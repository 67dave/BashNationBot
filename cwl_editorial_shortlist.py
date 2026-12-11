"""Consolidated BNSN CWL editorial candidates."""

import argparse
from collections import defaultdict, Counter
from datetime import datetime
from zoneinfo import ZoneInfo

import cwl_greatest_moments as gm

VERSION = "0.19N-B4"

WEIGHTS = {
    "MATHEMATICAL VICTORY CLINCHER": 35,
    "COMPETITIVE COMEBACK": 30,
    "CLUTCH ATTACK": 25,
    "PERMANENT LEAD CHANGE": 20,
    "DEFENSIVE HERO": 20,
    "GIANT SLAYER": 20,
    "COMEBACK VICTORY": 10,
    "OFFENSIVE TRIPLE STREAK": 15,
    "CLOSEST BATTLES": 10,
}


def consolidate(moments):

    grouped = defaultdict(list)

    for m in moments:

        a = m["attack"]

        key = (
            m["clan_tag"],
            m["war"],
            a["order"] if a else None
        )

        grouped[key].append(m)

    stories = []

    for key, items in grouped.items():

        m = items[0]

        a = m["attack"]

        categories = sorted({
            item["category"]
            for item in items
        })

        weights = sorted(
            (
                WEIGHTS.get(c, 0)
                for c in categories
            ),
            reverse=True
        )

        # Secondary achievements receive
        # reduced weight to limit double counting.

        score = (
            weights[0]
            + sum(weights[1:]) * 0.35
        )

        margin = abs(
            m["final"][0] - m["final"][1]
        )

        if margin <= 1:
            score += 15

        elif margin <= 2:
            score += 10

        if m["result"] == "WIN":
            score += 5

        if a:

            usage = m["used"]

            stage = sum(usage) / (
                2 * m["size"]
            )

            score += 15 * stage

            if sum(usage) == 2 * m["size"]:
                score += 10

            if "GIANT SLAYER" in categories:

                score += 8 * max(
                    0, a["gap"] or 0
                )

        for item in items:

            if item["category"] in (
                "COMPETITIVE COMEBACK",
                "OFFENSIVE TRIPLE STREAK"
            ):

                score += min(
                    15,
                    item["importance"] * 0.15
                )

        stories.append({
            "key": key,
            "moment": m,
            "categories": categories,
            "evidence": items,
            "score": round(score, 2)
        })

    return sorted(
        stories,
        key=lambda s: (
            -s["score"],
            s["moment"]["clan"],
            s["moment"]["round"],
            s["key"][2] or 0
        )
    )



def balanced_selection(
    stories, limit=20,
    per_war=2, per_clan=6
):

    selected = []
    keys = set()

    clan_counts = Counter()
    war_counts = Counter()

    def take(story):

        m = story["moment"]

        clan = m["clan_tag"]
        war = (clan, m["war"])

        if story["key"] in keys:
            return

        if len(selected) >= limit:
            return

        if clan_counts[clan] >= per_clan:
            return

        if war_counts[war] >= per_war:
            return

        selected.append(story)
        keys.add(story["key"])

        clan_counts[clan] += 1
        war_counts[war] += 1

    for clan in dict.fromkeys(
        s["moment"]["clan_tag"]
        for s in stories
    ):

        for story in stories:

            if story["moment"]["clan_tag"] == clan:
                take(story)
                break

    for story in stories:
        take(story)

    return sorted(
        selected,
        key=lambda s: -s["score"]
    )


def render(story, rank):

    m = story["moment"]

    a = m["attack"]

    print(
        f"\n{rank}. {m['clan']} | "
        f"R{m['round']} vs {m['opponent']}"
    )

    print("Editorial score:", story["score"])

    print(
        "Categories:",
        " | ".join(story["categories"])
    )

    print(
        f"Final result: {m['result']} "
        f"{m['final'][0]}-{m['final'][1]}"
    )

    print(
        f"Final destruction: "
        f"{m['destruction'][0]:.2f}% - "
        f"{m['destruction'][1]:.2f}%"
    )

    if a:

        defensive = any(
            item["category"] == "DEFENSIVE HERO"
            or (
                item["category"]
                == "MATHEMATICAL VICTORY CLINCHER"
                and "enemy attack" in item["detail"]
            )
            for item in story["evidence"]
        )

        if defensive:

            print(
                f"Recognition subject: "
                f"{a['target']} {a['target_tag']} "
                "(defending player)"
            )

        elif story["categories"] == [
            "OFFENSIVE TRIPLE STREAK"
        ]:

            print(
                "Recognition subject: Team streak; "
                "credit all listed contributors."
            )

        else:

            print(
                f"Recognition subject: "
                f"{a['name']} {a['tag']}"
            )

        if (
            "OFFENSIVE TRIPLE STREAK"
            in story["categories"]
            and len(story["categories"]) > 1
        ):

            print(
                "Also credit all listed "
                "team streak contributors."
            )

        print(
            f"Attack #{a['order']} | "
            f"Attacker: {a['name']} {a['tag']} "
            f"TH{a['th']}"
        )

        print(
            f"Defender: {a['target']} "
            f"{a['target_tag']} "
            f"TH{a['target_th']}"
        )

        print(
            f"Attack result: {a['stars']} stars | "
            f"{a['destruction']}% | "
            f"Duration: {a['duration']}s"
        )

        before = m["before"]
        after = m["after"]

        print(
            f"Score: {before[0]}-{before[1]} "
            f"-> {after[0]}-{after[1]}"
        )

        print(
            "Attacks used:",
            f"{m['used'][0]}/{m['size']}",
            "-",
            f"{m['used'][1]}/{m['size']}"
        )

    for item in story["evidence"]:

        print(
            f"  {item['category']}: "
            f"{item['detail']}"
        )

    print("War tag:", m["war"])
    print("Archive observed:", m["observed"])


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--season",
        default=datetime.now(
            ZoneInfo("America/New_York")
        ).strftime("%Y-%m")
    )

    parser.add_argument(
        "--limit", type=int, default=25
    )

    parser.add_argument(
        "--per-clan", type=int, default=5
    )

    args = parser.parse_args()

    if args.limit < 1 or args.per_clan < 1:
        parser.error("Limits must be positive")

    datetime.strptime(args.season, "%Y-%m")

    moments, coverage, warnings = gm.collect(
        args.season
    )

    stories = consolidate(moments)

    print("===== BNSN CWL EDITORIAL SHORTLIST =====")
    print("Version:", VERSION)
    print("Source engine:", gm.VERSION)
    print("Season:", args.season)
    print("Finalized wars only.")
    print("Private editorial candidates.")
    print("Scores are editorial heuristics.")
    print("Scores are not player ratings.")
    print("Actual broadcast recognition not evaluated.")
    print("Replay availability and strategy not verified.")
    print("Attack order is not an exact timestamp.")
    print("Defensive events credit the defending player.")

    print("\n===== COVERAGE =====")

    for line in coverage:
        print(line)

    for warning in warnings:
        print("WARNING:", warning)

    print("\nSource candidates:", len(moments))
    print("Consolidated records:", len(stories))

    print("\n===== OVERALL EDITORIAL SHORTLIST =====")

    for rank, story in enumerate(
        stories[:args.limit], 1
    ):

        render(story, rank)


    print()
    print("===== BALANCED FINALE SELECTION =====")
    print("Maximum two candidates per war.")
    print("Maximum six candidates per clan.")
    print("All available clans represented where possible.")
    print("Editorial diversity constraints, not player ratings.")

    balanced = balanced_selection(stories)

    for rank, story in enumerate(balanced, 1):
        render(story, rank)

    print()
    print("Balanced selection coverage:")

    for clan, count in sorted(
        Counter(
            s["moment"]["clan"]
            for s in balanced
        ).items()
    ):
        print(clan, count)

    print("\n===== BEST MOMENTS BY CLAN =====")

    for tag, name, _ in gm.radar.CLANS:

        print("\n" + "=" * 65)
        print(name)

        selected = [
            s for s in stories
            if s["moment"]["clan_tag"] == tag
        ]

        for rank, story in enumerate(
            selected[:args.per_clan], 1
        ):

            render(story, rank)

    print("\n===== END OF CWL EDITORIAL SHORTLIST =====")


if __name__ == "__main__":
    main()
