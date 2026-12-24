import json
import hashlib
import sqlite3
import sys
import time
from pathlib import Path
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.parse import quote
from urllib.error import HTTPError
from dotenv import dotenv_values

BASE = Path(__file__).resolve().parent
DB = BASE / "data/clan.db"
CONFIG = BASE / "family_clans.json"
API = "https://api.clashofclans.com/v1"


def now():
    return datetime.now(timezone.utc).isoformat()


def connect():
    db = sqlite3.connect(DB, timeout=30)
    db.row_factory = sqlite3.Row
    return db


def initialize():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS family_clans (
            clan_tag TEXT PRIMARY KEY,
            clan_name TEXT,
            role TEXT,
            league TEXT,
            observed_at TEXT,
            raw_json TEXT
        );

        CREATE TABLE IF NOT EXISTS family_groups (
            group_id TEXT PRIMARY KEY,
            season TEXT,
            state TEXT,
            observed_at TEXT,
            raw_json TEXT
        );

        CREATE TABLE IF NOT EXISTS family_group_history (
            group_id TEXT,
            fingerprint TEXT,
            observed_at TEXT,
            raw_json TEXT,
            PRIMARY KEY(group_id, fingerprint)
        );

        CREATE TABLE IF NOT EXISTS family_wars (
            war_tag TEXT PRIMARY KEY,
            group_id TEXT,
            season TEXT,
            round_number INTEGER,
            state TEXT,
            start_time TEXT,
            end_time TEXT,
            observed_at TEXT,
            raw_json TEXT
        );

        CREATE TABLE IF NOT EXISTS family_war_history (
            war_tag TEXT,
            fingerprint TEXT,
            observed_at TEXT,
            raw_json TEXT,
            PRIMARY KEY(war_tag, fingerprint)
        );

        CREATE TABLE IF NOT EXISTS family_checks (
            clan_tag TEXT PRIMARY KEY,
            checked_at TEXT,
            status TEXT
        );
        """)


def fingerprint(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True).encode()
    ).hexdigest()


def api_get(path, token):
    request = Request(
        API + path,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/json"
        }
    )

    with urlopen(request, timeout=20) as response:
        return json.load(response)


def check(tag, status):
    with connect() as db:
        db.execute("""
            INSERT OR REPLACE INTO family_checks
            VALUES (?, ?, ?)
        """, (tag, now(), status))


def collect():
    initialize()

    config = json.loads(CONFIG.read_text())
    token = dotenv_values(BASE / ".env").get(
        "COC_API_TOKEN"
    )

    if not token:
        raise RuntimeError("COC_API_TOKEN missing")

    groups_seen = set()
    wars_seen = set()
    successful = 0
    errors = 0

    for item in config:
        tag = item["tag"]
        role = item["role"]
        encoded = quote(tag, safe="")

        try:
            clan = api_get(
                "/clans/" + encoded, token
            )

            league = clan.get(
                "warLeague", {}
            ).get("name", "Unknown")

            with connect() as db:
                db.execute("""
                    INSERT OR REPLACE INTO family_clans
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    tag, clan["name"], role,
                    league, now(), json.dumps(clan)
                ))

            print(
                "\nClan:", clan["name"],
                "| League:", league,
                "| Role:", role
            )

            group = api_get(
                "/clans/" + encoded +
                "/currentwar/leaguegroup",
                token
            )

            season = group["season"]

            tags = sorted(
                c["tag"]
                for c in group.get("clans", [])
            )

            group_id = fingerprint(
                [season, tags]
            )

            if group_id in groups_seen:
                print("League group already collected.")
                check(tag, "Shared group collected")
                successful += 1
                continue

            with connect() as db:
                raw = json.dumps(group)

                db.execute("""
                    INSERT OR REPLACE INTO family_groups
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    group_id, season,
                    group["state"], now(), raw
                ))

                db.execute("""
                    INSERT OR IGNORE INTO family_group_history
                    VALUES (?, ?, ?, ?)
                """, (
                    group_id, fingerprint(group),
                    now(), raw
                ))

            count = 0
            group_errors = 0

            for rnd, round_data in enumerate(
                group.get("rounds", []), 1
            ):
                for war_tag in round_data.get(
                    "warTags", []
                ):
                    if (
                        war_tag == "#0"
                        or war_tag in wars_seen
                    ):
                        continue

                    try:
                        war = api_get(
                            "/clanwarleagues/wars/" +
                            quote(war_tag, safe=""),
                            token
                        )

                        raw = json.dumps(war)

                        with connect() as db:
                            db.execute("""
                                INSERT OR REPLACE INTO family_wars
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """, (
                                war_tag, group_id, season,
                                rnd, war["state"],
                                war.get("startTime"),
                                war.get("endTime"),
                                now(), raw
                            ))

                            db.execute("""
                                INSERT OR IGNORE INTO
                                family_war_history
                                VALUES (?, ?, ?, ?)
                            """, (
                                war_tag, fingerprint(war),
                                now(), raw
                            ))

                        wars_seen.add(war_tag)
                        count += 1

                    except Exception as exc:
                        print(
                            "War retrieval failed:",
                            war_tag,
                            type(exc).__name__
                        )
                        group_errors += 1

                    time.sleep(0.15)

            if group_errors == 0:
                groups_seen.add(group_id)

            print("War records collected:", count)

            if group_errors:
                check(
                    tag,
                    f"Partial: {group_errors} war errors"
                )
                errors += group_errors
            else:
                check(tag, "OK")

            successful += 1

        except HTTPError as exc:
            message = f"API HTTP {exc.code}"
            print(tag, message)
            check(tag, message)
            errors += 1

        except Exception as exc:
            message = type(exc).__name__
            print(tag, message)
            check(tag, message)
            errors += 1

    print("\n===== COLLECTION COMPLETE =====")
    print("Clans retrieved:", successful)
    print("Unique wars retrieved:", len(wars_seen))
    print("Errors:", errors)
    print("UTC:", now())


def localtime(value):
    if not value:
        return "Unknown"

    try:
        from zoneinfo import ZoneInfo

        dt = datetime.strptime(
            value, "%Y%m%dT%H%M%S.%fZ"
        ).replace(tzinfo=timezone.utc)

        return dt.astimezone(
            ZoneInfo("America/New_York")
        ).strftime("%b %d, %I:%M:%S %p %Z")

    except ValueError:
        return value


def report():
    print("===== BNSN | AROUND THE FAMILY =====")
    print("Generated UTC:", now())

    config = json.loads(CONFIG.read_text())

    with connect() as db:

        for item in config:
            tag = item["tag"]

            clan = db.execute("""
                SELECT * FROM family_clans
                WHERE clan_tag=?
            """, (tag,)).fetchone()

            print("\n" + "=" * 50)

            if not clan:
                print(tag, "| No clan data available")
                continue

            print(clan["clan_name"])
            print("Role:", item["role"])
            print("League shown in the game now:", clan["league"])
            try:
                from cwl_season_results import lines_for
                print("CWL FINAL RESULT:")
                print("\n".join(lines_for(tag)) or "No CWL season on file.")
            except Exception:
                print("WARNING: CWL final result unavailable.")

            status = db.execute("""
                SELECT * FROM family_checks
                WHERE clan_tag=?
            """, (tag,)).fetchone()

            if status:
                print(
                    "Collection:", status["status"],
                    "|", status["checked_at"]
                )

            groups = db.execute("""
                SELECT * FROM family_groups
                ORDER BY season DESC, observed_at DESC
            """).fetchall()

            group = next((
                row for row in groups
                if tag in {
                    c["tag"] for c in
                    json.loads(row["raw_json"]).get(
                        "clans", []
                    )
                }
            ), None)

            if not group:
                print("No CWL group available.")
                continue

            print("Season:", group["season"])

            standings = {}

            for member in json.loads(
                group["raw_json"]
            ).get("clans", []):

                standings[member["tag"]] = {
                    "name": member["name"],
                    "stars": 0,
                    "bonus": 0,
                    "destruction": 0,
                    "wins": 0,
                    "losses": 0,
                    "draws": 0
                }

            rows = db.execute("""
                SELECT * FROM family_wars
                WHERE group_id=?
                ORDER BY round_number, start_time
            """, (group["group_id"],)).fetchall()

            own_wars = []

            for row in rows:
                war = json.loads(row["raw_json"])

                a = war["clan"]
                b = war["opponent"]

                if tag in (a["tag"], b["tag"]):
                    own_wars.append((row, war))

                if war["state"] == "preparation":
                    continue

                for team in (a, b):
                    entry = standings.get(team["tag"])

                    if entry is not None:
                        entry["stars"] += team["stars"]
                        entry["destruction"] += (
                            team["destructionPercentage"]
                        )

                if war["state"] != "warEnded":
                    continue

                score_a = (
                    a["stars"],
                    a["destructionPercentage"]
                )

                score_b = (
                    b["stars"],
                    b["destructionPercentage"]
                )

                if score_a == score_b:
                    for team in (a, b):
                        standings[team["tag"]]["draws"] += 1
                else:
                    winner, loser = (
                        (a, b) if score_a > score_b
                        else (b, a)
                    )

                    standings[winner["tag"]]["bonus"] += 10
                    standings[winner["tag"]]["wins"] += 1
                    standings[loser["tag"]]["losses"] += 1

            print("\nLEAGUE STANDINGS")
            print("Includes live stars and finalized bonuses.")
            print("SCORING BASIS: CURRENT LIVE LEAGUE POINTS")
            print("Not historical completed-round standings.")
            print("Secured live bonuses excluded.")
            print("For round-end ranks, use FINALIZED ROUND STANDINGS.")

            ordered = sorted(
                standings.values(),
                key=lambda x: (
                    x["stars"] + x["bonus"],
                    x["destruction"]
                ),
                reverse=True
            )

            for rank, entry in enumerate(ordered, 1):
                print(
                    rank, entry["name"],
                    "| Battle stars:", entry["stars"],
                    "| Bonus:", entry["bonus"],
                    "| Total:",
                    entry["stars"] + entry["bonus"],
                    "| W-L-D:",
                    f"{entry['wins']}-"
                    f"{entry['losses']}-"
                    f"{entry['draws']}"
                )

            print("\nCLAN WAR RESULTS AND SCHEDULE")

            for row, war in own_wars:
                own = war["clan"]
                enemy = war["opponent"]

                if own["tag"] != tag:
                    own, enemy = enemy, own

                print(
                    "\nRound", row["round_number"],
                    "|", war["state"]
                )

                print(
                    own["name"], own["stars"],
                    "-", enemy["stars"], enemy["name"]
                )

                print(
                    "Destruction:",
                    own["destructionPercentage"],
                    "-", enemy["destructionPercentage"]
                )

                print("Ends:", localtime(row["end_time"]))
                print("Observed UTC:", row["observed_at"])

                allowance = (
                    war["teamSize"] *
                    war.get("attacksPerMember", 1)
                )

                print(
                    "Attacks used:",
                    own.get("attacks", 0),
                    "/", allowance
                )

                print(
                    "Remaining:",
                    allowance - own.get("attacks", 0)
                )

                if war["state"] == "preparation":
                    continue

                print("Recognition candidates:")

                defenders = {
                    m["tag"]: m
                    for m in enemy.get("members", [])
                }

                for member in own.get("members", []):
                    for attack in member.get("attacks", []):
                        defender = defenders.get(
                            attack["defenderTag"], {}
                        )

                        ath = member.get("townhallLevel", 0)
                        dth = defender.get("townhallLevel", 0)

                        stars = attack["stars"]
                        pct = attack["destructionPercentage"]

                        if stars == 3 or (
                            stars == 2 and pct >= 95
                        ):
                            reason = (
                                "Perfect attack"
                                if stars == 3
                                else "Near-perfect attack"
                            )

                            if stars == 3 and ath and dth > ath:
                                reason += (
                                    f" against TH +{dth-ath}"
                                )

                            print(
                                member["name"],
                                "|", stars, "stars",
                                "|", pct, "%",
                                "| TH", ath, "vs", dth,
                                "|", reason
                            )


if __name__ == "__main__":
    if "--report" in sys.argv:
        report()
    else:
        collect()
