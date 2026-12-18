#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]
sha256sum -c SHA256SUMS --quiet
[[ ! -e shadow.db && ! -L shadow.db && ! -e stage-receipt.json ]]
python3 -B -m unittest -q
echo "=== VERIFIED STAGE SEED ==="
python3 -B - <<'PY'
from pathlib import Path
from persistent import seed
from ledger import encode
source=Path('/root/competitive-perfect.m8bWcM/competitive-events-v1.1-perfect-stage/stage-perfect.db')
print(encode(seed(source,Path.cwd()/'shadow.db','11ef9143298b41eb83eac49dcb797aa8',122)))
PY
echo "=== PERSISTENT REFRESH ==="
if [[ -x /usr/bin/time ]]; then
  /usr/bin/time -f 'elapsed_seconds=%e max_rss_KiB=%M' timeout 120 python3 -B persistent.py refresh --stage
else
  time timeout 120 python3 -B persistent.py refresh --stage
fi
echo "=== SECOND PERSISTENT REFRESH ==="
if [[ -x /usr/bin/time ]]; then
  /usr/bin/time -f 'elapsed_seconds=%e max_rss_KiB=%M' timeout 120 python3 -B persistent.py refresh --stage
else
  time timeout 120 python3 -B persistent.py refresh --stage
fi
python3 -B - <<'PY'
from pathlib import Path
from persistent import status,digest
from shadow_stage import recovery_drill
from ledger import encode
p=Path.cwd()/'shadow.db'
before=digest(p);s=status(p)
assert s['revisions']>=122 and s['last_success_at'] and s['delivery_enabled'] is False
r=recovery_drill(p);assert before==digest(p)
print('STATUS',encode(s))
print('RECOVERY DRILL',encode(r))
Path('stage-receipt.json').write_text(encode(dict(sha256=before,generation=s['generation'],revisions=s['revisions']))+'\n')
PY
echo "STAGE PASS — no production service, timer, consumer grant or API requests"
pwd
