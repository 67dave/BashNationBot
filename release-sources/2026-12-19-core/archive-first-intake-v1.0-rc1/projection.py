"""Root-only scheduled projection. Never copies canonical blobs or raw database."""
import os, json, sqlite3, time, tempfile, grp
from pathlib import Path
from contextlib import closing
import bridge
DB=Path('/opt/bash-nation-bot/data/broadcast_archive/ledger.db')
OUT=Path('/var/lib/bnsn-archive-bridge/metadata.json')
CAP=16*1024*1024

def build(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
        db.execute('PRAGMA query_only=ON'); deadline=time.monotonic()+20
        db.set_progress_handler(lambda:int(time.monotonic()>deadline),1000); db.execute('BEGIN')
        summary=bridge.query(db,{'operation':'summary'}); episodes={}; after=''; total=0
        if summary['episode_count']>1000: raise ValueError('episode capacity')
        while True:
            page=bridge.query(db,{'operation':'list_episodes','after':after,'limit':50})
            for e in page['episodes']:
                if time.monotonic()>deadline: raise TimeoutError('projection deadline')
                eid=e['episode_id']; bridge.request(json.dumps({'schema_version':1,'operation':'episode','episode_id':eid}).encode())
                detail=bridge.query(db,{'operation':'episode','episode_id':eid}); rec=bridge.query(db,{'operation':'recognition','episode_id':eid,'limit':50}); occurrences=rec.pop('occurrences'); nxt=rec.pop('next_offset')
                while nxt is not None:
                    if time.monotonic()>deadline or len(occurrences)>10000: raise ValueError('recognition capacity')
                    r=bridge.query(db,{'operation':'recognition','episode_id':eid,'limit':50,'offset':nxt}); occurrences.extend(r['occurrences']); nxt=r['next_offset']
                total+=len(occurrences)
                if total>10000: raise ValueError('recognition capacity')
                episodes[eid]={'detail':detail,'recognition':rec,'occurrences':occurrences}
            if page['next_after'] is None: break
            after=page['next_after']
        if len(episodes)!=summary['episode_count']: raise ValueError('inventory mismatch')
        data=json.dumps({'schema_version':1,'generated_epoch':time.time(),'summary':summary,'episodes':episodes},ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()
        if len(data)>CAP: raise ValueError('projection size')
        return data

def publish(data,path,gid):
    path=Path(path); fd,tmp=tempfile.mkstemp(prefix='.metadata-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data); f.flush(); os.fchown(f.fileno(),0,gid); os.fchmod(f.fileno(),0o640); os.fsync(f.fileno())
        os.replace(tmp,path)
        d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try: os.fsync(d)
        finally: os.close(d)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
if __name__=='__main__':
    publish(build(DB),OUT,grp.getgrnam('bashbot').gr_gid)
    print('Private newsroom projection refreshed')
