"""Record verified operator-returned stage acceptance in living docs only."""
import hashlib,json,os,stat,tempfile,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
STAGE=Path('/root/cwl-readiness.FmmMbM/competitive-events-v1.3-cwl-consumer-stage')
ZIP=Path('/root/BashNation-Core-Competitive-Events-v1.3-cwl-consumer-stage.zip')
DOCS=Path('/opt/bash-nation-bot/docs')
NAMES=('CURRENT_STATUS.md','BACKLOG.md','CHANGELOG.md')
def digest(path):
    with path.open('rb') as f:
        h=hashlib.sha256()
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def atomic_write(p,contents,original):
    fd,tmp=tempfile.mkstemp(prefix='.core-doc-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(contents)
            os.fchown(f.fileno(),original.st_uid,original.st_gid)
            os.fchmod(f.fileno(),stat.S_IMODE(original.st_mode))
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def require(ok,why):
    if not ok:raise ValueError(why)
def main():
    require(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='bashnation-production-02','authoritative host only')
    require(STAGE.is_dir() and not STAGE.is_symlink() and STAGE.stat().st_uid==0,'accepted stage missing')
    require(ZIP.is_file() and not ZIP.is_symlink() and digest(ZIP)=='d3ee9f63620a5b3cd418f3671399b280a1d21b6f7f1b8237938daf5cbac5a4f1','prior package missing or changed')
    receipt=STAGE/'stage-receipt.json'
    require(receipt.is_file() and not receipt.is_symlink() and receipt.stat().st_uid==0 and receipt.stat().st_size<16384,'bad stage receipt')
    r=json.loads(receipt.read_bytes());s=r['status']
    require(r['seed_revisions']==122 and r['seasons']==['2026-12','2027-01'] and r['delivery_enabled'] is False,'unexpected seed or scope')
    require(s['generation']=='07100b9837874d8693aea393744d12e3' and s['revisions']==182 and s['review_pending']==0 and s['war_reviews']==0 and s['database_bytes']==8351744 and s['delivery_enabled'] is False,'unexpected prior stage acceptance')
    db=STAGE/'january-stage.db'
    require(db.is_file() and not db.is_symlink() and digest(db)==r['sha256'],'accepted stage database changed')
    block=(HERE/'MILESTONE.md').read_text().strip()
    marker=block.splitlines()[0]
    changes=[]
    for name in NAMES:
        p=DOCS/name
        require(p.is_file() and not p.is_symlink() and p.stat().st_uid==0 and p.stat().st_nlink==1,'unsafe doc '+name)
        old=p.read_text()
        if block in old:continue
        require(marker not in old,'different existing milestone '+name)
        lines=old.splitlines(keepends=True)
        new=(lines[0]+'\n'+block+'\n\n'+''.join(lines[1:]).lstrip('\n')) if lines and lines[0].startswith('# ') else block+'\n\n'+old
        changes.append((p,old.encode(),new.encode(),p.stat()))
    if not changes:
        print('MILESTONE already recorded')
        return
    backup=Path(tempfile.mkdtemp(prefix='living-doc-backup-',dir=HERE))
    for p,old,_,_ in changes:
        shutil.copy2(p,backup/p.name)
    done=[]
    try:
        for p,old,new,st in changes:
            require(p.read_bytes()==old,'doc changed during preparation')
            atomic_write(p,new,st);done.append((p,old,st))
    except BaseException:
        for p,old,st in reversed(done):atomic_write(p,old,st)
        raise
    print('MILESTONE RECORDED — stage acceptance only; documents backed up at',backup)
    print('Run existing preservation workflow separately after review. No checkpoint, app, service or Git change.')
if __name__=='__main__':
    os.umask(0o077)
    main()
