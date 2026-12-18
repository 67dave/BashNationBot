#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]
[[ $(stat -c '%a' .) == 700 ]]
sha256sum -c SHA256SUMS --quiet
sha256sum -c LIVE-BASELINE-SHA256 --quiet
[[ ! -e january-stage.db && ! -L january-stage.db && ! -e stage-receipt.json ]]
echo "=== EXISTING SERVICES ==="
systemctl is-active bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-player-war.socket bnsn-player-war-discord.socket bnsn-competitive-ledger.timer
python3 -B -m unittest -q
echo "=== CWL AND SHARED CONSUMER STAGE ==="
(
  ulimit -v 524288
  if [[ -x /usr/bin/time ]]; then
    /usr/bin/time -f 'elapsed_seconds=%e max_rss_KiB=%M' timeout 240 nice -n 10 python3 -B january_stage.py "$@"
  else
    time timeout 240 nice -n 10 python3 -B january_stage.py "$@"
  fi
)
echo "=== FINAL SERVICE HEALTH ==="
systemctl is-active bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-player-war.socket bnsn-player-war-discord.socket bnsn-competitive-ledger.timer
stat -c '%a %U:%G %s %n' january-stage.db
echo "=== PRESERVATION BASELINE (read-only) ==="
sha256sum /usr/local/bin/bash-nation-save
pwd
