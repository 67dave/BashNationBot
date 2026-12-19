"""Existing archive metadata and optional exact reviewed bundle rehearsal.

Writes only a private temporary copy; never writes or projects the canonical DB.
"""
import argparse, json, os, sqlite3, tempfile, time, stat
from contextlib import closing
from pathlib import Path
import archive, bridge, projection, gateway

DB=Path('/opt/bash-nation-bot/data/broadcast_archive/ledger.db')
CAP=256*1024*1024

def readonly(path):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=3)

def private_file(p):
    p=Path(p)
    st=p.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_mode&0o077:
        raise ValueError("Bundle files must be root-owned regular files, mode 0600")
    return p

def stage_bundle(manifest, script, pdf, actor):
    if not actor.strip():
        raise ValueError("Operator review identity required")
    manifest,script,pdf=map(private_file,(manifest,script,pdf))
    m=archive.validate(archive.parse(archive.read(manifest,4*1024**2)))
    if m['episode_id'].startswith(('SYNTHETIC_','TEST_ONLY')):
        raise ValueError("Real reviewed episodes only")
    with tempfile.TemporaryDirectory(prefix='archive-intake-',dir=Path.cwd()) as temp:
        dest=Path(temp)/'rehearsal.db'
        with closing(readonly(DB)) as source, closing(sqlite3.connect(dest)) as copy:
            source.execute('PRAGMA query_only=ON')
            if source.execute('PRAGMA page_count').fetchone()[0]*source.execute('PRAGMA page_size').fetchone()[0]>CAP:
                raise ValueError("Canonical archive exceeds rehearsal copy cap")
            deadline=time.monotonic()+20
            def progress(status,remaining,total):
                if time.monotonic()>deadline: raise TimeoutError("Backup deadline")
            source.backup(copy,pages=128,progress=progress,sleep=.05)
        with closing(archive.connect(dest,True)) as db:
            h=archive.bundle(db,manifest,script,pdf,actor)
            assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
        p=json.loads(projection.build(dest))
        detail=gateway.query(p,dict(operation='episode',episode_id=m['episode_id']))
        e=detail['episode']
        assert e['distribution_status']=='PRIVATE_ONLY' and e['publication_status']=='PUBLISHED'
        assert e['recognition_status']=='REVIEWED' and all(e['artifact_presence'].values())
        assert e['revision']==m['revision']
        assert e['manifest_sha256']==archive.sha(archive.canon(m).encode())
        rec=gateway.query(p,dict(operation='recognition',episode_id=m['episode_id'],limit=50))
        print(json.dumps(dict(status='REAL_BUNDLE_REHEARSAL_PASS',episode_id=m['episode_id'],
          published_at=e['published_at'],revision=e['revision'],manifest_sha256=e['manifest_sha256'],
          distribution_status=e['distribution_status'],recognition_first_page_count=len(rec['occurrences']),
          artifact_presence=e['artifact_presence'],commit_result=h),sort_keys=True))

if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('--bundle',nargs=3,metavar=('MANIFEST','SCRIPT','PDF'))
    parser.add_argument('--actor')
    a=parser.parse_args()
    p=json.loads(projection.build(DB))
    print("LIVE_READ_ONLY_ARCHIVE",json.dumps(p['summary'],sort_keys=True))
    if a.bundle:
        if not a.actor: parser.error('--actor required for review rehearsal')
        stage_bundle(*a.bundle,a.actor)
    else:
        print("REAL_BUNDLE_REHEARSAL_PENDING — supply original reviewed schema-2 bundle; synthetic tests are not ingestion.")
