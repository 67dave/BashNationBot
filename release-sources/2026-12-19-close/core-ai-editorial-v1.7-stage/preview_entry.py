"""Persistent synthetic-only preview, never connects to a paid provider."""
import contextlib,os,pwd,socket,sqlite3,stat,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import broker as b
from entry import peer_uid

STATE=Path('/var/lib/bnsn-ai-execution-preview')
CONSUMER='bnsn-website-ai'
def bind(state,initialize=False):
    s=state.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.geteuid() or stat.S_IMODE(s.st_mode)!=0o700:raise RuntimeError('UNSAFE_PREVIEW_STATE')
    from fixture import ai,gs,models
    ai.DB_PATH=gs.DB_PATH=state/'preview.db'
    os.environ.clear()
    os.environ.update(OPENAI_API_KEY='fixture-only-not-a-provider-key',OPENAI_MODEL=models.DEFAULT_MODEL,AI_COMMENTARY_ENABLED='true',AI_MONTHLY_BUDGET='10.00',AI_DAILY_REQUEST_LIMIT='1000')
    if initialize:
        if ai.DB_PATH.exists() or ai.DB_PATH.is_symlink():raise RuntimeError('PREVIEW_ALREADY_INITIALIZED')
        with contextlib.closing(sqlite3.connect(ai.DB_PATH)) as db:db.executescript((ROOT/'fixture-schema.sql').read_text())
        gs.initialize()
        (state/'gateway.lock').touch(mode=0o600,exist_ok=False)
    else:
        st=ai.DB_PATH.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or stat.S_IMODE(st.st_mode)!=0o600:raise RuntimeError('UNSAFE_PREVIEW_DB')
    return ai,models

def build_service(state,ai,models):
    from parity import Service
    from test_parity import article,response,request
    from test_question_capacity import large_question
    allowed=[request(k) for k in ('article','rewrite','question')]+[large_question(32038),large_question(42000)]
    inputs={(r['kind'],b.encode(r['input'])) for r in allowed}
    def fake(payload):
        result={'answer':'The clan earned 30 stars.','sources':['War archive']} if payload['text']['format']['name']=='bnsn_data_answer' else article()
        return response(result)
    svc=Service(ai,models,fake,state/'gateway.lock',state/'receipts')
    class SyntheticOnly:
        def dispatch(self,r):
            if isinstance(r,dict) and r.get('operation')=='reconcile':return svc.dispatch(r)
            try:
                if (r.get('kind'),b.encode(r.get('input'))) not in inputs:return b.error('PREVIEW_SYNTHETIC_ONLY')
            except Exception:return b.error('INVALID_REQUEST')
            return svc.dispatch(r)
    return SyntheticOnly()

def main():
    os.umask(0o077)
    if len(sys.argv)!=2 or sys.argv[1] not in ('--init','--preview'):
        print('LIVE ACTIVATION EXCLUDED',file=sys.stderr);return 78
    if sys.argv[1]=='--init':
        bind(STATE,True);return 0
    uid=pwd.getpwnam(CONSUMER).pw_uid
    if uid==0:raise RuntimeError('INVALID_CONSUMER')
    with socket.socket(fileno=0) as conn:
        if peer_uid(conn)!=uid:
            conn.settimeout(2)
            try:conn.sendall(b.encode(b.error('UNAUTHORIZED')).encode()+b'\n')
            except OSError:pass
            return 0
        ai,models=bind(STATE)
        b.handle(conn,build_service(STATE,ai,models),uid)
    return 0
if __name__=='__main__':
    try:sys.exit(main())
    except Exception:
        print('PREVIEW FAILED CLOSED',file=sys.stderr);sys.exit(1)
