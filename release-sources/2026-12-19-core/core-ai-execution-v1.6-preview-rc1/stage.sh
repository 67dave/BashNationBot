#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS --quiet
echo '=== LIVE CORE PARITY ==='
sha256sum -c LIVE-BASELINE-SHA256
echo '=== LIVE WEBSITE PARITY ==='
sha256sum -c WEBSITE-LIVE-SHA256
echo '=== EXISTING HEALTH ==='
systemctl is-active bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-competitive-ledger.timer
echo '=== TEMPLATE SYNTAX ONLY (NO UNIT INSTALLATION) ==='
systemd-analyze verify templates/bnsn-ai-execution-website.socket templates/bnsn-ai-execution-website@.service
systemd-analyze verify preview-units/bnsn-ai-execution-website.socket preview-units/bnsn-ai-execution-website@.service
echo '=== ISOLATED TESTS ==='
ulimit -v 393216
timeout 90s env -i PATH=/usr/bin:/bin python3 -I -B -m unittest -q
echo '=== TEMPORARY SOCKET AND EXISTING UID TEST ==='
timeout 90s env -i PATH=/usr/bin:/bin python3 -I -B gateway_stage.py
echo '=== FINAL HEALTH ==='
systemctl is-active bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-competitive-ledger.timer
echo 'STAGE PASS — temporary fixture sockets only; no production units, accounts, grants, live data or paid API calls'
