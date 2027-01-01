"""BashNation frozen eligibility and secure drawings."""

import json
import secrets
import hashlib

from datetime import datetime, timezone, timedelta
from contextlib import closing

import giveaway_events as events
import giveaway_tickets as tickets
import giveaway_eligibility as eligibility


def now():
    return datetime.now(timezone.utc)


def confirm_rules(guild, event_id, actor):

    with closing(events.connect()) as db, db:

        result = db.execute("""
            UPDATE giveaway_events
            SET rules_confirmed=1
            WHERE id=? AND guild_id=?
              AND status='OPEN'
        """, (event_id, str(guild)))

        if result.rowcount != 1:
            raise ValueError(
                "Only open giveaways can be confirmed."
            )

        events.audit(
            db, event_id,
            "RULES CONFIRMED", actor, {}
        )


def freeze(
    guild, event_id, actor,
    membership,
    coverage_confirmed=False
):

    event = events.get(guild, event_id)

    if event["status"] != "OPEN":
        raise ValueError("Giveaway is not open.")

    if not event["rules_confirmed"]:
        raise ValueError("Confirm the rules first.")

    end = eligibility.lock_from(
        event["month"], event["rules"]
    )

    if now() < end:
        raise ValueError(
            "The eligibility month has not ended."
        )

    if not coverage_confirmed:
        raise ValueError(
            "Historical war coverage must be reviewed."
        )

    if not membership:
        raise ValueError(
            "Fresh clan membership is required."
        )

    data = events.preview(guild, event_id)

    if data["issues"]:
        raise ValueError(
            "Unresolved war data issues."
        )

    players = data["players"]

    recorded = {
        p["tag"] for p in players
        if p["current_member"]
    }

    if recorded != set(membership):
        raise ValueError(
            "Recorded roster differs from fresh "
            "membership. Refresh tracking first."
        )

    pool = sorted(
        p["tag"] for p in players
        if p["eligible"]
        and p["tag"] in membership
    )

    if not pool:
        raise ValueError(
            "No eligible participants."
        )

    frozen = now().isoformat()

    digest = hashlib.sha256(
        json.dumps(
            pool,
            separators=(",", ":")
        ).encode()
    ).hexdigest()

    with closing(events.connect()) as db, db:

        db.execute("BEGIN IMMEDIATE")

        current = db.execute("""
            SELECT status, rules_confirmed, rules_json
            FROM giveaway_events
            WHERE id=? AND guild_id=?
        """, (
            event_id, str(guild)
        )).fetchone()

        if (
            not current
            or current["status"] != "OPEN"
            or not current["rules_confirmed"]
            or current["rules_json"] != event["rules_json"]
        ):
            raise ValueError(
                "Giveaway changed during review."
            )

        for p in players:

            db.execute("""
                INSERT INTO giveaway_entries
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                event_id,
                p["tag"],
                p["name"],
                int(p["tag"] in pool),
                json.dumps(
                    p, ensure_ascii=False
                ),
                frozen
            ))

        db.execute("""
            UPDATE giveaway_events
            SET status='FROZEN', frozen_at=?
            WHERE id=?
        """, (frozen, event_id))

        events.audit(
            db, event_id,
            "ELIGIBILITY FROZEN", actor,
            {
                "eligible_count": len(pool),
                "pool_sha256": digest,
                "roster_observed": data["roster_observed"],
                "war_count": len(data["wars"]),
                "coverage_confirmed": True,
                "rules": event["rules"]
            }
        )

    return {
        "eligible_count": len(pool),
        "pool_sha256": digest
    }


def draw(guild, event_id, actor, membership, numbered_tickets=False):

    if not membership:
        raise ValueError(
            "Fresh clan membership is required."
        )

    with closing(events.connect()) as db, db:

        db.execute("BEGIN IMMEDIATE")

        event = db.execute("""
            SELECT *
            FROM giveaway_events
            WHERE id=? AND guild_id=?
        """, (
            event_id, str(guild)
        )).fetchone()

        if not event:
            raise ValueError("Giveaway not found.")

        if event["status"] not in (
            "FROZEN", "DRAWN"
        ):
            raise ValueError(
                "Giveaway is not ready for drawing."
            )

        previous = db.execute("""
            SELECT *
            FROM giveaway_draws
            WHERE event_id=?
            ORDER BY draw_number DESC
        """, (event_id,)).fetchall()

        if previous:

            latest = previous[0]

            if latest["status"] != "PENDING":

                raise ValueError(
                    "Previous drawing is not pending."
                )

            deadline = datetime.fromisoformat(
                latest["claim_deadline"]
            )

            if now() < deadline:
                raise ValueError(
                    "The existing claim period "
                    "has not expired."
                )

        elif event["status"] != "FROZEN":

            raise ValueError(
                "Drawing history requires review."
            )

        if event["draw_at"] and not previous:

            scheduled = datetime.fromisoformat(
                event["draw_at"]
            )

            if now() < scheduled:
                raise ValueError(
                    "Scheduled drawing time "
                    "has not arrived."
                )

        excluded = {
            row["winner_tag"]
            for row in previous
        }

        frozen = db.execute("""
            SELECT player_tag, player_name
            FROM giveaway_entries
            WHERE event_id=? AND eligible=1
            ORDER BY player_tag
        """, (event_id,)).fetchall()

        pool = [
            dict(row) for row in frozen
            if row["player_tag"] in membership
            and row["player_tag"] not in excluded
        ]

        if not pool:
            raise ValueError(
                "No eligible remaining participants."
            )

        winner = tickets.select(frozen, pool) if numbered_tickets else secrets.choice(pool)

        drawn = now()

        deadline = drawn + timedelta(
            hours=event["claim_hours"]
        )

        number = len(previous) + 1

        if previous:

            db.execute("""
                UPDATE giveaway_draws
                SET status='EXPIRED'
                WHERE id=?
            """, (previous[0]["id"],))

        db.execute("""
            INSERT INTO giveaway_draws (
                event_id, draw_number,
                winner_tag, winner_name,
                pool_size, pool_json,
                drawn_by, drawn_at,
                claim_deadline, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            event_id,
            number,
            winner["player_tag"],
            winner["player_name"],
            len(pool),
            json.dumps(
                pool, ensure_ascii=False
            ),
            str(actor),
            drawn.isoformat(),
            deadline.isoformat(),
            "PENDING"
        ))

        db.execute("""
            UPDATE giveaway_events
            SET status='DRAWN'
            WHERE id=?
        """, (event_id,))

        events.audit(
            db, event_id,
            "DRAWN" if number == 1 else "REDRAWN",
            actor,
            {
                "draw_number": number,
                "winner": winner,
                "pool_size": len(pool),
                "claim_deadline": deadline.isoformat(),
                **({"winning_number": winner["winning_number"],
                    "tickets_per_player": tickets.TICKETS_PER_PLAYER,
                    "eligible_ticket_count": len(pool)*tickets.TICKETS_PER_PLAYER}
                   if numbered_tickets else {})
            }
        )

    return {
        "winner_tag": winner["player_tag"],
        "winner_name": winner["player_name"],
        "draw_number": number,
        "pool_size": len(pool),
        "claim_deadline": deadline.isoformat(),
        **({"winning_number": winner["winning_number"]} if numbered_tickets else {})
    }


def claim(guild, event_id, winner_tag, actor):

    with closing(events.connect()) as db, db:

        db.execute("BEGIN IMMEDIATE")

        event = db.execute("""
            SELECT status
            FROM giveaway_events
            WHERE id=? AND guild_id=?
        """, (
            event_id, str(guild)
        )).fetchone()

        if not event or event["status"] != "DRAWN":
            raise ValueError(
                "No active giveaway claim."
            )

        latest = db.execute("""
            SELECT *
            FROM giveaway_draws
            WHERE event_id=?
            ORDER BY draw_number DESC
            LIMIT 1
        """, (event_id,)).fetchone()

        if not latest or latest["status"] != "PENDING":
            raise ValueError(
                "No pending prize claim."
            )

        if latest["winner_tag"] != winner_tag:
            raise ValueError(
                "Player is not the current winner."
            )

        deadline = datetime.fromisoformat(
            latest["claim_deadline"]
        )

        if now() >= deadline:
            raise ValueError(
                "The claim period has expired."
            )

        claimed = now().isoformat()

        db.execute("""
            UPDATE giveaway_draws
            SET status='CLAIMED', claimed_at=?
            WHERE id=?
        """, (
            claimed, latest["id"]
        ))

        db.execute("""
            UPDATE giveaway_events
            SET status='CLAIMED'
            WHERE id=?
        """, (event_id,))

        events.audit(
            db, event_id, "CLAIMED", actor,
            {"winner_tag": winner_tag}
        )


def complete(guild, event_id, actor):

    with closing(events.connect()) as db, db:

        result = db.execute("""
            UPDATE giveaway_events
            SET status='COMPLETED',
                completed_at=?
            WHERE id=? AND guild_id=?
              AND status='CLAIMED'
        """, (
            now().isoformat(),
            event_id,
            str(guild)
        ))

        if result.rowcount != 1:
            raise ValueError(
                "Only claimed giveaways can be completed."
            )

        events.audit(
            db, event_id,
            "COMPLETED", actor, {}
        )
