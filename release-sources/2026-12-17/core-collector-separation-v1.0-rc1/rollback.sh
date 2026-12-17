#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
APP=/opt/bash-nation-bot
MARK=/etc/bnsn-core-collectors.external
test "$(id -u)" = 0
test -f bot.original.py
test -f bot.candidate.py
current=$(sha256sum "$APP/bot.py" | cut -d' ' -f1)
original=$(sha256sum bot.original.py | cut -d' ' -f1)
candidate=$(sha256sum bot.candidate.py | cut -d' ' -f1)
if [[ "$current" != "$original" && "$current" != "$candidate" ]]; then
    echo "STOP: Discord source changed since release; manual coordinated recovery required" >&2
    exit 1
fi
systemctl stop bnsn-core-wars.timer bnsn-core-players.timer
systemctl disable bnsn-core-wars.timer bnsn-core-players.timer
systemctl stop bnsn-core-collector@wars.service bnsn-core-collector@players.service
for u in bnsn-core-wars.timer bnsn-core-players.timer bnsn-core-collector@wars.service bnsn-core-collector@players.service; do
    [[ "$(systemctl show "$u" -p ActiveState --value)" =~ ^(inactive|failed)$ ]]
done
for u in bnsn-core-collector@wars.service bnsn-core-collector@players.service; do
    test "$(systemctl show "$u" -p MainPID --value)" = 0
    test "$(systemctl show "$u" -p ControlPID --value)" = 0
done
systemctl stop bash-nation-bot.service
test "$(systemctl show bash-nation-bot.service -p MainPID --value)" = 0
test "$(systemctl show bash-nation-bot.service -p ActiveState --value)" = inactive
python3 -B check_processes.py 0
if [[ -e "$MARK" || -L "$MARK" ]]; then
    test ! -L "$MARK"
    test "$(stat -c %u "$MARK")" = 0
    cmp -s "$MARK" marker.expected
    rm -- "$MARK"
fi
TMP=$(mktemp "$APP/.bot-rollback.XXXXXX")
cp -a bot.original.py "$TMP"
mv -T "$TMP" "$APP/bot.py"
test "$(sha256sum "$APP/bot.py" | cut -d' ' -f1)" = "$original"
systemctl start bash-nation-bot.service
systemctl is-active bash-nation-bot.service
echo "ROLLBACK: legacy ownership restored; new timers disabled; installed inactive files retained."
echo "Verify Discord command connectivity and fresh collection checks."
