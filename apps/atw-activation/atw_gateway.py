"""Private, one-request-per-connection Unix socket candidate. No public listener."""
import contextlib, json, os, pwd, socket, sqlite3, struct, sys, time, uuid
from pathlib import Path
from datetime import datetime, timezone
import atw_management as m
import atw_operations as a

MAX_REQUEST=4096
MAX_RESPONSE=131072
MAX_READ_SECONDS=3
SCHEMA=1
# RC2 deliberately allows no production mutation. The activation branch is
# injectable for isolated acceptance testing only.

def fail(code,retryable=False):
    return {'schema_version':SCHEMA,'ok':False,'error_code':code,'retryable':retryable}

def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d: raise ValueError('duplicate_key')
        d[k]=v
    return d

def decode(raw):
    if not raw or len(raw)>MAX_REQUEST: raise ValueError('invalid_size')
    x=json.loads(raw.decode('utf-8'),object_pairs_hook=unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('constant')))
    if not isinstance(x,dict) or type(x.get('schema_version')) is not int or x['schema_version']!=1: raise ValueError('invalid_schema')
    op=x.get('operation')
    fields={'list_registry':set(),'registry_status':{'clan_tag'},'operation_status':{'operation_id'},'ensure_independent_tracking':{'operation_id','clan_tag','reason'}}
    if not isinstance(op,str) or op not in fields or set(x)!=fields[op]|{'operation','schema_version'}: raise ValueError('invalid_operation')
    if 'clan_tag' in x: x['clan_tag']=m.canonical(x['clan_tag'])
    if 'operation_id' in x:
        if not isinstance(x['operation_id'],str) or len(x['operation_id'])!=36: raise ValueError('invalid_id')
        x['operation_id']=str(uuid.UUID(x['operation_id']))
    if 'reason' in x and x['reason']!='around_the_world': raise ValueError('invalid_reason')
    return x

def status(db,tag,now=None):
    result=m.status(db,tag)
    if result['tracking_state']=='not_registered': return result
    now=now or datetime.now(timezone.utc)
    profile=db.execute("SELECT CASE WHEN length(p.raw_json)<=1048576 THEN p.raw_json ELSE NULL END FROM latest l JOIN payloads p ON p.fingerprint=l.fingerprint WHERE l.clan_tag=? AND l.category='profile'",(tag,)).fetchone()
    result['verified_name']=None
    if profile and isinstance(profile[0],str) and len(profile[0])<=1048576:
        try:
            p=json.loads(profile[0]); name=p.get('name')
            if p.get('tag')==tag and isinstance(name,str) and 0<len(name)<=100: result['verified_name']=name
        except (ValueError,AttributeError): pass
    for cat in ('profile','currentwar','warlog'):
        item=result['categories'].setdefault(cat,{})
        observed=item.get('last_successful_observation')
        # Three missed 30-min current-war cycles or 2-hour profile/warlog cycles.
        threshold=5400 if cat=='currentwar' else 21600
        item['freshness_threshold_seconds']=threshold
        item['freshness']='unknown'
        if observed:
            try:
                age=(now-datetime.fromisoformat(observed)).total_seconds()
                if age>=0: item['freshness']='fresh' if age<=threshold else 'stale'
            except (ValueError,TypeError): pass
    return result

def dispatch(db,req,*,activation=None,operation_lookup=None):
    op=req['operation']
    if op=='list_registry':
        tags=db.execute('SELECT clan_tag FROM clans WHERE enabled=1 ORDER BY clan_tag LIMIT 101').fetchall()
        if len(tags)>100: return fail('registry_bound_exceeded')
        data=[status(db,t[0]) for t in tags]
    elif op=='registry_status': data=status(db,req['clan_tag'])
    elif op=='operation_status': data=(operation_lookup or a.lookup)(db,req['operation_id'])
    elif op=='ensure_independent_tracking':
        if activation is None: return fail('activation_disabled')
        data=activation(req)
    else: return fail('invalid_operation')
    return {'schema_version':SCHEMA,'ok':True,'operation':op,'data':data,'generated_at':a.w.now()}

def recv_request(sock):
    deadline=time.monotonic()+MAX_READ_SECONDS
    buf=bytearray()
    while True:
        remaining=deadline-time.monotonic()
        if remaining<=0: raise TimeoutError
        sock.settimeout(remaining)
        chunk=sock.recv(min(1024,MAX_REQUEST+1-len(buf)))
        if not chunk: raise ValueError('missing_newline')
        buf.extend(chunk)
        if len(buf)>MAX_REQUEST: raise ValueError('oversize')
        if b'\n' in buf:
            line,tail=bytes(buf).split(b'\n',1)
            if tail: raise ValueError('multiple_requests')
            return decode(line)

def serve(sock,allowed_uid,dbpath,*,activation=None,operation_lookup=None):
    try:
        _,uid,_=struct.unpack('3i',sock.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,struct.calcsize('3i')))
        if uid!=allowed_uid: result=fail('unauthorized')
        else:
            req=recv_request(sock)
            # All real RC2 requests use read-only SQLite. No init or migration.
            if req['operation']=='ensure_independent_tracking' and activation is not None:
                result=dispatch(None,req,activation=activation)
            else:
                with contextlib.closing(sqlite3.connect(Path(dbpath).resolve().as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
                    db.execute('PRAGMA query_only=ON')
                    deadline=time.monotonic()+5
                    db.set_progress_handler(lambda: int(time.monotonic()>deadline),1000)
                    db.execute('BEGIN')
                    result=dispatch(db,req,operation_lookup=operation_lookup)
    except (ValueError,TypeError,UnicodeError,RecursionError): result=fail('invalid_request')
    except (TimeoutError,socket.timeout): result=fail('request_timeout',True)
    except sqlite3.Error: result=fail('database_unavailable',True)
    except a.VerificationError as exc: result=fail(exc.code,exc.retryable)
    except Exception: result=fail('internal_error',True)
    raw=json.dumps(result,ensure_ascii=True,separators=(',',':')).encode()+b'\n'
    if len(raw)>MAX_RESPONSE: raw=json.dumps(fail('response_too_large')).encode()+b'\n'
    try:
        sock.settimeout(3); sock.sendall(raw)
    except OSError: pass

def main():
    # Accept=yes systemd socket supplies an already-connected fd as stdin.
    # No CLI override of peer identity, paths, or activation gate.
    uid=pwd.getpwnam('bnsn-online-admin').pw_uid
    with socket.socket(fileno=os.dup(0)) as s:
        serve(s,uid,a.DB)
if __name__=='__main__': main()
