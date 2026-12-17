import hashlib, os, shutil, stat, sys, tempfile
from pathlib import Path
APP=Path('/opt/bnsn-player-war')
B=Path(os.environ['FAMILY_ROLLBACK'])
BASE={line.split()[1]:line.split()[0] for line in Path('BASELINE.sha256').read_text().splitlines()}
# Legacy report renderer is intentionally not replaced.
REPLACE=['player_war_intelligence.py','regular_history.py','player_war_gateway.py']
ADD='family_directory.py'
def check():
    s=APP.lstat();assert stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,'unsafe app directory'
    for n,want in BASE.items():
        p=APP/n;s=p.lstat()
        assert stat.S_ISREG(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022,'unsafe installed file '+n
        assert hashlib.sha256(p.read_bytes()).hexdigest()==want,'baseline mismatch '+n
    assert not os.path.lexists(APP/ADD),'unexpected family directory module'
def put(src,dst,owner):
    fd,tmp=tempfile.mkstemp(prefix='.family-war-',dir=dst.parent);os.close(fd)
    try:
        shutil.copyfile(src,tmp)
        if owner:
            s=owner.stat();os.chown(tmp,s.st_uid,s.st_gid);os.chmod(tmp,stat.S_IMODE(s.st_mode))
        else:os.chown(tmp,0,0);os.chmod(tmp,0o644)
        os.replace(tmp,dst)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
if sys.argv[1]=='prepare':
    check()
    for n in REPLACE:shutil.copy2(APP/n,B/n)
    lines=['#!/bin/bash','set -euo pipefail','umask 077',
           '[[ $EUID == 0 && $(hostname -s) == bashnation-production-02 ]]',
           'if [[ ${1:-} != --installer-lock-held ]]; then exec 9>/root/.bnsn-unified-war-install.lock; flock -n 9; fi']
    # Gateway first on rollback, then older engines. Keep unused additive
    # module for any in-flight process; manual cleanup not part of rollback.
    for n in reversed(REPLACE):
        lines+=[f't=$(mktemp {APP}/.family-restore.XXXXXX)',f'cp -a -- {B/n} "$t"',f'mv -fT -- "$t" {APP/n}']
    lines+=['echo "Prior Unified War files restored; unused family module retained."']
    f=B/'rollback.sh';f.write_text('\n'.join(lines)+'\n');f.chmod(0o700)
elif sys.argv[1]=='install':
    check()
    put(ADD,APP/ADD,None)
    for n in REPLACE:put(n,APP/n,APP/n)
else:raise SystemExit('unknown command')
