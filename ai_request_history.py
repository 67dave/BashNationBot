"""BNSN private AI request explorer v0.19L-H1."""

import argparse
import json
import sqlite3

from pathlib import Path
from contextlib import closing
from datetime import datetime, timezone

DB_PATH = Path(__file__).resolve().parent / "data/clan.db"

VERSION = "0.19L-J4"
SCHEMA_VERSION = 1


def collect(request_id=None, purpose=None,
            status=None, limit=50, before_id=None):

    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("Limit must be between 1 and 200")

    conditions = []
    parameters = []

    if request_id is not None:
        conditions.append("id=?")
        parameters.append(request_id)

    if purpose is not None:
        conditions.append("purpose=?")
        parameters.append(purpose)

    if status is not None:
        conditions.append("status=?")
        parameters.append(status)

    if before_id is not None:
        conditions.append("id<?")
        parameters.append(before_id)

    where = (
        " WHERE " + " AND ".join(conditions)
        if conditions else ""
    )

    fields = """
        id, created_at, war_id, purpose,
        model, status, input_tokens, output_tokens,
        estimated_cost, published_at,
        completed_at, duration_ms,
        source_service, requested_by, trigger_type,
        failure_stage, failure_code, failure_detail,
        retry_parent_id, prompt_version,
        provider_response_id, configuration_revision,
        reserved_cost_usd, utilization_status, utilized_at
    """

    if request_id is not None:
        fields += ", facts_json, headline, narrative"
    else:
        fields += """
            , LENGTH(facts_json) AS facts_length
            , LENGTH(headline) AS headline_length
            , LENGTH(narrative) AS narrative_length
        """

    with closing(sqlite3.connect(
        DB_PATH.as_uri() + "?mode=ro",
        uri=True,
        timeout=15
    )) as db:

        db.row_factory = sqlite3.Row
        db.execute("BEGIN")

        rows = db.execute(
            "SELECT " + fields
            + " FROM ai_generations"
            + where
            + " ORDER BY id DESC LIMIT ?",
            (*parameters, limit + 1)
        ).fetchall()

        has_more = len(rows) > limit
        items = []

        for row in rows[:limit]:
            item = dict(row)

            item["estimated_cost_usd"] = item.pop(
                "estimated_cost"
            )

            if request_id is not None:
                raw = item.pop("facts_json")

                try:
                    item["facts"] = (
                        json.loads(raw) if raw else None
                    )
                    item["facts_parse_error"] = False

                except (ValueError, TypeError):
                    item["facts"] = None
                    item["facts_parse_error"] = True

            items.append(item)

    return {
        "schema_version": SCHEMA_VERSION,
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


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--id", type=int)
    parser.add_argument("--purpose")
    parser.add_argument("--status")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--before-id", type=int)

    args = parser.parse_args()

    result = collect(
        request_id=args.id,
        purpose=args.purpose,
        status=args.status,
        limit=args.limit,
        before_id=args.before_id
    )

    print(json.dumps(
        result,
        ensure_ascii=False,
        indent=2,
        allow_nan=False
    ))


if __name__ == "__main__":
    main()
