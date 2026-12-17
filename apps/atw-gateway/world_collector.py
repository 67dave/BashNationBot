"""BNSN Around the World collection A1."""

import json
import os
import sys
import time
import sqlite3
import hashlib

from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import quote

os.umask(0o077)

BASE = Path(__file__).resolve().parent
DATA = BASE / "data/world_collection"
DB = DATA / "world.db"

# Independent clan first, followed by
# 33 archived December CWL opponents.
TAGS = """
EXTERNALCLAN_2
292UP802
29RQ8JJV
2G02Y22JV
2GCJRCGPJ
2GJCQ2J2L
2GRCLL8PJ
2GVGQGPC0
2JYQ9VJCQ
2PGJ2Q2VY
2R09R0RG8
2YPLCGJC
2YYR9PQ0U
80C9CPP2
8Q90RG80
8RCUUQJQ
8Y92YGJ2
98C80RGP
9PU90CRG
9VQ82C9R
GJCQPQRC
J8QCG0P0
L22C8V2C
LYRRGVU9
P80QQ08C
PCRV2R2P
PGR29CRR
PJLGR2UY
PQR8Q92C
QLGUQJUQ
Y8JR82JV
Y8LJ00YU
YLUY2Y
YQ0G00Y
""".split()

TAGS = ["#" + tag for tag in TAGS]

assert len(TAGS) == len(set(TAGS)) == 34


def now():
    return datetime.now(timezone.utc).isoformat()


def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.execute("PRAGMA foreign_keys=ON")
    return db


def initialize(db):

    db.executescript("""
        CREATE TABLE IF NOT EXISTS clans (
            clan_tag TEXT PRIMARY KEY,
            origin TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            added_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS payloads (
            fingerprint TEXT PRIMARY KEY,
            raw_json TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS observations (
            id INTEGER PRIMARY KEY,
            clan_tag TEXT NOT NULL,
            category TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            FOREIGN KEY (fingerprint)
                REFERENCES payloads(fingerprint)
        );

        CREATE INDEX IF NOT EXISTS
            observations_lookup
        ON observations (
            clan_tag, category, observed_at
        );

        CREATE TABLE IF NOT EXISTS latest (
            clan_tag TEXT NOT NULL,
            category TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            PRIMARY KEY (clan_tag, category)
        );

        CREATE TABLE IF NOT EXISTS health (
            clan_tag TEXT NOT NULL,
            category TEXT NOT NULL,
            checked_at TEXT NOT NULL,
            success INTEGER NOT NULL,
            detail TEXT,
            PRIMARY KEY (clan_tag, category)
        );
    """)

    with db:
        for i, tag in enumerate(TAGS):
            db.execute("""
                INSERT OR IGNORE INTO clans
                VALUES (?, ?, 1, ?)
            """, (
                tag,
                "independent" if i == 0
                else "December 2026 CWL opponent",
                now()
            ))


def validate(tag, category, raw):

    if not isinstance(raw, dict):
        raise ValueError("Invalid API response")

    if category == "profile":
        if raw.get("tag") != tag:
            raise ValueError("Profile tag mismatch")

    elif category == "currentwar":

        state = raw.get("state")

        if state not in (
            "notInWar",
            "preparation",
            "inWar",
            "warEnded"
        ):
            raise ValueError("Unknown war state")

        if state != "notInWar":

            sides = [
                raw.get("clan", {}),
                raw.get("opponent", {})
            ]

            if tag not in [
                s.get("tag") for s in sides
            ]:
                raise ValueError("War tag mismatch")

            if not raw.get("endTime"):
                raise ValueError("Missing end time")

    elif category == "warlog":

        if not isinstance(raw.get("items"), list):
            raise ValueError("Missing war log items")


def save(db, tag, category, raw):

    observed = now()

    encoded = json.dumps(
        raw,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":")
    )

    fingerprint = hashlib.sha256(
        encoded.encode("utf-8")
    ).hexdigest()

    previous = db.execute("""
        SELECT fingerprint FROM latest
        WHERE clan_tag=? AND category=?
    """, (tag, category)).fetchone()

    changed = (
        previous is None
        or previous[0] != fingerprint
    )

    with db:

        if changed:

            db.execute("""
                INSERT OR IGNORE INTO payloads
                VALUES (?, ?)
            """, (fingerprint, encoded))

            db.execute("""
                INSERT INTO observations (
                    clan_tag, category,
                    observed_at, fingerprint
                )
                VALUES (?, ?, ?, ?)
            """, (
                tag, category,
                observed, fingerprint
            ))

        db.execute("""
            INSERT OR REPLACE INTO latest
            VALUES (?, ?, ?, ?)
        """, (
            tag, category,
            observed, fingerprint
        ))

        db.execute("""
            INSERT OR REPLACE INTO health
            VALUES (?, ?, ?, 1, ?)
        """, (
            tag, category, observed,
            "changed" if changed
            else "unchanged"
        ))

    return changed


def collect(db):

    from dotenv import dotenv_values
    from family_intelligence import api_get

    token = dotenv_values(
        BASE / ".env"
    ).get("COC_API_TOKEN")

    if not token:
        raise RuntimeError("API token unavailable")

    enabled = {
        row[0] for row in db.execute("""
            SELECT clan_tag FROM clans
            WHERE enabled=1
        """)
    }

    # Every 30 minutes, process one quarter
    # of profiles and war logs.
    shard = (int(time.time()) // 1800) % 4

    if "--initial" in sys.argv:
        shard = 0

    counts = {
        "success": 0,
        "changed": 0,
        "failed": 0
    }

    consecutive_errors = 0
    stop = False

    # Preserve original shard assignments; append new registry tags.
    ordered = TAGS + sorted(enabled.difference(TAGS))
    for index, tag in enumerate(ordered):

        if tag not in enabled:
            continue

        prefix = "/clans/" + quote(tag, safe="")

        jobs = [
            ("currentwar", prefix + "/currentwar")
        ]

        if index % 4 == shard:
            jobs = [
                ("profile", prefix),
                *jobs,
                ("warlog", prefix + "/warlog?limit=10")
            ]

        for category, endpoint in jobs:

            try:

                raw = api_get(endpoint, token)

                validate(tag, category, raw)

                changed = save(
                    db, tag, category, raw
                )

                counts["success"] += 1
                counts["changed"] += int(changed)

                consecutive_errors = 0

            except Exception as exc:

                code = getattr(exc, "code", None)

                detail = type(exc).__name__

                if isinstance(code, int):
                    detail += f" HTTP {code}"

                with db:
                    db.execute("""
                        INSERT OR REPLACE INTO health
                        VALUES (?, ?, ?, 0, ?)
                    """, (
                        tag, category,
                        now(), detail
                    ))

                counts["failed"] += 1

                print(
                    tag, category,
                    "UNAVAILABLE:", detail,
                    flush=True
                )

                # Private war logs and unavailable
                # clans are recorded, not treated
                # as evidence of no current war.
                if code not in (403, 404):
                    consecutive_errors += 1

                if (
                    code == 429
                    or consecutive_errors >= 3
                ):
                    print(
                        "STOP: API pressure or "
                        "repeated collection errors."
                    )
                    stop = True

            time.sleep(0.5)

            if stop:
                break

        if stop:
            break

    print(
        now(),
        "| World collection",
        "| Shard:", shard,
        "| Success:", counts["success"],
        "| Changed:", counts["changed"],
        "| Failed:", counts["failed"],
        flush=True
    )

    if stop or counts["success"] == 0:
        raise SystemExit(1)


def status(db):

    print("===== WORLD COLLECTION STATUS =====")

    print("Registered clans:", db.execute(
        "SELECT COUNT(*) FROM clans"
    ).fetchone()[0])

    for category in (
        "profile", "currentwar", "warlog"
    ):

        print("\nCATEGORY:", category)

        for success, count in db.execute("""
            SELECT success, COUNT(*)
            FROM health
            WHERE category=?
            GROUP BY success
        """, (category,)):

            print(
                "Successful" if success
                else "Unavailable",
                count
            )

        count = db.execute("""
            SELECT COUNT(*) FROM observations
            WHERE category=?
        """, (category,)).fetchone()[0]

        print("Historical observations:", count)

    print("\n===== CURRENT WORLD WARS =====")

    for tag, observed, raw, success in db.execute("""
        SELECT l.clan_tag, l.observed_at,
               p.raw_json, h.success
        FROM latest l
        JOIN payloads p
          ON p.fingerprint=l.fingerprint
        LEFT JOIN health h
          ON h.clan_tag=l.clan_tag
         AND h.category=l.category
        WHERE l.category='currentwar'
        ORDER BY l.clan_tag
    """):

        war = json.loads(raw)

        state = war.get("state")

        if state not in (
            "preparation", "inWar", "warEnded"
        ):
            continue

        own = war.get("clan", {})
        enemy = war.get("opponent", {})

        if own.get("tag") != tag:
            own, enemy = enemy, own

        print(
            own.get("name", tag),
            "|", state,
            "| vs", enemy.get("name"),
            "|", war.get("teamSize"), "v",
            war.get("teamSize"),
            "|", own.get("stars"),
            "-", enemy.get("stars"),
            "| Last observed:", observed,
            "| Latest check:",
            "OK" if success else "FAILED"
        )

    print("\n===== DATABASE HEALTH =====")

    print("Integrity:", db.execute(
        "PRAGMA quick_check"
    ).fetchone()[0])

    print("Unique payloads:", db.execute(
        "SELECT COUNT(*) FROM payloads"
    ).fetchone()[0])


if __name__ == "__main__":

    db = connect()

    try:
        initialize(db)

        if "--collect" in sys.argv:
            collect(db)
        else:
            status(db)
    finally:
        db.close()
