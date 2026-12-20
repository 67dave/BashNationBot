"""Process-per-connection candidate. Live mode is intentionally disabled."""
import argparse, contextlib, json, os, socket, sqlite3, stat, struct, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import broker as b

def peer_uid(conn):
    return struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[1]

def fixture_path(path):
    p=Path(path).resolve(strict=True);s=p.stat()
    # Only private scratch fixture under dedicated mkdtemp prefix. Never canonical paths.
    if p.name!='private' or p.parent.parent!=Path('/tmp') or not p.parent.name.startswith('bnsn-ai-gateway-stage-') or not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o077 or Path(path).is_symlink():
        raise RuntimeError('UNSAFE_FIXTURE_PATH')
    return p

def fixture_bind(path,initialize=False):
    # Never import installed Core modules or source outside this release.
    from fixture import ai,gs,models
    p=fixture_path(path)
    ai.DB_PATH=gs.DB_PATH=p/'clan.db'
    os.environ.clear()
    os.environ.update(OPENAI_API_KEY='fixture-only-not-a-provider-key',OPENAI_MODEL=models.DEFAULT_MODEL,AI_COMMENTARY_ENABLED='true',AI_MONTHLY_BUDGET='10.00',AI_DAILY_REQUEST_LIMIT='10')
    if initialize:
        if ai.DB_PATH.exists():raise RuntimeError('FIXTURE_EXISTS')
        with contextlib.closing(sqlite3.connect(ai.DB_PATH)) as db:
            db.executescript((ROOT/'fixture-schema.sql').read_text())
        gs.initialize()
        (p/'gateway.lock').touch(mode=0o600,exist_ok=False)
    else:
        if not ai.DB_PATH.is_file() or ai.DB_PATH.is_symlink():raise RuntimeError('FIXTURE_MISSING')
    return p,ai,models

def fixture_provider(payload):
    from test_parity import article,response
    # A fake transport result, deterministic and no network access.
    return response(article())

def main():
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--fixture-init',action='store_true')
    group.add_argument('--fixture-connection',action='store_true')
    group.add_argument('--live',action='store_true')
    parser.add_argument('--fixture-dir');parser.add_argument('--peer-uid',type=int)
    a=parser.parse_args();os.umask(0o077)
    if a.live:
        # Design approval only. Production transport cannot be reached through this entrypoint.
        print('LIVE ACTIVATION EXCLUDED FROM THIS RELEASE',file=sys.stderr)
        return 78
    if a.fixture_init:
        fixture_bind(a.fixture_dir,True);return 0
    if a.peer_uid is None or a.peer_uid<0:raise RuntimeError('PEER_UID_REQUIRED')
    with socket.socket(fileno=0) as conn:
        # Authenticate before importing accounting code, opening DB or reading frame.
        if peer_uid(conn)!=a.peer_uid:
            conn.settimeout(2)
            try:conn.sendall(b.encode(b.error('UNAUTHORIZED')).encode()+b'\n')
            except OSError:pass
            return 0
        p,ai,models=fixture_bind(a.fixture_dir)
        from parity import Service
        svc=Service(ai,models,fixture_provider,p/'gateway.lock',p/'receipts')
        b.handle(conn,svc,a.peer_uid)
    return 0
if __name__=='__main__':
    try:sys.exit(main())
    except Exception:
        print('GATEWAY FIXTURE FAILED CLOSED',file=sys.stderr);sys.exit(1)
