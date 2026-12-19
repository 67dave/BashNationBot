#!/usr/bin/env python3
"""Read-only readiness inventory for a future, separately approved live gateway.

Root/operator utility. Opens canonical SQLite only with mode=ro + query_only,
reads no generation content, never reads a credential value, makes no network
call and changes no unit/account/file/database. Stock report is safe to attach
to an Infrastructure request; it is not production activation approval.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import pwd
import socket
import sqlite3
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from live_entry import CANONICAL_DB, CONSUMER, CORE_DIR, CORE_FILE_SHA, EDITORIAL_RELATIVE, EDITORIAL_SHA, LIVE_STATE, WORKER

LIVE_APP = Path("/opt/bnsn-ai-execution")
CREDENTIAL_SOURCE = Path("/etc/bnsn-ai-execution/provider-key")
PREVIEW_SOCKET = Path("/run/bnsn-ai-execution-website.sock")
PREVIEW_EDITORIAL = Path("/opt/bnsn-ai-execution-preview") / EDITORIAL_RELATIVE
LIVE_SOCKET_UNIT = Path("/etc/systemd/system/bnsn-ai-execution-live.socket")
LIVE_WORKER_UNIT = Path("/etc/systemd/system/bnsn-ai-execution-live@.service")

REQUIRED_COLUMNS = {
    "ai_generations": {
        "id", "created_at", "war_id", "fingerprint", "purpose", "model", "status",
        "input_tokens", "output_tokens", "estimated_cost", "headline", "narrative",
        "facts_json", "published_at", "completed_at", "duration_ms", "source_service",
        "requested_by", "trigger_type", "failure_stage", "failure_code", "failure_detail",
        "retry_parent_id", "prompt_version", "provider_response_id", "configuration_revision",
        "reserved_cost_usd", "utilization_status", "utilized_at",
    },
    "ai_global_settings": {
        "id", "enabled", "monthly_budget_cents", "daily_request_limit", "revision", "updated_at", "updated_by",
    },
    "ai_blocked_requests": {"id", "created_at", "source_service", "purpose", "reason_code", "configuration_revision"},
    "ai_settings_audit": {
        "id", "changed_at", "actor", "reason", "previous_json", "current_json", "revision",
    },
}


def owner_mode(info: os.stat_result) -> str:
    return f"{stat.S_IMODE(info.st_mode):04o}"


def account_inventory(name: str) -> dict:
    try:
        entry = pwd.getpwnam(name)
    except KeyError:
        return {"exists": False}
    return {"exists": True, "uid": entry.pw_uid, "gid": entry.pw_gid, "login_shell": entry.pw_shell}


def core_inventory(core_dir: Path = CORE_DIR) -> dict:
    result = {}
    for name, expected in CORE_FILE_SHA.items():
        path = core_dir / name
        try:
            info = path.lstat()
            regular = stat.S_ISREG(info.st_mode) and not stat.S_ISLNK(info.st_mode)
            actual = hashlib.sha256(path.read_bytes()).hexdigest() if regular else None
            result[name] = {"regular": regular, "pinned_hash_matches": actual == expected}
        except OSError:
            result[name] = {"regular": False, "pinned_hash_matches": False}
    return result


def editorial_inventory(source: Path = PREVIEW_EDITORIAL) -> dict:
    """Inventory the accepted bundled helper available to a future live app."""
    try:
        info = source.lstat()
        regular = stat.S_ISREG(info.st_mode) and not stat.S_ISLNK(info.st_mode)
        actual = hashlib.sha256(source.read_bytes()).hexdigest() if regular else None
        return {"source": str(source), "regular": regular, "pinned_hash_matches": actual == EDITORIAL_SHA}
    except OSError:
        return {"source": str(source), "regular": False, "pinned_hash_matches": False}


def inspect_canonical(path: Path = CANONICAL_DB) -> dict:
    """Schema/integrity/settings readiness only; no generation rows returned."""
    report = {"integrity": None, "schema_ok": False, "missing_tables": [], "missing_columns": {}, "settings": None}
    try:
        info = path.lstat()
    except OSError:
        report["error"] = "CANONICAL_DB_UNAVAILABLE"
        return report
    report.update({"regular": stat.S_ISREG(info.st_mode) and not stat.S_ISLNK(info.st_mode), "mode": owner_mode(info), "owner_uid": info.st_uid})
    if not report["regular"]:
        report["error"] = "CANONICAL_DB_UNSAFE"
        return report
    try:
        with contextlib.closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
            db.execute("PRAGMA query_only=ON")
            report["integrity"] = db.execute("PRAGMA quick_check").fetchone()[0]
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table, required in REQUIRED_COLUMNS.items():
                if table not in tables:
                    report["missing_tables"].append(table)
                    continue
                columns = {row[1] for row in db.execute("PRAGMA table_info(" + table + ")")}
                missing = sorted(required - columns)
                if missing:
                    report["missing_columns"][table] = missing
            report["schema_ok"] = not report["missing_tables"] and not report["missing_columns"]
            if "ai_global_settings" in tables:
                row = db.execute("SELECT enabled, monthly_budget_cents, daily_request_limit, revision FROM ai_global_settings WHERE id=1").fetchone()
                if row is not None:
                    report["settings"] = {
                        "present": True,
                        "enabled": bool(row[0]),
                        "budget_nonnegative": type(row[1]) is int and row[1] >= 0,
                        "daily_limit_nonnegative": type(row[2]) is int and row[2] >= 0,
                        "revision": row[3],
                    }
                else:
                    report["settings"] = {"present": False}
    except sqlite3.Error as exc:
        report["error"] = "CANONICAL_DB_READ_FAILED_" + type(exc).__name__
    return report


def path_absent(path: Path) -> bool:
    return not path.exists() and not path.is_symlink()


def socket_inventory(path: Path = PREVIEW_SOCKET) -> dict:
    try:
        info = path.lstat()
    except OSError:
        return {"exists": False}
    result = {"exists": True, "is_socket": stat.S_ISSOCK(info.st_mode), "mode": owner_mode(info), "uid": info.st_uid, "gid": info.st_gid}
    try:
        result["owner"] = pwd.getpwuid(info.st_uid).pw_name
    except KeyError:
        result["owner"] = None
    return result


def unit_active(name: str) -> bool:
    try:
        result = subprocess.run(["systemctl", "is-active", "--quiet", name], timeout=5, check=False)
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def report(core_dir: Path = CORE_DIR, canonical: Path = CANONICAL_DB) -> dict:
    core = core_inventory(core_dir)
    editorial = editorial_inventory()
    db = inspect_canonical(canonical)
    accounts = {WORKER: account_inventory(WORKER), CONSUMER: account_inventory(CONSUMER)}
    targets = {
        "live_app_absent": path_absent(LIVE_APP),
        "live_state_absent": path_absent(LIVE_STATE),
        "live_socket_unit_absent": path_absent(LIVE_SOCKET_UNIT),
        "live_worker_unit_absent": path_absent(LIVE_WORKER_UNIT),
        "credential_source_absent": path_absent(CREDENTIAL_SOURCE),
    }
    try:
        credential_info = CREDENTIAL_SOURCE.lstat()
        credential_source = {
            "exists": True,
            "regular_no_symlink": stat.S_ISREG(credential_info.st_mode) and not stat.S_ISLNK(credential_info.st_mode),
            "root_owned": credential_info.st_uid == 0,
            "mode_0600": stat.S_IMODE(credential_info.st_mode) == 0o600,
            "single_link": credential_info.st_nlink == 1,
            "size_positive_le_4096": 0 < credential_info.st_size <= 4096,
        }
    except OSError:
        credential_source = {"exists": False}
    blockers = []
    if not all(item["pinned_hash_matches"] for item in core.values()) or not editorial["pinned_hash_matches"]:
        blockers.append("CORE_SOURCE_PINS_NOT_SATISFIED")
    if not (db.get("regular") and db.get("integrity") == "ok" and db.get("schema_ok") and (db.get("settings") or {}).get("present")):
        blockers.append("CANONICAL_BOOTSTRAP_NOT_READY")
    if not (accounts[WORKER].get("exists") and accounts[CONSUMER].get("exists") and accounts[CONSUMER].get("login_shell") == "/usr/sbin/nologin"):
        blockers.append("ACCOUNT_BOUNDARY_NOT_READY")
    if not all(targets.values()):
        blockers.append("LIVE_TARGET_ALREADY_EXISTS_REVIEW_REQUIRED")
    if not credential_source.get("exists"):
        blockers.append("PROVIDER_CREDENTIAL_NOT_PROVISIONED")
    blockers.append("SEPARATE_INFRASTRUCTURE_AND_OPERATOR_LIVE_APPROVAL_REQUIRED")
    return {
        "schema": "bnsn-ai-exec-live-preflight-v1-stage",
        "host": socket.gethostname(),
        "euid": os.geteuid(),
        "live_activation_authorized": False,
        "network_or_provider_called": False,
        "credential_value_read": False,
        "canonical_generation_content_read": False,
        "core_sources": core,
        "accepted_editorial_source": editorial,
        "canonical": db,
        "accounts": accounts,
        "credential_source": credential_source,
        "targets": targets,
        "existing_preview_socket": socket_inventory(),
        "existing_preview_socket_active": unit_active("bnsn-ai-execution-website.socket"),
        "proposed_worker_entry": "live_entry.py --live",
        "blockers": blockers,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit only the machine-readable report")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    data = report()
    print(json.dumps(data, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
