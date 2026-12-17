#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
python3 -B -m unittest -q
echo '=== PRODUCTION BASELINE HASHES (read only) ==='
for f in player_war_gateway.py player_war_intelligence.py regular_history.py unified_regular.py war_intelligence.py; do
    sha256sum "/opt/bnsn-player-war/$f"
done
echo '=== EXPECTED PRIOR RELEASE SOURCE HASHES ==='
cat BASELINE.sha256
echo '=== ACTUAL BASHBOT READ-ONLY FAMILY AUDIT ==='
TMP=$(mktemp -d /tmp/bnsn-family-player-stage.XXXXXX)
trap 'rm -rf -- "$TMP"' EXIT
install -m 0644 -- *.py "$TMP/"
chmod 0755 "$TMP"
runuser -u bashbot -- python3 -B "$TMP/audit_stage.py"
echo 'STAGE AUDIT COMPLETE — no production installation; review actual coverage'
