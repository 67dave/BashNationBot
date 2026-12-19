#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]
sha256sum -c SHA256SUMS --quiet
sha256sum -c LIVE-BASELINE-SHA256
systemctl is-active bnsn-archive-bridge.socket bnsn-archive-projection.timer
# A timeout during actual append can leave an uncertain receipt; never retry
# automatically. Verify intent against canonical state first.
(ulimit -v 524288; timeout 120 nice -n 10 python3 -B intake.py commit "$@")
systemctl is-active bnsn-archive-bridge.socket bnsn-archive-projection.timer
