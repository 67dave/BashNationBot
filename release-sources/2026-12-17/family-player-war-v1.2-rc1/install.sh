#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 && ${1:-} == --operator-approved-family-scope ]] || { echo 'STOP: authorized production host + explicit family-scope approval required'; exit 1; }
exec 9>/root/.bnsn-unified-war-install.lock
flock -n 9
bash validate.sh
echo '=== EXACT INSTALLED SOURCE BASELINE ==='
(cd /opt/bnsn-player-war; sha256sum -c "$OLDPWD/BASELINE.sha256")
systemctl is-active bash-nation-bot.service bnsn-player-war.socket bnsn-online-admin.service
[[ $(stat -c '%U:%G %a' /run/bnsn-player-war.sock) == 'bashbot:bnsn-online-admin 660' ]]
[[ $(systemctl show -p MaxConnections --value bnsn-player-war.socket) == 2 ]]
echo '=== EXISTING UNIT RESOURCE SETTINGS ==='
systemctl cat bnsn-player-war@.service | grep -E '^(User|Group|RuntimeMaxSec|MemoryMax|ProtectSystem|RestrictAddressFamilies)='
# Verify authoritative installed unit source from approved RC1; refuse drift.
sha256sum -c UNIT-BASELINE.sha256
FAMILY_ROLLBACK=$(mktemp -d /root/family-player-rollback.XXXXXX)
export FAMILY_ROLLBACK
python3 -B deploy_family.py prepare
TMP=$(mktemp -d /tmp/bnsn-family-smoke.XXXXXX)
chmod 0755 "$TMP"
install -m 0644 production_smoke.py "$TMP/"
trap 'rc=$?; rm -rf -- "$TMP"; if ((rc)); then echo "INSTALL FAILED: reverting application files"; bash "$FAMILY_ROLLBACK/rollback.sh" --installer-lock-held; fi' EXIT
python3 -B deploy_family.py install
echo '=== ACTUAL AUTHORIZED WEBSITE SOCKET ==='
runuser -u bnsn-online-admin -- python3 -B "$TMP/production_smoke.py"
echo '=== UNAUTHORIZED PEER ==='
python3 -B "$TMP/production_smoke.py" --unauthorized
systemctl is-active bash-nation-bot.service bnsn-player-war.socket bnsn-online-admin.service
# Existing newsroom consumer is exercised with original report renderer (no report replacement).
runuser -u bashbot -- python3 -B /opt/bnsn-player-war/regular_report.py > "$FAMILY_ROLLBACK/report-preview-private.txt"
grep -q 'validated_final' "$FAMILY_ROLLBACK/report-preview-private.txt"
trap - EXIT
rm -rf -- "$TMP"
echo 'INSTALL PASS — existing socket upgraded; no restart, API calls, database writes or report renderer replacement.'
echo 'Authenticated website clan-grant acceptance remains required before activating additional selectors.'
echo "Rollback: bash $FAMILY_ROLLBACK/rollback.sh"
