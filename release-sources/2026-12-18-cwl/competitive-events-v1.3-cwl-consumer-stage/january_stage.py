"""Integrated private stage run: no production service, credentials or API."""
import argparse,os,sqlite3,stat,time
from pathlib import Path
from contextlib import closing
from collections import Counter
from persistent import seed,refresh,status,digest,check_integrity
from durable import generation
from shadow_stage import ro
from coverage_stage import cwl_report,save_reports,SOLO,SEASON
from consumer_stage import exchange
from regular_history import ROOT,CLANS
from ledger import encode
from index_stage import require
LIVE=Path('/var/lib/bnsn-competitive-ledger/shadow.db')
BASE_GEN='bacb3d9564f644e5aecaa086fbba2cfc'

def smoke(path,seasons):
    before=digest(path);summary=[]
    for clan in CLANS:
        permit={os.getuid():{clan}}
        r=exchange(path,dict(schema_version=1,operation='regular_coverage',clan_tag=clan),permit)
        require(r['ok'] and r['notification_decision_eligible'] is False,'regular contract')
        summary.append(dict(clan_tag=clan,regular={k:r[k] for k in ('collector_observation_files','selection_cap','selection_truncated','indexed_war_perspectives','validated_final_perspectives','wars_review_pending')},collector_freshness=r['collector']['freshness']))
        for season in seasons:
            q=dict(schema_version=1,operation='cwl_season_status',clan_tag=clan,season=season)
            a=exchange(path,q,permit)
            require(a['ok'] and a['notification_decision_eligible'] is False and not a['current_war_confirmed'],'CWL contract')
            require(exchange(path,q,{})['error']=='UNAUTHORIZED','peer denial')
            summary.append(dict(clan_tag=clan,season=season,group_status=a['group_status'],group_clan_count=a['group_clan_count'],expected_rounds=a['expected_rounds'],final_rounds=a['validated_final_rounds'],round_statuses=[r['status'] for r in a['observed_rounds']],source_scan_diagnostics=a['source_scan_diagnostics']))
        req=dict(schema_version=1,operation='ledger_events',clan_tag=clan,limit=20)
        other=next(x for x in CLANS if x!=clan)
        require(exchange(path,dict(req,clan_tag=other),permit)['error']=='UNAUTHORIZED','clan denial')
        require(exchange(path,dict(req,operation='competitive_events'),permit)['error']=='INVALID_REQUEST','legacy unbound cursor denied')
        require(exchange(path,dict(req,after=1),permit)['error']=='CURSOR_GENERATION_MISMATCH','missing generation accepted')
        after=0;seen=set();counts=Counter();pending=0;token=None
        for _ in range(100):
            q=dict(req,after=after)
            if token:q['generation']=token
            p=exchange(path,q,permit);require(p['ok'],'event page failed')
            token=p['generation']
            for e in p['events']:
                require(e['clan_tag']==clan and e['sequence'] not in seen and e['delivery_eligible'] is False,'event scope, delivery or cursor error')
                seen.add(e['sequence']);counts[e['war_type']+':'+e['event_type']]+=1
                pending+=bool(e['review_pending'] or e['war_review_pending'])
            if not p['has_more']:break
            require(p['next_cursor']>after,'nonadvancing cursor');after=p['next_cursor']
        else:raise ValueError('event pagination budget exceeded')
        require(exchange(path,dict(req,generation=BASE_GEN),permit)['error']=='CURSOR_GENERATION_MISMATCH','production generation accepted')
        summary.append(dict(clan_tag=clan,event_types=dict(counts),revisions=len(seen),review_flagged_revisions=pending))
    require(before==digest(path),'query changed stage DB')
    return summary

def main():
    p=argparse.ArgumentParser();p.add_argument('seasons',nargs='+');a=p.parse_args()
    require(1<=len(a.seasons)<=2 and len(set(a.seasons))==len(a.seasons) and all(SEASON.fullmatch(s) for s in a.seasons),'one or two distinct seasons required')
    here=Path(__file__).resolve().parent
    require(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='bashnation-production-02' and not here.is_relative_to(Path('/opt')) and stat.S_IMODE(here.stat().st_mode)==0o700,'private stage authoritative host only')
    os.umask(0o077)
    path=here/'january-stage.db';require(not path.exists() and not path.is_symlink(),'stage database already exists')
    initial=seed(LIVE,path,expected_gen=BASE_GEN);require(initial['seed_revisions']>=122,'seed history missing')
    print('SEED',encode(initial),flush=True)
    for label in ('FIRST','INCREMENTAL'):
        started=time.monotonic()
        x=refresh(path,ROOT/'clan.db',ROOT/'regular_wars',a.seasons,include_live_cwl=True,per_clan_limit=350)
        print(label,encode(dict(x,elapsed_seconds=round(time.monotonic()-started,3))),flush=True)
    save_reports(path,ROOT/'clan.db',ROOT/'regular_wars',a.seasons)
    with closing(ro(path)) as db:check_integrity(db,full=True)
    print('SHARED CONTRACT',encode(smoke(path,a.seasons)),flush=True)
    # Independent storyline has a private, different archive and is deliberately
    # not added to family consumer grants or to the installed ledger's clan set.
    solo=ROOT/'special'/'bash_cwl.db'
    try:
        rows=[cwl_report(solo,None,s,(SOLO,))[SOLO] for s in a.seasons]
        print('SOLO COVERAGE ONLY',encode([dict(season=r['season'],group_status=r['group_status'],expected_rounds=r['expected_rounds'],observed_rounds=sum(x.get('war_tag') is not None for x in r['observed_rounds']),source_scan_diagnostics=r['source_scan_diagnostics']) for r in rows]),flush=True)
    except (OSError,sqlite3.Error,ValueError,RuntimeError) as ex:
        print('SOLO COVERAGE UNAVAILABLE',type(ex).__name__,flush=True)
    accepted=status(path)
    print('STATUS',encode(accepted),flush=True)
    (here/'stage-receipt.json').write_text(encode(dict(sha256=digest(path),seasons=a.seasons,status=accepted,seed_revisions=initial['seed_revisions'],delivery_enabled=False))+'\n')
    print('STAGE PASS — isolated copy, no live consumer permissions or notifications')
if __name__=='__main__':main()
