#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]
sha256sum -c SHA256SUMS --quiet
python3 -B -m unittest -q test_milestone
python3 -B record_milestone.py
