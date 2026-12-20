"""Atomic one-file editorial rollout; only after accepted stage and operator approval."""
import os,sys,stat,hashlib,json,shutil,tempfile,subprocess,fcntl
from pathlib import Path
HERE=Path(__file__).resolve().parent
APP=Path('/opt/bnsn-ai-execution')
LIVE=APP/'website_contract.py';CAND=HERE/'website_contract.py'
BACKUP=HERE/'original-website_contract.py';RECEIPT=HERE/'validated.json'
OLD='97cb4a792da4a730233ff8b96dadd798862eab2de091441999b0ab1669de52b2'
PARITY='60ad7f74cac7c6e4a6b0488909055ec1bbf70fb42c6bdb8f390ae62eeb36f1da'
HEALTH=['bnsn-ai-execution-live.socket','bash-nation-bot.service','bnsn-core-wars.timer','bnsn-core-players.timer','bnsn-competitive-ledger.timer']
def require(c,msg):
    if not c:raise RuntimeError(msg)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def regular(p):
    s=p.lstat();require(stat.S_ISREG(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,'unsafe file '+str(p));return s
def check():
    require(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='bashnation-production-02','authoritative host only')
    for d in (HERE,APP):
        s=d.lstat();require(stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,'unsafe directory')
    require(HERE.stat().st_mode&0o077==0,'private extraction required')
    subprocess.run(['sha256sum','-c','SHA256SUMS','--quiet'],cwd=HERE,check=True)
    regular(LIVE);regular(APP/'parity.py')
    require(sha(APP/'parity.py')==PARITY,'production parity changed')
    subprocess.run(['systemctl','is-active',*HEALTH],check=True)
    require(subprocess.check_output(['systemctl','show',HEALTH[0],'-p','Accept','--value'],text=True).strip()=='yes','socket activation baseline changed')
def atomic(data,s):
    fd,tmp=tempfile.mkstemp(prefix='.editorial-',dir=APP)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data);f.flush();os.fchown(f.fileno(),s.st_uid,s.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(s.st_mode));os.fsync(f.fileno())
        os.replace(tmp,LIVE)
        d=os.open(APP,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def mark():
    check();require(sha(LIVE)==OLD,'live baseline changed')
    require(not RECEIPT.exists() and not RECEIPT.is_symlink(),'validation receipt already exists')
    with RECEIPT.open('x') as f:json.dump({'original_sha':OLD,'candidate_sha':sha(CAND),'parity_sha':PARITY},f)
    print('VALIDATION RECEIPT:',RECEIPT)
def verify_receipt():
    regular(RECEIPT);r=json.loads(RECEIPT.read_text())
    require(r=={'original_sha':OLD,'candidate_sha':sha(CAND),'parity_sha':PARITY},'receipt mismatch')
def apply():
    check();verify_receipt();require(sha(LIVE)==OLD,'production baseline changed')
    require(not BACKUP.exists() and not BACKUP.is_symlink(),'backup exists; review before proceeding')
    shutil.copy2(LIVE,BACKUP);BACKUP.chmod(0o600);require(sha(BACKUP)==OLD,'backup hash failed')
    s=regular(LIVE);new=CAND.read_bytes();compile(new,str(LIVE),'exec')
    try:
        atomic(new,s);require(sha(LIVE)==sha(CAND),'install verification failed');check()
    except BaseException:
        if LIVE.is_file() and not LIVE.is_symlink() and sha(LIVE)==sha(CAND):atomic(BACKUP.read_bytes(),s)
        raise
    print('INSTALL PASS — one editorial contract file replaced; no restart, paid calls or provider configuration change')
    print('Rollback:',BACKUP)
    print('New requests load the new contract on socket activation; existing receipts remain unchanged.')
def rollback():
    check();verify_receipt();regular(BACKUP)
    require(sha(BACKUP)==OLD and sha(LIVE)==sha(CAND),'rollback baseline changed')
    atomic(BACKUP.read_bytes(),regular(LIVE));require(sha(LIVE)==OLD,'rollback checksum failed')
    print('ROLLBACK PASS — original editorial contract restored; receipt/accounting state unchanged')
def main():
    os.umask(0o077)
    args=sys.argv[1:]
    if args==['mark-validated']:mark();return
    require(args in (['install','--operator-approved-editorial'],['rollback','--operator-approved-editorial']),'explicit rollout/rollback approval required')
    fd=os.open('/run/lock/bnsn-ai-editorial-release.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'r+b') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        (apply if args[0]=='install' else rollback)()
if __name__=='__main__':main()
