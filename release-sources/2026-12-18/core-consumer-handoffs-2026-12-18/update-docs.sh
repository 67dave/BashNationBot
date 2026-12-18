#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS --quiet
python3 -B update_docs.py
bash-nation-save --auto "December 18: Discord pilot acceptance, perfect-war and broadcast intake priorities"
bash checkpoint-source/install-continuity.sh
echo "=== FOLLOW-UP PRESERVATION BASELINE ==="
sha256sum /usr/local/bin/bash-nation-save
echo "=== INSTALLED ARCHIVE BRIDGE SOURCE ==="
sha256sum /opt/bnsn-archive-bridge/{gateway,bridge,projection}.py
echo "=== LIVE UNIT HEALTH ==="
systemctl is-active bnsn-player-war-discord.socket bnsn-player-war.socket bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-archive-bridge.socket bnsn-archive-projection.timer
echo "DOCUMENTATION MILESTONE PASS"
