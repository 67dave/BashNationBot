"""Install only the exact previously accepted CWL stage files. No database writes."""
import argparse, fcntl, hashlib, json, os, resource, stat, subprocess, tempfile, zipfile
from contextlib import contextmanager, ExitStack
from pathlib import Path
from datetime import datetime, timezone

HERE=Path(__file__).resolve().parent
APP=Path('/opt/bash-nation-bot')
ZIP=Path('/root/BashNation-Core-Website-Readiness-v1.0-stage-r1.zip')
ZIP_HASH='37dbbdad1b44d482453705a9e90a170865402df7ce0e0054f534541539434454'
PREFIX='website-readiness-v1.0-stage-r1/cwl/'
MAIN='bnsn_intelligence.py'
ADAPTER='cwl_season_outcome.py'
BASE='9531eef9f70b719e200ed6db6f8542da4df27c79558f410f58dbbd642ce85275'
CAND='4bbddcd8873cd0670edc692af480afcc2d015bf08fd9cde7355c0d58caa0247f'
ADAPT='2099b370cf7b514b8baeed9dbcc0fbe6a3a0a5ccbc66057cc0a5532c7e34a667'
DEPENDENCIES={
 'cwl_league_rules.py':'77f7b4741cf240ed0af923cc51505db35b0d5403d914205f8597adc8fba2db19',
 'cwl_rule_provider.py':'c1500226ebb87aae289e2a6865cd4b298f9796fb0d9afb91f0f23c5c67bae59b',
 'cwl_finalized_standings.py':'3e492c6d216c8028c5f211554565cc1e6bb587d392c7f5be3adc0d928cdec7b3'}
EXPECTED={'#YOURCLANTAG':(3,'STAYED','Master III'),'#FAMILYCLAN_2':(2,'STAYED','Champion I'),
          '#FAMILYCLAN_3':(7,'RELEGATED','Champion II'),'#FAMILYCLAN_4':(7,'RELEGATED','Master III')}
FLAGS=('scoring_valid','qualification_rules_valid','qualification_event_eligible')
UNITS=['bash-nation-bot.service','bnsn-core-wars.timer','bnsn-core-players.timer',
       'bnsn-competitive-ledger.timer','bnsn-archive-bridge.socket','bnsn-archive-projection.timer',
       'bnsn-player-war.socket','bnsn-player-war-discord.socket','bash-nation-github.timer']
LIMIT=8*1024*1024

def require(ok,reason):
    if not ok: raise RuntimeError(reason)
def sha(b): return hashlib.sha256(b).hexdigest()
def read_checked(p,h):
    st=p.lstat()
    require(stat.S_ISREG(st.st_mode) and not st.st_mode & 0o022 and st.st_size<=LIMIT,'Unsafe source '+p.name)
    b=p.read_bytes();require(sha(b)==h,'Source hash differs: '+p.name)
    return b
def payloads(path=ZIP):
    read_checked(path,ZIP_HASH)
    with zipfile.ZipFile(path) as z:
        items={}
        for name,member,expected in ((MAIN,'bnsn_intelligence.candidate.py',CAND),(ADAPTER,ADAPTER,ADAPT)):
            info=z.getinfo(PREFIX+member)
            require(info.file_size<=512*1024,'Unexpected file size')
            b=z.read(info)
            require(sha(b)==expected,'Accepted code changed')
            compile(b,name,'exec')
            items[name]=b
        require(sha(z.read(PREFIX+'bnsn_intelligence.baseline'))==BASE,'Accepted baseline changed')
        return items

def atomic(path,data,mode,uid,gid):
    fd,tmp=tempfile.mkstemp(prefix='.cwl-final-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:
            out.write(data);out.flush()
            os.fchown(out.fileno(),uid,gid);os.fchmod(out.fileno(),mode);os.fsync(out.fileno())
        os.replace(tmp,path)
        fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try: os.fsync(fd)
        finally: os.close(fd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def metadata(p):
    st=p.stat();return (stat.S_IMODE(st.st_mode),st.st_uid,st.st_gid)
def absent(p): return not p.exists() and not p.is_symlink()

def restore(app,backup):
    data=read_checked(backup/MAIN,BASE)
    live=app/MAIN; module=app/ADAPTER
    # Guard externally changed files; no destructive overwrite or removal.
    require(not live.is_symlink() and sha(live.read_bytes()) in (BASE,CAND),'Live main changed; manual reconciliation required')
    if not absent(module): read_checked(module,ADAPT)
    if sha(live.read_bytes())!=BASE: atomic(live,data,*metadata(backup/MAIN))
    require(sha(live.read_bytes())==BASE,'Rollback main checksum failed')
    if not absent(module): module.unlink()
    fd=os.open(app,os.O_RDONLY|os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)

def transaction(app,backup,files,verify):
    live=app/MAIN; module=app/ADAPTER
    read_checked(live,BASE)
    require(absent(module),'Unexpected adapter already installed')
    require(set(files)=={MAIN,ADAPTER} and sha(files[MAIN])==CAND and sha(files[ADAPTER])==ADAPT,'Unexpected payload')
    require(backup.is_dir() and not backup.is_symlink() and stat.S_IMODE(backup.stat().st_mode)==0o700,'Unsafe rollback directory')
    mode,uid,gid=metadata(live)
    old=live.read_bytes()
    require(sha(old)==BASE,'Baseline changed before backup')
    atomic(backup/MAIN,old,mode,uid,gid)
    read_checked(backup/MAIN,BASE)
    try:
        # Dependency first; main changes atomically; original ownership retained.
        atomic(module,files[ADAPTER],mode&0o666,uid,gid)
        atomic(live,files[MAIN],mode,uid,gid)
        read_checked(live,CAND);read_checked(module,ADAPT)
        result=verify()
        return result
    except BaseException:
        restore(app,backup)
        raise

def health():
    subprocess.run(['systemctl','is-active',*UNITS],check=True,timeout=15)
def platform():
    require(os.geteuid()==0 and os.uname().nodename.split('.')[0]=='bashnation-production-02','Authoritative root operator only')
    require(APP.is_dir() and not APP.is_symlink(),'Unsafe application directory')
@contextmanager
def locks():
    with ExitStack() as stack:
        for path in ('/run/lock/bash-nation-github.lock','/run/lock/bnsn-cwl-final-outcome.lock'):
            fd=stack.enter_context(open(path,'a'))
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield

def child_limits():
    resource.setrlimit(resource.RLIMIT_FSIZE,(LIMIT,LIMIT))
    resource.setrlimit(resource.RLIMIT_AS,(512*1024**2,512*1024**2))
def query(season,clan=None):
    python=APP/'.venv/bin/python'
    require(python.is_file(),'Existing Core interpreter missing')
    cmd=['nice','-n','10',str(python),'-B',str(APP/MAIN),'--season',season]
    if clan: cmd+=['--clan',clan]
    with tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as err:
        r=subprocess.run(cmd,cwd=APP,stdout=out,stderr=err,timeout=80,preexec_fn=child_limits)
        require(r.returncode==0,'Existing CLI query failed, exit '+str(r.returncode))
        out.seek(0); data=out.read(LIMIT+1)
        require(len(data)<=LIMIT,'CLI result cap')
        return json.loads(data)
def verify_common(p,season,version):
    require(p['schema_version']==1 and p['interface_version']==version and p['visibility']=='PRIVATE_BACKEND' and p['season']==season,'Contract disagreement')
    for k in FLAGS:require(type(p[k]) is bool,'Existing aggregate flag lost')
def baseline_query():
    p=query('2026-12');verify_common(p,'2026-12','0.19K-E1')
    require(set(EXPECTED)<=set(p['clans']),'Expected family scope missing')
    return {k:p[k] for k in FLAGS}

def smoke(oldflags=None):
    p=query('2026-12');verify_common(p,'2026-12','0.19K-E2')
    flags={k:p[k] for k in FLAGS}
    if oldflags is not None:require(flags==oldflags,'December aggregate flags changed')
    for k in FLAGS:require(flags[k]==(not p['issues'] and all(c.get(k) is True for c in p['clans'].values())),'Aggregate flag semantics changed')
    results=[]
    for tag,expected in EXPECTED.items():
        c=p['clans'][tag]
        require(tuple(c[k] for k in ('final_rank','outcome','next_league'))==expected,'December outcome mismatch')
        require(c['season_outcome']['basis']=='VERIFIED_SEASON_RULES_AND_FINALIZED_STANDINGS' and c['season_outcome']['next_league_observed'] is False,'Provenance changed')
        results.append({'clan_tag':tag,'final_rank':c['final_rank'],'outcome':c['outcome'],'next_league':c['next_league']})
    jan=query('2027-01');verify_common(jan,'2027-01','0.19K-E2')
    for tag in EXPECTED:
        c=jan['clans'][tag]
        require(tuple(c[k] for k in ('final_rank','outcome','next_league'))==(None,'UNKNOWN',None),'January changed: review current source')
        require((c.get('league_rules') or {}).get('status')!='VERIFIED','January rules require separate review')
    scoped=query('2026-12','#YOURCLANTAG');verify_common(scoped,'2026-12','0.19K-E2')
    require(list(scoped['clans'])==['#YOURCLANTAG'],'Scope filter failure')
    for key in ('events','states'):
        require(all(r.get('clan_tag')=='#YOURCLANTAG' for r in scoped['qualification_ledger'][key]),'Scope ledger filter failure')
    require(tuple(scoped['clans']['#YOURCLANTAG'][k] for k in ('final_rank','outcome','next_league'))==EXPECTED['#YOURCLANTAG'],'Scoped outcome disagreement')
    health()
    return dict(december=results,december_existing_flags=flags,january='UNKNOWN_UNVERIFIED',clan_filter='PASS',interface_version='0.19K-E2')

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser();p.add_argument('action',choices=['install','rollback']);p.add_argument('--approved-additive-interface',action='store_true')
    a=p.parse_args()
    platform()
    backup=HERE/'rollback'
    with locks():
        if a.action=='rollback':
            require(a.approved_additive_interface,'Explicit operator approval required')
            require(backup.is_dir() and not backup.is_symlink() and backup.stat().st_uid==0 and stat.S_IMODE(backup.stat().st_mode)==0o700,'Invalid rollback directory')
            restore(APP,backup);baseline_query();health()
            print('ROLLBACK PASS — original source restored; no service restart')
            return
        require(a.approved_additive_interface,'Explicit operator approval required')
        require(absent(backup),'Rollback directory already exists; review previous installation')
        files=payloads()
        for name,h in DEPENDENCIES.items():read_checked(APP/name,h)
        read_checked(APP/MAIN,BASE);require(absent(APP/ADAPTER),'Adapter exists')
        health()
        flags=baseline_query()
        backup.mkdir(mode=0o700)
        print('ROLLBACK LOCATION:',backup,flush=True)
        receipt=HERE/'install-receipt.json'
        require(absent(receipt),'Receipt already exists')
        def verified():
            result=smoke(flags)
            result.update(installed_at=datetime.now(timezone.utc).isoformat(),main_sha256=CAND,
                          adapter_sha256=ADAPT,original_sha256=BASE,accepted_stage_sha256=ZIP_HASH)
            atomic(receipt,(json.dumps(result,sort_keys=True,indent=2)+'\n').encode(),0o600,0,0)
            return result
        try:
            result=transaction(APP,backup,files,verified)
        except BaseException:
            if receipt.exists(): receipt.unlink()
            if sha((APP/MAIN).read_bytes())==BASE and absent(APP/ADAPTER):print('ROLLBACK VERIFIED — original source restored',flush=True)
            raise
        print('ACTUAL CORE CLI',json.dumps(result,sort_keys=True))
        print('INSTALL PASS — two files only; no schema, permissions, listener, service restart or consumer grant changes')
if __name__=='__main__':main()
