#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
SEASON=${1:-2026-12}
sha256sum -c SHA256SUMS --quiet
[[ $(hostname -s) == bashnation-production-02 && $EUID == 0 ]]
[[ ! -e stage-perfect.db && ! -L stage-perfect.db ]]
python3 -B -m unittest -q
echo "=== FIRST PERFECT LEDGER BUILD ==="
time timeout 100 python3 -B shadow_stage.py --season "$SEASON"
echo "=== INCREMENTAL REFRESH ==="
time timeout 100 python3 -B shadow_stage.py --season "$SEASON"
echo "=== READ-ONLY EVENT SUMMARIES ==="
BEFORE=$(sha256sum stage-perfect.db)
python3 -B shadow_stage.py --season "$SEASON" --audit
echo "=== ISOLATED BACKUP AND GENERATION ROTATION ==="
python3 -B shadow_stage.py --season "$SEASON" --recovery-drill
[[ "$BEFORE" == "$(sha256sum stage-perfect.db)" ]]
stat -c 'Stage database: %s bytes, mode %a' stage-perfect.db
echo "STAGE PASS — no production service, API call, consumer grant or notification"
pwd
