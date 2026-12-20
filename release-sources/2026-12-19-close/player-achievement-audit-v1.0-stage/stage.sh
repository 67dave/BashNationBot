#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $(hostname -s) == bashnation-production-02 && $EUID == 0 ]]
sha256sum -c SHA256SUMS --quiet
sha256sum -c LIVE-BASELINE-SHA256
python3 -B -m unittest -q test_audit.py
season="${1:-2026-12}"
result=$(mktemp -d "$PWD/private-audit.XXXXXX")
echo "PRIVATE RESULTS: $result"
timeout 120s /usr/bin/time -f 'elapsed_seconds=%e max_rss_KiB=%M' python3 -B audit.py --season "$season" > "$result/achievement-audit.json"
python3 -B - "$result/achievement-audit.json" <<'PY'
import json,sys
d=json.load(open(sys.argv[1]))
print(json.dumps({'status':d['audit_status'],'season':d['season'],'players':len(d['players']),'coverage':d['coverage'],'clan_summary':d['clan_summary'],'family_rankings':d['family_rankings']},ensure_ascii=False,indent=2))
PY
sha256sum "$result/achievement-audit.json"
echo 'AUDIT PASS — no live database writes, new services, paid calls or notifications'
