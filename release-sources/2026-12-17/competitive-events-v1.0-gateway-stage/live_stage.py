"""Isolated stage: indexed observations and durable first-evidence event candidates."""
import argparse, hashlib, json, sqlite3
from pathlib import Path
from contextlib import closing
from index_stage import DDL, run, ROOT, require
from ledger import encode, initialize, append, page
from competitive import freshness

def event(row,kind,extra=None):
    identity=[row['clan_tag'],row['opponent_tag'],row['start_time']]
    key=hashlib.sha256(json.dumps([identity,kind],separators=(',',':')).encode()).hexdigest()
    return dict(event_id=key,event_type=kind,war_id=row['war_id'],war_type='REGULAR',clan_tag=row['clan_tag'],opponent_tag=row['opponent_tag'],start_time=row['start_time'],end_time=row['end_time'],observed_at=row['observed_at'],actual_event_time=None,status=row['status'],delivery_eligible=False,origin='staging_archive_discovery',evidence_reference=hashlib.sha256(encode(row).encode()).hexdigest(),**(extra or {}))

def candidates(row):
    if row['status'] not in ('validated_final','validated_live_observation'):return []
    b=row['competitive_bounds']; out=[]
    if row['perfect_score_achieved']:
        out.extend([event(row,'perfect_score_reached'),event(row,'perfect_war_completion_attack',row['completion_attack'])])
    if row['state']=='warEnded':
        out.extend([event(row,'war_finalized'),event(row,'war_result',{'result':b['final_result']})])
        if row['perfect_score_achieved']:out.append(event(row,'final_attack_in_perfect_war',row['last_attack']))
    else:
        for k in ('victory_secured','loss_unavoidable','draw_secured'):
            if b[k]:out.append(event(row,k))
    return out

def collect(db,result):
    allowed={r['war_id'] for r in result['wars'] if r['status'] in ('validated_final','validated_live_observation')}
    seen={}; conflicts=set(); previous={}; inserted=0; review=[]
    for payload, in db.execute('SELECT payload FROM evidence ORDER BY observed_at,digest'):
        r=json.loads(payload); wid=r['war_id']
        if wid not in allowed:continue
        if r['status'] not in ('validated_final','validated_live_observation'):continue
        for e in candidates(r):
            k=e['event_id']; old=seen.get(k)
            # Same achievement from subsequent observation is not a new event.
            fields=('player_tag','defender_tag','attack_order','raw_stars','net_stars','score_before','score_after','result')
            if old and any(old.get(f)!=e.get(f) for f in fields):conflicts.add(k)
            else:seen.setdefault(k,e)
    with db:
        db.execute('BEGIN IMMEDIATE')
        for k,e in seen.items():
            if k in conflicts:continue
            old=db.execute('SELECT payload,status FROM revisions WHERE event_id=? ORDER BY revision DESC LIMIT 1',(k,)).fetchone()
            if old:
                old_e=json.loads(old[0]); fields=('player_tag','defender_tag','attack_order','raw_stars','net_stars','score_before','score_after','result')
                if old[1]!='active' or any(old_e.get(f)!=e.get(f) for f in fields):review.append(k)
                continue
            inserted+=append(db,e)
    return dict(inserted=inserted,total_revisions=db.execute('SELECT count(*) FROM revisions').fetchone()[0],conflicts=sorted(conflicts),review_required=review)

def main():
    p=argparse.ArgumentParser();p.add_argument('--stage-db',required=True);a=p.parse_args();path=Path(a.stage_db);root=Path(__file__).resolve().parent
    require(not path.is_symlink() and path.resolve().parent==root and path.name=='stage-live.db' and not root.is_relative_to(Path('/opt')),'unsafe staging path')
    require(not path.exists() or path.stat().st_nlink==1,'unsafe database link')
    with closing(sqlite3.connect(path,timeout=3)) as db:
        db.executescript(DDL);initialize(db);r=run(db,ROOT/'clan.db',ROOT/'regular_wars');r['event_import']=collect(db,r)
        for w in r['wars']:
            w['freshness']=freshness(w,healthy_scan=not r['warnings'] and not r['invalid_observations']);w['upstream_health']='unknown';w['current_war_confirmed']=False
            w.pop('players',None);w.pop('final_signature',None)
        from regular_history import CLANS
        r['event_pages']={c:page(db,c,limit=100) for c in CLANS};print(encode(r))
if __name__=='__main__':main()
