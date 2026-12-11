"""BNSN private blocked AI request history."""

import sqlite3
from pathlib import Path
from contextlib import closing
from datetime import datetime, timezone

DB_PATH = Path(__file__).resolve().parent / "data/clan.db"

VERSION = "0.19L-J4"


def collect(limit=50, before_id=None,
            reason_code=None, source_service=None):

    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("Limit must be between 1 and 200")

    conditions = []
    parameters = []

    if before_id is not None:
        if type(before_id) is not int or before_id < 1:
            raise ValueError("Invalid request identifier")

        conditions.append("id < ?")
        parameters.append(before_id)

    for key, value in (
        ("reason_code", reason_code),
        ("source_service", source_service)
    ):
        if value is not None:
            if type(value) is not str or len(value) > 200:
                raise ValueError("Invalid blocked history filter")

            conditions.append(key + "=?")
            parameters.append(value)

    where = (
        " WHERE " + " AND ".join(conditions)
        if conditions else ""
    )

    with closing(sqlite3.connect(
        DB_PATH.as_uri() + "?mode=ro",
        uri=True,
        timeout=15
    )) as db:

        db.row_factory = sqlite3.Row

        rows = db.execute(
            """SELECT id, created_at, source_service,
                      requested_by, purpose, reason_code,
                      configuration_revision
               FROM ai_blocked_requests"""
            + where
            + " ORDER BY id DESC LIMIT ?",
            (*parameters, limit + 1)
        ).fetchall()

    items = [dict(row) for row in rows[:limit]]
    has_more = len(rows) > limit

    return {
        "schema_version": 1,
        "interface_version": VERSION,
        "visibility": "PRIVATE_ADMIN",
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "count": len(items),
        "has_more": has_more,
        "next_before_id": (
            items[-1]["id"]
            if has_more and items else None
        ),
        "requests": items
    }
