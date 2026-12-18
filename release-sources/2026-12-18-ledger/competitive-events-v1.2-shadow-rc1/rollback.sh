#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]
sha256sum -c SHA256SUMS --quiet
exec 9>/run/lock/bnsn-competitive-ledger-install.lock
flock -n 9
for unit in bnsn-competitive-ledger.service bnsn-competitive-ledger.timer; do
  [[ -f "/etc/systemd/system/$unit" && ! -L "/etc/systemd/system/$unit" ]]
  cmp -s "$unit" "/etc/systemd/system/$unit"
done
systemctl disable --now bnsn-competitive-ledger.timer
systemctl stop bnsn-competitive-ledger.service
rm -- /etc/systemd/system/bnsn-competitive-ledger.{timer,service}
systemctl daemon-reload
systemctl is-active bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-player-war.socket bnsn-player-war-discord.socket
echo "ROLLBACK PASS — timer and service removed; private app and state retained for recovery"
