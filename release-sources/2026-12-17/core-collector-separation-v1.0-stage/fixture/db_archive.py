import hashlib
import json
import sqlite3
import sys

from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1

DB_PATH = Path(__file__).resolve().parent / "data" / "clan.db"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def canonical_json(data):
    return json.dumps(
        data, sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False
    )


def digest(data):
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def archive_war(db, war_id, war, observed_at):

    payload = canonical_json(war)
    fingerprint = digest(payload)

    db.execute("""
        INSERT OR IGNORE INTO war_observations
        (war_id, fingerprint, observed_at, raw_json)
        VALUES (?, ?, ?, ?)
    """, (war_id, fingerprint, observed_at, payload))

    clan = war.get("clan", {})
    enemy = war.get("opponent", {})

    db.execute("""
        INSERT OR IGNORE INTO war_score_history
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        war_id, fingerprint, observed_at,
        clan.get("stars"),
        enemy.get("stars"),
        clan.get("destructionPercentage"),
        enemy.get("destructionPercentage"),
        war.get("state")
    ))

    for side in (clan, enemy):

        for member in side.get("members", []):

            member_json = canonical_json(member)

            db.execute("""
                INSERT OR IGNORE INTO war_roster_history
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                war_id,
                member["tag"],
                side.get("tag"),
                member.get("name"),
                member.get("townhallLevel",
                           member.get("townHallLevel")),
                member.get("mapPosition"),
                observed_at,
                member_json
            ))

            for attack in member.get("attacks", []):

                if attack.get("order") is None:
                    continue

                db.execute("""
                    INSERT INTO war_attacks (
                        war_id, attack_order,
                        attacker_tag, defender_tag,
                        attacker_clan, stars,
                        destruction, duration,
                        first_observed, last_observed,
                        raw_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(war_id, attack_order)
                    DO UPDATE SET
                        attacker_tag=excluded.attacker_tag,
                        defender_tag=excluded.defender_tag,
                        attacker_clan=excluded.attacker_clan,
                        stars=excluded.stars,
                        destruction=excluded.destruction,
                        duration=excluded.duration,
                        last_observed=excluded.last_observed,
                        raw_json=excluded.raw_json
                """, (
                    war_id,
                    attack["order"],
                    attack.get("attackerTag"),
                    attack.get("defenderTag"),
                    side.get("tag"),
                    attack.get("stars"),
                    attack.get("destructionPercentage"),
                    attack.get("duration"),
                    observed_at,
                    observed_at,
                    canonical_json(attack)
                ))


def migrate(path=DB_PATH):

    if not Path(path).is_file():
        raise RuntimeError("Existing database not found.")

    with sqlite3.connect(path, timeout=30) as db:

        db.execute("BEGIN IMMEDIATE")

        version = db.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        if version > SCHEMA_VERSION:
            raise RuntimeError(
                "Database is newer than this software."
            )

        if version == SCHEMA_VERSION:
            print(f"Database schema {version} is current.")
            return

        statements = [

            """CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL,
                description TEXT NOT NULL
            )""",

            """CREATE TABLE IF NOT EXISTS war_observations (
                war_id TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                observed_at TEXT NOT NULL,
                raw_json TEXT NOT NULL,
                PRIMARY KEY (war_id, fingerprint)
            )""",

            """CREATE TABLE IF NOT EXISTS war_score_history (
                war_id TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                observed_at TEXT NOT NULL,
                clan_stars INTEGER,
                opponent_stars INTEGER,
                clan_destruction REAL,
                opponent_destruction REAL,
                state TEXT,
                PRIMARY KEY (war_id, fingerprint)
            )""",

            """CREATE TABLE IF NOT EXISTS war_attacks (
                war_id TEXT NOT NULL,
                attack_order INTEGER NOT NULL,
                attacker_tag TEXT,
                defender_tag TEXT,
                attacker_clan TEXT,
                stars INTEGER,
                destruction REAL,
                duration INTEGER,
                first_observed TEXT,
                last_observed TEXT,
                raw_json TEXT NOT NULL,
                PRIMARY KEY (war_id, attack_order)
            )""",

            """CREATE TABLE IF NOT EXISTS war_roster_history (
                war_id TEXT NOT NULL,
                player_tag TEXT NOT NULL,
                clan_tag TEXT,
                player_name TEXT,
                town_hall INTEGER,
                map_position INTEGER,
                observed_at TEXT,
                raw_json TEXT NOT NULL,
                PRIMARY KEY (war_id, player_tag)
            )""",

            """CREATE INDEX IF NOT EXISTS idx_attacker
                ON war_attacks(attacker_tag)""",

            """CREATE INDEX IF NOT EXISTS idx_defender
                ON war_attacks(defender_tag)""",

            """CREATE INDEX IF NOT EXISTS idx_war_end
                ON wars(end_time)""",

            """CREATE INDEX IF NOT EXISTS idx_checks
                ON tracking_checks(category, checked_at)"""

        ]

        for statement in statements:
            db.execute(statement)

        # Backfill records from existing saved wars.
        rows = db.execute("""
            SELECT war_id, raw_json, updated_at
            FROM wars
        """).fetchall()

        for war_id, raw_json, observed_at in rows:
            archive_war(
                db, war_id, json.loads(raw_json),
                observed_at or utc_now()
            )

        db.execute("""
            INSERT INTO schema_migrations
            VALUES (?, ?, ?)
        """, (
            SCHEMA_VERSION,
            utc_now(),
            "Permanent war archive and attack history"
        ))

        db.execute("PRAGMA user_version = 1")

        result = db.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        if result != "ok":
            raise RuntimeError(result)

    print("Database migration completed successfully.")


if __name__ == "__main__":
    migrate(sys.argv[1] if len(sys.argv) > 1 else DB_PATH)
