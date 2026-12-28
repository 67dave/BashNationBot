"""Automatic BashNation giveaway timing."""

import json

from datetime import datetime, timezone, timedelta
from contextlib import closing

import giveaway_events as events
import giveaway_eligibility as eligibility

COUNTDOWN_MINUTES = 60
MAX_OBSERVATION_AGE = 900


def now():
    return datetime.now(timezone.utc)


def initialize():

    with closing(events.connect()) as db, db:

        db.execute("""
            CREATE TABLE IF NOT EXISTS giveaway_automation (
                event_id INTEGER PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 1,
                countdown_minutes INTEGER NOT NULL DEFAULT 60,
                coverage_confirmed INTEGER NOT NULL DEFAULT 0,
                last_checked TEXT,
                last_reason TEXT,
                FOREIGN KEY(event_id)
                    REFERENCES giveaway_events(id)
            )
        """)


def readiness(guild, event_id):

    event = events.get(guild, event_id)

    if event["status"] != "OPEN":
        return False, "Event is not open."

    if not event["rules_confirmed"]:
        return False, "Eligibility rules not confirmed."

    start, end = eligibility.window(
        event["month"], event["rules"]
    )

    opens = eligibility.lock_from(
        event["month"], event["rules"]
    )

    current = now()

    if current < opens:
        return False, "Qualification month still open."

    with closing(eligibility.connect()) as db:

        rows = db.execute("""
            SELECT war_id, state, raw_json, updated_at
            FROM wars
        """).fetchall()

        rows.extend(db.execute("""
            SELECT war_tag, state, raw_json, observed_at
            FROM cwl_wars
            WHERE raw_json IS NOT NULL
        """).fetchall())

    finalized = set()
    outstanding = set()
    recent_observation = False

    for war_id, state, raw, observed in rows:

        try:

            war = json.loads(raw)

            own = war.get("clan", {})
            enemy = war.get("opponent", {})

            if enemy.get("tag") == eligibility.CLAN_TAG:
                own, enemy = enemy, own

            if own.get("tag") != eligibility.CLAN_TAG:
                continue

            observation = eligibility.timestamp(observed)

            age = (
                current - observation
            ).total_seconds()

            # Seen after the opening moment: a war found before it
            # is then already on record.
            if (
                0 <= age <= MAX_OBSERVATION_AGE
                and observation >= opens
            ):
                recent_observation = True

            deadline = eligibility.timestamp(
                war["endTime"]
            )

            if not start <= deadline < end:
                continue

            key = (
                enemy["tag"],
                eligibility.timestamp(
                    war["startTime"]
                ).isoformat(),
                deadline.isoformat()
            )

            if (
                state == "warEnded"
                and war.get("state") == "warEnded"
            ):
                finalized.add(key)

            else:
                outstanding.add(key)

        except Exception as exc:

            return False, (
                f"War record requires review: {war_id}"
            )

    if outstanding - finalized:

        return False, (
            "Waiting for outstanding qualifying wars."
        )

    if not recent_observation:

        return False, (
            "Recent war observations unavailable."
        )

    data = events.preview(guild, event_id)

    if data["issues"]:

        return False, "War data requires review."

    if not data["wars"]:

        return False, "No finalized qualifying wars."

    if not any(
        p["eligible"] for p in data["players"]
    ):

        return False, "No eligible participants."

    return True, "Qualification records ready for review."


def countdown_time(frozen_at, minutes=COUNTDOWN_MINUTES):

    if not 1 <= minutes <= 1440:
        raise ValueError("Invalid countdown duration.")

    frozen = eligibility.timestamp(frozen_at)

    return frozen + timedelta(minutes=minutes)


def arm_countdown(guild, event_id, actor="automation"):

    initialize()

    with closing(events.connect()) as db, db:

        db.execute("BEGIN IMMEDIATE")

        event = db.execute("""
            SELECT status, frozen_at, draw_at
            FROM giveaway_events
            WHERE guild_id=? AND id=?
        """, (str(guild), event_id)).fetchone()

        if not event or event["status"] != "FROZEN":

            raise ValueError(
                "Eligibility must be frozen first."
            )

        if event["draw_at"]:

            return eligibility.timestamp(
                event["draw_at"]
            )

        config = db.execute("""
            SELECT countdown_minutes
            FROM giveaway_automation
            WHERE event_id=? AND enabled=1
        """, (event_id,)).fetchone()

        minutes = (
            config["countdown_minutes"]
            if config else COUNTDOWN_MINUTES
        )

        # Give members the full countdown even
        # if activation follows a delayed freeze.

        deadline = max(
            now(),
            eligibility.timestamp(event["frozen_at"])
        ) + timedelta(minutes=minutes)

        db.execute("""
            UPDATE giveaway_events
            SET draw_at=?
            WHERE id=?
        """, (
            deadline.isoformat(),
            event_id
        ))

        events.audit(
            db, event_id,
            "AUTOMATIC COUNTDOWN", actor,
            {
                "draw_at": deadline.isoformat(),
                "countdown_minutes": minutes
            }
        )

        return deadline
