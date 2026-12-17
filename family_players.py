import json
import sqlite3
import hashlib
import time
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import quote
from dotenv import dotenv_values
from family_intelligence import api_get

BASE = Path(__file__).resolve().parent
DB = BASE / "data/family/players.db"

CLANS = {
    "#FAMILYCLAN_2": "Mad RaM",
    "#FAMILYCLAN_3": "I Hawks",
    "#FAMILYCLAN_4": "The Shadow Gate"
}

TOKEN = dotenv_values(BASE / ".env")["COC_API_TOKEN"]


def now():
    return datetime.now(timezone.utc).isoformat()


def encode(data):
    return json.dumps(
        data, sort_keys=True, separators=(",", ":")
    )


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def connect():
    db = sqlite3.connect(DB, timeout=30)
    db.row_factory = sqlite3.Row
    return db


def initialize():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS clan_history (
            clan_tag TEXT,
            observed_at TEXT,
            fingerprint TEXT,
            raw_json TEXT,
            PRIMARY KEY(clan_tag, observed_at)
        );

        CREATE TABLE IF NOT EXISTS roster_history (
            clan_tag TEXT,
            observed_at TEXT,
            fingerprint TEXT,
            raw_json TEXT,
            PRIMARY KEY(clan_tag, observed_at)
        );

        CREATE TABLE IF NOT EXISTS player_history (
            player_tag TEXT,
            clan_tag TEXT,
            player_name TEXT,
            observed_at TEXT,
            fingerprint TEXT,
            raw_json TEXT,
            PRIMARY KEY(player_tag, observed_at)
        );

        CREATE TABLE IF NOT EXISTS current_levels (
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

        CREATE TABLE IF NOT EXISTS upgrades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_tag TEXT,
            player_name TEXT,
            clan_tag TEXT,
            category TEXT,
            village TEXT,
            item TEXT,
            old_level INTEGER,
            new_level INTEGER,
            previous_observation TEXT,
            detected_at TEXT
        );

        CREATE TABLE IF NOT EXISTS collection_checks (
            clan_tag TEXT,
            observed_at TEXT,
            expected INTEGER,
            retrieved INTEGER,
            errors INTEGER,
            PRIMARY KEY(clan_tag, observed_at)
        );

        CREATE INDEX IF NOT EXISTS idx_upgrade_clan
        ON upgrades(clan_tag, detected_at);
        """)


def get(path):
    return api_get(path, TOKEN)


def save_clan(clan):
    tag = clan["tag"]
    observed = now()

    with connect() as db:
        for table, data in (
            ("clan_history", clan),
            ("roster_history", clan.get("memberList", []))
        ):
            raw = encode(data)
            fingerprint = digest(raw)

            previous = db.execute(
                f"""SELECT fingerprint FROM {table}
                    WHERE clan_tag=?
                    ORDER BY observed_at DESC LIMIT 1""",
                (tag,)
            ).fetchone()

            if not previous or previous[0] != fingerprint:
                db.execute(
                    f"INSERT INTO {table} VALUES (?, ?, ?, ?)",
                    (tag, observed, fingerprint, raw)
                )


def levels(profile):
    for field, item, village in (
        ("townHallLevel", "Town Hall", "home"),
        ("townHallWeaponLevel", "Town Hall Weapon", "home"),
        ("builderHallLevel", "Builder Hall", "builderBase"),
        ("expLevel", "Experience", "account")
    ):
        value = profile.get(field)

        if isinstance(value, int):
            yield (
                "milestone", village, item,
                value, None
            )

    for category in (
        "troops", "heroes", "spells",
        "heroEquipment", "pets"
    ):
        for item in profile.get(category, []):
            if not isinstance(item.get("level"), int):
                continue

            yield (
                category,
                item.get("village", "home"),
                item["name"],
                item["level"],
                item.get("maxLevel")
            )


def save_player(profile, clan_tag):
    observed = now()
    tag = profile["tag"]
    name = profile["name"]

    raw = encode(profile)
    fingerprint = digest(raw)

    with connect() as db:
        previous = db.execute("""
            SELECT fingerprint
            FROM player_history
            WHERE player_tag=?
            ORDER BY observed_at DESC LIMIT 1
        """, (tag,)).fetchone()

        first_profile = previous is None

        if first_profile or previous[0] != fingerprint:
            db.execute("""
                INSERT INTO player_history
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                tag, clan_tag, name, observed,
                fingerprint, raw
            ))

        for category, village, item, level, maximum in \
                levels(profile):

            old = db.execute("""
                SELECT level, observed_at
                FROM current_levels
                WHERE player_tag=? AND category=?
                  AND village=? AND item=?
            """, (
                tag, category, village, item
            )).fetchone()

            if old and level > old["level"]:
                db.execute("""
                    INSERT INTO upgrades (
                        player_tag, player_name, clan_tag,
                        category, village, item,
                        old_level, new_level,
                        previous_observation, detected_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    tag, name, clan_tag,
                    category, village, item,
                    old["level"], level,
                    old["observed_at"], observed
                ))

                print(
                    "UPGRADE:", name, item,
                    old["level"], "->", level
                )

            db.execute("""
                INSERT OR REPLACE INTO current_levels
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                tag, category, village, item,
                level, maximum, observed
            ))


def collect():
    initialize()
    seen = set()
    total = 0
    total_errors = 0

    for clan_tag, name in CLANS.items():
        print("\n===== " + name + " =====", flush=True)

        try:
            clan = get(
                "/clans/" + quote(clan_tag, safe="")
            )

            save_clan(clan)

        except Exception as exc:
            print("Clan request failed:", type(exc).__name__)

            with connect() as db:
                db.execute("""
                    INSERT INTO collection_checks
                    VALUES (?, ?, ?, ?, ?)
                """, (clan_tag, now(), -1, 0, 1))

            total_errors += 1
            continue

        roster = clan.get("memberList", [])
        success = 0
        errors = 0

        print("Members:", len(roster))

        for member in roster:
            tag = member["tag"]

            if tag in seen:
                print("Already collected this cycle:", tag)
                continue

            try:
                profile = get(
                    "/players/" + quote(tag, safe="")
                )

                actual = profile.get("clan", {}).get("tag")

                if actual != clan_tag:
                    print(
                        "Membership changed:",
                        member["name"]
                    )
                    errors += 1
                    continue

                save_player(profile, clan_tag)
                seen.add(tag)
                success += 1
                total += 1

                print(
                    "Saved:", profile["name"], tag,
                    "| TH", profile.get("townHallLevel"),
                    flush=True
                )

            except Exception as exc:
                errors += 1
                print(
                    "Player request failed:",
                    tag, type(exc).__name__
                )

            time.sleep(0.25)

        with connect() as db:
            db.execute("""
                INSERT INTO collection_checks
                VALUES (?, ?, ?, ?, ?)
            """, (
                clan_tag, now(), len(roster),
                success, errors
            ))

        total_errors += errors

        print(
            "Retrieved:", success,
            "| Errors:", errors
        )

    print("\n===== FAMILY COLLECTION COMPLETE =====")
    print("Unique profiles retrieved:", total)
    print("Errors:", total_errors)
    print("UTC:", now())


if __name__ == "__main__":
    collect()
