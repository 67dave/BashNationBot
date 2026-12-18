"""Controlled upgrade/rollback wrapper; exact accepted RC1 code is not modified."""
from pathlib import Path
import argparse,fcntl,hashlib,json,os,re,shutil,sqlite3,stat,subprocess,sys,tempfile,time,zipfile
from contextlib import closing,contextmanager
from datetime import datetime,timezone

HERE=Path(__file__).resolve().parent
ZIP=Path('/root/BashNation-Core-Competitive-Events-v1.3-shadow-rc1.zip')
ZIP_SHA='4f27c20cd34ffe1adac44ec13a18471220d84a32c188b801549426e5fffa7b49'
STAGE=Path('/root/competitive-v13.Qg6pFO/competitive-events-v1.3-shadow-rc1')
RC_NAME='competitive-events-v1.3-shadow-rc1'
APP=Path('/opt/bnsn-competitive-ledger')
STATE=Path('/var/lib/bnsn-competitive-ledger')
DB=STATE/'shadow.db'
SERVICE='bnsn-competitive-ledger.service'
TIMER='bnsn-competitive-ledger.timer'
LOCK=Path('/run/lock/bnsn-competitive-ledger-install.lock')
OTHER=('bash-nation-bot.service','bnsn-core-wars.timer','bnsn-core-players.timer','bnsn-player-war.socket','bnsn-player-war-discord.socket')
BACKUP=HERE/'rollback'
MANIFEST=json.loads((HERE/'module-manifest.json').read_text())
BASE_GEN='bacb3d9564f644e5aecaa086fbba2cfc'
STAGE_GEN='c320bab4be854b2c8366a04c1beff33a'
MAX_DB=128*1024*1024
MIN_FREE=512*1024*1024
MIN_SEED_REVISIONS=122

def require(condition, message):
    if not condition: raise RuntimeError(message)
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def safe_file(p,mode=None):
    require(p.is_file() and not p.is_symlink(),'unsafe/missing file: '+str(p))
    s=p.stat()
    require(s.st_uid==os.geteuid() and s.st_nlink==1 and (mode is None or stat.S_IMODE(s.st_mode)==mode),'unexpected file owner/mode/link: '+str(p))
def safe_dir(p):
    require(p.is_dir() and not p.is_symlink() and p.stat().st_uid==os.geteuid() and stat.S_IMODE(p.stat().st_mode)==0o700,'unsafe private directory: '+str(p))
def verify_app(p,expected):
    safe_dir(p)
    require(set(x.name for x in p.iterdir())==set(expected),'unexpected application membership: '+str(p))
    for n,h in expected.items():
        f=p/n;safe_file(f,0o600);require(digest(f)==h,'application hash mismatch: '+n)
def verify_units():
    for line in (HERE/'LIVE-BASELINE-SHA256').read_text().splitlines():
        h,p=line.split();p=Path(p)
        if p.parent==Path('/etc/systemd/system'):
            safe_file(p,0o644);require(digest(p)==h,'unit hash mismatch: '+p.name)
    for unit in (SERVICE,TIMER):
        props=properties(unit,'FragmentPath','DropInPaths','LoadState')
        require(props=={'FragmentPath':'/etc/systemd/system/'+unit,'DropInPaths':'','LoadState':'loaded'},'unexpected effective unit or drop-ins: '+unit)
def run(*args):
    return subprocess.run(args,check=True,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=150).stdout.strip()
def properties(unit,*keys):
    args=['systemctl','show',unit,'--no-pager','--all']
    for k in keys:args.extend(('-p',k))
    return dict(l.split('=',1) for l in run(*args).splitlines() if '=' in l)
def healthy_other():
    print('EXISTING SERVICES',run('systemctl','is-active',*OTHER),flush=True)
def timer_active():
    require(run('systemctl','is-enabled',TIMER)=='enabled','ledger timer not enabled')
    require(run('systemctl','is-active',TIMER)=='active','ledger timer not active')
def wait_idle(allow_failed=False):
    deadline=time.monotonic()+130
    while time.monotonic()<deadline:
        p=properties(SERVICE,'ActiveState','SubState','Result','ExecMainStatus')
        if p.get('ActiveState') in ('inactive','failed'):
            if not allow_failed:
                require(p['ActiveState']=='inactive' and p.get('Result')=='success' and p.get('ExecMainStatus')=='0','existing writer failed')
            return
        time.sleep(.25)
    raise RuntimeError('ledger service did not become idle')
@contextmanager
def lock_file(p):
    fd=os.open(p,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'r+b') as f:
        s=os.fstat(f.fileno())
        require(stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600,'unsafe lock file')
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
def sync_dir(p):
    fd=os.open(p,os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
def durable_json(p,data):
    fd,n=tempfile.mkstemp(prefix='.receipt-',dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(data,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
        os.replace(n,p);sync_dir(p.parent)
    finally:Path(n).unlink(missing_ok=True)
def copy_verified(src,dst,h=None):
    safe_file(src)
    require(not dst.exists() and not dst.is_symlink(),'copy target exists')
    shutil.copyfile(src,dst);dst.chmod(0o600)
    with dst.open('rb') as f:os.fsync(f.fileno())
    require(digest(dst)==(h or digest(src)),'copy checksum mismatch')
def build_app(source,parent,manifest):
    p=Path(tempfile.mkdtemp(prefix='.bnsn-ledger-app-',dir=parent))
    for n,h in manifest.items():copy_verified(source/n,p/n,h)
    verify_app(p,manifest);sync_dir(p)
    return p
def swap_app(p,target):
    require(not target.is_symlink(),'unsafe app target')
    retained=None
    if target.exists():
        retained=Path(tempfile.mkdtemp(prefix='.bnsn-ledger-retained-',dir=target.parent))
        retained.rmdir()
        os.rename(target,retained);sync_dir(target.parent)
    try:
        os.rename(p,target);sync_dir(target.parent)
    except BaseException:
        if retained is not None and not target.exists():
            os.rename(retained,target);sync_dir(target.parent)
        raise
    return retained

def check_db_file(p):
    safe_file(p,0o600)
    require(0<p.stat().st_size<=MAX_DB,'ledger DB size cap')
    for ext in ('-wal','-shm','-journal'):
        side=Path(str(p)+ext)
        require(not side.exists() and not side.is_symlink(),'unexpected SQLite sidecar: '+side.name)

def db_connect(p):
    check_db_file(p)
    c=sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True,timeout=3)
    c.execute('PRAGMA query_only=ON')
    deadline=time.monotonic()+30
    c.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
    return c

def continuity(old,new):
    """Exact immutable-row subset, not simply counts; no payloads emitted."""
    check_db_file(old)
    with closing(db_connect(new)) as c:
        c.execute('ATTACH DATABASE ? AS baseline',(old.resolve().as_uri()+'?mode=ro',))
        counts={}
        for t in ('revisions','evidence','evidence_sources','review_decisions'):
            n=c.execute(f'SELECT count(*) FROM (SELECT * FROM baseline.{t} EXCEPT SELECT * FROM main.{t})').fetchone()[0]
            require(n==0,'immutable history lost or changed: '+t)
            counts[t]=c.execute(f'SELECT count(*) FROM baseline.{t}').fetchone()[0]
        return counts

def load_rc():
    safe_file(ZIP);require(digest(ZIP)==ZIP_SHA,'accepted RC ZIP hash mismatch')
    extracted=HERE/'accepted-rc'
    if not extracted.exists():
        with zipfile.ZipFile(ZIP) as z:
            entries=z.infolist()
            require(len({i.filename for i in entries})==len(entries),'duplicate RC ZIP entries')
            tmp=Path(tempfile.mkdtemp(prefix='.accepted-rc-',dir=HERE))
            for i in entries:
                rel=Path(i.filename)
                require(not rel.is_absolute() and '..' not in rel.parts and rel.parts[0]==RC_NAME and not stat.S_ISLNK(i.external_attr>>16),'unsafe RC ZIP entry')
                if i.is_dir():continue
                require(len(rel.parts)==2 and i.file_size<=512*1024,'unexpected RC ZIP entry')
                f=tmp/rel.name;f.write_bytes(z.read(i));f.chmod(0o600)
            tmp.rename(extracted)
    safe_dir(extracted)
    with zipfile.ZipFile(ZIP) as z:
        names={Path(i.filename).name:i for i in z.infolist() if not i.is_dir()}
        require(set(names)=={p.name for p in extracted.iterdir()},'RC extraction membership mismatch')
        for n,i in names.items():
            f=extracted/n;safe_file(f,0o600)
            require(hashlib.sha256(z.read(i)).hexdigest()==digest(f),'RC member hash mismatch')
    for n,h in MANIFEST['new'].items():require(digest(extracted/n)==h,'new module manifest mismatch')
    sys.path.insert(0,str(extracted))
    return extracted

def accepted_stage():
    safe_dir(STAGE)
    p=STAGE/'stage-receipt.json';safe_file(p,0o600)
    r=json.loads(p.read_text());s=r['status']
    require(r['seed_revisions']==122 and r['seasons']==['2026-12','2027-01'] and r['delivery_enabled'] is False,'RC stage scope mismatch')
    require(s['generation']==STAGE_GEN and s['revisions']==182 and s['review_pending']==s['war_reviews']==0 and s['delivery_enabled'] is False and s['database_bytes']==8441856,'RC stage acceptance mismatch')
    original=STAGE/'january-stage.db';check_db_file(original)
    require(digest(original)==r['sha256'],'accepted stage DB changed')

def measured_start():
    """Observe existing systemd service; no new unit, no resource changes."""
    started=time.monotonic()
    p=subprocess.Popen(['systemctl','start',SERVICE])
    peak=0;cpu=0;samples=0
    cgroup=Path('/sys/fs/cgroup/system.slice')/SERVICE
    while p.poll() is None:
        try:
            value=(cgroup/'memory.peak').read_text().strip()
            if value.isdigit():peak=max(peak,int(value));samples+=1
        except FileNotFoundError:pass
        try:
            lines=dict(l.split() for l in (cgroup/'cpu.stat').read_text().splitlines())
            cpu=max(cpu,int(lines.get('usage_usec',0)))
        except FileNotFoundError:pass
        if time.monotonic()-started>135:
            p.kill();p.wait();raise RuntimeError('systemctl start timeout')
        time.sleep(.025)
    require(p.returncode==0,'ledger refresh failed')
    p=properties(SERVICE,'Result','ExecMainStatus','MemoryPeak','CPUUsageNSec','ExecMainStartTimestamp','ExecMainExitTimestamp')
    require(p.get('Result')=='success' and p.get('ExecMainStatus')=='0','service result failed')
    result={'elapsed_seconds':round(time.monotonic()-started,3),'sampled_cgroup_memory_peak_bytes':peak if samples else None,'sampled_cgroup_cpu_usage_usec':cpu or None,'systemd':p}
    print('SERVICE RUN',json.dumps(result,sort_keys=True),flush=True)
    return result

def verify_reports(path):
    from regular_history import CLANS
    from persistent import status,seasons
    s=status(path)
    require(s['last_success_at'] and s['review_pending']==s['war_reviews']==0 and not s['delivery_enabled'],'ledger acceptance review or delivery violation')
    with closing(db_connect(path)) as c:
        rows=c.execute('SELECT operation,clan_tag,season,payload FROM stage_reports').fetchall()
    window=seasons(datetime.fromisoformat(s['last_success_at']))
    expected={('regular_coverage',clan,'') for clan in CLANS}|{('cwl_season_status',clan,month) for clan in CLANS for month in window}
    require(len(rows)==12 and {(op,clan,season) for op,clan,season,_ in rows}==expected,'unexpected active coverage window')
    for op,clan,season,payload in rows:
        r=json.loads(payload)
        require(r['ok'] is True and r['clan_tag']==clan and r['notification_decision_eligible'] is False,'report policy/scope mismatch')
        require(op!='cwl_season_status' or (r['season']==season and r['current_war_confirmed'] is False),'CWL report scope/eligibility mismatch')
    return window,len(rows)

def verify_post(pre,expected_generation,require_reports=True):
    from persistent import status,check_integrity
    s=status(DB)
    require(s['generation']==expected_generation and s['last_success_at'] and s['review_pending']==s['war_reviews']==0,'unexpected generation, absent refresh, or review pending')
    with closing(db_connect(DB)) as c:check_integrity(c,full=True)
    prefix=continuity(pre,DB)
    print('IMMUTABLE HISTORY VERIFIED',json.dumps(prefix,sort_keys=True),flush=True)
    if require_reports:
        window,count=verify_reports(DB)
        from january_stage import smoke
        smoke(DB,window)
        print('COVERAGE AND PRIVATE SOCKETPAIR SMOKE: PASS',count,'reports',','.join(window),flush=True)
    print('STATUS',json.dumps(s,sort_keys=True),flush=True)
    return s

def backup_valid():
    safe_dir(BACKUP);p=BACKUP/'backup.json';safe_file(p,0o600)
    r=json.loads(p.read_text())
    verify_app(BACKUP/'app',MANIFEST['old']);check_db_file(BACKUP/'shadow.db')
    require(digest(BACKUP/'shadow.db')==r['database_sha256'],'rollback DB checksum mismatch')
    return r

def restore_locked():
    from persistent import seed,status
    r=backup_valid()
    # Refuse unrelated app modifications; missing app is allowed only for an interrupted swap.
    if APP.exists():
        try:verify_app(APP,MANIFEST['new'])
        except RuntimeError:verify_app(APP,MANIFEST['old'])
    else:require(not APP.is_symlink(),'unsafe application target')
    # Retain current state even if a newly deployed refresh failed.
    if DB.exists():
        check_db_file(DB)
        kept=Path(tempfile.mkdtemp(prefix='retained-state-',dir=BACKUP))
        copy_verified(DB,kept/'shadow.db');sync_dir(kept)
        print('Retained post-upgrade private database:',kept,flush=True)
    p=build_app(BACKUP/'app',APP.parent,MANIFEST['old'])
    restore=STATE/('.restore-'+os.urandom(8).hex()+'.db')
    result=seed(BACKUP/'shadow.db',restore,r['generation'],r['revisions'])
    continuity(BACKUP/'shadow.db',restore)
    kept_app=swap_app(p,APP)
    os.replace(restore,DB);sync_dir(STATE)
    print('Restored old application; retained displaced application:',kept_app,flush=True)
    return result['generation']

def rollback_live():
    backup_valid()
    verify_units()
    run('systemctl','stop',TIMER)
    wait_idle(allow_failed=True)
    with lock_file(STATE/'.writer.lock'):
        generation=restore_locked()
    if properties(SERVICE,'ActiveState').get('ActiveState')=='failed':
        run('systemctl','reset-failed',SERVICE)
    metrics=measured_start()
    s=verify_post(BACKUP/'shadow.db',generation,False)
    verify_app(APP,MANIFEST['old'])
    healthy_other()
    run('systemctl','start',TIMER);timer_active()
    durable_json(BACKUP/'rollback-result.json',{'status':s,'metrics':metrics})
    print('ROLLBACK PASS — v1.2 restored with fresh generation; upgraded state retained.',flush=True)

def upgrade(rc):
    from persistent import seed,status,check_integrity
    verify_app(APP,MANIFEST['old']);verify_units();timer_active();healthy_other()
    safe_dir(STATE);check_db_file(DB)
    require(shutil.disk_usage(STATE).free>=MIN_FREE and shutil.disk_usage(HERE).free>=MIN_FREE,'insufficient approved workspace headroom')
    require(not BACKUP.exists() and not BACKUP.is_symlink(),'rollback directory already exists; review previous operation')
    app_ready=build_app(rc,APP.parent,MANIFEST['new'])
    paused=False; changed=False
    try:
        paused=True
        run('systemctl','stop',TIMER);wait_idle()
        with lock_file(STATE/'.writer.lock'):
            verify_app(APP,MANIFEST['old']);verify_units()
            before=status(DB)
            require(before['generation']==BASE_GEN and before['revisions']>=MIN_SEED_REVISIONS and before['review_pending']==before['war_reviews']==0,'live ledger baseline requires review')
            with closing(db_connect(DB)) as c:check_integrity(c,full=True)
            BACKUP.mkdir(mode=0o700)
            backup_app=build_app(APP,BACKUP,MANIFEST['old'])
            backup_app.rename(BACKUP/'app')
            copy_verified(DB,BACKUP/'shadow.db')
            durable_json(BACKUP/'backup.json',dict(database_sha256=digest(BACKUP/'shadow.db'),generation=before['generation'],revisions=before['revisions'],before=before))
            backup_valid()
            print('ROLLBACK LOCATION:',BACKUP,flush=True)
            nextdb=STATE/('.upgrade-'+os.urandom(8).hex()+'.db')
            result=seed(BACKUP/'shadow.db',nextdb,before['generation'],before['revisions'])
            continuity(BACKUP/'shadow.db',nextdb)
            require(result['generation']!=before['generation'],'generation did not rotate')
            changed=True
            kept_app=swap_app(app_ready,APP)
            os.replace(nextdb,DB);sync_dir(STATE)
            durable_json(BACKUP/'transition.json',{'generation':result['generation'],'displaced_app':str(kept_app)})
        metrics=measured_start()
        s=verify_post(BACKUP/'shadow.db',result['generation'])
        verify_app(APP,MANIFEST['new']);verify_units();healthy_other()
        run('systemctl','start',TIMER);timer_active()
        durable_json(BACKUP/'install-result.json',{'status':s,'metrics':metrics,'before':before})
        print('INSTALL PASS — v1.3 private shadow; existing timer active, no permissions or notifications.',flush=True)
    except BaseException:
        if changed:
            print('Upgrade failed; attempting validated rollback',file=sys.stderr,flush=True)
            try:rollback_live()
            except BaseException as error:
                print('ROLLBACK STOP — inspect before further action:',error,file=sys.stderr,flush=True)
                try:run('systemctl','stop',TIMER)
                except BaseException:pass
        elif paused:
            # No published source/DB mutation; restore original scheduling.
            run('systemctl','start',TIMER)
            timer_active()
        raise

def verify_periodic():
    from persistent import status,check_integrity
    backup_valid();verify_app(APP,MANIFEST['new']);verify_units();timer_active();healthy_other()
    p=BACKUP/'install-result.json';safe_file(p,0o600)
    accepted=json.loads(p.read_text())['status']
    wait_idle()
    with lock_file(STATE/'.writer.lock'):
        now=status(DB)
        require(now['generation']==accepted['generation'] and now['review_pending']==now['war_reviews']==0,'periodic generation or review state changed')
        with closing(db_connect(DB)) as c:check_integrity(c,full=True)
        continuity(BACKUP/'shadow.db',DB)
        window,count=verify_reports(DB)
        elapsed=(datetime.fromisoformat(now['last_success_at'])-datetime.fromisoformat(accepted['last_success_at'])).total_seconds()
        print('PERIODIC STATUS',json.dumps(now,sort_keys=True),flush=True)
        print('COVERAGE',count,'reports',','.join(window),flush=True)
    print('UNIT',properties(SERVICE,'Result','ExecMainStatus','MemoryPeak','CPUUsageNSec'),flush=True)
    print(run('systemctl','list-timers','--all','--no-pager',TIMER),flush=True)
    print(run('journalctl','-u',SERVICE,'-n','12','--no-pager','-o','short-iso'),flush=True)
    require(elapsed>=240,'periodic refresh not yet observed: wait for next five-minute timer run')
    durable_json(BACKUP/'periodic-result.json',{'status':now,'elapsed_from_install_success_seconds':elapsed,'report_count':count})
    print('PERIODIC ACCEPTANCE PASS — scheduled private shadow refresh observed',flush=True)

def main():
    os.umask(0o077)
    require(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='bashnation-production-02','authoritative host root only')
    safe_dir(HERE)
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['install','rollback','verify-periodic'])
    parser.add_argument('--infrastructure-approved-shadow-v13',action='store_true')
    a=parser.parse_args()
    require(a.action!='install' or a.infrastructure_approved_shadow_v13,'explicit Infrastructure-approved operation flag required')
    with lock_file(LOCK):
        rc=load_rc()
        if a.action=='install':
            accepted_stage()
            subprocess.run([sys.executable,'-B','-m','unittest','-q'],cwd=rc,check=True,timeout=120)
            upgrade(rc)
        elif a.action=='rollback':rollback_live()
        else:verify_periodic()
if __name__=='__main__':
    try:main()
    except (RuntimeError,ValueError,OSError,sqlite3.Error,subprocess.SubprocessError,KeyError) as error:
        print('STOP:',error,file=sys.stderr);sys.exit(1)
