"""Isolated historical ledger. No production writes or delivery."""
import argparse, hashlib, json, sqlite3
from datetime import datetime, timezone
from pathlib import Path
from contextlib import closing
from events import discover
from regular_history import history, CLANS

def encode(x): return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def now(): return datetime.now(timezone.utc).isoformat()
DDL='''CREATE TABLE IF NOT EXISTS revisions(sequence INTEGER PRIMARY KEY AUTOINCREMENT,event_id TEXT NOT NULL,revision INTEGER NOT NULL,clan_tag TEXT NOT NULL,recorded_at TEXT NOT NULL,status TEXT NOT NULL CHECK(status IN ('active','retracted')),payload TEXT NOT NULL,UNIQUE(event_id,revision));
CREATE INDEX IF NOT EXISTS revision_identity ON revisions(event_id,revision DESC);
CREATE INDEX IF NOT EXISTS revision_clan ON revisions(clan_tag,sequence);
CREATE TABLE IF NOT EXISTS batches(batch_id TEXT PRIMARY KEY,recorded_at TEXT NOT NULL,coverage TEXT NOT NULL,warnings TEXT NOT NULL);
'''
def initialize(db): db.executescript(DDL)
def append(db,e,status='active'):
    assert e['clan_tag'] in CLANS and e['delivery_eligible'] is False
    key=e['event_id']; payload=encode(e)
    previous=db.execute('SELECT revision,status,payload FROM revisions WHERE event_id=? ORDER BY revision DESC LIMIT 1',(key,)).fetchone()
    if previous and previous[1:]==(status,payload): return False
    db.execute('INSERT INTO revisions(event_id,revision,clan_tag,recorded_at,status,payload) VALUES(?,?,?,?,?,?)',(key,1 if previous is None else previous[0]+1,e['clan_tag'],now(),status,payload)); return True

def ingest(db,result):
    # Conflicts and missing evidence never silently retract prior facts.
    batch=hashlib.sha256(encode(result).encode()).hexdigest()
    with db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM batches WHERE batch_id=?',(batch,)).fetchone(): return 0
        n=0
        for e in result['events']:
            if e['event_id'] in result['conflicting_event_ids']: continue
            old=db.execute('SELECT status,payload FROM revisions WHERE event_id=? ORDER BY revision DESC LIMIT 1',(e['event_id'],)).fetchone()
            # Revised historical evidence needs explicit review; do not overwrite by arrival order.
            if old and (old[0]!='active' or old[1]!=encode(e)):
                raise ValueError('historical revision requires review')
            n+=append(db,e)
        db.execute('INSERT INTO batches VALUES(?,?,?,?)',(batch,now(),result['coverage'],encode(result['warnings'])))
    return n

def page(db,clan,after=0,limit=50):
    if clan not in CLANS or type(after) is not int or after<0 or type(limit) is not int or not 1<=limit<=100: raise ValueError('invalid scope or cursor')
    rows=db.execute('SELECT sequence,event_id,revision,recorded_at,status,payload FROM revisions WHERE clan_tag=? AND sequence>? ORDER BY sequence LIMIT ?',(clan,after,limit+1)).fetchall()
    return dict(schema_version=1,contract_status='stage',clan_tag=clan,events=[dict(json.loads(p),sequence=s,revision=r,recorded_at=t,ledger_status=st) for s,k,r,t,st,p in rows[:limit]],next_cursor=rows[min(limit,len(rows))-1][0] if rows else after,has_more=len(rows)>limit)

def main():
    p=argparse.ArgumentParser();p.add_argument('--stage-db',required=True);p.add_argument('--clan',choices=CLANS,default=CLANS[0]);p.add_argument('--after',type=int,default=0);p.add_argument('--read-only',action='store_true');a=p.parse_args()
    requested=Path(a.stage_db)
    if requested.is_symlink():p.error('unsafe stage database symlink')
    path=requested.resolve(); root=Path(__file__).resolve().parent
    if path.parent!=root or path.name!='stage-ledger.db' or root.is_relative_to(Path('/opt')):p.error('use stage-ledger.db in extracted staging directory outside /opt')
    if path.exists() and (path.is_symlink() or path.stat().st_nlink!=1):p.error('unsafe stage database')
    if a.read_only:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db: print(encode(page(db,a.clan,a.after)))
    else:
        result=discover(history())
        with closing(sqlite3.connect(path,timeout=3)) as db:
            initialize(db); n=ingest(db,result);print(encode(dict(inserted=n,total_revisions=db.execute('SELECT count(*) FROM revisions').fetchone()[0],coverage=result['coverage'],warnings=result['warnings'],conflicts=result['conflicting_event_ids'],unvalidated_wars=result['unvalidated_wars'],page=page(db,a.clan,a.after))))
if __name__=='__main__':main()
