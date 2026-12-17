import json
import sqlite3
from collections import defaultdict, Counter
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
SEASON = datetime.now(timezone.utc).strftime("%Y-%m")

MAIN = BASE / "data/clan.db"
FAMILY = BASE / "data/family/players.db"
SPECIAL = BASE / "data/special/bash_cwl.db"

CLANS = [
    ("#YOURCLANTAG", "#BashNation", MAIN),
    ("#FAMILYCLAN_2", "Mad RaM", MAIN),
    ("#FAMILYCLAN_3", "I Hawks", MAIN),
    ("#FAMILYCLAN_4", "The Shadow Gate", MAIN),
    ("#FAMILYCLAN_5", "Bash CWL", SPECIAL)
]


def connect(path):
    db = sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro",
        uri=True,
        timeout=30
    )
    db.row_factory = sqlite3.Row
    return db


def percent(a, b):
    return round(100 * a / b, 2) if b else None


def extract(team, enemy, row):
    defenders = {
        m["tag"]: m
        for m in enemy.get("members", [])
    }

    results = []

    for player in team.get("members", []):
        for attack in player.get("attacks", []):
            target = defenders.get(
                attack["defenderTag"], {}
            )

            th = player.get("townhallLevel")
            enemy_th = target.get("townhallLevel")

            gap = (
                enemy_th - th
                if isinstance(th, int)
                and isinstance(enemy_th, int)
                else None
            )

            results.append({
                "tag": player["tag"],
                "name": player["name"],
                "th": th,
                "target": target.get("name", "?"),
                "target_tag": attack["defenderTag"],
                "target_th": enemy_th,
                "gap": gap,
                "stars": attack["stars"],
                "destruction": attack[
                    "destructionPercentage"
                ],
                "duration": attack.get("duration"),
                "order": attack["order"],
                "round": row["round_number"],
                "state": row["state"],
                "war": row["war_tag"],
                "observed": row["observed_at"]
            })

    return results


def attack_line(a):
    duration = a["duration"]

    print(
        f"R{a['round']} | {a['state']} | "
        f"{a['name']} {a['tag']} "
        f"TH{a['th']} vs "
        f"{a['target']} {a['target_tag']} "
        f"TH{a['target_th']} | "
        f"{a['stars']} stars | "
        f"{a['destruction']}% | "
        f"Duration: {duration}s | "
        f"Order: {a['order']} | "
        f"War: {a['war']}"
    )


def performance(attacks, label):
    triples = [
        a for a in attacks if a["stars"] == 3
    ]

    print("\n", label, sep="")
    print("Attacks:", len(attacks))
    print("Stars:", sum(a["stars"] for a in attacks))
    print("Triples:", len(triples))
    print("Triple rate:", percent(
        len(triples), len(attacks)
    ))

    if attacks:
        print("Average destruction:", round(
            sum(a["destruction"] for a in attacks)
            / len(attacks), 2
        ))

    for gap in (1, 2, 3):
        attempts = [
            a for a in attacks
            if a["gap"] == gap
        ]
        perfect = [
            a for a in attempts if a["stars"] == 3
        ]

        print(
            f"TH +{gap}:",
            len(perfect), "/", len(attempts),
            "triples"
        )

    higher = [
        a for a in attacks
        if a["gap"] is not None and a["gap"] > 0
    ]

    print(
        "All higher TH triples:",
        sum(a["stars"] == 3 for a in higher),
        "/", len(higher)
    )


def streaks(attacks):
    players = defaultdict(list)

    for a in attacks:
        players[a["tag"]].append(a)

    print("\nTRIPLE STREAK CANDIDATES")

    found = False

    for tag, records in players.items():
        records.sort(
            key=lambda a: (a["round"], a["order"])
        )

        run = []
        best = []

        for a in records:
            if a["stars"] != 3:
                run = []
                continue

            if run and (
                a["round"] != run[-1]["round"] + 1
            ):
                run = []

            run.append(a)

            if len(run) > len(best):
                best = list(run)

        if len(best) >= 2:
            found = True
            print(
                best[-1]["name"], tag,
                "| Longest observed streak:", len(best),
                "| Rounds:", ",".join(
                    str(a["round"]) for a in best
                ),
                "| Finalized attacks:",
                sum(a["state"] == "warEnded" for a in best),
                "| Current observed run:", len(run)
            )

            for a in best:
                attack_line(a)

    if not found:
        print("No qualifying streaks in available data.")


def clan_report(tag, name, path):
    print("\n" + "=" * 65)
    print(name, tag)
    print(
        "SPECIAL INTEREST"
        if path == SPECIAL
        else "HOME / FAMILY"
    )

    if not path.exists():
        print("WARNING: Database unavailable.")
        return

    offense = []
    defense = []

    with connect(path) as db:
        health = db.execute("""
            SELECT checked_at, status
            FROM family_checks
            WHERE clan_tag=?
            ORDER BY checked_at DESC LIMIT 1
        """, (tag,)).fetchone()

        if health:
            print("Last collection check:", *health)

        rows = db.execute("""
            SELECT *
            FROM family_wars
            WHERE substr(season, 1, 7)=?
            ORDER BY round_number, observed_at
        """, (SEASON,)).fetchall()

    selected = {}

    for row in rows:
        war = json.loads(row["raw_json"])
        own = war["clan"]
        enemy = war["opponent"]

        if own["tag"] != tag:
            own, enemy = enemy, own

        if own["tag"] != tag:
            continue

        selected[row["war_tag"]] = (
            row, own, enemy, war
        )

    print("\nWAR RESULTS AND PARTICIPATION")

    for row, own, enemy, war in selected.values():
        print(
            f"\nR{row['round_number']} | "
            f"{row['state']} | "
            f"{own['name']} {own['stars']} - "
            f"{enemy['stars']} {enemy['name']}"
        )

        print("War tag:", row["war_tag"])
        print("Observed UTC:", row["observed_at"])
        print("Scheduled end UTC:", row["end_time"])
        print(
            "Destruction:",
            own.get("destructionPercentage"),
            "-",
            enemy.get("destructionPercentage")
        )

        if row["state"] not in (
            "warEnded", "inWar"
        ):
            continue

        own_attacks = extract(own, enemy, row)
        enemy_attacks = extract(enemy, own, row)

        offense.extend(own_attacks)
        defense.extend(enemy_attacks)

        print(
            "Attacks:",
            len(own_attacks), "/", war.get("teamSize")
        )
        print(
            "Triples:",
            sum(a["stars"] == 3 for a in own_attacks)
        )

        counts = Counter(
            a["target_tag"] for a in own_attacks
        )

        if (
            all(n == 1 for n in counts.values())
            and sum(a["stars"] for a in own_attacks)
            == own["stars"]
        ):
            print("Offensive star totals verified.")
        else:
            print(
                "WARNING: Attack totals need review."
            )

        print("OFFENSE")

        for a in sorted(
            own_attacks, key=lambda a: a["order"]
        ):
            attack_line(a)

        print("DEFENSE")

        for a in sorted(
            enemy_attacks, key=lambda a: a["order"]
        ):
            attack_line(a)

    performance(
        [a for a in offense
         if a["state"] == "warEnded"],
        "FINALIZED WAR STATISTICS"
    )

    performance(
        offense,
        "COMBINED STATISTICS INCLUDING LIVE WARS"
    )

    rounds = Counter(
        row["round_number"]
        for row, own, enemy, war
        in selected.values()
    )

    if any(n > 1 for n in rounds.values()):
        print(
            "WARNING: Multiple wars for a round."
            " Streak calculation withheld."
        )
    else:
        streaks(offense)

    print("\nGIANT SLAYER CANDIDATES")

    giants = [
        a for a in offense
        if a["stars"] == 3
        and a["gap"] is not None
        and a["gap"] > 0
    ]

    for a in sorted(
        giants, key=lambda a: (
            -a["gap"], a["round"], a["order"]
        )
    ):
        attack_line(a)

    print("\nFASTEST RECORDED TRIPLES")

    fast = [
        a for a in offense
        if a["stars"] == 3
        and isinstance(a["duration"], int)
        and a["duration"] > 0
    ]

    for a in sorted(
        fast, key=lambda a: a["duration"]
    )[:10]:
        attack_line(a)

    print("\nNEAR-PERFECT ATTACKS")

    for a in offense:
        if a["stars"] == 2 and a["destruction"] >= 95:
            attack_line(a)

    print("\nDEFENSIVE HOLD CANDIDATES")
    print("Listed attacker first, defending player second.")

    for a in defense:
        if a["gap"] is None or a["gap"] > 0:
            continue

        if (
            a["stars"] <= 1
            or (
                a["stars"] == 2
                and a["destruction"] <= 85
            )
        ):
            attack_line(a)


def progression():
    print("\n===== POWER WATCH =====")
    print("Detected level increases, not exact upgrade times.")

    for path, table, old in (
        (MAIN, "player_upgrade_history", "previous_level"),
        (FAMILY, "upgrades", "old_level"),
        (SPECIAL, "special_upgrades", "previous_level")
    ):
        print("\nSOURCE:", path.relative_to(BASE))

        if not path.exists():
            print("WARNING: Database unavailable.")
            continue

        with connect(path) as db:
            rows = db.execute(f"""
                SELECT *
                FROM {table}
                WHERE substr(detected_at, 1, 7)=?
                ORDER BY detected_at
            """, (SEASON,)).fetchall()

        print("Detected upgrade events:", len(rows))

        for r in rows:
            clan = (
                r["clan_tag"]
                if "clan_tag" in r.keys()
                else (
                    "#FAMILYCLAN_5"
                    if path == SPECIAL
                    else "#YOURCLANTAG"
                )
            )

            print(
                clan, "|",
                r["player_name"], r["player_tag"],
                "|", r["category"],
                "|", r["village"],
                "|", r["item"],
                "|", r[old], "->", r["new_level"],
                "| Interval:",
                r["previous_observation"],
                "to", r["detected_at"]
            )


def contribution_report(path, table, tag=None):
    if not path.exists():
        print("WARNING: Database unavailable.")
        return

    query = f"""
        SELECT observed_at, raw_json
        FROM {table}
    """
    args = ()

    if tag:
        query += " WHERE clan_tag=?"
        args = (tag,)

    query += " ORDER BY observed_at"

    with connect(path) as db:
        rows = db.execute(query, args).fetchall()

    previous = None
    previous_time = None

    for row in rows:
        raw = json.loads(row["raw_json"])

        if isinstance(raw, dict):
            raw = raw.get(
                "items", raw.get(
                    "memberList", raw.get("members", [])
                )
            )

        current = {m["tag"]: m for m in raw}
        observed = row["observed_at"]

        if previous is not None:
            print("\nInterval:", previous_time, "to", observed)

            for player_tag, member in current.items():
                if player_tag not in previous:
                    print("JOINED:", member["name"], player_tag)
                    continue

                for field in (
                    "donations", "donationsReceived"
                ):
                    a = previous[player_tag].get(field)
                    b = member.get(field)

                    if not isinstance(a, int) or not isinstance(b, int):
                        continue

                    if b > a:
                        print(
                            member["name"], player_tag,
                            field, "+", b-a
                        )
                    elif b < a:
                        print(
                            member["name"], player_tag,
                            field, "COUNTER DECREASE",
                            a, "->", b
                        )

            for player_tag in previous.keys() - current.keys():
                print(
                    "LEFT:",
                    previous[player_tag]["name"],
                    player_tag
                )

        previous = current
        previous_time = observed

    if previous is not None:
        print("\nLatest recorded roster:", previous_time)
        print("Members:", len(previous))

        for member in sorted(
            previous.values(),
            key=lambda m: m.get("donations", 0),
            reverse=True
        ):
            print(
                member["name"], member["tag"],
                "| Donated:", member.get("donations"),
                "| Received:", member.get("donationsReceived")
            )

    if len(rows) < 2:
        print("Baseline only; no interval changes available.")


def main():
    print("===== BNSN STORY RADAR =====")
    print("Season:", SEASON)
    print("Generated UTC:", datetime.now(timezone.utc).isoformat())
    print("Recognition candidates, not editorial selections.")
    print("Coverage is limited to available observations.")

    for tag, name, path in CLANS:
        clan_report(tag, name, path)

    progression()

    print("\n===== CLAN PULSE =====")
    print("Observed counter changes, not exact donation times.")
    print("Decreases and new members are not counted as gains.")

    for tag, name, path in CLANS:
        print("\n---", name, "---")

        if tag == "#YOURCLANTAG":
            contribution_report(
                MAIN, "clan_roster_history", tag
            )
        elif path == SPECIAL:
            contribution_report(
                SPECIAL, "special_roster_history"
            )
        else:
            contribution_report(
                FAMILY, "roster_history", tag
            )

    print("\n===== END OF BNSN STORY RADAR =====")


if __name__ == "__main__":
    main()
