"""Additive deployment of exact production-staged RC2 payload. Explicit independent approval required."""
import argparse, contextlib, fcntl, hashlib, json, os, pathlib, pwd, grp, shutil, sqlite3, stat, subprocess, sys, tempfile, time, zipfile
from datetime import datetime, timezone
Path=pathlib.Path
HERE=Path(__file__).resolve().parent
ORIGINAL=Path('/root/BashNation-Core-Consumer-Projections-v1.0-rc2.zip')
ZIP_SHA='6855ed195b40faab92e5ad8952a4a02769cce85940f374b1f509afe36d1f7f4a'
PREFIX='core-consumer-projections-v1.0-rc2/'
STAGE=Path('/root/core-projections-v1.0-rc2.e4Eupa/core-consumer-projections-v1.0-rc2/private-stage.iJE0t0')
STAGE_META={'leadership':('94fb341b4c1e4f629ea6a2c54c312940',950272),'events':('ca268f0774584a5592d033328c6253ee',98304)}
NAMES={'leadership':('bnsn-family-leadership','bnsn-leadership-reader','bnsn-online-admin'),
       'events':('bnsn-competitive-events-discord','bnsn-event-reader','bnsn-discord')}
LOCK=Path('/run/lock/bnsn-core-projections.lock')
CONF=Path('/etc/tmpfiles.d/bnsn-core-projections.conf')
CANON=Path('/var/lib/bnsn-competitive-ledger/shadow.db')
HEALTH=('bash-nation-bot.service','bnsn-core-wars.timer','bnsn-core-players.timer','bnsn-player-war.socket','bnsn-player-war-discord.socket','bnsn-competitive-ledger.timer','bnsn-archive-bridge.socket')
def require(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(data):return hashlib.sha256(data).hexdigest()
def absent(p):return not p.exists() and not p.is_symlink()
def regular(p,uid=0):
    s=p.lstat();require(stat.S_ISREG(s.st_mode) and s.st_uid==uid and not s.st_mode&0o022,'unsafe file '+str(p));return s
def read(p,limit=8*1024**2,uid=0):
    s=regular(p,uid);require(s.st_size<=limit,'file too large '+str(p));return p.read_bytes()
def names(kind):
    name,worker,consumer=NAMES[kind];return name,worker,consumer,(name+'-projection.service',name+'-projection.timer',name+'.socket',name+'@.service')
def payload(kind,path=ORIGINAL,expected=ZIP_SHA,uid=0):
    b=read(path,uid=uid);require(sha(b)==expected,'RC2 ZIP checksum mismatch')
    import io
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        member=PREFIX+'SHA256SUMS';require(z.getinfo(member).file_size<=65536,'manifest cap')
        manifest=dict((filename.removeprefix('./'),h) for h,filename in (line.split(None,1) for line in z.read(member).decode().splitlines()))
        name,_,_,units=names(kind)
        modules=['projection.py','gateway.py','LIVE-LEADERSHIP-SHA256' if kind=='leadership' else 'LIVE-EVENT-SHA256']
        if kind=='leadership':modules.append('family_leadership.py')
        selection=modules+['units/'+u for u in units]+['units/bnsn-core-projections.conf','stage_verify.py','existing_probe.py']
        files={}
        for file in selection:
            key=PREFIX+file;require(z.getinfo(key).file_size<=256*1024,'member cap')
            data=z.read(key);require(sha(data)==manifest[file],'RC2 inner file checksum mismatch '+file)
            if file.endswith('.py'):compile(data,file,'exec')
            files[file]=data
    return files
def assert_stage(kind,root=STAGE,uid=0):
    path=root/kind/'active.db';s=regular(path,uid)
    g,size=STAGE_META[kind];require(s.st_size==size and stat.S_IMODE(s.st_mode)==0o600,'returned stage database changed')
    with contextlib.closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        require(db.execute('PRAGMA quick_check').fetchall()==[('ok',)],'stage database integrity')
        m=dict(db.execute('SELECT key,value FROM meta'))
        require(m.get('generation')==g and m.get('kind')==kind and m.get('projection_version')=='1.0-rc2' and m.get('delivery_enabled')=='false','stage receipt mismatch')
        scopes=db.execute('SELECT DISTINCT clan_tag FROM reports ORDER BY clan_tag').fetchall()
        if kind=='leadership':
            require({x[0] for x in scopes}=={'#YOURCLANTAG','#FAMILYCLAN_2','#FAMILYCLAN_3','#FAMILYCLAN_4'},'stage scope')
        else:
            require(scopes==[('#YOURCLANTAG',)] and db.execute('SELECT count(*) FROM events').fetchone()[0]==57,'stage event count')
    return {'path':str(path),'sha256':sha(path.read_bytes()),'metadata':m,'bytes':size}
def call(args,timeout=30,check=True,input=None,quiet=False):
    r=subprocess.run(args,input=input,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=timeout)
    if not quiet and r.stdout:print(r.stdout.decode(errors='replace').rstrip(),flush=True)
    require(not check or r.returncode==0,'command failed: '+str(args[0])+' '+str(args[1:3]))
    return r
def health():call(['systemctl','is-active',*HEALTH])
def platform():require(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='bashnation-production-02','authoritative production root only')
def file_add(path,b,uid=0,gid=0,mode=0o644):
    require(absent(path),'refuse overwrite '+str(path))
    fd,tmp=tempfile.mkstemp(prefix='.core-preview-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(b);f.flush();os.fchown(f.fileno(),uid,gid);os.fchmod(f.fileno(),mode);os.fsync(f.fileno())
        os.link(tmp,path,follow_symlinks=False)
    finally:os.unlink(tmp)
def owned_match(p,h,uid=0):
    return sha(read(p,uid=uid))==h
def put_receipt(dir,r):
    path=dir/'receipt.json'
    fd,tmp=tempfile.mkstemp(prefix='.receipt-',dir=dir)
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(r,f,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def check_source(files,kind):
    key='LIVE-LEADERSHIP-SHA256' if kind=='leadership' else 'LIVE-EVENT-SHA256'
    for line in files[key].decode().splitlines():
        h,n=line.split(None,1);p=Path(n.strip());s=p.lstat()
        require(stat.S_ISREG(s.st_mode) and s.st_size<=2*1024**2 and sha(p.read_bytes())==h,'installed source changed '+str(p))
def canonical_modes():
    parent=CANON.parent.lstat();db=CANON.lstat()
    require(stat.S_ISDIR(parent.st_mode) and parent.st_uid==0 and stat.S_IMODE(parent.st_mode)==0o700 and stat.S_ISREG(db.st_mode) and db.st_uid==0 and stat.S_IMODE(db.st_mode)==0o600,'canonical ledger must stay root private')
    return [stat.S_IMODE(parent.st_mode),parent.st_uid,parent.st_gid,stat.S_IMODE(db.st_mode),db.st_uid,db.st_gid]
def account(name):
    p=pwd.getpwnam(name);g=grp.getgrnam(name)
    require(p.pw_uid!=0 and p.pw_gid==g.gr_gid,'unexpected consumer ID')
    return p.pw_uid,g.gr_gid
def account_absent(name):
    try:pwd.getpwnam(name)
    except KeyError:pass
    else:raise RuntimeError('worker account already exists; reconcile manually')
    try:grp.getgrnam(name)
    except KeyError:pass
    else:raise RuntimeError('worker group already exists; reconcile manually')
def preflight(kind,files):
    name,worker,consumer,units=names(kind)
    account_absent(worker);account(consumer);canonical_modes();health();check_source(files,kind)
    paths=[Path('/opt')/name,Path('/var/lib')/name,Path('/run')/(name+'.sock')]+[Path('/etc/systemd/system')/u for u in units]
    for p in paths:require(absent(p),'pre-existing path '+str(p))
    for u in units:
        for parent in ('/run/systemd/system','/usr/lib/systemd/system','/lib/systemd/system','/etc/systemd/system'):
            require(absent(Path(parent)/u),'pre-existing unit '+u)
        if not u.endswith('@.service'):
            r=call(['systemctl','show',u,'-p','LoadState','--value'],check=False,quiet=True)
            require(r.stdout.decode().strip()=='not-found','pre-existing unit '+u)
    if not absent(CONF):require(owned_match(CONF,sha(files['units/bnsn-core-projections.conf'])),'shared tmpfiles conflict')
    if not absent(LOCK):
        s=regular(LOCK);require(stat.S_IMODE(s.st_mode)==0o600 and s.st_gid==0 and s.st_nlink==1,'shared lock unsafe')
def validate_project(kind,worker,state):
    p=state/'active.db';uid,gid=account(worker);s=regular(p)
    require(stat.S_IMODE(s.st_mode)==0o640 and s.st_gid==gid and s.st_size<=20*1024**2,'projection file permissions or size')
    st=state.lstat();require(stat.S_IMODE(st.st_mode)==0o750 and st.st_uid==0 and st.st_gid==gid,'projection directory permissions')
    with contextlib.closing(sqlite3.connect(p.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        require(db.execute('PRAGMA quick_check').fetchall()==[('ok',)],'projection integrity')
        m=dict(db.execute('SELECT key,value FROM meta'))
        require(m.get('kind')==kind and m.get('projection_version')=='1.0-rc2' and m.get('delivery_enabled')=='false','projection metadata')
        age=(datetime.now(timezone.utc)-datetime.fromisoformat(m['generated_at'])).total_seconds()
        require(0<=age<900,'stale projection')
    require(sum(x.stat().st_size for x in state.iterdir())<=64*1024**2,'storage cap')
    return {'metadata':m,'bytes':s.st_size,'mode':'0640','worker_uid':uid,'worker_gid':gid}
def probe_users(files,kind):
    name,worker,consumer,units=names(kind);state=Path('/var/lib')/name
    call(['runuser','-u',worker,'--','test','-r',str(state/'active.db')])
    call(['runuser','-u',consumer,'--','test','!','-r',str(state/'active.db')])
    for f in (CANON,Path('/opt/bash-nation-bot/data/clan.db'),Path('/opt/bash-nation-bot/data/family/players.db')):
        call(['runuser','-u',worker,'--','test','!','-r',str(f)])
    call(['runuser','-u',consumer,'--','/usr/bin/python3','-B','-',kind],timeout=65,input=(HERE/'smoke.py').read_bytes())
    call(['/usr/bin/python3','-B',str(HERE/'smoke.py'),kind,'root-denied'])
    for user,op in [('bnsn-online-admin','website'),('bnsn-discord','discord')]:
        call(['runuser','-u',user,'--','/usr/bin/python3','-B','-',op],timeout=65,input=files['existing_probe.py'])
def sample_service(unit):
    start=time.monotonic()
    proc=subprocess.Popen(['systemctl','start',unit],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    peak=0;cpu=0;deadline=start+130
    while proc.poll() is None:
        if time.monotonic()>deadline:proc.kill();proc.wait();raise RuntimeError('projection service timeout')
        cg=Path('/sys/fs/cgroup/system.slice')/unit
        try:
            peak=max(peak,int((cg/'memory.current').read_text()))
            v=dict(l.split() for l in (cg/'cpu.stat').read_text().splitlines());cpu=max(cpu,int(v.get('usage_usec','0')))
        except (OSError,ValueError):pass
        time.sleep(.025)
    data=proc.communicate()[0]
    require(proc.returncode==0,'projection service failed: '+data.decode(errors='replace')[:500])
    props=call(['systemctl','show',unit,'-p','Result','-p','ExecMainStatus','-p','MemoryPeak','-p','CPUUsageNSec','-p','ExecMainExitTimestamp'],quiet=True).stdout.decode()
    require('Result=success\n' in props and 'ExecMainStatus=0\n' in props,'projection status not successful')
    return {'elapsed_seconds':round(time.monotonic()-start,3),'sampled_memory_peak_bytes':peak or None,'sampled_cpu_usec':cpu or None,'systemd':props}
def rollback(receipt_dir,r):
    name,worker,consumer,units=names(r['kind'])
    require(r['name']==name and r['original_sha256']==ZIP_SHA,'receipt mismatch')
    # Disable only names actually created by this transaction. Never touch other subsystem.
    stored=r['files'];allowed={str(Path('/opt')/name/f) for f in ('projection.py','gateway.py','family_leadership.py','LIVE-LEADERSHIP-SHA256','LIVE-EVENT-SHA256')}|{str(Path('/etc/systemd/system')/u) for u in units}
    require(set(stored)<=allowed,'invalid receipt target')
    for n in stored:
        path=Path(n)
        if not absent(path):require(owned_match(path,stored[n]),'changed file; manual rollback required '+n)
    if r.get('units_ready'):
        call(['systemctl','disable','--now',units[1],units[2]],check=False)
        call(['systemctl','stop',units[0],name+'@*.service'],check=False)
        for u in (units[0],units[1],units[2]):
            out=call(['systemctl','is-active',u],check=False,quiet=True).stdout.decode().strip()
            require(out in ('inactive','failed','unknown'),'new unit not stopped '+u)
        active=call(['systemctl','list-units','--state=active,activating,deactivating','--no-legend',name+'@*.service'],quiet=True).stdout.strip()
        require(not active,'new workers still active')
    state=Path('/var/lib')/name
    if r.get('state_created') and state.exists():
        require(state.is_dir() and not state.is_symlink() and state.stat().st_uid==0,'unsafe state rollback')
        target=state.with_name(name+'.rollback-'+receipt_dir.name)
        require(absent(target),'rollback target exists')
        state.chmod(0o700);os.chown(state,0,0);os.rename(state,target)
        r['private_state_retained']=str(target)
    for path in reversed(list(stored)):
        p=Path(path)
        if not absent(p):p.unlink()
    app=Path('/opt')/name
    if r.get('app_created') and app.exists():
        require(app.is_dir() and not app.is_symlink() and app.stat().st_uid==0,'unsafe application rollback')
        app.rmdir()
    call(['systemctl','daemon-reload'])
    r['status']='ROLLED_BACK';put_receipt(receipt_dir,r);health()
    print('ROLLBACK PASS — new worker account retained non-login; shared lock/config retained; existing services unchanged',flush=True)
def install(kind):
    files=payload(kind);stage=assert_stage(kind);preflight(kind,files)
    name,worker,consumer,units=names(kind)
    app=Path('/opt')/name;state=Path('/var/lib')/name
    before=canonical_modes()
    receipt_dir=Path(tempfile.mkdtemp(prefix='core-preview-'+kind+'-',dir='/root'))
    r={'kind':kind,'name':name,'original_sha256':ZIP_SHA,'stage':stage,'status':'IN_PROGRESS','files':{},'worker_created':False,'units_ready':False,'app_created':False,'state_created':False}
    put_receipt(receipt_dir,r);print('ROLLBACK RECEIPT:',receipt_dir,flush=True)
    try:
        call(['useradd','--system','--user-group','--no-create-home','--home-dir','/nonexistent','--shell','/usr/sbin/nologin',worker])
        r['worker_created']=True;put_receipt(receipt_dir,r)
        uid,gid=account(worker);require(pwd.getpwnam(worker).pw_shell=='/usr/sbin/nologin' and os.getgrouplist(worker,gid)==[gid],'worker identity')
        r['worker_uid']=uid;r['worker_gid']=gid;r['consumer_uid'],r['consumer_gid']=account(consumer);put_receipt(receipt_dir,r)
        app.mkdir(mode=0o755);app.chmod(0o755);r['app_created']=True;put_receipt(receipt_dir,r)
        state.mkdir(mode=0o750);os.chown(state,0,gid);state.chmod(0o750);r['state_created']=True;put_receipt(receipt_dir,r)
        for n,b in files.items():
            if n.startswith('units/') and n!='units/bnsn-core-projections.conf':dst=Path('/etc/systemd/system')/Path(n).name
            elif n in ('projection.py','gateway.py','family_leadership.py','LIVE-LEADERSHIP-SHA256','LIVE-EVENT-SHA256'):dst=app/n
            else:continue
            file_add(dst,b);r['files'][str(dst)]=sha(b);put_receipt(receipt_dir,r)
        shared=files['units/bnsn-core-projections.conf']
        if absent(CONF):file_add(CONF,shared)
        else:require(owned_match(CONF,sha(shared)),'shared config changed')
        if absent(LOCK):call(['systemd-tmpfiles','--create',str(CONF)])
        s=regular(LOCK);require(stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1 and s.st_gid==0,'shared lock unsafe')
        call(['systemd-analyze','verify',*[str(Path('/etc/systemd/system')/u) for u in units]])
        r['units_ready']=True;put_receipt(receipt_dir,r)
        call(['systemctl','daemon-reload'])
        r['initial_service']=sample_service(units[0]);r['projection']=validate_project(kind,worker,state);put_receipt(receipt_dir,r)
        print('INITIAL SERVICE',json.dumps(r['initial_service']),flush=True)
        call(['systemctl','start',units[2]])
        s=(Path('/run')/(name+'.sock')).lstat()
        require(stat.S_ISSOCK(s.st_mode) and stat.S_IMODE(s.st_mode)==0o600 and (s.st_uid,s.st_gid)==account(consumer),'socket DAC mismatch')
        probe_users(files,kind)
        require(canonical_modes()==before,'canonical mode changed');check_source(files,kind)
        call(['systemctl','enable','--now',units[1],units[2]])
        health();call(['systemctl','is-active',units[1],units[2]])
        r['status']='INITIAL_PRODUCTION_PREVIEW_ACCEPTED_PERIODIC_PENDING';put_receipt(receipt_dir,r)
        print('INSTALL PASS — restricted preview only; periodic acceptance pending; receipt:',receipt_dir,flush=True)
    except BaseException:
        try:rollback(receipt_dir,r)
        except BaseException as e:print('ROLLBACK REQUIRES MANUAL REVIEW:',receipt_dir,str(e),file=sys.stderr)
        raise
def main():
    os.umask(0o077);platform()
    p=argparse.ArgumentParser();p.add_argument('action',choices=['install','rollback','verify-stage']);p.add_argument('kind',choices=NAMES);p.add_argument('--approved-production-preview-leadership',action='store_true');p.add_argument('--approved-production-preview-events',action='store_true');p.add_argument('--rollback-new-preview',action='store_true');p.add_argument('--receipt',type=Path);a=p.parse_args()
    if a.action=='verify-stage':
        files=payload(a.kind);check_source(files,a.kind);print(json.dumps(assert_stage(a.kind)));health();return
    with open('/run/lock/bash-nation-github.lock','a') as l:
        fcntl.flock(l,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if a.action=='install':
            require((a.kind=='leadership' and a.approved_production_preview_leadership and not a.approved_production_preview_events) or (a.kind=='events' and a.approved_production_preview_events and not a.approved_production_preview_leadership),'separate Core/Infrastructure production approval required')
            install(a.kind)
        else:
            require(a.rollback_new_preview and a.receipt is not None,'rollback requires specific receipt')
            d=a.receipt.resolve();require(d.parent==Path('/root') and d.name.startswith('core-preview-'+a.kind+'-') and d.is_dir() and d.stat().st_uid==0,'invalid rollback receipt path')
            r=json.loads(read(d/'receipt.json'));require(r['kind']==a.kind,'rollback scope mismatch');rollback(d,r)
if __name__=='__main__':main()
