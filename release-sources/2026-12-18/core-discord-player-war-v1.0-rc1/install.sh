#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
# Operator invokes this only after explicit Core and Infrastructure approval.
[[ ${1:-} == --approved-live-read-only ]] || {
  echo 'STOP: obtain Core/operator and Infrastructure approval for 1 transient worker, 256 MiB and 50s; then use the documented explicit install argument.'
  exit 1
}
bash stage.sh
exec 9>/root/.bnsn-discord-player-war-install.lock
flock -n 9
# Recheck while locked.
sha256sum -c baseline.sha256 --quiet
for p in /opt/bnsn-player-war/discord_entry.py /etc/systemd/system/bnsn-player-war-discord.socket /etc/systemd/system/bnsn-player-war-discord@.service /run/bnsn-player-war-discord.sock; do [[ ! -e "$p" && ! -L "$p" ]]; done
if ! id bnsn-discord >/dev/null 2>&1; then
  useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin bnsn-discord
fi
[[ $(id -u bnsn-discord) -gt 0 && $(id -un bnsn-discord) == bnsn-discord && $(id -gn bnsn-discord) == bnsn-discord ]]
[[ $(id -G bnsn-discord) == "$(id -g bnsn-discord)" ]]
[[ $(getent passwd bnsn-discord | cut -d: -f7) == /usr/sbin/nologin ]]
runuser -u bnsn-discord -- test ! -r /opt/bash-nation-bot/data/clan.db
runuser -u bnsn-discord -- test ! -r /opt/bash-nation-bot/data/family/players.db
runuser -u bnsn-online-admin -- /usr/bin/python3 -B - website < smoke.py
# All three deployment files are additive; never overwrite previous files.
changed=()
rollback_on_error() {
    rc=$?
    trap - EXIT
    if [[ $rc -ne 0 ]]; then
        echo "Failure; stopping only new dedicated socket and restoring additive files."
        systemctl disable --now bnsn-player-war-discord.socket >/dev/null 2>&1 || true
        systemctl stop 'bnsn-player-war-discord@*.service' >/dev/null 2>&1 || true
        for p in "${changed[@]}"; do rm -f -- "$p"; done
        systemctl daemon-reload || true
        echo 'Dedicated account retained; existing Website and Discord services untouched.'
    fi
    exit "$rc"
}
trap rollback_on_error EXIT
add_file() {
    local src=$1 dst=$2
    [[ ! -e "$dst" && ! -L "$dst" ]]
    # Use no-clobber atomic hard link from a same-directory temp file.
    local tmp
    tmp=$(mktemp "$(dirname "$dst")/.discord-pilot.XXXXXX")
    install -o root -g root -m 0644 "$src" "$tmp"
    if ! ln -- "$tmp" "$dst"; then rm -f -- "$tmp"; return 1; fi
    changed+=("$dst")
    rm -f -- "$tmp"
}
add_file discord_entry.py /opt/bnsn-player-war/discord_entry.py
add_file bnsn-player-war-discord.socket /etc/systemd/system/bnsn-player-war-discord.socket
add_file bnsn-player-war-discord@.service /etc/systemd/system/bnsn-player-war-discord@.service
systemd-analyze verify /etc/systemd/system/bnsn-player-war-discord.socket /etc/systemd/system/bnsn-player-war-discord@.service
systemctl daemon-reload
systemctl enable --now bnsn-player-war-discord.socket
[[ $(stat -c '%a %U:%G' /run/bnsn-player-war-discord.sock) == '600 bnsn-discord:bnsn-discord' ]]
runuser -u bnsn-discord -- /usr/bin/python3 -B - discord < smoke.py
/usr/bin/python3 -B smoke.py root-denied
runuser -u bnsn-online-admin -- /usr/bin/python3 -B - website < smoke.py
sha256sum -c baseline.sha256 --quiet
systemctl is-active bnsn-player-war-discord.socket bnsn-player-war.socket bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer
trap - EXIT
echo 'INSTALL PASS — dedicated read-only home-CWL socket accepted; no new bot/session/collectors.'
