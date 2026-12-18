"""Private stage-only atomic durable refresh/recovery drill; no daemon, no live grants."""
import argparse,fcntl,hashlib,os,sqlite3,tempfile,uuid
from pathlib import Path
from collections import Counter
from contextlib import closing
from durable import init,collect,generation,ledger_page
from regular_history import ROOT,CLANS
from gateway_stage import Fault
from index_stage import run,require
from cwl_stage import ingest
from ledger import encode
MAX_DB=64*1024*1024

def ro(path):
    return sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=3)

def fsync_file(path):
    with open(path,'rb') as f:os.fsync(f.fileno())

def fsync_dir(path):
    fd=os.open(path,os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def safe_db(path):
    require(not path.is_symlink() and (not path.exists() or (path.is_file() and path.stat().st_nlink==1 and path.stat().st_size<=MAX_DB)),'unsafe or oversized stage DB')

def refresh(path,source_db,archive,season):
    safe_db(path)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.perfect-build-');os.close(fd);temp=Path(tmp)
    try:
        with closing(sqlite3.connect(temp,timeout=3)) as db:
            db.execute('PRAGMA journal_mode=DELETE');db.execute('PRAGMA synchronous=FULL')
            if path.exists():
                with closing(ro(path)) as old:old.backup(db)
            init(db)
            reg=run(db,source_db,archive);cwl=ingest(db,source_db,season)
            require(db.execute('SELECT count(*) FROM evidence_sources').fetchone()[0]<=4000,'source reference budget')
            result=collect(db)
            require(db.execute('PRAGMA quick_check').fetchone()[0]=='ok','stage quick check')
            # Ensure every emitted event has a resolvable immutable projected evidence hash.
            orphan=db.execute("""SELECT count(*) FROM revisions r WHERE NOT EXISTS (SELECT 1 FROM evidence_sources e WHERE e.war_id=json_extract(r.payload,'$.war_id') AND e.projection_sha256=json_extract(r.payload,'$.evidence_reference'))""").fetchone()[0]
            require(orphan==0,'orphan event evidence reference')
            summary=dict(regular={k:v for k,v in reg.items() if k!='wars'},cwl=cwl,ledger=result,generation=generation(db),orphan_event_evidence=orphan)
        require(temp.stat().st_size<=MAX_DB,'stage database size budget')
        fsync_file(temp);os.replace(temp,path);fsync_dir(path.parent)
        return summary
    finally:
        if temp.exists():temp.unlink()

def audit(path):
    safe_db(path);out=[]
    with closing(ro(path)) as db:
        db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        g=generation(db)
        for c in CLANS:
            after=0;counts=Counter();pending=0;revisions=0
            for _ in range(100):
                r=ledger_page(db,c,after,50,g)
                for e in r['events']:
                    require(e['delivery_eligible'] is False,'delivery unexpectedly enabled')
                    counts[(e['war_type'],e['event_type'])]+=1;pending+=bool(e['review_pending'] or e['war_review_pending']);revisions+=1
                if not r['has_more']:break
                after=r['next_cursor']
            else:raise ValueError('page budget')
            out.append(dict(clan_tag=c,revisions=revisions,event_types={k+':'+v:n for (k,v),n in sorted(counts.items())},review_pending=pending))
    return out

def recovery_drill(path):
    safe_db(path)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.recovery-drill-');os.close(fd);target=Path(tmp)
    try:
        with closing(ro(path)) as src,closing(sqlite3.connect(target)) as db:
            src.backup(db);old=generation(db)
            n=db.execute('SELECT count(*) FROM revisions').fetchone()[0]
            require(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok','backup check')
            # Restored stores must rotate generation before any consumer is enabled.
            with db:db.execute("UPDATE ledger_meta SET value=? WHERE key='generation'",(uuid.uuid4().hex,))
            require(generation(db)!=old and db.execute('SELECT count(*) FROM revisions').fetchone()[0]==n,'restore mismatch')
            try:ledger_page(db,CLANS[0],token=old)
            except Fault as e:require(str(e)=='CURSOR_GENERATION_MISMATCH','wrong cursor result')
            else:raise ValueError('stale generation accepted')
        fsync_file(target)
        return dict(revisions=n,restore_integrity='PASS',rotation='PASS',old_cursor_rejected='PASS')
    finally:target.unlink(missing_ok=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('--season',required=True);p.add_argument('--stage-db',default='stage-perfect.db');p.add_argument('--audit',action='store_true');p.add_argument('--recovery-drill',action='store_true');a=p.parse_args()
    here=Path(__file__).resolve().parent;path=Path(a.stage_db).absolute()
    require(path.parent==here and path.name=='stage-perfect.db' and not here.is_relative_to(Path('/opt')),'private isolated stage path required')
    os.umask(0o077)
    with open(here/'.perfect-stage.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if a.audit:out=audit(path)
        elif a.recovery_drill:out=recovery_drill(path)
        else:out=refresh(path,ROOT/'clan.db',ROOT/'regular_wars',a.season)
        print(encode(out))
if __name__=='__main__':main()
