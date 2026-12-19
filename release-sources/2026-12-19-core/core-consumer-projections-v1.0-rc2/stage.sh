#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]
MODE=${1:-both}
[[ "$MODE" == both || "$MODE" == leadership || "$MODE" == events ]]
sha256sum -c SHA256SUMS --quiet
echo '=== EXISTING LIVE SOURCE PARITY ==='
if [[ $MODE != events ]]; then sha256sum -c LIVE-LEADERSHIP-SHA256; fi
if [[ $MODE != leadership ]]; then sha256sum -c LIVE-EVENT-SHA256; fi
python3 -B -m unittest -q test_projection
PYTHONPATH="$PWD/reference-leadership" python3 -B -m unittest -q test_leadership test_sort_regression
echo '=== STAGGERED SCHEDULES ==='
systemd-analyze calendar --iterations=3 '*-*-* *:00/5:00 UTC' '*-*-* *:02/5:00 UTC'
systemd-analyze verify units/*.service units/*.socket units/*.timer
echo '=== EXISTING HEALTH ==='
health() { systemctl is-active bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-player-war.socket bnsn-player-war-discord.socket bnsn-competitive-ledger.timer bnsn-archive-bridge.socket; }
health
free -h
STAGE=$(mktemp -d "$PWD/private-stage.XXXXXX")
mkdir -m 700 "$STAGE/leadership" "$STAGE/events"
: > "$STAGE/shared.lock"; chmod 600 "$STAGE/shared.lock"
# Private stage lock is deliberately separate from production /run.
run_project() (
  ulimit -v 393216 || return 1
  ulimit -f 20480 || return 1
  /usr/bin/time -f 'projection_elapsed_seconds=%e max_rss_KiB=%M' timeout 120 nice -n 10 /usr/bin/python3 -I -B projection.py "$1" --stage-dir "$STAGE"
)
if [[ $MODE == events ]]; then FIRST=events; else FIRST=leadership; fi
echo '=== SHARED LOCK CONTENTION ==='
if (
    flock -n 8
    run_project "$FIRST"
) 8>"$STAGE/shared.lock" > "$STAGE/collision.log" 2>&1; then
    echo 'FAIL: lock collision succeeded'; exit 1
fi
grep -q 'PROJECTION_BUSY' "$STAGE/collision.log"
echo 'PASS: conflicting projection refused before source read'
echo '=== COMBINED EXISTING CONSUMER WORKLOAD ==='
timeout 65 runuser -u bnsn-online-admin -- /usr/bin/python3 -B - website < existing_probe.py > "$STAGE/website.log" 2>&1 & W=$!
timeout 65 runuser -u bnsn-discord -- /usr/bin/python3 -B - discord < existing_probe.py > "$STAGE/discord.log" 2>&1 & D=$!
trap 'wait "$W" 2>/dev/null || true; wait "$D" 2>/dev/null || true' EXIT
START=$SECONDS
FAILED=0
if [[ $MODE != events ]]; then
    echo '=== FAMILY LEADERSHIP PRIVATE PROJECTION ==='
    if run_project leadership &&
        (ulimit -v 131072; /usr/bin/time -f 'gateway_probe_elapsed_seconds=%e max_rss_KiB=%M' timeout 30 python3 -B stage_verify.py leadership "$STAGE/leadership/active.db"); then
        echo 'LEADERSHIP STAGE PASS'
    else
        echo 'LEADERSHIP STAGE FAILED — independent event check may continue' >&2
        FAILED=1
    fi
fi
if [[ $MODE != leadership ]]; then
    echo '=== COMPETITIVE EVENT PRIVATE PROJECTION ==='
    if run_project events &&
        (ulimit -v 131072; /usr/bin/time -f 'gateway_probe_elapsed_seconds=%e max_rss_KiB=%M' timeout 30 python3 -B stage_verify.py events "$STAGE/events/active.db"); then
        echo 'EVENT PROJECTION STAGE PASS'
    else
        echo 'EVENT PROJECTION STAGE FAILED' >&2
        FAILED=1
    fi
fi
wait "$W" || FAILED=1
wait "$D" || FAILED=1
trap - EXIT
cat "$STAGE/website.log" "$STAGE/discord.log"
printf 'Combined elapsed seconds: %s\n' "$(( SECONDS-START ))"
echo '=== STORAGE ==='
find "$STAGE" -name active.db -exec stat -c '%a %U:%G %s %n' {} +
echo '=== FINAL HEALTH ==='
health; free -h
printf 'Private results: %s\n' "$STAGE"
(( FAILED == 0 )) || { echo 'STAGE INCOMPLETE — independent results retained; no production changes' >&2; exit 1; }
echo 'STAGE PASS — no deployed accounts, timers, sockets, grants or production consumer activation'
