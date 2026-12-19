#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 && ${1:-} == --approved-additive-interface ]]
sha256sum -c SHA256SUMS --quiet
python3 -B deploy.py rollback --approved-additive-interface
