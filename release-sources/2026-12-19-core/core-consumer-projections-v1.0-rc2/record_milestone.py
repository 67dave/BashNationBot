"""Record already-returned evidence in living Core docs; no application or Git mutation."""
import fcntl, os, shutil, stat, tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
DOCS=Path('/opt/bash-nation-bot/docs')
NAMES=('CURRENT_STATUS.md','BACKLOG.md','CHANGELOG.md','INTEGRATION_API.md')
BLOCK=(HERE/'MILESTONE.md').read_bytes().rstrip()+b'\n'
MARKER=BLOCK.splitlines()[0]
def require(ok,reason):
    if not ok:raise ValueError(reason)
def update(path,data,st):
    fd,t=tempfile.mkstemp(prefix='.core-doc-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:
            out.write(data);os.fchown(out.fileno(),st.st_uid,st.st_gid)
            os.fchmod(out.fileno(),stat.S_IMODE(st.st_mode));out.flush();os.fsync(out.fileno())
        os.replace(t,path)
    finally:
        if os.path.exists(t):os.unlink(t)
def plan(directory):
    result=[]
    for name in NAMES:
        path=directory/name;st=path.lstat()
        require(stat.S_ISREG(st.st_mode) and st.st_uid==os.geteuid() and st.st_nlink==1 and st.st_size<=4*1024**2,'unsafe doc '+name)
        old=path.read_bytes()
        if BLOCK.strip() in old:continue
        require(MARKER not in old,'milestone already present with different content')
        lines=old.splitlines(keepends=True)
        new=(lines[0]+b'\n'+BLOCK+b'\n'+b''.join(lines[1:]).lstrip(b'\n')) if lines and lines[0].startswith(b'# ') else BLOCK+b'\n'+old
        result.append((path,old,new,st))
    return result
def commit(directory,backup_parent):
    changes=plan(directory)
    if not changes:return None
    backup=Path(tempfile.mkdtemp(prefix='living-doc-backup-',dir=backup_parent))
    for path,old,new,st in changes:
        shutil.copy2(path,backup/path.name)
        require((backup/path.name).read_bytes()==old,'backup mismatch')
    done=[]
    try:
        for path,old,new,st in changes:
            require(path.read_bytes()==old,'document changed during preparation')
            update(path,new,st);done.append((path,old,st))
    except BaseException:
        for path,old,st in reversed(done):update(path,old,st)
        raise
    return backup
def main():
    os.umask(0o077)
    require(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='bashnation-production-02','authoritative root only')
    require(DOCS.is_dir() and not DOCS.is_symlink() and DOCS.stat().st_uid==0,'unsafe docs directory')
    with open('/run/lock/bash-nation-github.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        backup=commit(DOCS,HERE)
    print('MILESTONE RECORDED with backup:' if backup else 'MILESTONE already recorded',backup or '')
    print('No application, database, service or Git changes; preserve via existing workflow after review.')
if __name__=='__main__':main()
