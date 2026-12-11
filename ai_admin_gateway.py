"""BNSN restricted local AI administration gateway."""

import json
import os
import pwd
import socket
import struct
import sys
import sqlite3

from decimal import Decimal, InvalidOperation

import ai_admin
import ai_admin_control
import ai_request_history
import ai_blocked_history

VERSION = "0.19L-J4"
MAX_REQUEST = 16384


def verify_peer():
    allowed = pwd.getpwnam(
        "bnsn-online-admin"
    ).pw_uid

    with socket.socket(
        fileno=os.dup(0)
    ) as connection:

        credentials = connection.getsockopt(
            socket.SOL_SOCKET,
            socket.SO_PEERCRED,
            struct.calcsize("3i")
        )

        pid, uid, gid = struct.unpack(
            "3i", credentials
        )

        if uid != allowed:
            raise PermissionError(
                "Unauthorized service account"
            )


def dispatch(request):
    if type(request) is not dict:
        raise ValueError("JSON object required")

    operation = request.get("operation")

    if operation == "status":
        if set(request) != {"operation"}:
            raise ValueError("Unexpected fields")

        return ai_admin.collect()

    if operation == "update":
        if set(request) != {
            "operation", "configuration"
        }:
            raise ValueError("Unexpected fields")

        return ai_admin_control.update(
            request["configuration"]
        )

    if operation == "history":
        allowed = {
            "operation", "request_id",
            "purpose", "status",
            "limit", "before_id"
        }

        if set(request) - allowed:
            raise ValueError("Unexpected fields")

        filters = {
            k: v for k, v in request.items()
            if k != "operation"
        }

        for key in ("request_id", "before_id"):
            if key in filters:
                if (
                    type(filters[key]) is not int
                    or filters[key] < 1
                ):
                    raise ValueError(
                        "Invalid request identifier"
                    )

        for key in ("purpose", "status"):
            if key in filters:
                if (
                    type(filters[key]) is not str
                    or len(filters[key]) > 200
                ):
                    raise ValueError(
                        "Invalid history filter"
                    )

        return ai_request_history.collect(
            **filters
        )

    if operation == "blocked_history":

        allowed = {
            "operation", "limit", "before_id",
            "reason_code", "source_service"
        }

        if set(request) - allowed:
            raise ValueError("Unexpected fields")

        filters = {
            k: v for k, v in request.items()
            if k != "operation"
        }

        return ai_blocked_history.collect(**filters)

    raise ValueError("Unsupported operation")


def main():
    try:
        verify_peer()

        raw = sys.stdin.buffer.readline(
            MAX_REQUEST + 1
        )

        if len(raw) > MAX_REQUEST:
            raise ValueError("Request too large")

        request = json.loads(
            raw.decode("utf-8"),
            parse_float=Decimal,
            parse_constant=(
                ai_admin_control.reject_constant
            ),
            object_pairs_hook=(
                ai_admin_control.unique_object
            )
        )

        response = {
            "ok": True,
            "gateway_version": VERSION,
            "data": dispatch(request)
        }

    except PermissionError:
        response = {
            "ok": False,
            "error": "Unauthorized service account"
        }

    except (
        ValueError, TypeError,
        InvalidOperation, UnicodeError
    ) as exc:

        response = {
            "ok": False,
            "error": str(exc)
        }

    except (
        sqlite3.Error, OSError, RuntimeError
    ):
        response = {
            "ok": False,
            "error": "AI backend unavailable"
        }

    print(json.dumps(
        response,
        ensure_ascii=False,
        allow_nan=False
    ), flush=True)


if __name__ == "__main__":
    main()
