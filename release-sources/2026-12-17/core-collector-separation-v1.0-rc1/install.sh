#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
test "$(id -u)" = 0
test "$(hostname -s)" = bashnation-production-02
test "${1:-}" = --infrastructure-approved-coordinated-cutover
test "$#" = 1
sha256sum -c SHA256SUMS
python3 -B -m unittest -v test_collectors test_acceptance
APP=/opt/bash-nation-bot
TARGET=/opt/bnsn-core-collectors
UNIT=/etc/systemd/system
MARK=/etc/bnsn-core-collectors.external
BOT=bash-nation-bot.service
TIMER1=bnsn-core-wars.timer
TIMER2=bnsn-core-players.timer
WORKER1=bnsn-core-collector@wars.service
WORKER2=bnsn-core-collector@players.service
PY="$APP/.venv/bin/python"
exec 9>/run/lock/bnsn-core-cutover.lock
flock -n 9
for p in "$TARGET" "$MARK" "$UNIT/bnsn-core-collector@.service" "$UNIT/$TIMER1" "$UNIT/$TIMER2"; do
    if [[ -e "$p" || -L "$p" ]]; then echo "STOP: existing $p"; exit 1; fi
done
for u in "$BOT" cron.service bnsn-online-admin.service; do systemctl is-active "$u"; done
test "$(systemctl show "$BOT" -p User --value)" = bashbot
test "$(systemctl show "$BOT" -p WorkingDirectory --value)" = "$APP"
test "$(systemctl show "$BOT" -p KillMode --value)" = control-group
test -x "$PY"
id bashbot >/dev/null
pid=$(systemctl show "$BOT" -p MainPID --value)
python3 -B check_processes.py "$pid"
# Read-only environment check; never output the credential.
"$PY" -B check_config.py "$pid"
runuser -u bashbot -- "$PY" -B - < check_config.py
ROLL=$(mktemp -d /root/core-collector-rollback.XXXXXX)
echo "Rollback directory: $ROLL"
cp -a "$APP/bot.py" "$ROLL/bot.original.py"
python3 -B preview.py --output "$ROLL/bot.candidate.py"
cp rollback.sh check_processes.py "$ROLL/"
printf 'external-v1\n' > "$ROLL/marker.expected"
python3 -B acceptance.py > "$ROLL/pre-cutover-health.json"
python3 -B family_health.py > "$ROLL/family-before.json"
# Validate source still matches what was backed up before changing anything.
cmp -s "$APP/bot.py" "$ROLL/bot.original.py"
# Install disabled service definitions. Do not activate timers until legacy collector is stopped.
install -d -o root -g root -m 0755 "$TARGET"
install -o root -g root -m 0644 collector.py "$TARGET/collector.py"
for u in bnsn-core-collector@.service "$TIMER1" "$TIMER2"; do
    install -o root -g root -m 0644 "$u" "$UNIT/$u"
done
systemctl daemon-reload
systemd-analyze verify "$UNIT/bnsn-core-collector@.service" "$UNIT/$TIMER1" "$UNIT/$TIMER2"
runuser -u bashbot -- "$PY" -B -c 'import aiohttp, dotenv; print("Existing Python dependencies: PASS")'
# From here on, automatically recover legacy ownership if any acceptance step fails.
armed=1
on_exit() {
    rc=$?
    if [[ "$rc" != 0 && "$armed" = 1 ]]; then
        echo "CUTOVER FAILED; attempting coordinated rollback: $ROLL/rollback.sh" >&2
        bash "$ROLL/rollback.sh" || echo "ROLLBACK FAILED: preserve exclusivity; manual recovery required" >&2
    fi
    exit "$rc"
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
systemctl stop "$BOT"
test "$(systemctl show "$BOT" -p ActiveState --value)" = inactive
test "$(systemctl show "$BOT" -p MainPID --value)" = 0
test "$(systemctl show "$BOT" -p ControlPID --value)" = 0
python3 -B check_processes.py 0
cmp -s "$APP/bot.py" "$ROLL/bot.original.py"
# Capture cutoff AFTER legacy process is stopped, not before.
python3 -B acceptance.py > "$ROLL/pre-cutover-health.json"
TMP=$(mktemp "$APP/.bot-core-cutover.XXXXXX")
cp -a "$ROLL/bot.original.py" "$TMP"
cat "$ROLL/bot.candidate.py" > "$TMP"
mv -T "$TMP" "$APP/bot.py"
cmp -s "$APP/bot.py" "$ROLL/bot.candidate.py"
install -o root -g root -m 0644 "$ROLL/marker.expected" "$MARK"
START=$(date +%s)
systemctl start "$BOT"
# Wait for the ready-listener's explicit ownership log, then enable independent jobs.
ready=0
for ((n=0;n<90;n++)); do
    if journalctl -u "$BOT" --since "@$START" --no-pager -o cat | grep -F 'Core owns home-clan collection; Discord collectors disabled' >/dev/null; then ready=1; break; fi
    systemctl is-active --quiet "$BOT" || exit 1
    sleep 2
done
test "$ready" = 1
python3 -B check_processes.py "$(systemctl show "$BOT" -p MainPID --value)"
echo "Discord ready event and legacy tracker suppression: PASS"
systemctl enable --now "$TIMER1" "$TIMER2"
# These boot-triggered timers run immediately on an already-booted production server.
# No manual service start, which could accidentally repeat a successful initial collection.
echo "Waiting for the first scheduled war and player checks (up to 27 minutes)..."
ok=0
for ((n=0;n<324;n++)); do
    for u in "$WORKER1" "$WORKER2"; do
        if systemctl is-failed --quiet "$u"; then echo "FAIL: $u"; exit 1; fi
    done
    if python3 -B acceptance.py "$ROLL/pre-cutover-health.json" > "$ROLL/health-after.json" 2>&1 &&
       journalctl -u "$WORKER1" --since "@$START" --no-pager -o cat | grep -F 'COLLECTOR_METRICS job=wars outcome=finished' >/dev/null &&
       journalctl -u "$WORKER2" --since "@$START" --no-pager -o cat | grep -F 'COLLECTOR_METRICS job=players outcome=finished' >/dev/null; then
        ok=1; break
    fi
    sleep 5
done
test "$ok" = 1
echo "=== ACCEPTANCE ==="
cat "$ROLL/health-after.json"
python3 -B family_health.py "$ROLL/family-before.json" | tee "$ROLL/family-after.txt"
for u in "$WORKER1" "$WORKER2"; do
    echo "$u"
    journalctl -u "$u" --since "@$START" --no-pager -o cat | grep 'COLLECTOR_METRICS' | tail -1
    systemctl show "$u" -p Result -p ExecMainStatus -p MemoryPeak -p CPUUsageNSec
done
for u in "$BOT" cron.service bnsn-online-admin.service "$TIMER1" "$TIMER2"; do systemctl is-active "$u"; done
for u in "$TIMER1" "$TIMER2"; do systemctl is-enabled "$u"; done
systemctl list-timers --all "$TIMER1" "$TIMER2"
cmp -s "$MARK" "$ROLL/marker.expected"
cmp -s "$APP/bot.py" "$ROLL/bot.candidate.py"
armed=0
echo "CUTOVER PASS — independent home-clan collectors active; legacy ready listener suppressed."
echo "Discord authenticated command test remains required; family health is not a guarantee of every historical observation."
echo "Rollback: bash $ROLL/rollback.sh"
