"""Private Core shadow writer. Existing archives read-only; no consumer service."""
import sys
from pathlib import Path
if __name__=="__main__":sys.path.insert(0,str(Path(__file__).resolve().parent))
import argparse,fcntl,hashlib,json,os,re,shutil,sqlite3,stat,tempfile,time,uuid
from contextlib import closing
from datetime import datetime,timezone,timedelta
from index_stage import run,require
from cwl_stage import ingest
from durable import init,collect,generation
from regular_history import ROOT
from ledger import encode
from shadow_stage import ro,fsync_file,fsync_dir
from gateway_stage import Fault
from durable import ledger_page
MAX_DB=128*1024*1024
MIN_FREE=512*1024*1024
MAX_DIRTY=256
STATE=Path('/var/lib/bnsn-competitive-ledger')

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def check_path(p):
    require(not p.is_symlink() and p.is_file() and p.stat().st_uid==os.geteuid() and p.stat().st_nlink==1 and p.stat().st_size<=MAX_DB and stat.S_IMODE(p.stat().st_mode)==0o600,'unsafe/oversized private DB')

def last_row(db):
    return db.execute('SELECT coalesce(max(rowid),0) FROM evidence').fetchone()[0]

def meta(db,key):
    row=db.execute('SELECT value FROM ledger_meta WHERE key=?',(key,)).fetchone()
    return row[0] if row else None

def put(db,key,value):
    db.execute('INSERT OR REPLACE INTO ledger_meta VALUES(?,?)',(key,str(value)))

def setup(db):
    db.execute('PRAGMA journal_mode=DELETE')
    db.execute('PRAGMA synchronous=FULL')
    init(db)
    db.execute('CREATE INDEX IF NOT EXISTS source_projection ON evidence_sources(war_id,projection_sha256)')
    cap=MAX_DB//db.execute('PRAGMA page_size').fetchone()[0]
    require(db.execute('PRAGMA max_page_count='+str(cap)).fetchone()[0]<=cap,'DB page budget')
    db.commit()

def check_integrity(db,after=0,full=False):
    value=db.execute('PRAGMA '+('integrity_check' if full else 'quick_check')).fetchone()[0]
    require(value=='ok','SQLite integrity check')
    n=db.execute("""SELECT count(*) FROM revisions r WHERE sequence>? AND NOT EXISTS
    (SELECT 1 FROM evidence_sources e WHERE e.war_id=json_extract(r.payload,'$.war_id') AND e.projection_sha256=json_extract(r.payload,'$.evidence_reference'))""",(after,)).fetchone()[0]
    require(n==0,'orphan event evidence reference')
    require(db.execute("SELECT count(*) FROM revisions WHERE json_extract(payload,'$.delivery_eligible') IS NOT 0").fetchone()[0]==0,'delivery flag violation')

def temp_path(path):
    require(path.parent.is_dir() and not path.parent.is_symlink() and shutil.disk_usage(path.parent).free>=MIN_FREE,'state directory/disk budget')
    fd,name=tempfile.mkstemp(dir=path.parent,prefix='.ledger-work-');os.close(fd);return Path(name)

def publish(temp,path):
    require(temp.stat().st_size<=MAX_DB,'database size cap')
    fsync_file(temp);os.replace(temp,path);fsync_dir(path.parent)

def seed(src,path,expected_gen=None,expected_count=None):
    check_path(src);require(not path.exists() and not path.is_symlink(),'seed target must be absent')
    before=digest(src);tmp=temp_path(path)
    try:
        with closing(ro(src)) as old,closing(sqlite3.connect(tmp,timeout=3)) as db:
            old.backup(db);setup(db)
            g=generation(db);n=db.execute('SELECT count(*) FROM revisions').fetchone()[0]
            require(expected_gen is None or g==expected_gen,'seed generation changed')
            require(expected_count is None or n==expected_count,'seed event count changed')
            check_integrity(db,full=True)
            with db:
                put(db,'shadow_format','2')
                put(db,'generation',uuid.uuid4().hex)
                put(db,'last_evidence_rowid',last_row(db))
                db.execute("DELETE FROM ledger_meta WHERE key='last_success_at'")
            require(digest(src)==before,'source changed during seeding')
            try:ledger_page(db,'#YOURCLANTAG',token=g)
            except Fault as ex:require(str(ex)=='CURSOR_GENERATION_MISMATCH','unexpected cursor error')
            else:raise ValueError('prior generation accepted')
            summary=dict(seed_revisions=n,seed_generation_rotated=True,generation=generation(db))
        publish(tmp,path);return summary
    finally:tmp.unlink(missing_ok=True)

def seasons(now=None):
    now=now or datetime.now(timezone.utc)
    a=now.date().replace(day=1)
    return [(a-timedelta(days=1)).strftime('%Y-%m'),a.strftime('%Y-%m')]

def refresh(path,source_db,archive,seasons_to_scan=None,*,include_live_cwl=False,per_clan_limit=250,include_reports=False):
    check_path(path);tmp=temp_path(path)
    try:
        with closing(ro(path)) as old,closing(sqlite3.connect(tmp,timeout=3)) as db:
            old.backup(db);setup(db)
            require(meta(db,'shadow_format')=='2','wrong DB format')
            last=int(meta(db,'last_evidence_rowid'));require(0<=last<=last_row(db),'evidence watermark invalid')
            previous=db.execute('SELECT coalesce(max(sequence),0) FROM revisions').fetchone()[0]
            r=run(db,source_db,archive,persistent=True,per_clan_limit=per_clan_limit)
            window=seasons_to_scan or seasons()
            cw=[ingest(db,source_db,s,include_live=include_live_cwl) for s in window]
            new=last_row(db)
            dirty=[x for x, in db.execute('SELECT DISTINCT war_id FROM evidence WHERE rowid>? LIMIT ?',(last,MAX_DIRTY+1))]
            require(len(dirty)<=MAX_DIRTY,'dirty war batch limit')
            result=collect(db,dirty)
            if include_reports:
                from coverage_stage import write_reports
                reports=write_reports(db,source_db,archive,window,per_clan_limit)
                require(len(reports)==(len(window)+1)*4,'report scope count')
            check_integrity(db,previous)
            with db:
                put(db,'last_evidence_rowid',new)
                put(db,'last_success_at',datetime.now(timezone.utc).isoformat())
            summary=dict(generation=generation(db),regular={k:v for k,v in r.items() if k!='wars'},cwl=cw,ledger=result,dirty_wars=len(dirty),new_evidence=new-last,delivery_enabled=False,report_count=len(reports) if include_reports else 0)
        publish(tmp,path)
        summary.update(database_bytes=path.stat().st_size,capacity_warning=path.stat().st_size>=MAX_DB*0.75)
        return summary
    finally:tmp.unlink(missing_ok=True)

def status(path):
    check_path(path)
    with closing(ro(path)) as db:
        db.execute('PRAGMA query_only=ON')
        return dict(generation=generation(db),last_success_at=meta(db,'last_success_at'),revisions=db.execute('SELECT count(*) FROM revisions').fetchone()[0],evidence=db.execute('SELECT count(*) FROM evidence').fetchone()[0],evidence_sources=db.execute('SELECT count(*) FROM evidence_sources').fetchone()[0],cache=db.execute('SELECT count(*) FROM observations').fetchone()[0],review_pending=db.execute('SELECT count(*) FROM review_queue').fetchone()[0],war_reviews=db.execute('SELECT count(*) FROM war_review').fetchone()[0],database_bytes=path.stat().st_size,delivery_enabled=False)

def cleanup_abandoned(directory):
    # The writer lock is held by the caller; only unpublished work copies/journals.
    count=0
    for p in directory.glob('.ledger-work-*'):
        require(re.fullmatch(r'\.ledger-work-[A-Za-z0-9_]{8}(-journal|-wal|-shm)?',p.name) is not None,'unexpected work filename')
        x=p.lstat()
        require(stat.S_ISREG(x.st_mode) and x.st_uid==os.geteuid() and x.st_nlink==1,'unsafe abandoned work file')
        p.unlink();count+=1
    if count:fsync_dir(directory)
    return count

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['refresh','status']);p.add_argument('--stage',action='store_true');p.add_argument('--season');a=p.parse_args()
    here=Path(__file__).resolve().parent
    if a.stage:
        require(not here.is_relative_to(Path('/opt')),'stage only outside /opt')
        directory=here
    else:
        require(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='bashnation-production-02' and here==Path('/opt/bnsn-competitive-ledger'),'production root-only fixed installation')
        directory=STATE
    require(directory.is_dir() and not directory.is_symlink() and directory.stat().st_uid==os.geteuid() and stat.S_IMODE(directory.stat().st_mode)==0o700,'private state directory required')
    os.umask(0o077)
    db=directory/'shadow.db'
    fd=os.open(directory/'.writer.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'r+b') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if a.action=='refresh':
            cleaned=cleanup_abandoned(directory)
            summary=refresh(db,ROOT/'clan.db',ROOT/'regular_wars',[a.season] if a.season else None,include_live_cwl=True,per_clan_limit=350,include_reports=True)
            summary['abandoned_work_files_removed']=cleaned
        else:summary=status(db)
        print(encode(summary))
if __name__=='__main__':main()
