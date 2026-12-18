#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS --quiet
# Documentation only; current live app source/service files unchanged.
python3 -B update_docs.py
bash-nation-save --auto "December 17: preservation v2.1, ledger stage acceptance, Discord and Website backlog reconciliation"
bash checkpoint-source/install-continuity.sh
echo 'DOCUMENTATION MILESTONE PASS'
