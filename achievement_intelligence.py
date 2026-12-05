import json
from collections import defaultdict
from datetime import datetime, timezone

import story_radar as radar


def evidence(attack):
    radar.attack_line(attack)


def report_clan(tag, name, path):
    print("\n" + "=" * 65)
    print(name, tag)
    print("Season:", radar.SEASON)

    if not path.exists():
        print("WARNING: Database unavailable.")
        return

    offense = defaultdict(list)
    defense = defaultdict(list)
    roster_rounds = defaultdict(set)
    completed_rounds = set()
    observed_rounds = set()
    live_rounds = set()
    seen_wars = set()
    war_rounds = set()
    team_records = []
    two_way = []
    giants = []
    near_perfect = []
    fast = []

    with radar.connect(path) as db:
        rows = db.execute("""
            SELECT *
            FROM family_wars
            WHERE substr(season, 1, 7)=?
            ORDER BY round_number, observed_at
        """, (radar.SEASON,)).fetchall()

    for row in rows:
        war = json.loads(row["raw_json"])
        own = war["clan"]
        enemy = war["opponent"]

        if own["tag"] != tag:
            own, enemy = enemy, own

        if own["tag"] != tag:
            continue

        if row["war_tag"] in seen_wars:
            continue

        seen_wars.add(row["war_tag"])

        if row["state"] not in ("warEnded", "inWar"):
            continue

        number = row["round_number"]

        if number in war_rounds:
            print("WARNING: Multiple wars for the same round.")
            print("Achievement analysis withheld for this clan.")
            return

        war_rounds.add(number)
        observed_rounds.add(number)

        if row["state"] == "warEnded":
            completed_rounds.add(number)
        else:
            live_rounds.add(number)

        for member in own.get("members", []):
            roster_rounds[member["tag"]].add(number)

        attacks = radar.extract(own, enemy, row)
        incoming = radar.extract(enemy, own, row)

        holds = defaultdict(list)

        for a in incoming:
            defense[a["target_tag"]].append(a)

            if (
                a["gap"] is not None
                and a["gap"] <= 0
                and (
                    a["stars"] <= 1
                    or (
                        a["stars"] == 2
                        and a["destruction"] <= 85
                    )
                )
            ):
                holds[a["target_tag"]].append(a)

        for a in attacks:
            offense[a["tag"]].append(a)

            if a["stars"] == 3:
                if a["gap"] is not None and a["gap"] > 0:
                    giants.append(a)

                if isinstance(a["duration"], int) and a["duration"] > 0:
                    fast.append(a)

                for hold in holds[a["tag"]]:
                    two_way.append((a, hold))

            elif a["stars"] == 2 and a["destruction"] >= 95:
                near_perfect.append(a)

        size = war.get("teamSize", 0)
        maximum = size * 3

        team_records.append({
            "round": number,
            "state": row["state"],
            "opponent": enemy["name"],
            "stars": own["stars"],
            "maximum": maximum,
            "attacks": len(attacks),
            "size": size,
            "destruction": own.get("destructionPercentage")
        })

    print("Completed rounds:", sorted(completed_rounds))
    print("Live rounds:", sorted(live_rounds))

    print("\n===== TRIPLE THREAT =====")

    for player, attacks in offense.items():
        attacks.sort(key=lambda a: a["round"])

        run = []
        best = []

        for a in attacks:
            if a["stars"] != 3:
                run = []
                continue

            if run and a["round"] != run[-1]["round"] + 1:
                run = []

            run.append(a)

            if len(run) > len(best):
                best = list(run)

        if len(best) < 2:
            continue

        label = (
            "TRIPLE THREAT"
            if len(best) >= 3
            else "TWO-TRIPLE STREAK"
        )

        print(
            "\n", label, "|",
            best[-1]["name"], player,
            "| Best streak:", len(best),
            "| Finalized:",
            sum(a["state"] == "warEnded" for a in best)
        )

        for a in best:
            evidence(a)

        latest = max(observed_rounds)

        if run and run[-1]["round"] == latest:
            print("Current observed streak:", len(run))

        elif run and latest in live_rounds:
            print("Awaiting next observed attack.")

        else:
            print("Current streak not confirmed.")

    print("\n===== PERFECT CAMPAIGN WATCH =====")
    print("Perfect season awards withheld until full schedule verified.")

    for player, attacks in offense.items():
        rounds = {a["round"] for a in attacks}

        if (
            len(attacks) >= 2
            and rounds == observed_rounds
            and len(attacks) == len(rounds)
            and all(a["stars"] == 3 for a in attacks)
        ):
            print(
                attacks[-1]["name"], player,
                "| Perfect through",
                len(rounds), "observed rounds",
                "| Stars:", sum(a["stars"] for a in attacks)
            )

    print("\n===== GIANT SLAYERS =====")

    for a in sorted(
        giants,
        key=lambda a: (-a["gap"], a["round"], a["order"])
    ):
        print("Town Hall disadvantage:", a["gap"])
        evidence(a)

    print("\n===== TWO-WAY STANDOUTS =====")

    for attack, hold in two_way:
        print(
            "\n", attack["name"], attack["tag"],
            "| Round:", attack["round"]
        )

        print("OFFENSIVE PERFORMANCE")
        evidence(attack)

        print("DEFENSIVE PERFORMANCE")
        evidence(hold)

    print("\n===== DEFENSIVE CONSISTENCY =====")

    for player, attacks in defense.items():
        attacks.sort(key=lambda a: (
            a["round"], a["order"]
        ))

        run = []
        best = []

        for a in attacks:
            if a["stars"] >= 3:
                run = []
                continue

            if run and a["round"] != run[-1]["round"] + 1:
                run = []

            run.append(a)

            if len(run) > len(best):
                best = list(run)

        if len(best) >= 2:
            print(
                "\n", best[-1]["target"], player,
                "| Consecutive rounds with recorded holds:",
                len(best)
            )

            for a in best:
                evidence(a)

    print("\n===== FASTEST RECORDED TRIPLES =====")

    for a in sorted(
        fast, key=lambda a: a["duration"]
    )[:10]:
        evidence(a)

    print("\n===== NEAR PERFECTION =====")

    for a in near_perfect:
        evidence(a)

    print("\n===== TEAM ACHIEVEMENTS =====")

    for r in team_records:
        print(
            "Round", r["round"],
            "|", r["state"],
            "| vs", r["opponent"],
            "| Stars:", r["stars"], "/", r["maximum"],
            "| Attacks:", r["attacks"], "/", r["size"],
            "| War destruction:", r["destruction"]
        )

        if r["size"] and r["attacks"] == r["size"]:
            print("PERFECT PARTICIPATION")

        if r["maximum"] and r["stars"] == r["maximum"]:
            print("FLAWLESS OFFENSIVE SCORE")

        elif r["maximum"] and r["stars"] == r["maximum"] - 1:
            print("ONE STAR SHORT OF PERFECTION")


def main():
    print("===== BNSN ADVANCED ACHIEVEMENT INTELLIGENCE =====")
    print("Generated UTC:", datetime.now(timezone.utc).isoformat())
    print("Recognition candidates, not awarded honors.")
    print("Live-war achievements are provisional.")
    print("Historical comparisons limited to stored observations.")

    print("\n===== OFFICIAL CLAN FAMILY =====")

    for tag, name, path in radar.CLANS:
        if path == radar.MAIN:
            report_clan(tag, name, path)

    print("\n===== INDEPENDENT SPECIAL INTEREST =====")

    for tag, name, path in radar.CLANS:
        if path == radar.SPECIAL:
            report_clan(tag, name, path)

    print("\n===== END OF BNSN ACHIEVEMENT INTELLIGENCE =====")


if __name__ == "__main__":
    main()
