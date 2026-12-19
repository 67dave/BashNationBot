"""Additive synthetic-preview installer. Explicit independent approval required."""
import contextlib,hashlib,json,os,pwd,grp,shutil,sqlite3,stat,subprocess,sys,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
APP=Path('/opt/bnsn-ai-execution-preview')
STATE=Path('/var/lib/bnsn-ai-execution-preview')
UNITDIR=Path('/etc/systemd/system')
SOCKET='bnsn-ai-execution-website.socket'
WORKER='bnsn-ai-execution-website@.service'
SOCK=Path('/run/bnsn-ai-execution-website.sock')
ACCOUNT='bnsn-website-ai'
HEALTH=['bash-nation-bot.service','bnsn-core-wars.timer','bnsn-core-players.timer','bnsn-competitive-ledger.timer']
NAMES=('broker.py','parity.py','reconciliation.py','receipts.py','transport.py','website_contract.py','fixture.py','fixture-schema.sql','test_parity.py','test_question_capacity.py','entry.py','preview_entry.py','preview_probe.py')
def require(ok,msg):
    if not ok:raise RuntimeError(msg)
def absent(p):return not p.exists() and not p.is_symlink()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def cmd(args,check=True,timeout=30,capture=False):
    return subprocess.run(args,check=check,timeout=timeout,stdout=subprocess.PIPE if capture else None,stderr=subprocess.STDOUT if capture else None,text=True)
def health():cmd(['systemctl','is-active',*HEALTH])
def platform():require(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='bashnation-production-02','authoritative server root only')
def record(d,r):
    p=d/'receipt.json';tmp=d/'receipt.tmp'
    with tmp.open('w') as f:json.dump(r,f,indent=2);f.flush();os.fsync(f.fileno())
    os.replace(tmp,p);fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
def validated_files():
    files={APP/n:ROOT/n for n in NAMES}
    for n in ('ai_commentary.py','ai_global_settings.py','ai_model_config.py','editorial_v0113.py'):files[APP/'reference'/n]=ROOT/'reference'/n
    for n in (SOCKET,WORKER):files[UNITDIR/n]=ROOT/'preview-units'/n
    manifest={n.removeprefix('./'):h for h,n in (line.split(None,1) for line in (ROOT/'SHA256SUMS').read_text().splitlines())}
    for src in files.values():
        require(src.is_file() and not src.is_symlink() and sha(src)==manifest[src.relative_to(ROOT).as_posix()],'payload mismatch')
    return files
def install_file(src,dst):
    fd,tmp=tempfile.mkstemp(prefix='.preview-',dir=dst.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(src.read_bytes());f.flush();os.fchmod(f.fileno(),0o644);os.fsync(f.fileno())
        os.link(tmp,dst)
    finally:Path(tmp).unlink(missing_ok=True)
def account(name):p=pwd.getpwnam(name);return p.pw_uid,p.pw_gid
def preflight():
    platform();cmd(['sha256sum','-c','SHA256SUMS','--quiet']);cmd(['sha256sum','-c','LIVE-BASELINE-SHA256']);cmd(['sha256sum','-c','WEBSITE-LIVE-SHA256']);health()
    for p in (APP,STATE,SOCK,UNITDIR/SOCKET,UNITDIR/WORKER):require(absent(p),'refuse existing target '+str(p))
    for u in (SOCKET,WORKER):
        r=cmd(['systemctl','cat',u],check=False,capture=True);require(r.returncode!=0,'existing unit '+u)
    for lookup in (pwd.getpwnam,grp.getgrnam):
        try:lookup(ACCOUNT)
        except KeyError:continue
        raise RuntimeError('existing account/group; review required')
    require(account('bashbot')[0]!=0,'invalid worker')
    cmd(['systemd-analyze','verify',str(ROOT/'preview-units'/SOCKET),str(ROOT/'preview-units'/WORKER)])
def rollback(d,r):
    require(d.parent==Path('/root') and d.name.startswith('core-ai-preview-rollback-') and d.stat().st_uid==0 and stat.S_IMODE(d.stat().st_mode)==0o700,'invalid receipt')
    permitted={str(p):sha(src) for p,src in validated_files().items()}
    require(all(permitted.get(k)==v for k,v in r['files'].items()),'unrecognized rollback target')
    for n,h in r['files'].items():
        p=Path(n)
        if not absent(p):require(p.is_file() and not p.is_symlink() and sha(p)==h,'changed installed file; manual rollback '+n)
    if r['units_ready']:
        cmd(['systemctl','disable','--now',SOCKET],check=False)
        cmd(['systemctl','stop','bnsn-ai-execution-website@*.service'],check=False)
        require(cmd(['systemctl','is-active',SOCKET],check=False,capture=True).stdout.strip() in ('inactive','failed','unknown'),'socket not stopped')
        active=cmd(['systemctl','list-units','--state=active,activating,deactivating','--no-legend','bnsn-ai-execution-website@*.service'],capture=True).stdout.strip()
        require(not active,'preview workers still active')
    if r['state_created'] and STATE.exists():
        require(STATE.is_dir() and not STATE.is_symlink() and STATE.stat().st_uid==account('bashbot')[0],'unexpected state ownership')
        target=STATE.with_name(STATE.name+'.rollback-'+d.name)
        require(absent(target),'rollback state target exists')
        os.rename(STATE,target);os.chown(target,0,0);target.chmod(0o700)
        r['retained_private_state']=str(target);record(d,r)
    for n in reversed(list(r['files'])):
        p=Path(n)
        if not absent(p):p.unlink()
    if r['app_created'] and APP.exists():
        require(APP.is_dir() and not APP.is_symlink() and APP.stat().st_uid==0,'unexpected app ownership')
        if (APP/'reference').exists():(APP/'reference').rmdir()
        APP.rmdir()
    cmd(['systemctl','daemon-reload'])
    r['status']='ROLLED_BACK';record(d,r);health()
    print('ROLLBACK PASS — synthetic state retained root-private; non-login account retained with no socket/grant')
def install():
    preflight()
    files=validated_files()
    d=Path(tempfile.mkdtemp(prefix='core-ai-preview-rollback-',dir='/root'));d.chmod(0o700)
    r={'status':'IN_PROGRESS','files':{},'app_created':False,'state_created':False,'units_ready':False,'account_created':False}
    record(d,r);print('ROLLBACK RECEIPT:',d,flush=True)
    try:
        cmd(['useradd','--system','--user-group','--no-create-home','--home-dir','/nonexistent','--shell','/usr/sbin/nologin',ACCOUNT])
        r['account_created']=True;record(d,r)
        uid,gid=account(ACCOUNT);require(uid!=0 and os.getgrouplist(ACCOUNT,gid)==[gid] and pwd.getpwnam(ACCOUNT).pw_shell=='/usr/sbin/nologin','unsafe consumer')
        APP.mkdir();APP.chmod(0o755);r['app_created']=True;record(d,r)
        (APP/'reference').mkdir();(APP/'reference').chmod(0o755)
        STATE.mkdir(mode=0o700);os.chown(STATE,*account('bashbot'));r['state_created']=True;record(d,r)
        for dst,src in files.items():
            r['files'][str(dst)]=sha(src);record(d,r);install_file(src,dst)
        cmd(['/usr/sbin/runuser','-u','bashbot','--','/usr/bin/python3','-I','-B',str(APP/'preview_entry.py'),'--init'])
        cmd(['systemctl','daemon-reload']);r['units_ready']=True;record(d,r)
        cmd(['systemctl','start',SOCKET])
        s=SOCK.lstat();require(stat.S_ISSOCK(s.st_mode) and (s.st_uid,s.st_gid)==(uid,gid) and stat.S_IMODE(s.st_mode)==0o600,'socket DAC failure')
        t=time.monotonic()
        for who,mode in ((ACCOUNT,'allow'),('root','deny'),('nobody','dac')):
            cmd(['/usr/sbin/runuser','-u',who,'--','/usr/bin/python3','-I','-B',str(APP/'preview_probe.py'),mode],timeout=90)
        dbdeny=cmd(['/usr/sbin/runuser','-u',ACCOUNT,'--','/usr/bin/python3','-I','-B','-c','import sys;open(sys.argv[1],"rb")',str(STATE/'preview.db')],check=False,capture=True)
        require(dbdeny.returncode!=0 and 'PermissionError' in dbdeny.stdout,'private DB accessible')
        with contextlib.closing(sqlite3.connect((STATE/'preview.db').as_uri()+'?mode=ro',uri=True)) as db:
            require(db.execute('PRAGMA integrity_check').fetchone()==('ok',),'preview integrity')
            require(db.execute('SELECT count(*) FROM ai_generations').fetchone()==(3,),'unexpected fixture rows')
        print('PREVIEW PROBES PASS, elapsed_seconds=',round(time.monotonic()-t,3),flush=True)
        cmd(['systemctl','enable',SOCKET]);health();cmd(['systemctl','is-active',SOCKET])
        r['status']='SYNTHETIC_PREVIEW_ACCEPTED';r['consumer_uid']=uid;record(d,r)
        print('INSTALL PASS — synthetic preview only; no provider, credentials, canonical DB or Website cutover')
    except BaseException:
        try:rollback(d,r)
        except Exception as e:print('ROLLBACK REQUIRES OPERATOR:',e,file=sys.stderr)
        raise
if __name__=='__main__':
    os.umask(0o077);os.chdir(ROOT);platform()
    if sys.argv[1:]==['install','--infrastructure-approved-synthetic-preview']:install()
    elif len(sys.argv)==4 and sys.argv[1]=='rollback' and sys.argv[3]=='--operator-approved':
        d=Path(sys.argv[2]);rollback(d,json.loads((d/'receipt.json').read_text()))
    else:sys.exit('Explicit infrastructure approval required; no action.')
