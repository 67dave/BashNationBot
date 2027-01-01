"""Automatic monthly giveaway execution."""

import asyncio
import logging
from datetime import timedelta

from contextlib import closing
from urllib.parse import quote

import giveaway_events as events
import giveaway_drawing as drawing
import giveaway_automation as automation
import giveaway_eligibility as eligibility
import giveaway_publication as publication
import giveaway_admin as admin
import giveaway_launch as launch
import giveaway_messages as messages

log = logging.getLogger("giveaway_autorun")


def enable(guild, event_id, actor):

    automation.initialize()

    event = events.get(guild, event_id)

    if event["status"] != "OPEN":
        raise ValueError("Giveaway must be open.")

    if not event["rules_confirmed"]:
        raise ValueError("Confirm giveaway rules first.")

    if event["draw_at"]:
        raise ValueError(
            "Automatic events cannot have a manual schedule."
        )

    with closing(events.connect()) as db, db:

        db.execute("""
            INSERT INTO giveaway_automation (
                event_id, enabled, countdown_minutes,
                coverage_confirmed
            )
            VALUES (?, 1, ?, 0)
            ON CONFLICT(event_id)
            DO UPDATE SET enabled=1
        """, (event_id, 30 if launch.is_production(guild) else 60))

        events.audit(
            db, event_id,
            "AUTOMATION ENABLED", actor, {}
        )


def set_reason(event_id, reason):

    with closing(events.connect()) as db, db:

        db.execute("""
            UPDATE giveaway_automation
            SET last_checked=?, last_reason=?
            WHERE event_id=?
        """, (
            automation.now().isoformat(),
            reason,
            event_id
        ))


async def membership(coc_get):

    data = await coc_get(
        f"clans/{quote(eligibility.CLAN_TAG, safe='')}/members"
    )

    members = data.get("items", [])

    if not members:
        raise ValueError(
            "Fresh clan membership unavailable."
        )

    return {member["tag"] for member in members}


async def run(bot, coc_get):

    automation.initialize()

    with closing(events.connect()) as db:

        rows = db.execute("""
            SELECT e.guild_id, e.id,
                   a.coverage_confirmed
            FROM giveaway_events e
            JOIN giveaway_automation a
              ON a.event_id=e.id
            WHERE a.enabled=1
              AND e.status IN (
                  'OPEN', 'FROZEN', 'DRAWN'
              )
        """).fetchall()

    for guild, event_id, coverage in rows:

        try:

            event = events.get(guild, event_id)

            destination = publication.channel_id(guild)

            if not destination:

                set_reason(
                    event_id,
                    "Giveaway channel not configured."
                )

                continue

            if event["status"] == "OPEN":

                ready, reason = await asyncio.to_thread(
                    automation.readiness,
                    guild, event_id
                )

                if not ready:

                    set_reason(event_id, reason)
                    continue

                if not coverage:

                    set_reason(
                        event_id,
                        "Historical coverage approval required."
                    )

                    continue

                members = await membership(coc_get)

                await asyncio.to_thread(
                    drawing.freeze,
                    guild, event_id,
                    "automation",
                    members,
                    True
                )

                event = events.get(guild, event_id)

            if event["status"] == "FROZEN":

                deadline = automation.arm_countdown(
                    guild, event_id
                )

                event = events.get(guild, event_id)

                with closing(events.connect()) as db:
                    minutes = db.execute("SELECT countdown_minutes FROM giveaway_automation WHERE event_id=?", (event_id,)).fetchone()[0]

                result = await publication.publish(
                    bot, guild, event_id,
                    "automatic-countdown",
                    messages.lock_embed(event, minutes) if launch.is_production(guild) else admin.event_embed(event)
                )

                with closing(events.connect()) as db:

                    delivery = db.execute("""
                        SELECT status, updated_at
                        FROM giveaway_publications
                        WHERE event_id=?
                          AND publication_key=?
                    """, (
                        event_id,
                        "automatic-countdown"
                    )).fetchone()

                if not delivery or delivery[0] != "sent":

                    set_reason(
                        event_id,
                        "Countdown delivery unverified: "
                        + result
                    )

                    continue


                published = eligibility.timestamp(
                    delivery[1]
                )

                with closing(events.connect()) as db:

                    config = db.execute("""
                        SELECT countdown_minutes
                        FROM giveaway_automation
                        WHERE event_id=?
                    """, (event_id,)).fetchone()

                deadline = max(
                    deadline,
                    published + timedelta(
                        minutes=config[0]
                    )
                )

                if automation.now() < deadline:

                    set_reason(
                        event_id,
                        "Automatic countdown running."
                    )

                    continue

                members = await membership(coc_get)

                await asyncio.to_thread(
                    drawing.draw,
                    guild, event_id,
                    "automation",
                    members,
                    launch.is_production(guild)
                )

                set_reason(
                    event_id,
                    "Automatic winner selected."
                )
                if launch.is_production(guild):
                    event = events.get(guild, event_id)
                    result = publication.latest_draw(event_id)
                    await publication.publish(bot, guild, event_id,
                        f"winner-{result['draw_number']}", messages.winner_embed(event, result))

            elif event["status"] == "DRAWN":

                latest = publication.latest_draw(event_id)

                if not latest:
                    continue

                if latest["status"] != "PENDING":
                    continue

                deadline = eligibility.timestamp(
                    latest["claim_deadline"]
                )

                if automation.now() < deadline:

                    set_reason(
                        event_id,
                        "Waiting for prize claim."
                    )

                    continue

                with closing(events.connect()) as db:

                    delivered = db.execute("""
                        SELECT status, updated_at
                        FROM giveaway_publications
                        WHERE event_id=?
                          AND publication_key=?
                    """, (
                        event_id,
                        f"winner-{latest['draw_number']}"
                    )).fetchone()

                if not delivered or delivered[0] != "sent":

                    set_reason(
                        event_id,
                        "Winner announcement requires review."
                    )

                    continue


                announced = eligibility.timestamp(
                    delivered[1]
                )

                fair_deadline = announced + timedelta(
                    hours=event["claim_hours"]
                )

                if automation.now() < fair_deadline:

                    set_reason(
                        event_id,
                        "Waiting for full public claim period."
                    )

                    continue

                members = await membership(coc_get)

                await asyncio.to_thread(
                    drawing.draw,
                    guild, event_id,
                    "automation",
                    members,
                    launch.is_production(guild)
                )

                set_reason(
                    event_id,
                    "Automatic redraw completed."
                )

        except Exception as exc:

            set_reason(
                event_id,
                str(exc)[:500]
            )

            log.exception(
                "Giveaway automation suspended: %s",
                event_id
            )
