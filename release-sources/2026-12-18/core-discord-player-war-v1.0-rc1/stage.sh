#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS --quiet
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]
sha256sum -c baseline.sha256
systemctl is-active bnsn-player-war.socket bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer
stat -c '%A %U:%G %n' /run/bnsn-player-war.sock
BNSN_TEST_CORE_PATH=/opt/bnsn-player-war /usr/bin/python3 -B -m unittest -v test_discord_entry.py
if id bnsn-discord >/dev/null 2>&1; then
    id bnsn-discord
else
    echo 'Dedicated account absent; creation pending approval.'
fi
for p in /opt/bnsn-player-war/discord_entry.py /etc/systemd/system/bnsn-player-war-discord.socket /etc/systemd/system/bnsn-player-war-discord@.service /run/bnsn-player-war-discord.sock; do
    [[ ! -e "$p" && ! -L "$p" ]] || { echo "STOP: Existing target $p"; exit 1; }
done
echo 'STAGE PASS — no account, socket, service, collector or production changes.'
