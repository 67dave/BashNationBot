"""Isolated bounded observation index; no collector or production writes."""
import argparse, hashlib, json, sqlite3, time, stat
from pathlib import Path
from datetime import datetime, timezone
from contextlib import closing
from regular_history import ROOT, CLANS, HOME
from unified_regular import reconstruct, stamp, require
from ledger import encode
from competitive import bounds, achievement, attack_evidence
MAX_FILE=2*1024*1024
MAX_BYTES=128*1024*1024
MAX_ROWS=2000
DDL='''CREATE TABLE IF NOT EXISTS observations(source TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, digest TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS evidence(war_id TEXT NOT NULL, observed_at TEXT NOT NULL, digest TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(war_id, observed_at,digest));
CREATE TABLE IF NOT EXISTS evidence_sources(war_id TEXT NOT NULL,observed_at TEXT NOT NULL,digest TEXT NOT NULL,source TEXT NOT NULL,raw_sha256 TEXT NOT NULL,projection_sha256 TEXT NOT NULL,PRIMARY KEY(war_id,observed_at,digest,source));'''
def sha(b):return hashlib.sha256(b).hexdigest()
def project(raw,clan,observed,*,war_type='REGULAR',war_tag=None,season=None,round_number=None,allow_live_cwl=False):
    require(war_type in ('REGULAR','CWL'),'war type')
    allowance=2 if war_type=='REGULAR' else 1
    if raw.get('state')=='notInWar' or raw.get('attacksPerMember',1 if allowance==1 else None)!=allowance:return None
    if war_type=='CWL':require(war_tag and season and type(round_number) is int and (raw.get('state')=='warEnded' or allow_live_cwl),'archived finalized CWL only')
    obs,start,end=map(stamp,(observed,raw['startTime'],raw['endTime']))
    require(start<end and obs<=datetime.now(timezone.utc),'invalid times')
    sides=[raw['clan'],raw['opponent']]; require(clan in [s['tag'] for s in sides] and sides[0]['tag']!=sides[1]['tag'],'invalid clan')
    opponent=next(s['tag'] for s in sides if s['tag']!=clan)
    state=raw['state'];require(state in ('preparation','inWar','warEnded'),'invalid state')
    row=dict(war_id=sha(encode([clan,opponent,start.isoformat()]).encode()),clan_tag=clan,opponent_tag=opponent,start_time=start.isoformat(),end_time=end.isoformat(),observed_at=obs.isoformat(),state=state,status='observed_not_validated',perfect_score_achieved=None,remaining_attacks=None,players=None,final_signature=None)
    if war_type=='CWL':
        row.update(war_id=sha(encode(['CWL',clan,war_tag]).encode()),war_type='CWL',war_tag=war_tag,season=season,round_number=round_number)
    else:row['war_type']='REGULAR'
    if state=='preparation':
        if war_type=='CWL':
            require(obs<start and type(raw.get('teamSize')) is int and 1<=raw['teamSize']<=50,'invalid CWL preparation')
            row['team_size']=raw['teamSize']
        return row
    try:
        require(state!='warEnded' or end<=obs,'final before deadline')
        require(state!='inWar' or start<=obs,'live before start')
        require(war_type!='CWL' or state!='inWar' or obs<end,'CWL live past deadline')
        # Shared reconstruction validates full attack roster, count, order and score.
        # Temporary state substitution only permits structural validation of live facts.
        a=reconstruct(dict(raw,state='warEnded'),clan,allowance=allowance)
        target=3*raw['teamSize']; own=a['own']; opp=a['opponent']
        row.update(status='validated_final' if state=='warEnded' else 'validated_live_observation',perfect_score_achieved=own['score']==target,remaining_attacks={'own':own['unused_attack_slots'],'opponent':opp['unused_attack_slots']},players=[{'player_tag':p['player_tag'],'remaining':p['missed_attacks']} for p in a['players']],score={'own':own['score'],'opponent':opp['score'],'target':target})
        row['competitive_bounds']=bounds(raw,a,clan)
        row['completion_attack']=achievement(a,clan,target) if own['score']==target else None
        row['opponent_perfect_score_achieved']=opp['score']==target
        row['opponent_completion_attack']=achievement(a,opponent,target,score_index=1) if opp['score']==target else None
        row['team_size']=raw['teamSize']
        if war_type=='CWL' and allow_live_cwl:
            row['attack_facts']=[[r[k] for k in ('order','attacker_tag','defender_tag','stars','destruction','duration')] for r in a['timeline']]
            row['higher_th_triples']=[dict(attack_evidence(r),attacker_th=r['attacker_th'],defender_th=r['defender_th'],achievement_clan_tag=r['attacker_clan']) for r in a['timeline'] if r['stars']==3 and type(r['attacker_th']) is int and type(r['defender_th']) is int and r['attacker_th']<r['defender_th']]
        if state=='warEnded' and opp['score']==target:row['opponent_last_attack']=attack_evidence([r for r in a['timeline'] if r['attacker_clan']==opponent][-1])
        if state=='warEnded' and own['score']==target:row['last_attack']=attack_evidence([r for r in a['timeline'] if r['attacker_clan']==clan][-1])
        if state=='warEnded':row['final_signature']=sha(encode([[r[k] for k in ('order','attacker_tag','defender_tag','stars','destruction','duration')] for r in a['timeline']]+[own['score'],opp['score'],own['destruction_percentage'],opp['destruction_percentage']]).encode())
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError) as e:row.update(status='unverified',reason=str(e),perfect_score_achieved=None,remaining_attacks=None,players=None,score=None,competitive_bounds=None,completion_attack=None,last_attack=None,opponent_perfect_score_achieved=None,opponent_completion_attack=None,opponent_last_attack=None)
    return row

def run(db,source_db,directory,*,persistent=False,per_clan_limit=250):
    require(type(per_clan_limit) is int and 1<=per_clan_limit<=350 and (persistent or per_clan_limit==250),'regular selection limit')
    deadline=time.monotonic()+35; bytes_read=0; reused=0; processed=0; warnings=[]; seen=set()
    def check():
        if time.monotonic()>deadline:raise RuntimeError('deadline exceeded')
    def account(b):
        nonlocal bytes_read
        bytes_read+=len(b);require(len(b)<=MAX_FILE and bytes_read<=MAX_BYTES,'byte budget exceeded');check()
    def save(source,fingerprint,load,clan=None,observed=None):
        nonlocal reused,processed
        check();seen.add(source)
        old=db.execute('SELECT fingerprint,digest,payload FROM observations WHERE source=?',(source,)).fetchone()
        if old and old[0]==fingerprint:reused+=1;return
        b=load();
        if clan is None:account(b)
        digest=sha(b+encode([clan,observed]).encode())
        if old and old[1]==digest: row=json.loads(old[2]);reused+=1
        else:
            try:
                r=json.loads(b)
                if clan is None:
                    require(r['clan_tag'] in CLANS and Path(source[5:]).name.startswith(r['clan_tag'][1:]+'-'),'invalid collector clan');row=project(r['raw'],r['clan_tag'],r['observed_at'])
                else:row=project(r,clan,observed)
            except (ValueError,KeyError,TypeError,AttributeError,OverflowError) as e:row={'error':str(e)}
            processed+=1
        db.execute('INSERT OR REPLACE INTO observations VALUES(?,?,?,?)',(source,fingerprint,digest,encode(row)))
        if row and 'war_id' in row:
            db.execute('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?)',(row['war_id'],row['observed_at'],digest,encode(row)))
            db.execute('INSERT OR IGNORE INTO evidence_sources VALUES(?,?,?,?,?,?)',(row['war_id'],row['observed_at'],digest,source,sha(b),sha(encode(row).encode())))
    with db:
        db.execute('BEGIN IMMEDIATE')
        with closing(sqlite3.connect(Path(source_db).resolve().as_uri()+'?mode=ro',uri=True,timeout=3)) as src:
            src.execute('PRAGMA query_only=ON');src.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
            for i,(wid,raw,obs) in enumerate(src.execute('SELECT war_id,CASE WHEN length(raw_json)<=2097152 THEN raw_json END,updated_at FROM wars WHERE war_id LIKE ? ORDER BY end_time DESC,war_id LIMIT 101',('Regular:'+HOME+':%',))):
                if i==100:warnings.append('home selection truncated');break
                if raw is None:warnings.append('oversized home observation');continue
                b=raw.encode();account(b);save('sqlite:'+wid,sha(b+encode(obs).encode()),lambda:b,HOME,obs)
        for clan in CLANS:
            folder=Path(directory)/'observations'; key=clan[1:];paths=[]
            if not folder.is_dir():warnings.append('observation directory unavailable')
            for i,p in enumerate(folder.glob(key+'-*.json')):
                check();require(i<10000,'inventory limit');paths.append(p)
            if len(paths)>per_clan_limit:warnings.append(clan+' selection truncated')
            for p in [Path(directory)/(key+'-latest.json')]+sorted(paths,reverse=True)[:per_clan_limit]:
                check()
                if not p.exists():continue
                s=p.lstat()
                if not stat.S_ISREG(s.st_mode) or s.st_size>MAX_FILE:warnings.append('unsafe or oversized file');continue
                fp=encode([s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns])
                def load(p=p,fp=fp):
                    with p.open('rb') as f:b=f.read(MAX_FILE+1)
                    t=p.lstat();require(fp==encode([t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns,t.st_ctime_ns]),'file changed during read');return b
                save('file:'+str(p),fp,load)
        if persistent:
            # Only transient fingerprints are aged out; never delete evidence or revisions.
            db.execute('CREATE TEMP TABLE IF NOT EXISTS current_scan(source TEXT PRIMARY KEY)')
            db.execute('DELETE FROM current_scan')
            db.executemany('INSERT INTO current_scan VALUES(?)',((x,) for x in sorted(seen)))
            evicted=db.execute('DELETE FROM observations WHERE source NOT IN (SELECT source FROM current_scan)').rowcount
            require(db.execute('SELECT count(*) FROM observations').fetchone()[0]<=MAX_ROWS,'observation cache budget')
            invalid=sum(bool((json.loads(p) or {}).get('error')) for p, in db.execute('SELECT payload FROM observations'))
            count=db.execute("SELECT count(DISTINCT war_id) FROM evidence WHERE coalesce(json_extract(payload,'$.war_type'),'REGULAR')='REGULAR'").fetchone()[0]
            return dict(contract_status='shadow',coverage='ARCHIVED_ONLY_PARTIAL',processed=processed,reused=reused,payload_bytes_read=bytes_read,invalid_observations=invalid,warnings=sorted(set(warnings)),war_count=count,cache_evicted=evicted,wars=[])
        require(db.execute('SELECT count(*) FROM evidence').fetchone()[0]<=MAX_ROWS,'stage evidence row limit')
        require(db.execute('SELECT count(*) FROM observations').fetchone()[0]<=MAX_ROWS,'stage observation cache limit')
        groups={}; invalid=0
        for source,payload in db.execute('SELECT source,payload FROM observations'):
            if source in seen and (json.loads(payload) or {}).get('error'):invalid+=1
        for (payload,) in db.execute('SELECT payload FROM evidence ORDER BY observed_at,digest'):
            check();r=json.loads(payload)
            if r.get('war_type','REGULAR')=='REGULAR':groups.setdefault(r['war_id'],[]).append(r)
        wars=[]
        for rows in groups.values():
            latest=dict(rows[-1]); finals=[r for r in rows if r['state']=='warEnded']; ends=list(dict.fromkeys(r['end_time'] for r in rows)); latest['observed_deadlines']=ends
            latest['schedule_revision_count']=sum(a['end_time']!=b['end_time'] for a,b in zip(rows,rows[1:]))
            same=[r for r in rows if r['observed_at']==latest['observed_at']]
            if len({encode(r) for r in same})>1 or (finals and (any(r['status']!='validated_final' for r in finals) or len({r['final_signature'] for r in finals})>1 or latest['state']!='warEnded')):
                latest.update(status='conflicting_evidence',perfect_score_achieved=None,remaining_attacks=None,players=None,score=None,competitive_bounds=None,completion_attack=None,last_attack=None)
            wars.append(latest)
        return dict(contract_status='stage',coverage='ARCHIVED_ONLY_PARTIAL',processed=processed,reused=reused,payload_bytes_read=bytes_read,invalid_observations=invalid,warnings=sorted(set(warnings)),war_count=len(wars),wars=wars)

def main():
    p=argparse.ArgumentParser();p.add_argument('--stage-db',required=True);a=p.parse_args();path=Path(a.stage_db);root=Path(__file__).resolve().parent
    require(not path.is_symlink() and path.resolve().parent==root and path.name=='stage-live.db' and not root.is_relative_to(Path('/opt')),'unsafe staging path')
    require(not path.exists() or path.stat().st_nlink==1,'unsafe database link')
    with closing(sqlite3.connect(path,timeout=3)) as db:
        db.executescript(DDL);result=run(db,ROOT/'clan.db',ROOT/'regular_wars');print(encode(result))
if __name__=='__main__':main()
