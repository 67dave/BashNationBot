import json
from collections import defaultdict
from datetime import datetime, timezone
from statistics import mean

import story_radar as radar

WINDOW = 3


def compare(earlier, recent):
    return {
        "stars": mean(a["stars"] for a in recent)
                 - mean(a["stars"] for a in earlier),
        "destruction": mean(a["destruction"] for a in recent)
                       - mean(a["destruction"] for a in earlier),
        "triples": 100 * (
            mean(a["stars"] == 3 for a in recent)
            - mean(a["stars"] == 3 for a in earlier)
        )
    }


def summarize(attacks):
    return (
        f"Attacks: {len(attacks)} | "
        f"Avg stars: {mean(a['stars'] for a in attacks):.2f} | "
        f"Avg destruction: "
        f"{mean(a['destruction'] for a in attacks):.2f}% | "
        f"Triple rate: "
        f"{100 * mean(a['stars'] == 3 for a in attacks):.1f}%"
    )


def report_clan(tag, name, path):
    print("\n" + "=" * 65)
    print(name, tag)

    offense = defaultdict(list)
    defense = defaultdict(list)
    seen = set()

    with radar.connect(path) as db:
        rows = db.execute("""
            SELECT *
            FROM family_wars
            WHERE state='warEnded'
            ORDER BY end_time, round_number
        """).fetchall()

    for row in rows:
        raw = json.loads(row["raw_json"])

        own = raw["clan"]
        enemy = raw["opponent"]

        if own["tag"] != tag:
            own, enemy = enemy, own

        if own["tag"] != tag:
            continue

        if row["war_tag"] in seen:
            continue

        seen.add(row["war_tag"])

        attacks = radar.extract(own, enemy, row)
        incoming = radar.extract(enemy, own, row)

        for team, records in (
            (own, attacks), (enemy, incoming)
        ):
            best = {}

            for a in records:
                target = a["target_tag"]
                best[target] = max(
                    best.get(target, 0), a["stars"]
                )

            if (
                sum(best.values()) != team["stars"]
                or len(records) != team.get("attacks")
            ):
                print("WARNING: Unverified war:", row["war_tag"])
                break
        else:
            for a in attacks:
                offense[a["tag"]].append(a)

            # Use strongest enemy result per defended base.
            # Unattacked bases are not defensive evidence.
            defended = {}

            for a in incoming:
                player = a["target_tag"]
                old = defended.get(player)

                if old is None or (
                    a["stars"], a["destruction"]
                ) > (
                    old["stars"], old["destruction"]
                ):
                    defended[player] = a

            for player, a in defended.items():
                defense[player].append(a)

    print("Finalized wars observed:", len(seen))
    print("\n===== OFFENSIVE RISING STAR WATCH =====")

    qualified = 0
    emerging = 0

    for player, attacks in offense.items():
        player_name = attacks[-1]["name"]

        if len(attacks) < WINDOW * 2:
            emerging += 1

            print(
                player_name, player,
                "| Developing history:",
                len(attacks), "/", WINDOW * 2
            )

            if any(a["stars"] == 3 for a in attacks):
                print("EMERGING TALENT WATCH")
                print(summarize(attacks))

            continue

        earlier = attacks[-WINDOW * 2:-WINDOW]
        recent = attacks[-WINDOW:]

        changes = compare(earlier, recent)
        qualified += 1

        print("\n", player_name, player)
        print("EARLIER:", summarize(earlier))
        print("RECENT:", summarize(recent))

        print(
            f"Stars change: {changes['stars']:+.2f} | "
            f"Destruction change: "
            f"{changes['destruction']:+.2f} pp | "
            f"Triple rate change: "
            f"{changes['triples']:+.1f} pp"
        )

        if (
            changes["stars"] >= 0.30
            and changes["destruction"] >= 0
        ):
            print("OFFENSIVE RISING STAR CANDIDATE")

        if changes["triples"] >= 25:
            print("TRIPLE IMPROVEMENT CANDIDATE")

        if changes["destruction"] >= 10:
            print("DESTRUCTION IMPROVEMENT CANDIDATE")

        for label, window in (
            ("EARLIER", earlier),
            ("RECENT", recent)
        ):
            higher = [
                a for a in window
                if a["gap"] is not None and a["gap"] > 0
            ]

            print(
                label, "higher TH triples:",
                sum(a["stars"] == 3 for a in higher),
                "/", len(higher)
            )

            for a in window:
                radar.attack_line(a)

    print("\nAccounts with sufficient offensive history:",
          qualified)
    print("Accounts developing history:", emerging)

    print("\n===== DEFENSIVE RISING STAR WATCH =====")

    for player, attacks in defense.items():
        if len(attacks) < WINDOW * 2:
            continue

        earlier = attacks[-WINDOW * 2:-WINDOW]
        recent = attacks[-WINDOW:]

        stars_before = mean(a["stars"] for a in earlier)
        stars_after = mean(a["stars"] for a in recent)

        destruction_before = mean(
            a["destruction"] for a in earlier
        )

        destruction_after = mean(
            a["destruction"] for a in recent
        )

        if (
            stars_before - stars_after >= 0.30
            and destruction_after <= destruction_before
        ):
            print(
                recent[-1]["target"], player,
                "| DEFENSIVE IMPROVEMENT CANDIDATE"
            )

            print(
                f"Average stars conceded: "
                f"{stars_before:.2f} -> {stars_after:.2f}"
            )

            print(
                f"Average destruction conceded: "
                f"{destruction_before:.2f}% "
                f"-> {destruction_after:.2f}%"
            )

            for a in earlier + recent:
                radar.attack_line(a)


def main():
    print("===== BNSN RISING STAR INTELLIGENCE =====")
    print("Generated UTC:", datetime.now(timezone.utc).isoformat())
    print("Finalized CWL performances only.")
    print("Comparison: three earlier vs three recent observations.")
    print("Candidates are not official award winners.")
    print("Matchup and league difficulty require editorial review.")

    for tag, name, path in radar.CLANS:
        if path == radar.SPECIAL:
            print("\n===== INDEPENDENT SPECIAL INTEREST =====")

        report_clan(tag, name, path)

    print("\n===== END OF BNSN RISING STAR INTELLIGENCE =====")


if __name__ == "__main__":
    main()
