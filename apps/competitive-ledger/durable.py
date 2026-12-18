"""Persistent revision/correction candidate, strictly staging-only."""
import argparse, fcntl, hashlib, json, os, sqlite3, tempfile, uuid, time
from contextlib import closing
from pathlib import Path
from index_stage import DDL,run,ROOT,require,stamp
from regular_history import CLANS
from ledger import initialize,append,page,encode,now
from live_stage import event,candidates
from current_stage import current
MAX_EVIDENCE_BYTES=16*1024*1024
FIELDS=('achievement_clan_tag','achievement_side','perfect_target','war_type','war_tag','season','round_number','event_type','war_id','clan_tag','opponent_tag','start_time','player_tag','player_name','defender_tag','attacker_th','defender_th','attack_order','raw_stars','net_stars','score_before','score_after','result','schedule_revision','previous_end_time','new_end_time')
SCHEMA='''
CREATE TABLE IF NOT EXISTS ledger_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS review_queue(event_id TEXT PRIMARY KEY,clan_tag TEXT NOT NULL,expected_revision INTEGER NOT NULL,reason TEXT NOT NULL,candidate TEXT,opened_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS review_decisions(decision_id INTEGER PRIMARY KEY,event_id TEXT NOT NULL,expected_revision INTEGER NOT NULL,new_revision INTEGER NOT NULL,action TEXT NOT NULL,reason TEXT NOT NULL,decided_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS war_review(war_id TEXT PRIMARY KEY,clan_tag TEXT NOT NULL,reason TEXT NOT NULL,observed_at TEXT NOT NULL);
'''
def sha(obj):return hashlib.sha256(encode(obj).encode()).hexdigest()
def init(db):
    db.executescript(DDL);initialize(db);db.executescript(SCHEMA)
    db.execute('INSERT OR IGNORE INTO ledger_meta VALUES(?,?)',('generation',uuid.uuid4().hex));db.commit()
def generation(db):return db.execute("SELECT value FROM ledger_meta WHERE key='generation'").fetchone()[0]
def groups(db):
    require(db.execute('SELECT coalesce(sum(length(payload)),0) FROM evidence').fetchone()[0]<=MAX_EVIDENCE_BYTES,'evidence budget')
    rows=db.execute('SELECT payload FROM evidence ORDER BY observed_at,digest LIMIT 2001').fetchall();require(len(rows)<=2000,'evidence row limit')
    g={}
    for p, in rows:
        r=json.loads(p);g.setdefault(r['war_id'],[]).append(r)
    return g
def chronology(rows):
    # Same timestamp with different projections is ambiguous, even in older history.
    by={}
    for r in rows:
        t=r['observed_at']
        if t in by and by[t]!=r:
            old=by[t];extra={'attack_facts','higher_th_triples'}
            # A v1.3 CWL projection may add attack evidence to a byte-identical
            # v1.2 projection, without replacing the original evidence record.
            base=lambda x:{k:v for k,v in x.items() if k not in extra}
            if old.get('war_type')!='CWL' or r.get('war_type')!='CWL' or base(old)!=base(r) or bool(extra&old.keys())==bool(extra&r.keys()):
                return [],'SIMULTANEOUS_CONFLICT'
            enriched=r if extra<=r.keys() else old if extra<=old.keys() else None
            if enriched is None:return [],'SIMULTANEOUS_CONFLICT'
            by[t]=enriched
        else:by[t]=r
    rows=sorted(by.values(),key=lambda r:stamp(r['observed_at']))
    order={'preparation':0,'inWar':1,'warEnded':2}
    finals=[];previous=None;last_score=None;last_attacks=None
    for r in rows:
        if r['status'] not in ('validated_live_observation','validated_final','observed_not_validated'):return [],'UNVALIDATED_EVIDENCE'
        if r['state']=='preparation':
            if not stamp(r['observed_at'])<stamp(r['start_time']):return [],'INVALID_PREPARATION_TIMING'
        elif r['status']=='observed_not_validated':return [],'UNVALIDATED_EVIDENCE'
        if previous and order[r['state']]<order[previous['state']]:return [],'STATE_REGRESSION'
        if previous and previous['state']=='warEnded' and r['end_time']!=previous['end_time']:return [],'FINAL_DEADLINE_CONFLICT'
        if r.get('score'):
            s=r['score']
            if last_score and (s['target']!=last_score['target'] or s['own']<last_score['own'] or s['opponent']<last_score['opponent']):return [],'SCORE_REGRESSION'
            last_score=s
        if 'attack_facts' in r:
            attack_facts=r['attack_facts']
            if last_attacks is not None and attack_facts[:len(last_attacks)]!=last_attacks:
                return [],'ATTACK_EVIDENCE_REGRESSION'
            last_attacks=attack_facts
        if r['state']=='warEnded':finals.append(r['final_signature'])
        previous=r
    if len(set(finals))>1:return [],'FINAL_SIGNATURE_CONFLICT'
    return rows,None
def schedule_events(rows):
    out=[];n=0
    for a,b in zip(rows,rows[1:]):
        if a['end_time']==b['end_time']:continue
        n+=1
        e=event(b,'war_schedule_changed',dict(schedule_revision=n,previous_end_time=a['end_time'],new_end_time=b['end_time'],previous_observed_at=a['observed_at']))
        # Ordinal identity is stable for append-only observations; backfill that
        # shifts an ordinal is a proposed correction, not automatic overwrite.
        e['event_id']=sha([b['war_id'],'war_schedule_changed',n])
        out.append(e)
    return out
def material(e):return tuple(e.get(k) for k in FIELDS)
def last(db,k):return db.execute('SELECT revision,status,payload FROM revisions WHERE event_id=? ORDER BY revision DESC LIMIT 1',(k,)).fetchone()
def queue(db,e,revision,reason,candidate=None):
    db.execute('INSERT INTO review_queue VALUES(?,?,?,?,?,?) ON CONFLICT(event_id) DO UPDATE SET expected_revision=excluded.expected_revision,reason=excluded.reason,candidate=excluded.candidate WHERE review_queue.expected_revision!=excluded.expected_revision OR review_queue.reason!=excluded.reason OR review_queue.candidate IS NOT excluded.candidate',(e['event_id'],e['clan_tag'],revision,reason,encode(candidate) if candidate else None,now()))
def per_war_groups(db,war_ids):
    # Read exactly one dirty war at a time; total historical evidence can grow.
    for wid in sorted(set(war_ids)):
        require(db.execute('SELECT coalesce(sum(length(CAST(payload AS BLOB))),0) FROM evidence WHERE war_id=?',(wid,)).fetchone()[0]<=MAX_EVIDENCE_BYTES,'per-war evidence budget')
        rows=db.execute('SELECT payload FROM evidence WHERE war_id=? ORDER BY observed_at,digest LIMIT 2001',(wid,)).fetchall()
        require(len(rows)<=2000,'per-war evidence row budget')
        yield wid,[json.loads(p) for p, in rows]

def collect(db,war_ids=None):
    grouped=groups(db).items() if war_ids is None else per_war_groups(db,war_ids)
    inserted=0;bad=0;schedules=0
    with db:
        db.execute('BEGIN IMMEDIATE')
        for wid,source_rows in grouped:
            rows,problem=chronology(source_rows)
            if problem:
                bad+=1
                r=source_rows[-1]
                db.execute('INSERT OR REPLACE INTO war_review VALUES(?,?,?,?)',(wid,r['clan_tag'],problem,r['observed_at']))
                # Mark previously active facts for this war as needing review;
                # never retract or edit based on conflicting archive observations.
                for rev,status,payload in db.execute('SELECT revision,status,payload FROM revisions r WHERE clan_tag=? AND revision=(SELECT max(revision) FROM revisions WHERE event_id=r.event_id)',(r['clan_tag'],)).fetchall():
                    e=json.loads(payload)
                    if e.get('war_id')==wid and status=='active':queue(db,e,rev,problem)
                continue
            seen={};conflicts=set()
            for r in rows:
                for e in candidates(r):
                    k=e['event_id']
                    if k in seen and material(seen[k])!=material(e):conflicts.add(k)
                    else:seen.setdefault(k,e)
            for e in schedule_events(rows):seen[e['event_id']]=e
            if conflicts:
                bad+=1
                db.execute('INSERT OR REPLACE INTO war_review VALUES(?,?,?,?)',(wid,rows[-1]['clan_tag'],'EVENT_EVIDENCE_CONFLICT',rows[-1]['observed_at']))
                # All events in this war are withheld, including previously stored facts.
                for rev,status,payload in db.execute('SELECT revision,status,payload FROM revisions r WHERE clan_tag=? AND revision=(SELECT max(revision) FROM revisions WHERE event_id=r.event_id)',(rows[-1]['clan_tag'],)).fetchall():
                    e=json.loads(payload)
                    if e.get('war_id')==wid and status=='active':queue(db,e,rev,'EVENT_EVIDENCE_CONFLICT')
                continue
            # Prior review remains durable even after disappearance of conflicting data.
            if db.execute('SELECT 1 FROM war_review WHERE war_id=?',(wid,)).fetchone():continue
            schedule_pending=any(e['event_type']=='war_schedule_changed' and (old:=last(db,k)) and old[1]=='active' and material(json.loads(old[2]))!=material(e) for k,e in seen.items())
            for k,e in seen.items():
                old=last(db,k)
                if old:
                    if old[1]=='active' and material(json.loads(old[2]))!=material(e):queue(db,e,old[0],'MATERIAL_EVIDENCE_CHANGED',e)
                    # Previously retracted events remain retracted, never resurrected automatically.
                    continue
                if e['event_type']=='war_schedule_changed':
                    if schedule_pending:continue
                    schedules+=1
                inserted+=append(db,e)
    return dict(inserted=inserted,schedule_events_inserted=schedules,conflicting_wars=bad,review_pending=db.execute('SELECT count(*) FROM review_queue').fetchone()[0],war_reviews=db.execute('SELECT count(*) FROM war_review').fetchone()[0],total_revisions=db.execute('SELECT count(*) FROM revisions').fetchone()[0])
def review(db,event_id,expected,action,reason,candidate_hash=None):
    require(type(expected) is int and expected>=1 and action in ('accept','retract') and isinstance(reason,str) and 1<=len(reason.strip())<=500,'invalid review')
    with db:
        db.execute('BEGIN IMMEDIATE')
        old=last(db,event_id);require(old and old[0]==expected and old[1]=='active','stale or inactive revision')
        e=json.loads(old[2])
        pending=db.execute('SELECT expected_revision,candidate FROM review_queue WHERE event_id=?',(event_id,)).fetchone()
        if action=='accept':
            require(pending and pending[0]==expected and pending[1] is not None,'no coherent candidate')
            candidate=json.loads(pending[1]);require(candidate_hash==sha(candidate),'candidate digest changed')
            require(all(candidate[k]==e[k] for k in ('event_id','war_id','clan_tag','event_type')),'identity mismatch')
            require(not db.execute('SELECT 1 FROM war_review WHERE war_id=?',(e['war_id'],)).fetchone(),'war conflict unresolved')
            e=candidate
        require(append(db,e,'active' if action=='accept' else 'retracted'),'no revision change')
        db.execute('INSERT INTO review_decisions(event_id,expected_revision,new_revision,action,reason,decided_at) VALUES(?,?,?,?,?,?)',(event_id,expected,expected+1,action,reason.strip(),now()))
        db.execute('DELETE FROM review_queue WHERE event_id=?',(event_id,))
    return expected+1
def ledger_page(db,clan,after=0,limit=50,token=None):
    from gateway_stage import Fault
    g=generation(db)
    if (token is not None and token!=g) or (after and token is None):raise Fault('CURSOR_GENERATION_MISMATCH')
    if after>db.execute('SELECT coalesce(max(sequence),0) FROM revisions').fetchone()[0]:raise Fault('CURSOR_INVALID')
    r=page(db,clan,after,limit)
    for e in r['events']:
        e['delivery_eligible']=False
        e['review_pending']=bool(db.execute('SELECT 1 FROM review_queue WHERE event_id=?',(e['event_id'],)).fetchone())
        e['war_review_pending']=bool(db.execute('SELECT 1 FROM war_review WHERE war_id=?',(e.get('war_id'),)).fetchone())
        d=db.execute('SELECT action,reason,decided_at FROM review_decisions WHERE event_id=? AND new_revision=?',(e['event_id'],e['revision'])).fetchone()
        if d:e['review_decision']=dict(action=d[0],reason=d[1],decided_at=d[2])
    return dict(r,ok=True,generation=g,coverage='ARCHIVED_ONLY_PARTIAL',notification_decision_eligible=False)
def reconcile(db,directory,clan):
    r=current(directory,clan);r['collector_current_state_confirmed']=r['current_state_confirmed'];r['collector_current_war_confirmed']=r['current_war_confirmed']
    r['index_reconciliation']='COLLECTOR_UNCONFIRMED'
    r['current_state_confirmed']=r['current_war_confirmed']=False
    if not r['collector_current_state_confirmed']:return r
    if not r['war']:
        r['index_reconciliation']='NO_WAR_NOT_INDEXED';return r
    w=r['war'];g={k:[x for x in v if x.get('war_type','REGULAR')=='REGULAR'] for k,v in groups(db).items()};rows,problem=chronology(g.get(w['war_id'],[]))
    if problem or db.execute('SELECT 1 FROM war_review WHERE war_id=?',(w['war_id'],)).fetchone():
        r['index_reconciliation']='CONFLICTING_EVIDENCE';return r
    if not rows or not any(x['observed_at']==w['observed_at'] and sha(x)==r['projection_digest'] for x in rows):
        r['index_reconciliation']='CURRENT_OBSERVATION_NOT_INDEXED';return r
    latest=max((x['observed_at'] for group in g.values() for x in group if x['clan_tag']==clan),default=None)
    if latest and stamp(latest)>stamp(w['observed_at']):
        r['index_reconciliation']='INDEX_AHEAD';return r
    if any(x['observed_at']==w['observed_at'] and x['war_id']!=w['war_id'] and x['clan_tag']==clan for group in g.values() for x in group):
        r['index_reconciliation']='CONFLICTING_WAR_IDENTITY';return r
    r['index_reconciliation']='MATCHED';r['current_state_confirmed']=True;r['current_war_confirmed']=r['collector_current_war_confirmed'];w['schedule_revision_count']=len(schedule_events(rows))
    return r
def build(path):
    # Work on private copy; publish only after index and ledger both complete.
    fd,temp=tempfile.mkstemp(dir=path.parent,prefix='.ledger-build-');os.close(fd)
    try:
        with closing(sqlite3.connect(temp,timeout=3)) as db:
            if path.exists():
                with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=3)) as src:src.backup(db)
            init(db);r=run(db,ROOT/'clan.db',ROOT/'regular_wars');s=collect(db)
            require(db.execute('PRAGMA quick_check').fetchone()[0]=='ok','staging database check')
            result={k:v for k,v in r.items() if k!='wars'};result.update(s,generation=generation(db))
        os.replace(temp,path)
        return result
    finally:
        if os.path.exists(temp):os.unlink(temp)
def main():
    p=argparse.ArgumentParser();p.add_argument('--stage-db',required=True);p.add_argument('--review-list',action='store_true');p.add_argument('--review-event');p.add_argument('--expected-revision',type=int);p.add_argument('--action',choices=('accept','retract'));p.add_argument('--reason');p.add_argument('--candidate-hash');a=p.parse_args()
    root=Path(__file__).resolve().parent;path=Path(a.stage_db).absolute()
    require(not path.is_symlink() and path.resolve().parent==root and path.name=='stage-durable.db' and not root.is_relative_to(Path('/opt')),'unsafe staging path')
    require(not path.exists() or path.stat().st_nlink==1,'unsafe staging link')
    os.umask(0o077)
    with open(root/'.stage.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if a.review_list:
            require(path.exists(),'missing stage ledger')
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
                out=[]
                for k,c,v,reason,payload,t in db.execute('SELECT * FROM review_queue ORDER BY event_id'):
                    candidate=json.loads(payload) if payload else None
                    out.append(dict(event_id=k,clan_tag=c,expected_revision=v,reason=reason,candidate_hash=sha(candidate) if candidate else None,candidate=candidate,current=json.loads(last(db,k)[2]),opened_at=t))
                print(encode(dict(review_queue=out,war_reviews=[dict(war_id=w,clan_tag=c,reason=r,observed_at=t) for w,c,r,t in db.execute('SELECT * FROM war_review')])))
        elif a.review_event:
            require(path.exists(),'missing stage ledger')
            with closing(sqlite3.connect(path,timeout=3)) as db:print(encode(dict(new_revision=review(db,a.review_event,a.expected_revision,a.action,a.reason,a.candidate_hash))))
        else:print(encode(build(path)))
if __name__=='__main__':main()
