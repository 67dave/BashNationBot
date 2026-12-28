"""Persistent BashNation giveaway events."""

import json
import sqlite3
import copy

from datetime import datetime, timezone
from contextlib import closing

import bot_store
import giveaway_eligibility as eligibility


def now():
    return datetime.now(timezone.utc).isoformat()


def connect():

    db = bot_store.connect()

    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")

    return db


def initialize():

    with closing(connect()) as db, db:

        db.executescript("""
            CREATE TABLE IF NOT EXISTS giveaway_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                name TEXT NOT NULL,
                month TEXT NOT NULL,
                prize TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'OPEN',
                rules_json TEXT NOT NULL,
                rules_confirmed INTEGER NOT NULL DEFAULT 0,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                claim_hours INTEGER NOT NULL DEFAULT 48,
                draw_at TEXT,
                frozen_at TEXT,
                completed_at TEXT,
                UNIQUE(guild_id, name)
            );

            CREATE TABLE IF NOT EXISTS giveaway_entries (
                event_id INTEGER NOT NULL,
                player_tag TEXT NOT NULL,
                player_name TEXT NOT NULL,
                eligible INTEGER NOT NULL,
                evidence_json TEXT NOT NULL,
                frozen_at TEXT NOT NULL,
                PRIMARY KEY(event_id, player_tag),
                FOREIGN KEY(event_id)
                    REFERENCES giveaway_events(id)
            );

            CREATE TABLE IF NOT EXISTS giveaway_draws (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL,
                draw_number INTEGER NOT NULL,
                winner_tag TEXT NOT NULL,
                winner_name TEXT NOT NULL,
                pool_size INTEGER NOT NULL,
                pool_json TEXT NOT NULL,
                drawn_by TEXT NOT NULL,
                drawn_at TEXT NOT NULL,
                claim_deadline TEXT NOT NULL,
                status TEXT NOT NULL,
                claimed_at TEXT,
                UNIQUE(event_id, draw_number),
                UNIQUE(event_id, winner_tag),
                FOREIGN KEY(event_id)
                    REFERENCES giveaway_events(id)
            );

            CREATE TABLE IF NOT EXISTS giveaway_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                actor TEXT NOT NULL,
                detail_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(event_id)
                    REFERENCES giveaway_events(id)
            );

            CREATE INDEX IF NOT EXISTS
                idx_giveaway_events_guild
            ON giveaway_events(guild_id, status);
        """)


def audit(db, event_id, action, actor, detail):

    db.execute("""
        INSERT INTO giveaway_audit (
            event_id, action, actor,
            detail_json, created_at
        )
        VALUES (?, ?, ?, ?, ?)
    """, (
        event_id,
        action,
        str(actor),
        json.dumps(detail, ensure_ascii=False),
        now()
    ))


def validate_settings(rules):

    for key in ("starts_at", "ends_at"):

        if rules.get(key) is not None:

            moment = datetime.fromisoformat(rules[key])

            if moment.tzinfo is None:
                raise ValueError("A date needs a time zone.")

    for key in ("lock_early", "full_wars_only"):

        if type(rules.get(key, False)) is not bool:
            raise ValueError(f"Invalid setting: {key}")

    limit = rules.get("cwl_limit")

    if limit is not None and (type(limit) is not int or limit < 0):
        raise ValueError("Invalid CWL limit.")

    excluded = rules.get("excluded", {})

    if not isinstance(excluded, dict) or not all(
        isinstance(t, str) and t.startswith("#")
        and isinstance(n, str)
        for t, n in excluded.items()
    ):
        raise ValueError("Invalid exclusion.")


def validate_rules(rules):

    validate_settings(rules)

    if rules["miss_mode"] != "wars":
        raise ValueError(
            "Giveaway penalties must count missed wars."
        )

    minimum = rules["minimum_regular"]

    if type(minimum) is not int or minimum < 0:
        raise ValueError("Invalid regular-war minimum.")

    thresholds = rules["required_wars"]

    if not thresholds:
        raise ValueError("Missing eligibility thresholds.")

    keys = sorted(int(key) for key in thresholds)

    if keys != list(range(len(keys))):
        raise ValueError(
            "Miss thresholds must begin at zero "
            "and remain consecutive."
        )

    previous = 0

    for key in keys:

        required = thresholds[str(key)]

        if type(required) is not int:
            raise ValueError("Invalid war requirement.")

        if required < minimum or required < previous:
            raise ValueError(
                "War requirements cannot decrease "
                "as penalties increase."
            )

        previous = required

    return True


def create(
    guild, name, month, prize,
    actor, rules=None, claim_hours=48
):

    name = name.strip()
    prize = prize.strip()

    if not name or len(name) > 100:
        raise ValueError("Invalid giveaway name.")

    if not prize or len(prize) > 500:
        raise ValueError("Invalid prize description.")

    if type(claim_hours) is not int:
        raise ValueError("Invalid claim period.")

    if not 1 <= claim_hours <= 168:
        raise ValueError(
            "Claim period must be 1–168 hours."
        )

    eligibility.month_bounds(month)

    rules = copy.deepcopy(
        rules or eligibility.DEFAULT_RULES
    )

    validate_rules(rules)

    initialize()

    with closing(connect()) as db, db:

        result = db.execute("""
            INSERT INTO giveaway_events (
                guild_id, name, month, prize,
                rules_json, created_by,
                created_at, claim_hours
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            str(guild),
            name,
            month,
            prize,
            json.dumps(rules),
            str(actor),
            now(),
            claim_hours
        ))

        event_id = result.lastrowid

        audit(
            db, event_id, "CREATED",
            actor, {"rules": rules}
        )

    return event_id


def get(guild, event_id):

    with closing(connect()) as db:

        row = db.execute("""
            SELECT *
            FROM giveaway_events
            WHERE id=? AND guild_id=?
        """, (
            event_id,
            str(guild)
        )).fetchone()

    if not row:
        raise ValueError("Giveaway not found.")

    result = dict(row)

    result["rules"] = json.loads(
        result["rules_json"]
    )

    return result


def events(guild):

    with closing(connect()) as db:

        rows = db.execute("""
            SELECT *
            FROM giveaway_events
            WHERE guild_id=?
            ORDER BY id DESC
        """, (str(guild),)).fetchall()

    return [dict(row) for row in rows]


def update_rules(guild, event_id, rules, actor):

    # The Discord command only knows the thresholds:
    # keep this giveaway's own settings when it leaves them out.
    kept = get(guild, event_id)["rules"]
    rules = {
        **{
            key: kept[key]
            for key in eligibility.SETTINGS
            if key in kept
        },
        **rules
    }

    validate_rules(rules)

    with closing(connect()) as db, db:

        result = db.execute("""
            UPDATE giveaway_events
            SET rules_json=?, rules_confirmed=0
            WHERE id=? AND guild_id=?
              AND status='OPEN'
        """, (
            json.dumps(rules),
            event_id,
            str(guild)
        ))

        if result.rowcount != 1:
            raise ValueError(
                "Only open giveaways can be modified."
            )

        audit(
            db, event_id,
            "RULES UPDATED", actor, rules
        )


def preview(guild, event_id):

    event = get(guild, event_id)

    return eligibility.collect(
        event["month"],
        event["rules"]
    )


def cancel(guild, event_id, actor):

    with closing(connect()) as db, db:

        result = db.execute("""
            UPDATE giveaway_events
            SET status='CANCELLED'
            WHERE id=? AND guild_id=?
              AND status='OPEN'
        """, (
            event_id,
            str(guild)
        ))

        if result.rowcount != 1:
            raise ValueError(
                "Only open giveaways can be cancelled."
            )

        audit(
            db, event_id,
            "CANCELLED", actor, {}
        )
