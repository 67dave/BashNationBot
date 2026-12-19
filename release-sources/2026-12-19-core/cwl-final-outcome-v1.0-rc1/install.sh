#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 && ${1:-} == --approved-additive-interface ]]
sha256sum -c SHA256SUMS --quiet
python3 -B -m unittest -q
python3 -B deploy.py install --approved-additive-interface
