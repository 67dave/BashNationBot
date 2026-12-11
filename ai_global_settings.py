"""BNSN persistent global AI settings v0.19L-B."""

import os
import json
import sqlite3

from pathlib import Path
from decimal import Decimal
from datetime import datetime, timezone

DB_PATH = Path(__file__).resolve().parent / "data/clan.db"
VERSION = "0.19L-B"


def now():
    return datetime.now(timezone.utc).isoformat()


def connect():
    return sqlite3.connect(DB_PATH, timeout=15)


def validate(enabled, budget, daily_limit):
    if type(enabled) is not bool:
        raise ValueError("Enabled must be boolean")

    amount = Decimal(str(budget))

    if not amount.is_finite():
        raise ValueError("Budget must be finite")

    if not 0 <= amount <= 10000:
        raise ValueError("Budget outside allowed range")

    if amount != amount.quantize(Decimal("0.01")):
        raise ValueError("Budget must use cents")

    if type(daily_limit) is not int:
        raise ValueError("Daily limit must be an integer")

    if not 0 <= daily_limit <= 100000:
        raise ValueError("Daily limit outside allowed range")

    return int(enabled), int(amount * 100), daily_limit


def initialize():
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")

        db.execute("""
            CREATE TABLE IF NOT EXISTS ai_global_settings (
                id INTEGER PRIMARY KEY CHECK(id=1),
                enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
                monthly_budget_cents INTEGER NOT NULL,
                daily_request_limit INTEGER NOT NULL,
                revision INTEGER NOT NULL,
                updated_at TEXT NOT NULL,
                updated_by TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS ai_settings_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                changed_at TEXT NOT NULL,
                actor TEXT NOT NULL,
                reason TEXT NOT NULL,
                previous_json TEXT,
                current_json TEXT NOT NULL,
                revision INTEGER NOT NULL
            )
        """)

        existing = db.execute("""
            SELECT id FROM ai_global_settings WHERE id=1
        """).fetchone()

        if existing:
            return

        enabled = os.environ["AI_COMMENTARY_ENABLED"]
        budget = os.environ["AI_MONTHLY_BUDGET"]
        limit = os.environ["AI_DAILY_REQUEST_LIMIT"]

        if enabled.lower() not in ("true", "false"):
            raise ValueError("Invalid environment enable setting")

        values = validate(
            enabled.lower() == "true",
            budget,
            int(limit)
        )

        db.execute("""
            INSERT INTO ai_global_settings
            VALUES (1, ?, ?, ?, 1, ?, ?)
        """, (*values, now(), "environment-migration"))

        current = read(db)

        db.execute("""
            INSERT INTO ai_settings_audit (
                changed_at, actor, reason,
                previous_json, current_json, revision
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (
            now(),
            "environment-migration",
            "Initial migration of existing global AI limits",
            None,
            json.dumps(current),
            1
        ))


def read(db=None):
    if db is None:
        with connect() as connection:
            return read(connection)

    row = db.execute("""
        SELECT enabled, monthly_budget_cents,
               daily_request_limit, revision,
               updated_at, updated_by
        FROM ai_global_settings
        WHERE id=1
    """).fetchone()

    if row is None:
        raise RuntimeError("Global AI settings unavailable")

    return {
        "enabled": bool(row[0]),
        "monthly_budget_usd": row[1] / 100,
        "monthly_budget_cents": row[1],
        "daily_request_limit": row[2],
        "revision": row[3],
        "updated_at": row[4],
        "updated_by": row[5]
    }


def update(enabled, budget, daily_limit,
           expected_revision, actor, reason):

    values = validate(enabled, budget, daily_limit)

    if type(expected_revision) is not int:
        raise ValueError("Expected revision must be integer")

    if not isinstance(actor, str) or not actor.strip():
        raise ValueError("Actor required")

    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Change reason required")

    if len(actor) > 200 or len(reason) > 1000:
        raise ValueError("Audit field too long")

    with connect() as db:
        db.execute("BEGIN IMMEDIATE")

        previous = read(db)

        if previous["revision"] != expected_revision:
            raise ValueError(
                "Configuration changed; reload before saving"
            )

        if values == (
            int(previous["enabled"]),
            previous["monthly_budget_cents"],
            previous["daily_request_limit"]
        ):
            return previous

        revision = previous["revision"] + 1

        db.execute("""
            UPDATE ai_global_settings
            SET enabled=?,
                monthly_budget_cents=?,
                daily_request_limit=?,
                revision=?,
                updated_at=?,
                updated_by=?
            WHERE id=1
        """, (*values, revision, now(), actor))

        current = read(db)

        db.execute("""
            INSERT INTO ai_settings_audit (
                changed_at, actor, reason,
                previous_json, current_json, revision
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (
            now(), actor, reason,
            json.dumps(previous),
            json.dumps(current),
            revision
        ))

        return current
