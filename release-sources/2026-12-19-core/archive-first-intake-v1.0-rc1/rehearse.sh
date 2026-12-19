#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]
sha256sum -c SHA256SUMS --quiet
sha256sum -c LIVE-BASELINE-SHA256
python3 -B -m unittest -q
systemctl is-active bnsn-archive-bridge.socket bnsn-archive-projection.timer
(ulimit -v 524288; timeout 100 nice -n 10 python3 -B intake.py rehearse "$@")
