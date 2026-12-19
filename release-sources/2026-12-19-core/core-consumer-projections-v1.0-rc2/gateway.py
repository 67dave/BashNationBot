"""Read-only projection consumer, isolated from all canonical sources."""
import argparse, os, pwd, socket, sqlite3, struct, sys, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from projection import (NAMES,FAMILY,HOME,GEN,MAX_AGE,REPORT_CAP,EVENT_RESPONSE,Fault,check,
                        encode,decode,read_db,metadata,clock,fresh,month_et,months)
MAX_REQUEST=4096
CONSUMERS={'leadership':'bnsn-online-admin','events':'bnsn-discord'}
OPS={'leadership':{'leadership_summary'},'events':{'ledger_events','regular_coverage','cwl_season_status'}}
def error(code):return {'schema_version':1,'ok':False,'error':code,'notification_decision_eligible':False}
def request_shape(kind,r,now):
    check(isinstance(r,dict),'INVALID_REQUEST')
    check(type(r.get('schema_version')) is int and r['schema_version']==1,'UNSUPPORTED_VERSION')
    op=r.get('operation');clan=r.get('clan_tag')
    check(isinstance(op,str) and op in OPS[kind],'UNAUTHORIZED')
    check(isinstance(clan,str) and clan in (FAMILY if kind=='leadership' else (HOME,)),'UNAUTHORIZED')
    required={'schema_version','operation','clan_tag'}
    if op=='leadership_summary':
        required.add('month');check(r.get('month')==month_et(now),'PERIOD_UNAVAILABLE')
    elif op=='cwl_season_status':
        required.add('season');check(r.get('season') in months(now),'PERIOD_UNAVAILABLE')
    elif op=='ledger_events':
        check(not set(r)-required-{'after','limit','generation'},'INVALID_REQUEST')
        after=r.get('after',0);limit=r.get('limit',50);g=r.get('generation')
        check(type(after) is int and 0<=after<=2**63-1 and type(limit) is int and 1<=limit<=100,'INVALID_REQUEST')
        check('generation' not in r or (isinstance(g,str) and GEN.fullmatch(g)),'INVALID_REQUEST')
        return op,clan,''
    check(set(r)==required,'INVALID_REQUEST')
    return op,clan,r.get('month',r.get('season',''))
def query(kind,path,r,now=None):
    now=now or clock();op,clan,season=request_shape(kind,r,now)
    with read_db(path,immutable=True,seconds=3) as db:
        m=metadata(db)
        check(m.get('kind')==kind and m.get('delivery_enabled')=='false','QUERY_UNAVAILABLE')
        check(fresh(m.get('generated_at'),now),'STALE_PROJECTION')
        if kind=='events':
            check(fresh(m.get('canonical_last_success_at'),now),'STALE_CANONICAL')
            check(m.get('current_season')==months(now)[-1],'STALE_PROJECTION')
        else:check(m.get('month')==month_et(now),'STALE_PROJECTION')
        g=m['generation']
        check(GEN.fullmatch(g),'QUERY_UNAVAILABLE')
        if op=='ledger_events':
            after=r.get('after',0);limit=r.get('limit',50);token=r.get('generation')
            check(not ((after and token is None) or (token is not None and token!=g)),'CURSOR_GENERATION_MISMATCH')
            # Only valid home-scope revision sequences are resumable; no other-clan cursor.
            check(after==0 or db.execute('SELECT 1 FROM events WHERE sequence=?',(after,)).fetchone(),'CURSOR_INVALID')
            rows=db.execute('SELECT sequence,payload FROM events WHERE sequence>? ORDER BY sequence LIMIT ?',(after,limit+1)).fetchall()
            events=[decode(p) for _,p in rows[:limit]]
            check(all(e.get('clan_tag')==HOME and e.get('delivery_eligible') is False for e in events),'QUERY_UNAVAILABLE')
            result={'schema_version':1,'ok':True,'clan_tag':clan,'generation':g,
                    'events':events,'next_cursor':rows[min(len(rows),limit)-1][0] if rows else after,
                    'has_more':len(rows)>limit,'coverage':'ARCHIVED_ONLY_PARTIAL'}
        else:
            row=db.execute('SELECT payload FROM reports WHERE operation=? AND clan_tag=? AND season=?',(op,clan,season)).fetchone()
            check(row is not None,'NOT_FOUND')
            result=decode(row[0]);check(result.get('clan_tag')==clan,'QUERY_UNAVAILABLE')
            if kind=='leadership':check(result.get('month')==season,'QUERY_UNAVAILABLE')
            if op=='cwl_season_status':check(result.get('season')==season,'QUERY_UNAVAILABLE')
            result.update(ok=True,generation=g)
        result.update(contract_status='private_preview',projection_generated_at=m['generated_at'],notification_decision_eligible=False,delivery_enabled=False)
        if kind=='events':result['canonical_last_success_at']=m['canonical_last_success_at']
        return result
def wire(kind,result):
    b=encode(result).encode()+b'\n'
    cap=REPORT_CAP+1 if kind=='leadership' else EVENT_RESPONSE
    if len(b)>cap:b=encode(error('RESOURCE_LIMIT')).encode()+b'\n'
    return b
def handle(conn,kind,path,uid):
    try:
        _,peer,_=struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
        check(peer==uid,'UNAUTHORIZED')
        buf=b'';deadline=time.monotonic()+2
        while b'\n' not in buf:
            left=deadline-time.monotonic();check(left>0,'INVALID_REQUEST')
            conn.settimeout(left)
            part=conn.recv(min(4097-len(buf),4096))
            check(bool(part),'INVALID_REQUEST');buf+=part
            check(len(buf)<=MAX_REQUEST,'INVALID_REQUEST')
        raw,tail=buf.split(b'\n',1);check(not tail,'INVALID_REQUEST')
        # Exactly one request is processed; never a second frame on this connection.
        result=query(kind,path,decode(raw.decode('utf-8')))
    except Fault as e:result=error(str(e))
    except (ValueError,TypeError,UnicodeError,RecursionError,TimeoutError):result=error('INVALID_REQUEST')
    except (sqlite3.Error,OSError,KeyError,AttributeError,OverflowError):result=error('QUERY_UNAVAILABLE')
    conn.settimeout(2)
    try:conn.sendall(wire(kind,result))
    except (OSError,ValueError):pass
def main():
    p=argparse.ArgumentParser();p.add_argument('kind',choices=NAMES);a=p.parse_args()
    name,worker=NAMES[a.kind]
    expected=pwd.getpwnam(worker).pw_uid;uid=pwd.getpwnam(CONSUMERS[a.kind]).pw_uid
    check(expected!=0 and uid!=0 and os.geteuid()==expected,'WORKER_IDENTITY')
    check(Path(__file__).resolve().parent==Path('/opt')/name,'INSTALL_PATH')
    with socket.socket(fileno=0) as conn:
        handle(conn,a.kind,Path('/var/lib')/name/'active.db',uid)
if __name__=='__main__':main()
