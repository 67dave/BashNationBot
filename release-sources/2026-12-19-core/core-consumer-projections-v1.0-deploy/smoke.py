"""Actual stage-after-approval socket client. No private record output."""
import datetime as dt,json,os,socket,sys,time
from zoneinfo import ZoneInfo
KIND=sys.argv[1]
LEAD=KIND=='leadership'
PATH='/run/'+('bnsn-family-leadership' if LEAD else 'bnsn-competitive-events-discord')+'.sock'
CAP=4*1024**2 if LEAD else 1024**2
HOME='#YOURCLANTAG';FAMILY=(HOME,'#FAMILYCLAN_2','#FAMILYCLAN_3','#FAMILYCLAN_4')
MONTH=dt.datetime.now(ZoneInfo('America/New_York' if LEAD else 'UTC')).strftime('%Y-%m')
BASE=dict(schema_version=1,clan_tag=HOME,operation='leadership_summary' if LEAD else 'ledger_events')
if LEAD:BASE['month']=MONTH
else:BASE['limit']=50
def payload(r):return json.dumps(r,separators=(',',':')).encode()+b'\n'
def recv(s):
    with s.makefile('rb') as f:raw=f.readline(CAP+1)
    assert raw and raw.endswith(b'\n') and len(raw)<=CAP,'frame bound'
    return json.loads(raw),len(raw)
def call(req):
    for i in range(3):
        try:
            t=time.monotonic()
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(5);s.connect(PATH)
                if req is not None:s.sendall(payload(req))
                r,n=recv(s)
            time.sleep(.15);return r,n,round((time.monotonic()-t-.15)*1000,1)
        except (ConnectionRefusedError,ConnectionResetError,BrokenPipeError):
            if i==2:raise
            time.sleep(.3)
def valid(r,c):
    assert r['ok'] and r['clan_tag']==c and r['delivery_enabled'] is False and r['notification_decision_eligible'] is False
def denied(req,code):assert call(req)[0]['error']==code
def busy():
    with socket.socket(socket.AF_UNIX) as first:
        first.settimeout(5);first.connect(PATH)
        b=payload(BASE);first.sendall(b[:1]);time.sleep(.35)
        with socket.socket(socket.AF_UNIX) as second:
            second.settimeout(.45)
            try:
                second.connect(PATH);second.sendall(b);r=second.recv(4096)
                assert not r,'second connection got reply while first incomplete'
            except (ConnectionResetError,BrokenPipeError,ConnectionRefusedError,TimeoutError):pass
        first.sendall(b[1:]);r,_=recv(first);valid(r,HOME)
    time.sleep(.2)
if len(sys.argv)>2:
    assert os.geteuid()==0;denied(None,'UNAUTHORIZED');print('PASS actual wrong peer denied before frame');sys.exit()
assert os.geteuid()!=0
if LEAD:
    for c in FAMILY:
        r,n,ms=call(dict(BASE,clan_tag=c));valid(r,c);assert r['month']==MONTH and len(r['players'])<=50
        print(json.dumps(dict(clan_tag=c,players=len(r['players']),bytes=n,latency_ms=ms,coverage=r['coverage_status'])))
else:
    r,n,ms=call(BASE);valid(r,HOME);assert all(e['clan_tag']==HOME and not e['delivery_eligible'] for e in r['events'])
    print(json.dumps(dict(operation='ledger_events',page=len(r['events']),has_more=r['has_more'],bytes=n,latency_ms=ms,generation=r['generation'])))
    if r['has_more']:
        r2,n,ms=call(dict(BASE,after=r['next_cursor'],generation=r['generation']));valid(r2,HOME)
        assert all(x['sequence']>r['next_cursor'] and not x['delivery_eligible'] for x in r2['events'])
    wrong='0'*32 if r['generation']!='0'*32 else '1'*32;denied(dict(BASE,generation=wrong),'CURSOR_GENERATION_MISMATCH')
    for op,extras in [('regular_coverage',{}),('cwl_season_status',{'season':MONTH})]:
        r,n,ms=call(dict(schema_version=1,operation=op,clan_tag=HOME,**extras));valid(r,HOME)
        print(json.dumps(dict(operation=op,bytes=n,latency_ms=ms,coverage=r.get('coverage'))))
denied(dict(BASE,clan_tag='#FAMILYCLAN_5'),'UNAUTHORIZED')
denied(dict(BASE,operation='current_war'),'UNAUTHORIZED')
denied(dict(BASE,sql='SELECT 1'),'INVALID_REQUEST')
busy()
print('PASS actual scope, operation, SQL, one-concurrent-connection behavior, delivery disabled')
