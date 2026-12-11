"""Season-wide CWL editorial intelligence."""

import argparse
import json
from collections import defaultdict, Counter
from contextlib import closing
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import story_radar as radar
import war_intelligence as wi
import league_clinching as lc

VERSION = "0.19N-B2"
EASTERN = ZoneInfo("America/New_York")


def competitive_deficit(
    ours, theirs, own_used, enemy_used
):
    advantage = max(0, enemy_used - own_used)

    return max(
        0, theirs - ours - 3 * advantage
    )


def ceiling(best, remaining):

    deficits = sorted(
        (3 - s for s in best.values()),
        reverse=True
    )

    return sum(best.values()) + sum(
        deficits[:remaining]
    )


def analyze(row, war, tag, name):

    own = war["clan"]
    enemy = war["opponent"]

    if enemy["tag"] == tag:
        own, enemy = enemy, own

    assert own["tag"] == tag

    assert row["state"] == war["state"]

    size = int(war["teamSize"])
    allowance = int(war.get("attacksPerMember", 1))

    assert size > 0
    assert allowance == 1

    lc.assess(own, enemy, size, allowance)
    lc.assess(enemy, own, size, allowance)

    report = wi.analyze(war, tag)

    assert report["score_verified"]
    assert report["attack_order_complete"]

    attacks = {}

    for team, opponent in (
        (own, enemy),
        (enemy, own)
    ):

        for a in radar.extract(team, opponent, row):

            assert a["order"] not in attacks
            attacks[a["order"]] = a

    timeline = report["timeline"]

    assert len(timeline) == len(attacks)

    final = (
        int(own["stars"]),
        int(enemy["stars"])
    )

    destruction = (
        float(own["destructionPercentage"]),
        float(enemy["destructionPercentage"])
    )

    won = (
        final[0], destruction[0]
    ) > (
        final[1], destruction[1]
    )

    lost = (
        final[0], destruction[0]
    ) < (
        final[1], destruction[1]
    )

    result = (
        "WIN" if won
        else "LOSS" if lost
        else "DRAW"
    )

    margin = final[0] - final[1]

    moments = []

    def add(category, importance, detail,
            a=None, before=None, after=None,
            used=None):

        moments.append({
            "category": category,
            "importance": round(importance, 4),
            "detail": detail,
            "clan": name,
            "clan_tag": tag,
            "opponent": enemy["name"],
            "round": row["round_number"],
            "war": row["war_tag"],
            "observed": row["observed_at"],
            "state": row["state"],
            "size": size,
            "result": result,
            "final": final,
            "destruction": destruction,
            "attack": a,
            "before": before,
            "after": after,
            "used": used,
        })

    previous = (0, 0)

    used = {
        tag: 0,
        enemy["tag"]: 0
    }

    best = {
        m["tag"]: 0
        for m in own["members"]
    }

    deepest_deficit = 0
    recovered_deficit = 0

    deepest_competitive = 0
    recovered_competitive = 0
    competitive_context = None

    clinched = False
    permanent = None

    final_defenses = {}

    for t in timeline:

        a = attacks[t["order"]]

        side = t["side"]

        after = (
            t["our_score"],
            t["enemy_score"]
        )

        before_margin = previous[0] - previous[1]
        after_margin = after[0] - after[1]

        used[side] += 1

        usage = (
            used[tag], used[enemy["tag"]]
        )

        stage = sum(usage) / (2 * size)

        if after_margin < 0:

            deepest_deficit = max(
                deepest_deficit,
                -after_margin
            )

        adjusted = competitive_deficit(
            after[0], after[1],
            usage[0], usage[1]
        )

        if adjusted > deepest_competitive:
            deepest_competitive = adjusted
            competitive_context = (
                after, usage, a["order"]
            )

        if side == tag:

            if before_margin <= 0 and after_margin > 0:

                permanent = (
                    a, previous, after, usage
                )

                if won and deepest_deficit >= 3:

                    if deepest_deficit > recovered_deficit:

                        recovered_deficit = deepest_deficit

                        add(
                            "COMEBACK VICTORY",
                            100 * deepest_deficit / (3 * size),
                            f"Recovered a {deepest_deficit}-star "
                            "scoreboard deficit and moved ahead.",
                            a, previous, after, usage
                        )

                if (
                    won
                    and deepest_competitive >= 2
                    and deepest_competitive
                        > recovered_competitive
                ):
                    recovered_competitive = (
                        deepest_competitive
                    )

                    peak, peak_used, peak_order = (
                        competitive_context
                    )

                    add(
                        "COMPETITIVE COMEBACK",
                        100 * deepest_competitive
                        / (3 * size),
                        f"Recovered an attack-adjusted "
                        f"deficit of {deepest_competitive} stars. "
                        f"Peak context: {peak[0]}-{peak[1]}, "
                        f"attacks used {peak_used[0]}-{peak_used[1]}, "
                        f"after attack #{peak_order}.",
                        a, previous, after, usage
                    )

                deepest_competitive = 0
                competitive_context = None
                deepest_deficit = 0

            elif after_margin <= 0:

                permanent = None

            if (
                t["new_stars"] > 0
                and before_margin <= 0
                and after_margin >= 0
                and stage >= 0.5
            ):

                add(
                    "CLUTCH ATTACK",
                    100 * stage
                    + 10 * t["new_stars"],
                    "Late-stage equalizer or "
                    "go-ahead scoring contribution.",
                    a, previous, after, usage
                )

            if (
                a["stars"] == 3
                and a["gap"] is not None
                and a["gap"] > 0
            ):

                add(
                    "GIANT SLAYER",
                    100 * a["gap"]
                    + 20 * stage
                    + 5 * t["new_stars"],
                    f"Tripled a Town Hall "
                    f"{a['gap']} level(s) higher; "
                    f"+{t['new_stars']} scoreboard stars.",
                    a, previous, after, usage
                )

        else:

            target = a["target_tag"]

            best[target] = max(
                best[target], a["stars"]
            )

            old = final_defenses.get(target)

            if old is None or (
                a["stars"], a["destruction"]
            ) > (
                old[0]["stars"],
                old[0]["destruction"]
            ):

                final_defenses[target] = (
                    a, previous, after, usage
                )

            if after_margin <= 0:
                permanent = None

        remaining_enemy = size - used[enemy["tag"]]

        enemy_ceiling = ceiling(
            best, remaining_enemy
        )

        assert sum(best.values()) == after[1]

        if (
            not clinched
            and after[0] > enemy_ceiling
        ):

            clinched = True

            add(
                "MATHEMATICAL VICTORY CLINCHER",
                100 * stage,
                f"Opponent's remaining star ceiling "
                f"was {enemy_ceiling}. "
                f"Our score was {after[0]}. "
                + (
                    "Secured by an own-clan attack."
                    if side == tag
                    else (
                        "Victory secured following "
                        f"an enemy attack against "
                        f"{a['target']} {a['target_tag']}, "
                        f"which conceded "
                        f"{a['stars']} attack stars."
                    )
                ),
                a, previous, after, usage
            )

        previous = after

    if won and margin > 0 and permanent:

        a, before, after, usage = permanent

        add(
            "PERMANENT LEAD CHANGE",
            100 * sum(usage) / (2 * size),
            "Established the final uninterrupted "
            "strict star lead.",
            a, before, after, usage
        )

    if won and 0 <= margin <= 2:

        for a, before, after, usage in final_defenses.values():

            if a["stars"] >= 3:
                continue

            saved = 3 - a["stars"]

            if saved < margin:
                continue

            add(
                "DEFENSIVE HERO",
                100 * saved
                + (100 - a["destruction"]) / 10,
                f"Final best enemy result against "
                f"{a['target']} was {a['stars']} stars, "
                f"{a['destruction']}% destruction. "
                f"War margin: {margin} stars. "
                "Contribution, not proof of sole causation.",
                a, before, after, usage
            )

    if abs(margin) <= 2:

        add(
            "CLOSEST BATTLES",
            100 - 100 * abs(margin) / (3 * size),
            "Destruction-decided or drawn war."
            if margin == 0
            else f"Finished with a "
                 f"{abs(margin)}-star margin."
        )

    # Consecutive own-clan triples.

    streak = []
    runs = []

    previous = (0, 0)
    used_own = 0
    used_enemy = 0

    for t in timeline:

        after = (
            t["our_score"],
            t["enemy_score"]
        )

        if t["side"] == tag:

            used_own += 1

            if t["stars"] == 3:

                streak.append((
                    attacks[t["order"]],
                    previous,
                    after,
                    (used_own, used_enemy)
                ))

            else:

                if streak:
                    runs.append(streak)

                streak = []

        else:
            used_enemy += 1

        previous = after

    if streak:
        runs.append(streak)

    for run in runs:

        if len(run) < 4:
            continue

        first = run[0]
        last = run[-1]

        players = ", ".join(
            item[0]["name"]
            for item in run
        )

        add(
            "OFFENSIVE TRIPLE STREAK",
            100 * len(run) / size,
            f"{len(run)} consecutive own-clan triples. "
            f"Attack orders {first[0]['order']}"
            f"-{last[0]['order']}. "
            f"Players: {players}. "
            f"Run starting score: "
            f"{first[1][0]}-{first[1][1]}. "
            "Enemy attacks may occur between triples.",
            last[0], last[1], last[2], last[3]
        )

    return moments


def render_moment(m, rank):

    print(
        f"\n{rank}. {m['clan']} | "
        f"R{m['round']} vs {m['opponent']}"
    )

    print(m["detail"])

    print(
        f"Result: {m['result']} | "
        f"{m['final'][0]}-{m['final'][1]} | "
        f"{m['size']}v{m['size']}"
    )

    print(
        "Destruction:",
        f"{m['destruction'][0]:.2f}%",
        "-",
        f"{m['destruction'][1]:.2f}%"
    )

    a = m["attack"]

    if a:

        print(
            f"Attack #{a['order']} | "
            f"{a['name']} {a['tag']} "
            f"TH{a['th']} vs "
            f"{a['target']} {a['target_tag']} "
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
            "Attacks used after event:",
            f"{m['used'][0]}/{m['size']}",
            "-",
            f"{m['used'][1]}/{m['size']}"
        )

    print("War tag:", m["war"])
    print("Archive observed:", m["observed"])


def collect(season):

    all_moments = []
    coverage = []
    warnings = []

    for tag, name, path in radar.CLANS:

        try:

            with closing(radar.connect(path)) as db:

                db.execute("BEGIN")

                groups = db.execute("""
                    SELECT *
                    FROM family_groups
                    WHERE substr(season,1,7)=?
                """, (season,)).fetchall()

                matched = []

                for group in groups:

                    raw = json.loads(group["raw_json"])

                    if tag in {
                        c["tag"] for c in raw["clans"]
                    }:

                        matched.append((group, raw))

                assert len(matched) == 1

                group, raw = matched[0]

                rows = db.execute("""
                    SELECT *
                    FROM family_wars
                    WHERE group_id=?
                    AND substr(season,1,7)=?
                    ORDER BY round_number, war_tag
                """, (
                    group["group_id"], season
                )).fetchall()

            expected = len(raw["rounds"])
            selected = []

            scheduled = {
                w: number
                for number, r in enumerate(
                    raw["rounds"], 1
                )
                for w in r.get("warTags", [])
                if w != "#0"
            }

            for row in rows:

                war = json.loads(row["raw_json"])

                if tag not in (
                    war["clan"]["tag"],
                    war["opponent"]["tag"]
                ):
                    continue

                selected.append((row, war))

            rounds = Counter(
                row["round_number"]
                for row, _ in selected
            )

            states = Counter(
                row["state"]
                for row, _ in selected
            )

            verified = 0

            for row, war in selected:

                if row["state"] != "warEnded":
                    continue

                try:

                    assert rounds[row["round_number"]] == 1

                    assert scheduled.get(
                        row["war_tag"]
                    ) == row["round_number"]

                    moments = analyze(
                        row, war, tag, name
                    )

                    all_moments.extend(moments)
                    verified += 1

                except Exception as exc:

                    warnings.append(
                        f"{name} | R{row['round_number']} "
                        f"| {row['war_tag']} | "
                        f"{type(exc).__name__}: {exc}"
                    )

            coverage.append(
                f"{name} | Expected: {expected} | "
                f"Verified finalized: {verified} | "
                f"Live: {states['inWar']} | "
                f"Preparation: {states['preparation']} | "
                f"Archived: {len(selected)}"
            )

            if len(selected) != expected:

                warnings.append(
                    f"{name}: "
                    "Incomplete scheduled war coverage."
                )

        except Exception as exc:

            warnings.append(
                f"{name}: {type(exc).__name__}: {exc}"
            )

    return all_moments, coverage, warnings


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--season",
        default=datetime.now(EASTERN).strftime("%Y-%m")
    )

    parser.add_argument(
        "--limit", type=int, default=15
    )

    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit must be positive")

    datetime.strptime(args.season, "%Y-%m")

    moments, coverage, warnings = collect(
        args.season
    )

    print("===== BNSN CWL GREATEST MOMENTS =====")
    print("Engine version:", VERSION)
    print("Season:", args.season)
    print("Generated:", datetime.now(timezone.utc))
    print("Finalized wars only.")
    print("Rankings are editorial heuristics by category.")
    print("Rankings are not probabilities or player ratings.")
    print("Candidates may overlap across categories.")
    print("Scoreboard deficits can reflect unequal attacks used.")
    print("Competitive deficits adjust for attack usage.")
    print("Adjusted deficits are editorial heuristics.")
    print("Triple streaks count consecutive own-clan attacks.")
    print("Close battles have a margin of two stars or fewer.")
    print("Attack order is not an execution timestamp.")
    print("War observation time is not attack time.")
    print("No claims about replay availability or strategy.")
    print("Recognition candidates, not actual aired features.")

    print("\n===== COVERAGE =====")

    for line in coverage:
        print(line)

    for warning in warnings:
        print("WARNING:", warning)

    print("\nTotal candidate records:", len(moments))

    groups = defaultdict(list)

    for m in moments:
        groups[m["category"]].append(m)

    for category, items in groups.items():

        print("\n" + "=" * 65)
        print(category)
        print("Candidates:", len(items))

        items.sort(
            key=lambda m: (
                -m["importance"],
                m["clan"],
                m["round"]
            )
        )

        for rank, m in enumerate(
            items[:args.limit], 1
        ):

            render_moment(m, rank)


    print()
    print("===== SEASON NARRATIVES =====")

    for tag, name, _ in radar.CLANS:

        close = [
            m for m in moments
            if m["clan_tag"] == tag
            and m["category"] == "CLOSEST BATTLES"
        ]

        losses = [
            m for m in close
            if m["result"] == "LOSS"
        ]

        wins = [
            m for m in close
            if m["result"] == "WIN"
        ]

        draws = [
            m for m in close
            if m["result"] == "DRAW"
        ]

        print()
        print(name)
        print("Close victories:", len(wins))
        print("Close defeats:", len(losses))
        print("Exact draws:", len(draws))

        print(
            "One-star defeats:",
            sum(
                m["final"][1] - m["final"][0] == 1
                for m in losses
            )
        )

        print(
            "Combined star margin of close defeats:",
            sum(
                m["final"][1] - m["final"][0]
                for m in losses
            )
        )

        for m in sorted(
            losses, key=lambda x: x["round"]
        ):
            print(
                f"  R{m['round']} vs {m['opponent']} "
                f"| {m['final'][0]}-{m['final'][1]} "
                f"| War: {m['war']}"
            )

    print("\n===== PER-CLAN CANDIDATE COVERAGE =====")

    for tag, name, _ in radar.CLANS:

        print("\n", name)

        counts = Counter(
            m["category"]
            for m in moments
            if m["clan_tag"] == tag
        )

        for category, count in sorted(counts.items()):
            print(category + ":", count)

    print("\n===== END OF CWL GREATEST MOMENTS =====")


if __name__ == "__main__":
    main()
