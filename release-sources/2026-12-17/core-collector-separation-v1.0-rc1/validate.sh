#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
python3 -B -m unittest -v test_collectors test_acceptance
OUT=$(mktemp -d /root/core-collector-preview.XXXXXX)
python3 -B preview.py --output "$OUT/bot.candidate.py"
echo "=== EXISTING SERVICE HEALTH ==="
systemctl is-active bash-nation-bot.service
echo "=== LIVE SOURCE COLLECTION CHECKS (read only) ==="
python3 -B - <<'PY'
import sqlite3
db=sqlite3.connect("file:/opt/bash-nation-bot/data/clan.db?mode=ro",uri=True,timeout=5)
db.execute("PRAGMA query_only=ON")
for category in ("Regular","CWL","CWL League Archive","Players","Player Progression"):
    row=db.execute("SELECT checked_at,success FROM tracking_checks WHERE category=? ORDER BY id DESC LIMIT 1",(category,)).fetchone()
    print(category,row)
db.close()
PY
echo "STAGE PASS — no API calls, installed source modification, database writes or service changes."
echo "Private preview: $OUT"
