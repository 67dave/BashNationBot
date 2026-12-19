#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS --quiet
python3 -B record_docs.py "${1:-}"
bash-nation-save --auto "December 18: shared Core CWL final outcome interface and website readiness"
echo '=== GITHUB COVERAGE ==='
(
 cd /root/bash-nation-github/source
 test -z "$(git status --porcelain)"
 git ls-files --error-unmatch bnsn_intelligence.py cwl_season_outcome.py
 head=$(git rev-parse HEAD)
 remote=$(git ls-remote origin "refs/heads/$(git branch --show-current)" | awk '{print $1}')
 test "$head" = "$remote"
 printf 'Local and remote HEAD: %s\n' "$head"
)
bash checkpoint-source/install-continuity.sh
systemctl is-active bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-competitive-ledger.timer bnsn-archive-bridge.socket bnsn-archive-projection.timer bash-nation-github.timer
echo 'DOCUMENTATION AND PRESERVATION MILESTONE PASS'
