"""Operator-only intake of genuine reviewed originals via existing immutable archive engine."""
import argparse, fcntl, hashlib, json, os, shutil, sqlite3, stat, tempfile, time
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
import archive, projection, gateway

HERE=Path(__file__).resolve().parent
DB=Path('/opt/bash-nation-bot/data/broadcast_archive/ledger.db')
MAX_DB=256*1024*1024
CAPS={'manifest':4*1024**2,'script':8*1024**2,'pdf':32*1024**2}
TABLES={'archive_inventory','archive_revisions','archive_artifacts','archive_audit','manifests','legacy_rows','episodes','scripts'}
def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(data):return hashlib.sha256(data).hexdigest()
def private_dir(p):
    st=p.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==os.geteuid() and stat.S_IMODE(st.st_mode)==0o700,'Unsafe private directory')
def private_input(p,cap):
    p=Path(p)
    archive.name_ok(p.name)
    # Open the exact regular private file without following a terminal symlink.
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as src:
        st=os.fstat(src.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_uid==os.geteuid() and stat.S_IMODE(st.st_mode)==0o600 and st.st_size<=cap,'Input must be private regular file, mode 0600, within cap')
        b=src.read(cap+1)
        after=os.fstat(src.fileno())
        require(len(b)<=cap and len(b)==st.st_size and (st.st_mtime_ns,st.st_size)==(after.st_mtime_ns,after.st_size),'Input changed or oversized')
        return b
def write_new(path,data):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as out:out.write(data);out.flush();os.fsync(out.fileno())
def require_real(m):
    require(m['review_status']=='REVIEWED' and m['publication_status']=='PUBLISHED','Reviewed, actually published original required')
    eid=m['episode_id']
    require(not eid.upper().startswith(('SYNTHETIC','TEST_ONLY','FIXTURE')),'Synthetic or provisional episode prohibited')
    require(m.get('script') is not None,'Original script required for first intake; exceptions separate')
    require(m.get('published_at') and m.get('publication_evidence') and m.get('review_basis'),'Actual publication and review evidence required')
def stage_originals(work,paths,actor):
    require(isinstance(actor,str) and 0<len(actor.strip())<=100,'Reviewer/operator identity required')
    private_dir(work);bundle=work/'bundle';bundle.mkdir(mode=0o700)
    files={}
    try:
        for kind,p in paths.items():
            p=Path(p); data=private_input(p,CAPS[kind]);name=p.name
            require(name not in [v['filename'] for v in files.values()],'Duplicate artifact filename')
            dst=bundle/name;write_new(dst,data)
            files[kind]={'filename':name,'sha256':sha(data),'bytes':len(data)}
        return files
    except BaseException:
        # Never change original input files; keep incomplete private work for inspection.
        raise
def verify_inputs(work,files):
    private_dir(work); bundle=work/'bundle';private_dir(bundle)
    require(set(files)==set(CAPS),'Bundle file membership')
    require({p.name for p in bundle.iterdir()}=={v['filename'] for v in files.values()},'Unexpected files in sealed bundle')
    paths={}
    for kind,info in files.items():
        archive.name_ok(info['filename'])
        p=bundle/info['filename'];data=private_input(p,CAPS[kind])
        require(sha(data)==info['sha256'] and len(data)==info['bytes'],'Sealed bundle changed')
        paths[kind]=p
    m=archive.validate(archive.parse(private_input(paths['manifest'],CAPS['manifest'])));require_real(m)
    for kind,key in [('script','script'),('pdf','as_aired_pdf')]:
        require(m[key]['filename']==files[kind]['filename'] and m[key]['sha256']==files[kind]['sha256'],'Manifest artifact identity mismatch')
    return m,paths
def connect(path,write=False):
    db=sqlite3.connect(Path(path).resolve().as_uri()+('?mode=rw' if write else '?mode=ro'),uri=True,timeout=5)
    db.execute('PRAGMA foreign_keys=ON')
    if not write:db.execute('PRAGMA query_only=ON')
    require(TABLES<={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")},'Existing archive schema unavailable; do not create or migrate')
    return db
def integrity(db):
    deadline=time.monotonic()+20
    db.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
    try:require(db.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'SQLite integrity check failed')
    finally:db.set_progress_handler(None,0)
def backup(source,dest):
    require(not dest.exists() and not dest.is_symlink(),'Backup already exists')
    # Pre-create private file; consistent SQLite backup rather than copying a live database.
    write_new(dest,b'')
    with closing(connect(source)) as src,closing(sqlite3.connect(dest)) as dst:
        require(src.execute('PRAGMA page_count').fetchone()[0]*src.execute('PRAGMA page_size').fetchone()[0]<=MAX_DB,'Archive backup cap')
        deadline=time.monotonic()+25
        # Obtain page size once; avoid recursively using source connection in progress callback.
        page_size=src.execute('PRAGMA page_size').fetchone()[0]
        def check_progress(status,remaining,total):
            require(time.monotonic()<deadline and total*page_size<=MAX_DB,'Backup deadline/cap')
        src.backup(dst,pages=128,progress=check_progress,sleep=.05)
        integrity(dst)
    require(dest.stat().st_size<=MAX_DB,'Archive backup cap')
def commit_engine(path,paths,actor):
    with closing(connect(path,True)) as db:
        # Existing engine alone validates revision, artifact hashes and immutable transaction.
        result=archive.bundle(db,paths['manifest'],paths['script'],paths['pdf'],actor)
        return result
def verify(path,m,files):
    h=sha(archive.canon(m).encode())
    with closing(connect(path)) as db:
        integrity(db)
        row=db.execute('SELECT digest,original FROM archive_revisions WHERE episode_id=? AND revision=?',(m['episode_id'],m['revision'])).fetchone()
        require(row and row[0]==h and sha(row[1])==files['manifest']['sha256'],'Committed manifest exact-byte mismatch')
        rows=db.execute('SELECT kind,filename,digest,content FROM archive_artifacts WHERE episode_id=? AND revision=?',(m['episode_id'],m['revision'])).fetchall()
        require(len(rows)==2,'Missing archive artifacts')
        for kind,name,digest,content in rows:
            expected=files['script' if kind=='script' else 'pdf']
            require(kind in ('script','as_aired_pdf') and name==expected['filename'] and digest==expected['sha256'] and sha(content)==digest,'Artifact mismatch')
    # Prove the existing private metadata projection can consume the new revision;
    # do not publish/replace any live metadata file from this operator utility.
    p=json.loads(projection.build(path))
    detail=gateway.query(p,{'operation':'episode','episode_id':m['episode_id']})['episode']
    require(detail['revision']==m['revision'] and detail['manifest_sha256']==h and detail['distribution_status']=='PRIVATE_ONLY' and detail['recognition_status']=='REVIEWED' and detail['publication_status']=='PUBLISHED' and all(detail['artifact_presence'].values()),'Private projection acceptance mismatch')
    recognition=gateway.query(p,{'operation':'recognition','episode_id':m['episode_id'],'limit':50})
    return {'episode_id':m['episode_id'],'revision':m['revision'],'published_at':m['published_at'],'manifest_sha256':h,
            'distribution_status':'PRIVATE_ONLY','occurrences_first_page':len(recognition['occurrences']),'next_offset':recognition['next_offset'],
            'artifact_presence':detail['artifact_presence'],'integrity':'ok','episode_count':p['summary']['episode_count']}
def rehearsal(db,work,paths,actor):
    files=stage_originals(work,paths,actor)
    m,stored=verify_inputs(work,files)
    clone=work/'rehearsal.db'
    backup(db,clone)
    result=commit_engine(clone,stored,actor)
    check=verify(clone,m,files)
    receipt={'status':'REHEARSAL_PASS','actor':actor,'files':files,'result':result,'metadata':check}
    write_new(work/'rehearsal-receipt.json',(json.dumps(receipt,sort_keys=True,indent=2)+'\n').encode())
    return receipt
def actual_commit(db,work,episode):
    receipt=json.loads(private_input(work/'rehearsal-receipt.json',128*1024))
    require(receipt.get('status')=='REHEARSAL_PASS','Missing rehearsal acceptance')
    files=receipt['files'];actor=receipt['actor']
    require(isinstance(actor,str) and 0<len(actor.strip())<=100,'Missing rehearsal actor')
    m,stored=verify_inputs(work,files)
    require(episode==m['episode_id']==receipt['metadata']['episode_id'] and receipt['metadata']['manifest_sha256']==sha(archive.canon(m).encode()),'Exact rehearsed episode required')
    require(not (work/'commit-intent.json').exists() and not (work/'commit-receipt.json').exists(),'Prior commit attempt: inspect canonical record before retry')
    recovery=work/'recovery';recovery.mkdir(mode=0o700)
    pre=recovery/'pre-intake.db';backup(db,pre)
    # Rehearse against the freshly taken, exact pre-intake backup, not stale data.
    temp=work/'fresh-rehearsal.db';shutil.copyfile(pre,temp);temp.chmod(0o600)
    commit_engine(temp,stored,actor);verify(temp,m,files)
    # Durable intent before the one real append. No blind database rollback on an
    # exception after commit; immutable originals and concurrent changes protected.
    write_new(work/'commit-intent.json',(json.dumps({'episode_id':episode,'revision':m['revision'],'manifest_sha256':sha(archive.canon(m).encode()),'started_at':datetime.now(timezone.utc).isoformat()})+'\n').encode())
    result=commit_engine(db,stored,actor)
    check=verify(db,m,files)
    final={'status':'COMMIT_ACCEPTED','commit_result':result,'metadata':check,'backup_path':str(pre),'accepted_at':datetime.now(timezone.utc).isoformat()}
    write_new(work/'commit-receipt.json',(json.dumps(final,sort_keys=True,indent=2)+'\n').encode())
    return final

def platform():
    require(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='bashnation-production-02','Authoritative root operator only')
    private_dir(DB.parent)
    st=DB.lstat();require(stat.S_ISREG(st.st_mode) and st.st_uid==0 and stat.S_IMODE(st.st_mode)==0o600,'Canonical database permissions changed')
@contextmanager
def lock():
    with open('/run/lock/bnsn-archive-operator-intake.lock','a') as fd:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='action',required=True)
    pre=sub.add_parser('rehearse');pre.add_argument('--manifest',type=Path,required=True);pre.add_argument('--script',type=Path,required=True);pre.add_argument('--pdf',type=Path,required=True);pre.add_argument('--actor',required=True)
    c=sub.add_parser('commit');c.add_argument('--work',type=Path,required=True);c.add_argument('--episode',required=True);c.add_argument('--approved-reviewed-original',action='store_true')
    args=p.parse_args();platform()
    with lock():
        if args.action=='rehearse':
            work=Path(tempfile.mkdtemp(prefix='private-intake-',dir=HERE));private_dir(work)
            print('PRIVATE WORK:',work,flush=True)
            r=rehearsal(DB,work,{'manifest':args.manifest,'script':args.script,'pdf':args.pdf},args.actor)
            print('REHEARSAL PASS',json.dumps(r['metadata'],sort_keys=True))
            print('No canonical archive or metadata projection change. Review before commit.')
        else:
            require(args.approved_reviewed_original,'Explicit operator approval required')
            work=args.work
            require(work.resolve().parent==HERE and work.name.startswith('private-intake-'),'Expected retained private rehearsal directory')
            private_dir(work)
            print('BACKUP LOCATION:',work/'recovery/pre-intake.db',flush=True)
            r=actual_commit(DB,work,args.episode)
            print('COMMIT ACCEPTED',json.dumps(r,sort_keys=True))
            print('Immutable private archive only; existing scheduled metadata projection will refresh. No public PDF or consumer grant.')
if __name__=='__main__':main()
