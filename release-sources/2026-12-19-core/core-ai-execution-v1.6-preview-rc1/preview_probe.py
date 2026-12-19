"""Authorized synthetic requests and reconciliation; no user data."""
import json,os,socket,sys,uuid,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_parity import request
from test_question_capacity import large_question
PATH='/run/bnsn-ai-execution-website.sock'
def once(r):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(15);s.connect(PATH)
        if r is not None:s.sendall(json.dumps(r,ensure_ascii=False).encode()+b'\n')
        with s.makefile('rb') as f:raw=f.readline(32769)
        if not raw:raise ConnectionResetError('no frame')
        assert raw.endswith(b'\n') and len(raw)<=32768
        v=json.loads(raw);assert v['contract_status']=='stage' and v['paid_provider_calls_authorized'] is False
        return v
def query(r):
    for attempt in range(6):
        try:return once(r)
        except (ConnectionResetError,ConnectionRefusedError,BrokenPipeError):
            if attempt==5:raise
            time.sleep(.2*(attempt+1))
if sys.argv[1]=='deny':
    assert query(None)['error']=='UNAUTHORIZED'
    print('WRONG PEER PASS')
elif sys.argv[1]=='dac':
    try:query(None)
    except PermissionError:print('DAC DENIAL PASS');sys.exit(0)
    raise AssertionError('DAC unexpectedly allowed')
else:
    for r in [request('article'),request('rewrite'),large_question(32038)]:
        r['request_id']=uuid.uuid4().hex
        v=query(r);assert v['ok'],v.get('error')
        replay=query(r);assert replay['ok'] and replay['replayed'] and replay['generation_id']==v['generation_id']
        rec=query({'schema_version':1,'operation':'reconcile','request_id':r['request_id']})
        assert rec['ok'] and rec['state']=='ACCEPTED' and rec['attempt_count']==1
        print(json.dumps({'kind':r['kind'],'id':r['request_id'],'generation_id':v['generation_id'],'replay':'PASS','reconcile':'PASS'}))
    bad=request('question');bad['request_id']=uuid.uuid4().hex;bad['input']['question']='Not an approved synthetic fixture'
    assert query(bad)['error']=='PREVIEW_SYNTHETIC_ONLY'
    print('SYNTHETIC SCOPE PASS')
