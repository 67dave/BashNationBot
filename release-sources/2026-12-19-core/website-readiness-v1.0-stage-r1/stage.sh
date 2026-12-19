#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]] || { echo 'STOP: production operator only'; exit 1; }
sha256sum -c SHA256SUMS --quiet
echo '=== LIVE BASELINE PARITY ==='
sha256sum -c LIVE-BASELINE-SHA256
echo '=== TESTS ==='
(cd cwl && python3 -B -m unittest -q)
(cd archive && python3 -B -m unittest -q)
python3 -B -m unittest -q test_family_coverage
echo '=== EXISTING CWL SUMMARY CANDIDATE ==='
(ulimit -v 524288; timeout 90 nice -n 10 python3 -B cwl/check_live.py)
echo '=== PRIVATE ARCHIVE ==='
(ulimit -v 524288; timeout 60 nice -n 10 python3 -B archive/check_live.py "$@")
echo '=== FAMILY SOURCE COVERAGE ==='
(ulimit -v 524288; timeout 40 nice -n 10 python3 -B family_coverage.py)
echo '=== EXISTING HEALTH ==='
systemctl is-active bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-competitive-ledger.timer bnsn-archive-bridge.socket bnsn-archive-projection.timer
echo 'STAGE PASS — no live application, database, service, rule activation, permission, publication or notification changes'
