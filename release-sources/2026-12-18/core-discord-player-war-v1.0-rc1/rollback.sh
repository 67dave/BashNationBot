#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]
sha256sum -c SHA256SUMS --quiet
exec 9>/root/.bnsn-discord-player-war-install.lock
flock -n 9
for pair in "discord_entry.py:/opt/bnsn-player-war/discord_entry.py" "bnsn-player-war-discord.socket:/etc/systemd/system/bnsn-player-war-discord.socket" "bnsn-player-war-discord@.service:/etc/systemd/system/bnsn-player-war-discord@.service"; do
  src=${pair%%:*}; dst=${pair#*:}
  [[ -f "$dst" && ! -L "$dst" ]] && cmp -s "$src" "$dst" || { echo "STOP: changed/missing $dst"; exit 1; }
done
systemctl disable --now bnsn-player-war-discord.socket
systemctl stop 'bnsn-player-war-discord@*.service' || true
rm -- /opt/bnsn-player-war/discord_entry.py /etc/systemd/system/bnsn-player-war-discord.socket /etc/systemd/system/bnsn-player-war-discord@.service
systemctl daemon-reload
sha256sum -c baseline.sha256 --quiet
systemctl is-active bnsn-player-war.socket bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer
echo 'ROLLBACK PASS — new socket removed; dedicated account retained for coordinated ownership.'
