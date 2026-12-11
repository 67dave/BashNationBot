"""BNSN AI administration interface v0.19L-D."""

import argparse
import json
import sqlite3

from pathlib import Path
from datetime import datetime, timezone, timedelta
from contextlib import closing

import ai_global_settings as settings

VERSION = "0.19L-J4"
SCHEMA_VERSION = 1

DB_PATH = Path(__file__).resolve().parent / "data/clan.db"


def utcnow():
    return datetime.now(timezone.utc)


def aggregate(db, period, length):
    row = db.execute("""
        SELECT COUNT(*),
               COALESCE(SUM(input_tokens), 0),
               COALESCE(SUM(output_tokens), 0),
               COALESCE(SUM(estimated_cost), 0),
               COALESCE(SUM(
                   CASE WHEN status='pending'
                   THEN 1 ELSE 0 END
               ), 0),
               COALESCE(SUM(
                   CASE WHEN status='accepted'
                   THEN 1 ELSE 0 END
               ), 0),
               COALESCE(SUM(
                   CASE WHEN status='failed'
                   THEN 1 ELSE 0 END
               ), 0),
               COALESCE(SUM(
                   CASE WHEN status='pending'
                   THEN estimated_cost ELSE 0 END
               ), 0)
        FROM ai_generations
        WHERE substr(created_at, 1, ?)=?
    """, (length, period)).fetchone()

    return {
        "requests": row[0],
        "input_tokens": row[1],
        "output_tokens": row[2],
        "estimated_cost_usd": row[3],
        "pending_requests": row[4],
        "accepted_requests": row[5],
        "failed_requests": row[6],
        "pending_reserved_usd": row[7]
    }


def collect():
    now = utcnow()
    today = now.strftime("%Y-%m-%d")
    month = now.strftime("%Y-%m")

    tomorrow = (
        now.replace(
            hour=0, minute=0, second=0, microsecond=0
        ) + timedelta(days=1)
    )

    next_month = (
        now.replace(day=28)
        + timedelta(days=4)
    ).replace(
        day=1, hour=0, minute=0,
        second=0, microsecond=0
    )

    with closing(sqlite3.connect(
        DB_PATH.as_uri() + "?mode=ro",
        uri=True,
        timeout=15
    )) as db:

        db.row_factory = sqlite3.Row
        db.execute("BEGIN")

        config = settings.read(db)

        daily = aggregate(db, today, 10)
        monthly = aggregate(db, month, 7)

        breakdown = [
            dict(row) for row in db.execute("""
                SELECT purpose,
                       COUNT(*) AS requests,
                       COALESCE(SUM(input_tokens), 0)
                           AS input_tokens,
                       COALESCE(SUM(output_tokens), 0)
                           AS output_tokens,
                       COALESCE(SUM(estimated_cost), 0)
                           AS estimated_cost_usd
                FROM ai_generations
                WHERE substr(created_at, 1, 7)=?
                GROUP BY purpose
                ORDER BY requests DESC
            """, (month,))
        ]

        daily_history = [
            dict(row) for row in db.execute("""
                SELECT substr(created_at, 1, 10) AS date,
                       COUNT(*) AS requests,
                       COALESCE(SUM(estimated_cost), 0)
                           AS estimated_cost_usd,
                       COALESCE(SUM(input_tokens), 0)
                           AS input_tokens,
                       COALESCE(SUM(output_tokens), 0)
                           AS output_tokens
                FROM ai_generations
                WHERE substr(created_at, 1, 7)=?
                GROUP BY date
                ORDER BY date
            """, (month,))
        ]

        blocked_daily = db.execute("""
            SELECT COUNT(*)
            FROM ai_blocked_requests
            WHERE substr(created_at, 1, 10)=?
        """, (today,)).fetchone()[0]

        blocked_monthly = db.execute("""
            SELECT COUNT(*)
            FROM ai_blocked_requests
            WHERE substr(created_at, 1, 7)=?
        """, (month,)).fetchone()[0]

        blocked_by_reason = [
            dict(row) for row in db.execute("""
                SELECT reason_code,
                       COUNT(*) AS requests
                FROM ai_blocked_requests
                WHERE substr(created_at, 1, 7)=?
                GROUP BY reason_code
                ORDER BY requests DESC
            """, (month,))
        ]

        audit = []

        for row in db.execute("""
            SELECT id, changed_at, actor, reason,
                   previous_json, current_json, revision
            FROM ai_settings_audit
            ORDER BY id DESC
            LIMIT 100
        """):
            item = dict(row)

            item["previous"] = json.loads(
                item.pop("previous_json") or "null"
            )

            item["current"] = json.loads(
                item.pop("current_json")
            )

            audit.append(item)

    remaining_requests = max(
        0,
        config["daily_request_limit"]
        - daily["requests"]
    )

    remaining_budget = max(
        0,
        config["monthly_budget_usd"]
        - monthly["estimated_cost_usd"]
    )

    blocked = []

    if not config["enabled"]:
        blocked.append("GLOBAL_AI_DISABLED")

    if remaining_requests == 0:
        blocked.append("DAILY_LIMIT_REACHED")

    if remaining_budget < 0.01:
        blocked.append("MONTHLY_ALLOWANCE_REACHED")

    return {
        "schema_version": SCHEMA_VERSION,
        "interface_version": VERSION,
        "visibility": "PRIVATE_ADMIN",
        "generated_at": now.isoformat(),
        "configuration": config,
        "accounting": {
            "timezone": "UTC",
            "daily_period": today,
            "monthly_period": month,
            "daily_reset_at": tomorrow.isoformat(),
            "monthly_reset_at": next_month.isoformat(),
            "cost_basis": "Estimated model costs",
            "pending_reservation_usd": 0.01
        },
        "usage": {
            "daily": daily,
            "monthly": monthly,
            "remaining_daily_requests": remaining_requests,
            "remaining_monthly_budget_usd": remaining_budget
        },
        "availability": {
            "reservation_allowed_by_report": not blocked,
            "blocked_reasons": blocked
        },
        "blocked_requests": {
            "daily": blocked_daily,
            "monthly": blocked_monthly,
            "monthly_by_reason": blocked_by_reason,
            "included_in_generation_usage": False
        },
        "usage_by_purpose": breakdown,
        "daily_history": daily_history,
        "configuration_audit": audit
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--status",
        action="store_true"
    )

    parser.parse_args()

    print(json.dumps(
        collect(),
        indent=2,
        ensure_ascii=False,
        allow_nan=False
    ))
