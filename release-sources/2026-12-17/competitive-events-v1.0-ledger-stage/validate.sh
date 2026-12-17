#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
python3 -B -m unittest -q
echo '=== FIRST INDEX AND LEDGER BUILD ==='
time python3 -B durable.py --stage-db stage-durable.db
echo '=== INCREMENTAL BUILD ==='
time python3 -B durable.py --stage-db stage-durable.db
echo '=== ACTUAL READ-ONLY GATEWAY QUERIES ==='
BEFORE=$(sha256sum stage-durable.db)
python3 -B audit_durable.py --stage-db stage-durable.db
[[ "$BEFORE" == "$(sha256sum stage-durable.db)" ]]
echo 'STAGING DATABASE UNCHANGED BY QUERIES: PASS'
echo 'STAGE COMPLETE — no production installation, API requests or notifications'
pwd
