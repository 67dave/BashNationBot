"""Persistent BNSN achievement registry."""

import hashlib
import json
import sqlite3

from pathlib import Path
from datetime import datetime, timezone
from contextlib import closing

BASE = Path(__file__).resolve().parent

DB = BASE / "data/clan.db"
RECORDS = BASE / "data/records/record_history.db"

CLANS = {
    "#YOURCLANTAG": "#BashNation",
    "#FAMILYCLAN_2": "Mad RaM",
    "#FAMILYCLAN_3": "I Hawks",
    "#FAMILYCLAN_4": "The Shadow Gate"
}


def now():
    return datetime.now(timezone.utc).isoformat()


def connect():
    return sqlite3.connect(DB, timeout=30)


def initialize():

    with closing(connect()) as db, db:

        db.executescript("""
            CREATE TABLE IF NOT EXISTS achievement_registry (
                achievement_id TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                clan_tag TEXT NOT NULL,
                player_tag TEXT,
                player_name TEXT,
                headline TEXT NOT NULL,
                detail TEXT NOT NULL,
                evidence_json TEXT NOT NULL,
                detected_at TEXT NOT NULL,
                registered_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS achievement_channels (
                guild_id TEXT PRIMARY KEY,
                channel_id TEXT NOT NULL,
                enabled_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS achievement_delivery (
                guild_id TEXT NOT NULL,
                achievement_id TEXT NOT NULL,
                status TEXT NOT NULL,
                message_id TEXT,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (
                    guild_id, achievement_id
                )
            );

            CREATE INDEX IF NOT EXISTS
                idx_achievement_detected
            ON achievement_registry(detected_at);
        """)


def achievement_id(*parts):

    data = json.dumps(
        parts,
        ensure_ascii=False,
        separators=(",", ":")
    )

    return hashlib.sha256(
        data.encode("utf-8")
    ).hexdigest()


def store(db, event):

    result = db.execute("""
        INSERT OR IGNORE INTO achievement_registry
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        event["id"],
        event["category"],
        event["clan_tag"],
        event.get("player_tag"),
        event.get("player_name"),
        event["headline"],
        event["detail"],
        json.dumps(
            event["evidence"],
            ensure_ascii=False
        ),
        event["detected_at"],
        now()
    ))

    return result.rowcount


def record_candidates():

    candidates = []

    with closing(sqlite3.connect(
        RECORDS.as_uri() + "?mode=ro",
        uri=True,
        timeout=15
    )) as db:

        rows = db.execute("""
            SELECT id, detected_at, event_type,
                   scope, category, new_score,
                   new_evidence
            FROM record_events
            WHERE event_type='RECORD BROKEN'
            ORDER BY id
        """).fetchall()

    for (
        source_id, detected, event_type,
        scope, category, score, evidence
    ) in rows:

        parts = [part.strip() for part in scope.split("|")]

        if len(parts) != 3:
            continue

        if parts[0] != "FAMILY" or parts[1] != "CLAN":
            continue

        matches = [
            tag for tag in CLANS
            if tag in scope.split()
            or f"({tag})" in scope
        ]

        if len(matches) != 1:
            continue

        clan = matches[0]

        candidates.append({
            "id": achievement_id(
                "record_history", source_id
            ),
            "category": "History Maker",
            "clan_tag": clan,
            "headline": (
                f"{CLANS[clan]} breaks a record"
            ),
            "detail": category,
            "detected_at": detected,
            "evidence": {
                "source": "record_history",
                "source_id": source_id,
                "scope": scope,
                "score": score,
                "performance": evidence
            }
        })

    return candidates


def collect():

    from achievement_progression import candidates as progression_candidates

    candidates = record_candidates()
    candidates.extend(progression_candidates())

    from achievement_battlefield import candidates as battlefield_candidates
    candidates.extend(battlefield_candidates())

    initialize()

    added = 0

    with closing(connect()) as db, db:

        for event in candidates:
            added += store(db, event)

    return {
        "candidates": len(candidates),
        "added": added
    }


def summary():

    with closing(connect()) as db:

        return db.execute("""
            SELECT category, COUNT(*)
            FROM achievement_registry
            GROUP BY category
            ORDER BY category
        """).fetchall()
