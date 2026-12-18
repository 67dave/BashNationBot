#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]
sha256sum -c SHA256SUMS --quiet
echo "=== LIVE BASELINE PARITY ==="
sha256sum -c LIVE-BASELINE-SHA256
echo "=== TESTS ==="
python3 -B -m unittest -q
echo "=== EXISTING CORE READ-ONLY SEASON ASSESSMENT ==="
(
    ulimit -v 524288
    timeout 60 nice -n 10 python3 -B season_readiness.py --root /opt/bash-nation-bot
)
echo "=== EXISTING CORE HEALTH ==="
systemctl is-active bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-competitive-ledger.timer
echo "STAGE PASS — no installation, rule activation, registry mutation, API request or consumer change"
