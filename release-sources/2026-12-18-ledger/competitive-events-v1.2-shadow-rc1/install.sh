#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ ${1:-} == --infrastructure-approved-shadow ]] || { echo 'STOP: explicit Infrastructure and operator approval required'; exit 1; }
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]
sha256sum -c SHA256SUMS --quiet
[[ -f stage-receipt.json && ! -L stage-receipt.json ]]
exec 9>/run/lock/bnsn-competitive-ledger-install.lock
flock -n 9
APP=/opt/bnsn-competitive-ledger
STATE=/var/lib/bnsn-competitive-ledger
SERVICE=/etc/systemd/system/bnsn-competitive-ledger.service
TIMER=/etc/systemd/system/bnsn-competitive-ledger.timer
for p in "$APP" "$STATE" "$SERVICE" "$TIMER"; do [[ ! -e "$p" && ! -L "$p" ]] || { echo "STOP: existing target $p"; exit 1; }; done
systemctl is-active bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-player-war.socket bnsn-player-war-discord.socket
python3 -B - <<'PY'
import json
from pathlib import Path
from persistent import digest,status
p=Path.cwd()/'shadow.db';r=json.loads(Path('stage-receipt.json').read_text())
s=status(p);assert digest(p)==r['sha256'] and s['generation']==r['generation'] and s['revisions']==r['revisions'] and s['revisions']>=122
PY
trap 'rc=$?; if [[ $rc -ne 0 ]]; then systemctl disable --now bnsn-competitive-ledger.timer 2>/dev/null || true; systemctl stop bnsn-competitive-ledger.service 2>/dev/null || true; echo "STOP: shadow service disabled; files/state retained for investigation. Existing services untouched."; fi; exit "$rc"' EXIT
install -d -o root -g root -m 0700 "$APP" "$STATE"
for f in persistent.py shadow_stage.py durable.py cwl_stage.py index_stage.py competitive.py current_stage.py events.py gateway_stage.py ledger.py live_stage.py player_war_intelligence.py regular_history.py unified_regular.py war_intelligence.py; do
  install -o root -g root -m 0600 "$f" "$APP/$f"
done
python3 -B - <<'PY'
import json
from pathlib import Path
from persistent import seed
from ledger import encode
r=json.loads(Path('stage-receipt.json').read_text())
print(encode(seed(Path.cwd()/'shadow.db',Path('/var/lib/bnsn-competitive-ledger/shadow.db'),r['generation'],r['revisions'])))
PY
install -o root -g root -m 0644 bnsn-competitive-ledger.service "$SERVICE"
install -o root -g root -m 0644 bnsn-competitive-ledger.timer "$TIMER"
systemd-analyze verify "$SERVICE" "$TIMER"
systemctl daemon-reload
systemctl start bnsn-competitive-ledger.service
systemctl show bnsn-competitive-ledger.service -p Result -p ExecMainStatus -p MemoryPeak -p CPUUsageNSec
/usr/bin/python3 -I -B "$APP/persistent.py" status
systemctl enable --now bnsn-competitive-ledger.timer
systemctl is-active bnsn-competitive-ledger.timer bash-nation-bot.service bnsn-core-wars.timer bnsn-core-players.timer bnsn-player-war.socket bnsn-player-war-discord.socket
stat -c '%a %U:%G %n' "$STATE" "$STATE/shadow.db"
trap - EXIT
echo "INSTALL PASS — private shadow only; no notifications or consumer grants"
