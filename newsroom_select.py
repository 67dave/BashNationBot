import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import bot_store
import story_radar as radar

BASE = Path(__file__).resolve().parent


def section(title, module, *args):
    print("\n===== " + title + " =====", flush=True)

    subprocess.run(
        [sys.executable, str(BASE / module), *args],
        cwd=BASE,
        check=True
    )


def family():
    section(
        "AROUND THE FAMILY",
        "family_intelligence.py",
        "--report"
    )

    for tag, name, path in radar.CLANS:
        if path == radar.MAIN:
            radar.clan_report(tag, name, path)


def pulse():
    section(
        "BASHNATION CLAN PULSE",
        "clan_activity.py",
        "--report"
    )

    for tag, name, path in radar.CLANS:
        if tag == "#YOURCLANTAG":
            continue

        print("\n===== " + name + " =====")

        if path == radar.SPECIAL:
            radar.contribution_report(
                path, "special_roster_history"
            )
        else:
            radar.contribution_report(
                radar.FAMILY, "roster_history", tag
            )


    print("", flush=True)

    subprocess.run(
        [sys.executable, str(BASE / "hero_progression.py")],
        cwd=BASE,
        check=True
    )

    print("", flush=True)

    result = subprocess.run(
        [
            sys.executable,
            str(BASE / "progression_recognition.py")
        ],
        cwd=BASE,
        check=False
    )

    if result.returncode:
        print(
            "WARNING: Combined progression recognition unavailable."
        )



def special():
    section(
        "CWL SPECIAL INTEREST",
        "special_intelligence.py",
        "--report"
    )

    for tag, name, path in radar.CLANS:
        if path == radar.SPECIAL:
            radar.clan_report(tag, name, path)


def replays():
    section(
        "WEBSITE REPLAY SUBMISSIONS",
        "website_replay_intelligence.py"
    )

    section(
        "REPLAY REQUESTS",
        "replay_scout.py",
        "--report"
    )

    print("\n===== APPROVED BNSN REPLAYS =====")

    with bot_store.read() as db:
        rows = db.execute("""
            SELECT id, player_name, opponent,
                   description, created_at
            FROM replay_library
            WHERE bnsn_allowed=1
            ORDER BY id DESC
        """).fetchall()

    if not rows:
        print("No approved replay submissions.")

    for row in rows:
        print(*row, sep=" | ")


def round_report(number):
    print("Requested CWL round:", number)
    print("Season:", radar.SEASON)
    print("Clans may be on different CWL rounds.")

    for tag, name, path in radar.CLANS:
        print("\n===== " + name + " =====")

        if not path.exists():
            print("WARNING: Database unavailable.")
            continue

        with radar.connect(path) as db:
            rows = db.execute("""
                SELECT *
                FROM family_wars
                WHERE substr(season, 1, 7)=?
                  AND round_number=?
                ORDER BY observed_at
            """, (
                radar.SEASON, number
            )).fetchall()

        found = False

        for row in rows:
            war = json.loads(row["raw_json"])

            own = war["clan"]
            enemy = war["opponent"]

            if own["tag"] != tag:
                own, enemy = enemy, own

            if own["tag"] != tag:
                continue

            found = True

            print("War tag:", row["war_tag"])
            print("State:", row["state"])
            print("Observed UTC:", row["observed_at"])
            print("Scheduled end:", row["end_time"])

            print(
                own["name"], own["stars"],
                "-", enemy["stars"], enemy["name"]
            )

            print(
                "Destruction:",
                own.get("destructionPercentage"),
                "-",
                enemy.get("destructionPercentage")
            )

            if row["state"] not in (
                "inWar", "warEnded"
            ):
                continue

            offense = radar.extract(own, enemy, row)
            defense = radar.extract(enemy, own, row)

            print(
                "Attacks used:",
                len(offense), "/", war.get("teamSize")
            )

            radar.performance(
                offense, "ROUND PERFORMANCE"
            )

            print("\nOFFENSE")

            for attack in sorted(
                offense, key=lambda a: a["order"]
            ):
                radar.attack_line(attack)

            print("\nDEFENSE")

            for attack in sorted(
                defense, key=lambda a: a["order"]
            ):
                radar.attack_line(attack)

        if not found:
            print("Round not yet available.")


def main():
    parser = argparse.ArgumentParser(
        description="BNSN Unified Newsroom"
    )

    options = parser.add_mutually_exclusive_group()

    for flag in (
        "cwl", "family", "power", "pulse",
        "special", "records", "replays", "league"
    ):
        options.add_argument(
            "--" + flag, action="store_true"
        )

    options.add_argument(
        "--round", type=int, choices=range(1, 8)
    )

    args = parser.parse_args()

    print("===== BNSN UNIFIED NEWSROOM =====")
    print(
        "Generated UTC:",
        datetime.now(timezone.utc).isoformat()
    )
    print("Season:", radar.SEASON)
    print("Live results are provisional.")
    print("Recognition candidates are not editorial selections.")

    if args.cwl or args.league or args.family or args.special:
        section("CWL FINAL RESULTS", "cwl_season_results.py")

    if args.cwl:
        section(
            "BATTLE INTELLIGENCE",
            "war_intelligence.py"
        )

        section(
            "LEAGUE INTELLIGENCE",
            "league_intelligence.py"
        )

        section(
            "PLAYER PERFORMANCE",
            "player_intelligence.py"
        )

        radar.clan_report(
            "#YOURCLANTAG", "#BashNation", radar.MAIN
        )


    elif args.league:

        section(
            "AROUND THE LEAGUE",
            "around_the_league.py",
            "--season",
            str(radar.SEASON)[:7]
        )

        section(
            "CWL ROAD TO GLORY",
            "cwl_race_intelligence.py",
            "--season",
            str(radar.SEASON)[:7]
        )

    elif args.family:
        family()

    elif args.power:
        radar.progression()

        section(
            "PLAYER RECOGNITION INTELLIGENCE",
            "recognition_intelligence.py"
        )

        for module in (
            "hero_progression.py",
            "progression_recognition.py",
        ):

            print("", flush=True)

            result = subprocess.run(
                [
                    sys.executable,
                    str(BASE / module)
                ],
                cwd=BASE,
                check=False
            )

            if result.returncode:

                print(
                    "WARNING: Intelligence unavailable:",
                    module
                )

    elif args.pulse:
        pulse()
        section("PLAYER RECOGNITION INTELLIGENCE", "recognition_intelligence.py")

    elif args.special:
        special()

    elif args.records:
        radar.main()

        section(
            "ADVANCED ACHIEVEMENT INTELLIGENCE",
            "achievement_intelligence.py"
        )

        section(
            "BNSN HISTORICAL RECORD BOOK",
            "record_book.py"
        )

        section(
            "BNSN RECORD HISTORY",
            "record_history.py"
        )

        section(
            "RISING STAR INTELLIGENCE",
            "rising_star.py"
        )

    elif args.replays:
        replays()

    elif args.round is not None:
        round_report(args.round)

    else:
        parser.error("Select a report option.")

    print("\n===== END OF BNSN NEWSROOM PACKAGE =====")

    section("LEAGUE-WIDE CLINCHING", "league_clinching.py")

    section("ROUND-END SCENARIOS", "cwl_scenario_report.py")


if __name__ == "__main__":
    main()
