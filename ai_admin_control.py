"""BNSN AI administration control interface v0.19L-E."""

import argparse
import json
import sys
import sqlite3

from decimal import Decimal, InvalidOperation

import ai_global_settings as settings
import ai_admin

VERSION = "0.19L-E"
SCHEMA_VERSION = 1

REQUIRED_FIELDS = {
    "enabled",
    "monthly_budget_usd",
    "daily_request_limit",
    "expected_revision",
    "actor",
    "reason"
}


def unique_object(pairs):
    result = {}

    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value

    return result


def update(payload):
    if type(payload) is not dict:
        raise ValueError("JSON object required")

    if set(payload) != REQUIRED_FIELDS:
        raise ValueError(
            "Unexpected or missing configuration fields"
        )

    budget = payload["monthly_budget_usd"]

    if type(budget) not in (int, Decimal):
        raise ValueError("Numeric budget required")

    current = settings.update(
        enabled=payload["enabled"],
        budget=budget,
        daily_limit=payload["daily_request_limit"],
        expected_revision=payload["expected_revision"],
        actor=payload["actor"],
        reason=payload["reason"]
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "interface_version": VERSION,
        "ok": True,
        "configuration": current
    }


def reject_constant(value):
    raise ValueError("Non-finite number rejected")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=("status", "update")
    )

    args = parser.parse_args()

    try:
        if args.action == "status":
            result = ai_admin.collect()
        else:
            raw = sys.stdin.buffer.read(8193)

            if len(raw) > 8192:
                raise ValueError("Request too large")

            payload = json.loads(
                raw.decode("utf-8"),
                parse_float=Decimal,
                parse_constant=reject_constant,
                object_pairs_hook=unique_object
            )

            result = update(payload)

        print(json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
            allow_nan=False
        ))

        return 0

    except (
        ValueError,
        TypeError,
        InvalidOperation,
        UnicodeError
    ) as exc:

        print(json.dumps({
            "ok": False,
            "error": str(exc)
        }))

        return 2

    except (sqlite3.Error, OSError, RuntimeError):
        print(json.dumps({
            "ok": False,
            "error": "Backend configuration unavailable"
        }))

        return 1


if __name__ == "__main__":
    raise SystemExit(main())
