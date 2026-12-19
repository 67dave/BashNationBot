#!/usr/bin/env python3
"""Root-only consistent accounting + receipts backup for a future authorized live gateway.

Usage on authoritative production after separate operator approval:
  python3 -I -B /opt/bnsn-ai-execution/backup_live.py --destination /root/bnsn-ai-accounting-backup-<unique>

Creates only a new root-private 0700 directory. Never prints DB rows or receipt
contents; never rotates/deletes unresolved receipts. Uses SQLite online backup
API from canonical DB and copies receipt files byte-for-byte into that root-only
backup. This helper is not scheduled automatically; Infrastructure retention
and offsite encryption remain separate operational duties.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import deploy_live  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        deploy_live.need(os.geteuid() == 0 and socket.gethostname().split(".")[0] == "bashnation-production-02", "AUTHORITATIVE_PRODUCTION_ROOT_REQUIRED")
        destination = args.destination
        deploy_live.need(destination.is_absolute() and destination.parent == Path("/root") and destination.name.startswith("bnsn-ai-accounting-backup-"), "ROOT_PRIVATE_NEW_DESTINATION_REQUIRED")
        deploy_live.need(not destination.exists() and not destination.is_symlink(), "DESTINATION_EXISTS")
        deployment = deploy_live.Deployment()
        result = deployment.backup(destination)
        print(json.dumps({"status": "BACKUP COMPLETE", "destination": str(destination), **result}, indent=2, sort_keys=True))
        return 0
    except Exception as exc:
        print("BACKUP FAILED CLOSED: " + deploy_live.safe_code(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
