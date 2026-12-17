#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS
python3 -B -m unittest -q
echo '=== CURRENT COLLECTOR SOURCE ==='
sha256sum /opt/bash-nation-bot/regular_war_intelligence.py
echo 'Documented source SHA256: 6dcfbf8920d8d8e974ec963a553f8fa2003440bb31b696960c20c56ee395fe83'
echo '=== FAMILY CURRENT STATE ==='
python3 -B current_stage.py > current-results.jsonl
python3 -B - <<'PY'
import json
rows=[json.loads(l) for l in open('current-results.jsonl')]
assert len(rows)==4
for item in rows:
    r=item['response'];assert r['ok'] and r['notification_decision_eligible'] is False
    w=r['war'] or {}; b=w.get('competitive_bounds') or {}
    print(json.dumps({**{k:r.get(k) for k in ('clan_tag','observed_state','state','observed_at','checked_at','age_seconds','upstream_health','freshness','current_state_confirmed','current_war_confirmed','notification_decision_eligible','reason')},'score':w.get('score'),'remaining_attacks':w.get('remaining_attacks'),'unused_attack_slots':w.get('unused_attack_slots'),'perfect_score_achieved':w.get('perfect_score_achieved'),'victory_secured':b.get('victory_secured'),'loss_unavoidable':b.get('loss_unavoidable'),'draw_secured':b.get('draw_secured'),'own_remaining_attacks_can_change_outcome':b.get('own_remaining_attacks_can_change_outcome')},ensure_ascii=False))
PY
echo 'STAGE QUERY COMPLETE — review real collector evidence above; no installation'
pwd
