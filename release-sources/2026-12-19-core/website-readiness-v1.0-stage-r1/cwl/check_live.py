"""Run exact patched shared summary read-only; live dependencies remain unchanged."""
import importlib.util, json, sys
from pathlib import Path

here=Path(__file__).resolve().parent
live=Path('/opt/bash-nation-bot')
# Prefer stage adapter and pinned rule modules, all other imports from production.
# Existing modules calculate paths from their own location; use live dependencies
# rather than stage copies to keep path resolution identical to production.
sys.path.insert(0,str(live))
sys.path.insert(0,str(here))
# cwl_finalized_standings and provider use __file__ to locate the actual database.
# Explicitly use live versions instead of stage copies.
for name in ('cwl_league_rules','cwl_rule_provider','cwl_finalized_standings'):
    spec=importlib.util.spec_from_file_location(name,live/(name+'.py'))
    module=importlib.util.module_from_spec(spec)
    sys.modules[name]=module
    spec.loader.exec_module(module)
spec=importlib.util.spec_from_file_location('website_candidate',here/'bnsn_intelligence.candidate.py')
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.ROOT=live
expected={'#YOURCLANTAG':(3,'STAYED','Master III'),'#FAMILYCLAN_2':(2,'STAYED','Champion I'),
          '#FAMILYCLAN_3':(7,'RELEGATED','Champion II'),'#FAMILYCLAN_4':(7,'RELEGATED','Master III')}
for season in ('2026-12','2027-01'):
    p=module.collect(season)
    assert p['schema_version']==1 and p['season']==season and p['visibility']=='PRIVATE_BACKEND'
    flags=('scoring_valid','qualification_rules_valid','qualification_event_eligible')
    for field in flags:
        assert type(p[field]) is bool
        assert p[field] == (not p['issues'] and all(c.get(field) is True for c in p['clans'].values()))
    print('EXISTING AGGREGATE FLAGS',season,json.dumps({k:p[k] for k in flags},sort_keys=True))
    results=[]
    for tag, expected_result in expected.items():
        c=p['clans'][tag]
        info=c.get('league_rules') or {}
        result=tuple(c[k] for k in ('final_rank','outcome','next_league'))
        if season=='2026-12':
            if result!=expected_result: raise RuntimeError('December baseline disagreement: '+tag+': '+repr(result))
        else:
            if result!=(None,'UNKNOWN',None) or info.get('status')=='VERIFIED':
                raise RuntimeError('January source changed: obtain new season evidence and review')
        results.append(dict(clan_tag=tag,season=season,final_rank=result[0],outcome=result[1],
                            next_league=result[2],next_league_display_name=c['next_league_display_name'],
                            league=info.get('league'),rule_status=info.get('status','UNVERIFIED'),
                            promotion_status=c.get('promotion',{}).get('status','UNVERIFIED')))
    print(json.dumps(results,sort_keys=True))
