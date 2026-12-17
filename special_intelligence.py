import sys
import json
import sqlite3
import hashlib
import time
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import quote

from dotenv import dotenv_values
import family_intelligence as engine

BASE = Path(__file__).resolve().parent
DB = BASE / "data/special/bash_cwl.db"
TAG = "#FAMILYCLAN_5"

engine.DB = DB
engine.CONFIG = BASE / "special_clans.json"


def now():
    return datetime.now(timezone.utc).isoformat()


def connect():
    db = sqlite3.connect(DB, timeout=30)
    db.row_factory = sqlite3.Row
    return db


def fingerprint(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True).encode()
    ).hexdigest()


def initialize():
    engine.initialize()

    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS special_roster_history (
            observed_at TEXT PRIMARY KEY,
            fingerprint TEXT NOT NULL,
            raw_json TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS special_player_history (
            player_tag TEXT,
            player_name TEXT,
            observed_at TEXT,
            fingerprint TEXT,
            raw_json TEXT,
            PRIMARY KEY(player_tag, observed_at)
        );

        CREATE TABLE IF NOT EXISTS special_levels (
            player_tag TEXT,
            category TEXT,
            village TEXT,
            item TEXT,
            level INTEGER,
            max_level INTEGER,
            observed_at TEXT,
            PRIMARY KEY(
                player_tag, category, village, item
            )
        );

        CREATE TABLE IF NOT EXISTS special_upgrades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_tag TEXT,
            player_name TEXT,
            category TEXT,
            village TEXT,
            item TEXT,
            previous_level INTEGER,
            new_level INTEGER,
            previous_observation TEXT,
            detected_at TEXT
        );

        CREATE TABLE IF NOT EXISTS special_collection_checks (
            observed_at TEXT PRIMARY KEY,
            profiles_expected INTEGER,
            profiles_retrieved INTEGER,
            errors INTEGER
        );
        """)


def extract_levels(profile):
    for field, name, village in (
        ("townHallLevel", "Town Hall", "home"),
        ("townHallWeaponLevel", "Town Hall Weapon", "home"),
        ("builderHallLevel", "Builder Hall", "builderBase"),
        ("expLevel", "Experience", "account")
    ):
        level = profile.get(field)

        if isinstance(level, int):
            yield (
                "milestone", village, name,
                level, None
            )

    pets = {
        "L.A.S.S.I", "Electro Owl",
        "Mighty Yak", "Unicorn", "Frosty",
        "Diggy", "Poison Lizard", "Phoenix",
        "Spirit Fox", "Angry Jelly",
        "Sneezy"
    }

    for category in (
        "troops", "heroes", "spells",
        "heroEquipment", "pets"
    ):
        for item in profile.get(category, []):
            if not isinstance(item.get("level"), int):
                continue

            actual = category

            if category == "troops" and item["name"] in pets:
                actual = "pets"

            yield (
                actual,
                item.get("village", "home"),
                item["name"],
                item["level"],
                item.get("maxLevel")
            )


def store_profile(profile):
    observed = now()
    tag = profile["tag"]
    name = profile["name"]
    digest = fingerprint(profile)

    with connect() as db:
        previous = db.execute("""
            SELECT fingerprint
            FROM special_player_history
            WHERE player_tag=?
            ORDER BY observed_at DESC LIMIT 1
        """, (tag,)).fetchone()

        if not previous or previous[0] != digest:
            db.execute("""
                INSERT INTO special_player_history
                VALUES (?, ?, ?, ?, ?)
            """, (
                tag, name, observed,
                digest, json.dumps(profile)
            ))

        for category, village, item, level, maximum in \
                extract_levels(profile):

            old = db.execute("""
                SELECT level, observed_at
                FROM special_levels
                WHERE player_tag=?
                AND category=?
                AND village=?
                AND item=?
            """, (
                tag, category, village, item
            )).fetchone()

            if old and level > old["level"]:
                db.execute("""
                    INSERT INTO special_upgrades (
                        player_tag, player_name,
                        category, village, item,
                        previous_level, new_level,
                        previous_observation, detected_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    tag, name, category, village, item,
                    old["level"], level,
                    old["observed_at"], observed
                ))

                print(
                    "UPGRADE:", name, item,
                    old["level"], "->", level
                )

            db.execute("""
                INSERT OR REPLACE INTO special_levels
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                tag, category, village, item,
                level, maximum, observed
            ))


def collect_profiles():
    initialize()

    token = dotenv_values(BASE / ".env").get(
        "COC_API_TOKEN"
    )

    if not token:
        raise RuntimeError("COC_API_TOKEN missing")

    clan = engine.api_get(
        "/clans/" + quote(TAG, safe=""),
        token
    )

    roster = clan.get("memberList", [])
    observed = now()
    digest = fingerprint(roster)

    with connect() as db:
        previous = db.execute("""
            SELECT fingerprint
            FROM special_roster_history
            ORDER BY observed_at DESC LIMIT 1
        """).fetchone()

        if not previous or previous[0] != digest:
            db.execute("""
                INSERT INTO special_roster_history
                VALUES (?, ?, ?)
            """, (
                observed, digest, json.dumps(roster)
            ))

    success = 0
    errors = 0

    print("Clan:", clan["name"])
    print("Roster members:", len(roster))

    for member in roster:
        try:
            profile = engine.api_get(
                "/players/" +
                quote(member["tag"], safe=""),
                token
            )

            if profile.get("clan", {}).get("tag") != TAG:
                print("Membership changed:", member["name"])
                errors += 1
                continue

            store_profile(profile)
            success += 1

            print(
                "Saved:", profile["name"],
                "|", profile["tag"],
                "| TH", profile.get("townHallLevel")
            )

        except Exception as exc:
            errors += 1
            print(
                "Profile failed:", member["tag"],
                type(exc).__name__
            )

        time.sleep(0.15)

    with connect() as db:
        db.execute("""
            INSERT INTO special_collection_checks
            VALUES (?, ?, ?, ?)
        """, (
            now(), len(roster), success, errors
        ))

    print("\n===== PROFILE COLLECTION COMPLETE =====")
    print("Profiles retrieved:", success)
    print("Errors:", errors)
    print("UTC:", now())


def report():
    print("===== BNSN SPECIAL INTEREST: BASH CWL =====")
    print("The following clan is not a registered family clan.")
    print("Generated UTC:", now())

    engine.report()

    with connect() as db:
        print("\n===== COMPLETE CWL ATTACK DETAILS =====")

        for row in db.execute("""
            SELECT round_number, state,
                   observed_at, raw_json
            FROM family_wars
            ORDER BY season, round_number
        """):
            war = json.loads(row["raw_json"])

            own = war["clan"]
            enemy = war["opponent"]

            if own["tag"] != TAG:
                own, enemy = enemy, own

            if own["tag"] != TAG:
                continue

            if row["state"] == "preparation":
                continue

            print(
                "\nRound", row["round_number"],
                "|", row["state"],
                "|", enemy["name"],
                "| Observed:", row["observed_at"]
            )

            for label, attackers, defenders in (
                ("OFFENSE", own, enemy),
                ("DEFENSE", enemy, own)
            ):
                print(label)

                lookup = {
                    m["tag"]: m
                    for m in defenders.get("members", [])
                }

                attacks = []

                for member in attackers.get("members", []):
                    for attack in member.get("attacks", []):
                        attacks.append((member, attack))

                attacks.sort(
                    key=lambda x: x[1]["order"]
                )

                for member, attack in attacks:
                    target = lookup.get(
                        attack["defenderTag"], {}
                    )

                    print(
                        member["name"],
                        member["tag"],
                        "| TH", member.get("townhallLevel"),
                        "| vs", target.get("name", "?"),
                        attack["defenderTag"],
                        "| TH", target.get("townhallLevel"),
                        "|", attack["stars"], "stars",
                        "|", attack["destructionPercentage"], "%",
                        "| Order:", attack["order"],
                        "| Duration:", attack.get("duration")
                    )

        print("\n===== PLAYER PROGRESSION =====")

        upgrades = db.execute("""
            SELECT player_name, player_tag, category,
                   item, previous_level, new_level,
                   previous_observation, detected_at
            FROM special_upgrades
            ORDER BY detected_at DESC
        """).fetchall()

        if not upgrades:
            print("No upgrades detected since baseline.")

        for row in upgrades:
            print(*row, sep=" | ")

        print("\n===== CURRENT PLAYER PROFILES =====")

        for row in db.execute("""
            SELECT p.*
            FROM special_player_history p
            WHERE observed_at = (
                SELECT MAX(observed_at)
                FROM special_player_history
                WHERE player_tag=p.player_tag
            )
            ORDER BY player_name
        """):
            profile = json.loads(row["raw_json"])

            print(
                profile["name"], profile["tag"],
                "| TH", profile.get("townHallLevel"),
                "| BH", profile.get("builderHallLevel"),
                "| XP", profile.get("expLevel"),
                "| Attack wins:", profile.get("attackWins"),
                "| Donations:", profile.get("donations"),
                "| Received:", profile.get("donationsReceived"),
                "| Last changed snapshot:", row["observed_at"]
            )

        print("\n===== DONATION OBSERVATIONS =====")
        print("Increases are observed between snapshots.")
        print("Counter resets may affect historical totals.")

        previous = None
        previous_time = None

        for row in db.execute("""
            SELECT observed_at, raw_json
            FROM special_roster_history
            ORDER BY observed_at
        """):
            roster = json.loads(row["raw_json"])

            current = {
                m["tag"]: m for m in roster
            }

            if previous is not None:
                print(
                    "\nInterval:", previous_time,
                    "to", row["observed_at"]
                )

                for tag, member in current.items():
                    if tag not in previous:
                        print("Joined roster:", member["name"])
                        continue

                    for field in (
                        "donations", "donationsReceived"
                    ):
                        old = previous[tag].get(field)
                        new = member.get(field)

                        if old is None or new is None:
                            continue

                        if new > old:
                            print(
                                member["name"], tag,
                                field, "+", new-old
                            )

                        elif new < old:
                            print(
                                member["name"], tag,
                                field, "counter decreased"
                            )

                for tag in previous.keys() - current.keys():
                    print(
                        "Left roster:",
                        previous[tag]["name"]
                    )

            previous = current
            previous_time = row["observed_at"]

        print("\n===== COLLECTION HEALTH =====")

        for row in db.execute("""
            SELECT * FROM special_collection_checks
            ORDER BY observed_at DESC LIMIT 5
        """):
            print(*row, sep=" | ")

        for table in (
            "family_wars",
            "family_war_history",
            "special_player_history",
            "special_roster_history",
            "special_levels",
            "special_upgrades"
        ):
            count = db.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

            print(table, "| Records:", count)

    print(
        "Independent database size:",
        round(DB.stat().st_size / 1024**2, 2),
        "MB"
    )


if __name__ == "__main__":
    if "--report" in sys.argv:
        report()

    elif "--profiles" in sys.argv:
        collect_profiles()

    else:
        initialize()
        engine.collect()
