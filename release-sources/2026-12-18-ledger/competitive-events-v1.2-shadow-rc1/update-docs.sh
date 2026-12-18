#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS --quiet
python3 -B update_docs.py
bash-nation-save --auto "December 18: Git v2.2 preservation and perfect-war ledger staging acceptance"
bash checkpoint-source/install-continuity.sh
echo "=== LIVE UNIT HEALTH ==="
systemctl is-active bnsn-player-war-discord.socket bnsn-player-war.socket bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-archive-bridge.socket bnsn-archive-projection.timer bash-nation-github.timer
echo "DOCUMENTATION MILESTONE PASS"
