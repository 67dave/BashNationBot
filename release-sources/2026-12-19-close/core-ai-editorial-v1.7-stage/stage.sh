#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]
sha256sum -c SHA256SUMS --quiet
sha256sum -c LIVE-BASELINE-SHA256
echo '=== LIVE GATEWAY HEALTH ==='
systemctl is-active bnsn-ai-execution-live.socket bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-competitive-ledger.timer
systemctl show bnsn-ai-execution-live.socket -p Accept -p MaxConnections -p ActiveState
[[ $(systemctl show bnsn-ai-execution-live.socket -p Accept --value) == yes ]]
echo '=== ISOLATED REGRESSION ==='
(ulimit -v 393216; timeout 90s env -i PATH=/usr/bin:/bin python3 -I -B -m unittest -q)
python3 -B deploy.py mark-validated
sha256sum website_contract.py parity.py
systemctl is-active bnsn-ai-execution-live.socket bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-competitive-ledger.timer
echo 'STAGE PASS — fixture-only; no production changes, provider calls, restart or spending authorization'
