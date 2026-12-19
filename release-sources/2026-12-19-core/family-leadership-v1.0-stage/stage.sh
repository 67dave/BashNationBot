#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]
sha256sum -c SHA256SUMS --quiet
echo '=== LIVE SHARED ENGINE PARITY ==='
sha256sum -c LIVE-BASELINE-SHA256
echo '=== TESTS ==='
PYTHONPATH="$PWD/reference" python3 -B -m unittest -q
echo '=== EXISTING HEALTH ==='
systemctl is-active bash-nation-bot.service bnsn-player-war.socket bnsn-player-war-discord.socket bnsn-core-wars.timer bnsn-core-players.timer bnsn-competitive-ledger.timer
MONTH=${1:-2026-12}
[[ $MONTH =~ ^20[0-9]{2}-(0[1-9]|1[0-2])$ ]]
RESULT=$(mktemp -d "$PWD/private-results.XXXXXX")
chmod 700 "$RESULT"
echo "PRIVATE STAGE RESULTS: $RESULT"
FAILED=0
for CLAN in '#YOURCLANTAG' '#FAMILYCLAN_2' '#FAMILYCLAN_3' '#FAMILYCLAN_4'; do
    echo "=== CLAN $CLAN ==="
    if (
      ulimit -v 524288 || exit 1
      export PYTHONPATH="/opt/bnsn-player-war:/opt/bash-nation-bot"
      /usr/bin/time -f 'elapsed_seconds=%e max_rss_KiB=%M' timeout 105 nice -n 10 /usr/bin/python3 -B stage_check.py --clan "$CLAN" --month "$MONTH" --output "$RESULT/${CLAN#\#}.json"
    ); then
      echo "CLAN STAGE PASS: $CLAN"
    else
      echo "CLAN STAGE FAILED: $CLAN — independent clan checks continue" >&2
      FAILED=1
    fi
done
echo '=== FINAL HEALTH ==='
systemctl is-active bash-nation-bot.service bnsn-player-war.socket bnsn-player-war-discord.socket bnsn-core-wars.timer bnsn-core-players.timer bnsn-competitive-ledger.timer
shopt -s nullglob
FILES=("$RESULT"/*.json)
if (( ${#FILES[@]} )); then stat -c '%a %U:%G %s %n' "${FILES[@]}"; fi
(( FAILED == 0 )) || { echo "STAGE INCOMPLETE — review failed clan checks; no production change"; exit 1; }
echo 'STAGE PASS — private projections only; no installation, database writes, API requests, website grants or publication'
