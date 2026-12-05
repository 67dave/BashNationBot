import json
from collections import defaultdict
from datetime import datetime, timezone
from fractions import Fraction

import story_radar as radar


class RecordBook:

    def __init__(self):
        self.records = {}
        self.challengers = []

    def add(self, scope, category, score, evidence, final=True):
        key = (scope, category)

        if not final:
            self.challengers.append((key, score, evidence))
            return

        current = self.records.get(key)

        if current is None or score > current[0]:
            self.records[key] = (score, [evidence])

        elif score == current[0]:
            if evidence not in current[1]:
                current[1].append(evidence)

    def show(self, prefix):
        for key in sorted(self.records):
            scope, category = key

            if not scope.startswith(prefix):
                continue

            score, holders = self.records[key]

            print("\n", scope, "|", category)

            for holder in holders:
                print(holder)

            if len(holders) > 1:
                print("Tied qualifying performances:", len(holders))

    def show_challengers(self):
        print("\n===== LIVE RECORD CHALLENGERS =====")
        found = False

        for key, score, evidence in self.challengers:
            current = self.records.get(key)

            if current is None:
                label = "PROVISIONAL FIRST BENCHMARK"

            elif score > current[0]:
                label = "POTENTIAL NEW RECORD"

            elif score == current[0]:
                label = "POTENTIAL RECORD TIE"

            else:
                continue

            found = True
            print("\n", label, "|", *key)
            print(evidence)

        if not found:
            print("No qualifying live challengers.")


def attack_evidence(a, clan, season):
    return (
        f"{clan} | {season} | R{a['round']} | "
        f"{a['name']} {a['tag']} TH{a['th']} vs "
        f"{a['target']} {a['target_tag']} "
        f"TH{a['target_th']} | "
        f"{a['stars']} stars | "
        f"{a['destruction']}% | "
        f"{a['duration']}s | "
        f"{a['state']} | War {a['war']} | "
        f"Order {a['order']} | "
        f"Observed {a['observed']}"
    )


def scopes(tag, name, path, player):
    prefix = (
        "SPECIAL"
        if path == radar.SPECIAL
        else "FAMILY"
    )

    return [
        f"{prefix} | OVERALL",
        f"{prefix} | CLAN | {name} {tag}",
        f"{prefix} | PERSONAL | {player}"
    ]


def verify_attacks(team, attacks):
    targets = {}

    for a in attacks:
        target = a["target_tag"]
        targets[target] = max(
            targets.get(target, 0), a["stars"]
        )

    return (
        sum(targets.values()) == team["stars"]
        and len(attacks) == team.get("attacks")
    )


def collect_clan(book, tag, name, path):
    print("\nCoverage:", name, tag)

    if not path.exists():
        print("WARNING: Database unavailable.")
        return

    with radar.connect(path) as db:
        rows = db.execute("""
            SELECT *
            FROM family_wars
            ORDER BY season, round_number
        """).fetchall()

    streaks = defaultdict(dict)
    round_wars = defaultdict(set)
    final_count = 0
    live_count = 0
    seasons = set()
    excluded = 0

    prefix = (
        "SPECIAL"
        if path == radar.SPECIAL
        else "FAMILY"
    )

    for row in rows:
        if row["state"] not in ("warEnded", "inWar"):
            continue

        raw = json.loads(row["raw_json"])
        own = raw["clan"]
        enemy = raw["opponent"]

        if own["tag"] != tag:
            own, enemy = enemy, own

        if own["tag"] != tag:
            continue

        season = row["season"][:7]
        group = row["group_id"]
        number = row["round_number"]
        final = row["state"] == "warEnded"

        round_wars[(season, group, number)].add(
            row["war_tag"]
        )

        offense = radar.extract(own, enemy, row)
        defense = radar.extract(enemy, own, row)

        if not (
            verify_attacks(own, offense)
            and verify_attacks(enemy, defense)
        ):
            excluded += 1
            print(
                "WARNING: Unverified attack totals:",
                row["war_tag"]
            )
            continue

        seasons.add(season)

        if final:
            final_count += 1
        else:
            live_count += 1

        for a in offense:
            detail = attack_evidence(a, name, season)

            player_scopes = scopes(
                tag, name, path, a["tag"]
            )

            key = (season, group, a["tag"])

            streaks[key].setdefault(
                number, []
            ).append(a)

            if a["stars"] != 3:
                continue

            duration = a["duration"]
            gap = a["gap"]

            for scope in player_scopes:
                if isinstance(duration, int) and duration > 0:
                    book.add(
                        scope, "FASTEST TRIPLE",
                        -duration, detail, final
                    )

                    if gap == 0:
                        book.add(
                            scope, "FASTEST SAME-TH TRIPLE",
                            -duration, detail, final
                        )

                    if gap is not None and gap > 0:
                        book.add(
                            scope, "FASTEST HIGHER-TH TRIPLE",
                            -duration, detail, final
                        )

                if gap is not None and gap > 0:
                    book.add(
                        scope, "LARGEST TH DISADVANTAGE OVERCOME",
                        gap, detail, final
                    )

        for a in defense:
            gap = a["gap"]

            if gap is None or gap > 0:
                continue

            if a["stars"] >= 3:
                continue

            detail = (
                "Defender: " + a["target"] + " | "
                + attack_evidence(a, name, season)
            )

            for scope in scopes(
                tag, name, path, a["target_tag"]
            ):
                score = (-a["stars"], -a["destruction"])

                book.add(
                    scope, "BEST DEFENSE VS EQUAL OR HIGHER TH",
                    score, detail, final
                )

                if gap < 0:
                    book.add(
                        scope, "BEST DEFENSE VS HIGHER TH",
                        score, detail, final
                    )

        size = raw.get("teamSize", 0)
        clan_scope = f"{prefix} | CLAN | {name} {tag}"

        if size:
            detail = (
                f"{season} R{number} | "
                f"{name} vs {enemy['name']} | "
                f"{own['stars']}/{size * 3} stars | "
                f"{own.get('destructionPercentage')}% "
                f"war destruction | "
                f"{len(offense)}/{size} attacks | "
                f"{row['state']} | War {row['war_tag']}"
            )

            book.add(
                clan_scope,
                "HIGHEST WAR SCORING PERCENTAGE",
                Fraction(own["stars"], size * 3),
                detail, final
            )

            destruction = own.get("destructionPercentage")

            if isinstance(destruction, (int, float)):
                book.add(
                    clan_scope,
                    "HIGHEST WAR DESTRUCTION",
                    destruction, detail, final
                )

            book.add(
                clan_scope,
                "HIGHEST PARTICIPATION RATE",
                Fraction(len(offense), size),
                detail, final
            )

    for (season, group, player), rounds in streaks.items():
        run = []

        for number in sorted(rounds):
            attacks = rounds[number]

            if len(round_wars[(season, group, number)]) != 1:
                run = []
                continue

            if len(attacks) != 1:
                run = []
                continue

            a = attacks[0]

            if a["stars"] != 3:
                run = []
                continue

            if run and number != run[-1]["round"] + 1:
                run = []

            run.append(a)

            detail = (
                f"{a['name']} {player} | {name} | "
                f"{season} | {len(run)} consecutive triples | "
                f"Rounds {run[0]['round']}-{number} | "
                f"Wars: {', '.join(x['war'] for x in run)}"
            )

            final = all(
                x["state"] == "warEnded"
                for x in run
            )

            for scope in scopes(tag, name, path, player):
                book.add(
                    scope, "LONGEST TRIPLE STREAK",
                    len(run), detail, final
                )

    print("Stored seasons:", ", ".join(sorted(seasons)))
    print("Verified finalized wars:", final_count)
    print("Verified live wars:", live_count)
    print("Excluded wars:", excluded)


def main():
    print("===== BNSN HISTORICAL RECORD BOOK =====")
    print("Generated UTC:", datetime.now(timezone.utc).isoformat())
    print("Records are limited to retained CWL observations.")
    print("Initial benchmarks are not newly broken records.")
    print("Finalized and live performances are kept separate.")
    print("Recorded attack durations are used as supplied.")
    print("Unattacked bases do not qualify as defenses.")

    book = RecordBook()

    for tag, name, path in radar.CLANS:
        collect_clan(book, tag, name, path)

    print("\n===== OFFICIAL FAMILY RECORDS =====")
    book.show("FAMILY | OVERALL")

    print("\n===== INDIVIDUAL CLAN RECORDS =====")
    book.show("FAMILY | CLAN")

    print("\n===== PERSONAL FAMILY RECORDS =====")
    book.show("FAMILY | PERSONAL")

    print("\n===== INDEPENDENT SPECIAL INTEREST =====")
    book.show("SPECIAL | OVERALL")
    book.show("SPECIAL | CLAN")
    book.show("SPECIAL | PERSONAL")

    book.show_challengers()

    print("\nEstablished record categories:", len(book.records))

    print("\n===== END OF BNSN RECORD BOOK =====")


if __name__ == "__main__":
    main()
