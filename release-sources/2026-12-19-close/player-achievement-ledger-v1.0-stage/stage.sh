#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $(hostname -s) == bashnation-production-02 && $EUID == 0 ]]
sha256sum -c SHA256SUMS --quiet
python3 -B -m unittest -q test_ledger.py
AUDIT=/root/player-achievement-audit.7uKxyu/player-achievement-audit-v1.0-stage/private-audit.C8ePYe/achievement-audit.json
EXPECTED=5b98eb8e71f4b78d4c69d165475e409129f0ab836874f3bd7428a41e7e759658
echo "$EXPECTED  $AUDIT" | sha256sum -c -
OUT=$(mktemp -d "$PWD/private-ledger.XXXXXX")
echo "PRIVATE RESULTS: $OUT"
timeout 60s /usr/bin/time -f 'elapsed_seconds=%e max_rss_KiB=%M' python3 -B ledger.py --audit "$AUDIT" --sha256 "$EXPECTED" --out "$OUT" >/dev/null
python3 -B - "$OUT/summary.json" <<'PY'
import sys,json
d=json.load(open(sys.argv[1]))
for key in ('status','period','players','first','replay','monthly_candidates','war_candidates','delivery_enabled'):
    print(key,json.dumps(d[key],ensure_ascii=False,sort_keys=True))
for key in ('perfect_offense','maximum_efficiency','giant_slayer','cleanup_specialist','unbreached_fortress','double_triple_specialist','dual_format_perfection','all_rounder'):
    print(key,':',', '.join('/'.join(p['player']) for p in d['monthly_candidate_players'].get(key,[])) or 'none')
PY
stat -c '%a %U:%G %s %n' "$OUT/"*
sha256sum "$OUT/"*
echo 'STAGE PASS — isolated candidate ledger, no production DB changes, awards, giveaway changes, notifications or permissions'
