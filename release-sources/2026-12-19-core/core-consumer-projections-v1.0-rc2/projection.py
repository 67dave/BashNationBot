"""Core-owned isolated, bounded atomic projections. Canonical sources remain private."""
import argparse, contextlib, datetime as dt, fcntl, grp, hashlib, json, os, re, sqlite3, stat, sys, time, uuid
from pathlib import Path
from zoneinfo import ZoneInfo

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
FAMILY=('#YOURCLANTAG','#FAMILYCLAN_2','#FAMILYCLAN_3','#FAMILYCLAN_4')
HOME=FAMILY[0]
TZ=ZoneInfo('America/New_York')
UTC=dt.timezone.utc
MIB=1024**2
DB_CAP=20*MIB
STORAGE_CAP=64*MIB
MAX_AGE=900
REPORT_CAP=4*MIB-1
EVENT_CAP=64*1024
EVENT_RESPONSE=MIB
MAX_EVENTS=20000
GEN=re.compile(r'[0-9a-f]{32}')
NAMES={'leadership':('bnsn-family-leadership','bnsn-leadership-reader'),'events':('bnsn-competitive-events-discord','bnsn-event-reader')}
CANON=Path('/var/lib/bnsn-competitive-ledger/shadow.db')
LIVE_LOCK=Path('/run/lock/bnsn-core-projections.lock')
SCHEMA="""CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE reports(operation TEXT,clan_tag TEXT,season TEXT,payload TEXT NOT NULL,PRIMARY KEY(operation,clan_tag,season));
CREATE TABLE events(sequence INTEGER PRIMARY KEY,payload TEXT NOT NULL);"""
class Fault(Exception): pass
def check(ok,msg):
    if not ok: raise Fault(msg)
def clock(): return dt.datetime.now(UTC)
def encode(x): return json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def unique(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ValueError('duplicate key')
        out[k]=v
    return out
def invalid(v): raise ValueError('nonfinite JSON')
def decode(s): return json.loads(s,object_pairs_hook=unique,parse_constant=invalid)
def stamp(s):
    t=dt.datetime.fromisoformat(s)
    check(t.tzinfo is not None,'INVALID_TIMESTAMP')
    return t.astimezone(UTC)
def fresh(s,now):
    try:return 0<=(now-stamp(s)).total_seconds()<=MAX_AGE
    except (Fault,TypeError,ValueError,OverflowError):return False
def months(now):
    # Canonical ledger coverage window runs in UTC; leadership current ET.
    d=now.astimezone(UTC).date().replace(day=1)
    return [(d-dt.timedelta(days=1)).strftime('%Y-%m'),d.strftime('%Y-%m')]
def month_et(now):return now.astimezone(TZ).strftime('%Y-%m')
def regular(path,expected_owner=None):
    s=path.lstat();check(stat.S_ISREG(s.st_mode) and not s.st_mode&0o022,'UNSAFE_FILE')
    if expected_owner is not None:check(s.st_uid==expected_owner,'UNSAFE_OWNER')
    return s
def syncdir(p):
    fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
@contextlib.contextmanager
def locked(path):
    # Live tmpfiles defines this pre-existing inode; stage creates its private counterpart.
    fd=os.open(path,os.O_RDWR|os.O_NOFOLLOW)
    try:
        s=os.fstat(fd);check(stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1,'UNSAFE_LOCK')
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise Fault('PROJECTION_BUSY')
        yield
    finally:os.close(fd)
@contextlib.contextmanager
def read_db(path,immutable=False,seconds=8):
    s=regular(path)
    if immutable:check(s.st_size<=DB_CAP,'PROJECTION_CAP')
    db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro'+('&immutable=1' if immutable else ''),uri=True,timeout=2)
    try:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA temp_store=MEMORY')
        deadline=time.monotonic()+seconds
        db.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
        db.execute('BEGIN')
        yield db
    finally:db.close()

def metadata(db):return dict(db.execute('SELECT key,value FROM meta'))
def report(db,op,clan,season,payload,cap):
    b=encode(payload)
    check(len(b.encode())<=cap,'REPORT_LIMIT')
    db.execute('INSERT INTO reports VALUES(?,?,?,?)',(op,clan,season,b))
def leadership_build(db,now,producer):
    month=month_et(now)
    for clan in FAMILY:
        p=producer(clan,month)
        check(p['schema_version']==1 and p['visibility']=='PRIVATE_BACKEND' and p['clan_tag']==clan and p['month']==month,'LEADERSHIP_SCOPE')
        players=p['players']
        check(1<=len(players)<=50 and len({r['player_tag'] for r in players})==len(players),'ROSTER_BOUND')
        check(all(r['giveaway_eligibility'] is None for r in players),'ELIGIBILITY_UNAVAILABLE')
        if clan!=HOME:check(all(r['activity']['active_days'] is None for r in players),'AWAY_ACTIVE_DAYS')
        report(db,'leadership_summary',clan,month,p,REPORT_CAP-2048)
    return {'generation':uuid.uuid4().hex,'month':month}
# Exact allowlisted event facts; canonical sources/review reason and diagnostic paths withheld.
EVENT_FIELDS=set('event_id event_type war_id war_type clan_tag opponent_tag start_time end_time observed_at actual_event_time status delivery_eligible season round_number war_tag evidence_reference achievement_clan_tag achievement_side score_perspective_clan_tag perfect_target score result player_tag player_name defender_tag attacker_th defender_th attack_order raw_stars net_stars score_before score_after target first_final_observed schedule_revision previous_end_time new_end_time sequence revision recorded_at ledger_status review_pending war_review_pending'.split())
def clean_event(e):
    check(e['clan_tag']==HOME and isinstance(e['event_id'],str) and GEN.fullmatch(e['event_id'][:32]) and re.fullmatch(r'[0-9a-f]{64}',e['event_id']),'EVENT_SCOPE')
    check(type(e['sequence']) is int and e['sequence']>0 and type(e['revision']) is int and e['revision']>0,'EVENT_CURSOR')
    check(e['ledger_status'] in ('active','retracted') and type(e['review_pending']) is bool and type(e['war_review_pending']) is bool,'EVENT_REVIEW')
    out={k:v for k,v in e.items() if k in EVENT_FIELDS}
    out['delivery_eligible']=False
    if 'review_decision' in e:
        d=e['review_decision']
        out['review_decision']={k:d[k] for k in ('action','decided_at')}
    return out
def clean_report(p,op,season):
    check(p.get('clan_tag')==HOME and p.get('schema_version')==1 and p.get('ok') is True and p.get('notification_decision_eligible') is False,'REPORT_SCOPE')
    if op=='cwl_season_status':check(p.get('season')==season,'REPORT_SEASON')
    # Existing accepted reports are already scoped. Remove the free-form collector reason.
    p=dict(p)
    if isinstance(p.get('collector'),dict):p['collector']={k:v for k,v in p['collector'].items() if k!='reason'}
    return p

def event_build(db,now,source,page,generation):
    with read_db(source,seconds=70) as src:
        g=generation(src);check(isinstance(g,str) and GEN.fullmatch(g),'GENERATION')
        last=src.execute("SELECT value FROM ledger_meta WHERE key='last_success_at'").fetchone()
        check(last and fresh(last[0],now),'CANONICAL_STALE')
        source_time=last[0]
        cursor=0;count=0
        while True:
            batch=page(src,HOME,cursor,100,g)
            check(batch.get('generation')==g and batch.get('clan_tag')==HOME and batch.get('notification_decision_eligible') is False,'PAGE_SCOPE')
            for e in batch['events']:
                v=clean_event(e);s=v['sequence']
                check(s>cursor,'PAGE_ORDER');cursor=s;count+=1
                check(count<=MAX_EVENTS,'EVENT_COUNT_CAP')
                payload=encode(v);check(len(payload.encode())<=EVENT_CAP,'EVENT_RECORD_CAP')
                db.execute('INSERT INTO events VALUES(?,?)',(s,payload))
            check(batch['next_cursor']==cursor,'PAGE_CURSOR')
            if not batch['has_more']:break
            check(bool(batch['events']),'PAGE_NO_PROGRESS')
        window=months(now)
        for op,season in [('regular_coverage','')]+[('cwl_season_status',s) for s in window]:
            row=src.execute('SELECT payload FROM stage_reports WHERE operation=? AND clan_tag=? AND season=?',(op,HOME,season)).fetchone()
            check(row is not None,'CANONICAL_REPORT_MISSING')
            report(db,op,HOME,season,clean_report(decode(row[0]),op,season),EVENT_RESPONSE-2048)
        check(src.execute('SELECT count(*) FROM revisions WHERE clan_tag=?',(HOME,)).fetchone()[0]==count,'EVENT_HISTORY_INCOMPLETE')
    return {'generation':g,'canonical_last_success_at':source_time,'event_count':str(count),'current_season':window[-1]}

def publish(directory,kind,build,now,gid=None,finish=clock):
    """Single immutable SQLite file per generation. At most active+previous+work = 60 MiB."""
    s=directory.lstat()
    check(stat.S_ISDIR(s.st_mode) and s.st_uid==os.geteuid() and not s.st_mode&0o027,'UNSAFE_DIRECTORY')
    active,previous,work,bak=[directory/n for n in ('active.db','previous.db','.work.db','.previous-link')]
    for p in directory.iterdir():
        check(p in (active,previous,work,bak),'UNEXPECTED_STORAGE_ENTRY')
        check(regular(p,os.geteuid()).st_size<=DB_CAP,'EXISTING_STORAGE_CAP')
    # All abandoned work owned by projector, protected by the shared lock.
    for p in (work,bak):p.unlink(missing_ok=True)
    try:
        fd=os.open(work,os.O_CREAT|os.O_EXCL|os.O_RDWR|os.O_NOFOLLOW,0o600);os.close(fd)
        with contextlib.closing(sqlite3.connect(work)) as db:
            db.execute('PRAGMA page_size=4096')
            db.execute(f'PRAGMA max_page_count={DB_CAP//4096}')
            db.execute('PRAGMA journal_mode=OFF') # never used on canonical DB
            db.execute('PRAGMA temp_store=MEMORY')
            db.executescript(SCHEMA)
            meta=build(db,now)
            finished=finish()
            check(month_et(now)==month_et(finished) if kind=='leadership' else months(now)==months(finished),'PERIOD_CHANGED')
            if kind=='events':check(fresh(meta['canonical_last_success_at'],finished),'CANONICAL_STALE')
            meta.update(kind=kind,projection_version='1.0-rc2',generated_at=finished.isoformat(),delivery_enabled='false')
            db.executemany('INSERT INTO meta VALUES(?,?)',meta.items());db.commit()
            check(db.execute('PRAGMA quick_check').fetchall()==[('ok',)],'PROJECTION_INTEGRITY')
        check(work.stat().st_size<=DB_CAP,'STORAGE_CAP')
        fd=os.open(work,os.O_RDONLY|os.O_NOFOLLOW)
        try:
            if gid is not None:os.fchown(fd,-1,gid)
            os.fchmod(fd,0o640 if gid is not None else 0o600);os.fsync(fd)
        finally:os.close(fd)
        if active.exists():
            os.link(active,bak,follow_symlinks=False);os.replace(bak,previous)
        os.replace(work,active);syncdir(directory)
        check(sum(p.stat().st_size for p in directory.iterdir())<=STORAGE_CAP,'STORAGE_CAP')
        return dict(meta,database_bytes=active.stat().st_size)
    finally:
        work.unlink(missing_ok=True);bak.unlink(missing_ok=True)

def live_build(kind):
    manifest=HERE/('LIVE-LEADERSHIP-SHA256' if kind=='leadership' else 'LIVE-EVENT-SHA256')
    for line in manifest.read_text().splitlines():
        expected,name=line.split(None,1)
        f=Path(name.strip())
        s=f.lstat()
        check(stat.S_ISREG(s.st_mode) and s.st_size<=2*MIB,'BASELINE_SOURCE')
        check(hashlib.sha256(f.read_bytes()).hexdigest()==expected,'BASELINE_CHANGED:'+f.name)
    if kind=='leadership':
        sys.path[:0]=['/opt/bnsn-player-war','/opt/bash-nation-bot']
        import family_leadership as f
        return lambda db,now:leadership_build(db,now,lambda c,m:f.project(f.ROOT,c,m,now.astimezone(TZ)))
    sys.path.insert(0,'/opt/bnsn-competitive-ledger')
    from durable import ledger_page,generation
    # Canonical root private permission check prior to any read.
    check(CANON.parent.stat().st_uid==0 and stat.S_IMODE(CANON.parent.stat().st_mode)==0o700,'CANONICAL_DIRECTORY_MODE')
    s=regular(CANON,0);check(stat.S_IMODE(s.st_mode)==0o600,'CANONICAL_MODE')
    return lambda db,now:event_build(db,now,CANON,ledger_page,generation)

def main():
    p=argparse.ArgumentParser();p.add_argument('kind',choices=NAMES);p.add_argument('--stage-dir',type=Path);a=p.parse_args()
    check(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='bashnation-production-02','AUTHORITATIVE_HOST_REQUIRED')
    os.umask(0o077)
    name,group=NAMES[a.kind]
    if a.stage_dir:
        root=a.stage_dir.resolve()
        check(root.parent==HERE and root.name.startswith('private-stage.') and not HERE.is_relative_to(Path('/opt')),'STAGE_SCOPE')
        directory=root/a.kind;lock=root/'shared.lock';gid=None
    else:
        check(HERE==Path('/opt')/name,'INSTALL_PATH')
        directory=Path('/var/lib')/name;lock=LIVE_LOCK;gid=grp.getgrnam(group).gr_gid
        check(directory.stat().st_gid==gid and stat.S_IMODE(directory.stat().st_mode)==0o750,'PROJECTION_DAC')
    with locked(lock):
        result=publish(directory,a.kind,live_build(a.kind),clock(),gid)
        print(encode(result))
if __name__=='__main__':
    try:main()
    except Fault as e:
        print('PROJECTION FAILED:',e,file=sys.stderr);sys.exit(1)
