"""Isolated read-only consumer contract. Never authorizes live notifications."""
import json, os, re, socket, sqlite3, struct, time
from pathlib import Path
from contextlib import closing
from ledger import page, encode
from regular_history import CLANS
MAX_REQUEST=4096
MAX_RESPONSE=1024*1024
class Fault(Exception): pass

def unique(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ValueError('duplicate key')
        out[k]=v
    return out

def invalid_constant(v): raise ValueError('nonfinite')

def error(code): return dict(schema_version=1,contract_status='stage',ok=False,error=code)

def query(path,request,allowed,current_directory=None):
    if not isinstance(request,dict): raise Fault('INVALID_REQUEST')
    if type(request.get('schema_version')) is not int or request['schema_version']!=1: raise Fault('UNSUPPORTED_VERSION')
    op=request.get('operation'); clan=request.get('clan_tag')
    if not isinstance(clan,str) or clan not in CLANS: raise Fault('INVALID_REQUEST')
    if clan not in allowed: raise Fault('UNAUTHORIZED')
    keys={'schema_version','operation','clan_tag'}
    if op in ('competitive_events','ledger_events'): keys|={'after','limit'}
    if op=='ledger_events':keys.add('generation')
    elif op=='cwl_season_status':keys.add('season')
    elif op in ('competitive_events','war_state','current_war','indexed_current_war','regular_coverage'): pass
    else: raise Fault('INVALID_REQUEST')
    if set(request)-keys: raise Fault('INVALID_REQUEST')
    after=request.get('after',0); limit=request.get('limit',50)
    if type(after) is not int or not 0<=after<=2**63-1 or type(limit) is not int or not 1<=limit<=100: raise Fault('INVALID_REQUEST')
    if op=='cwl_season_status' and (not isinstance(request.get('season'),str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',request['season'])):raise Fault('INVALID_REQUEST')
    if op=='current_war':
        if current_directory is None: raise Fault('QUERY_UNAVAILABLE')
        from current_stage import current
        return current(current_directory,clan)
    deadline=time.monotonic()+5
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
        db.execute('PRAGMA query_only=ON'); db.set_progress_handler(lambda:int(time.monotonic()>deadline),1000); db.execute('BEGIN')
        if op in ('cwl_season_status','regular_coverage'):
            from durable import generation
            row=db.execute('SELECT payload FROM stage_reports WHERE operation=? AND clan_tag=? AND season=?',(op,clan,request.get('season',''))).fetchone()
            if not row:raise Fault('NOT_FOUND')
            result=json.loads(row[0])
            if result.get('clan_tag')!=clan or result.get('notification_decision_eligible') is not False:raise Fault('QUERY_UNAVAILABLE')
            result['generation']=generation(db)
            return result
        if op=='ledger_events':
            from durable import ledger_page
            token=request.get('generation')
            if 'generation' in request and (not isinstance(token,str) or len(token)!=32):raise Fault('INVALID_REQUEST')
            return ledger_page(db,clan,after,limit,token)
        if op=='indexed_current_war':
            if current_directory is None:raise Fault('QUERY_UNAVAILABLE')
            from durable import reconcile
            return reconcile(db,current_directory,clan)
        if op=='competitive_events':
            if after>db.execute('SELECT coalesce(max(sequence),0) FROM revisions').fetchone()[0]: raise Fault('CURSOR_INVALID')
            result=page(db,clan,after,limit)
            # Stage events cannot trigger automatic delivery, even if source flags change.
            for e in result['events']: e['delivery_eligible']=False
        else:
            # Bounded archive inspection only; not authoritative current-war selection.
            if db.execute('SELECT coalesce(sum(length(payload)),0) FROM evidence').fetchone()[0]>16*1024*1024: raise Fault('RESOURCE_LIMIT')
            rows=db.execute('SELECT payload FROM evidence ORDER BY observed_at DESC,digest LIMIT 2001').fetchall()
            if len(rows)>2000: raise Fault('RESOURCE_LIMIT')
            matching=[json.loads(p) for p, in rows]; matching=[r for r in matching if r['clan_tag']==clan and r.get('war_type','REGULAR')=='REGULAR']
            if not matching: raise Fault('NOT_FOUND')
            r=matching[0]; same=[x for x in matching if x['observed_at']==r['observed_at']]
            group=[x for x in matching if x['war_id']==r['war_id']]; finals=[x for x in group if x['state']=='warEnded']
            conflict=len({encode(x) for x in same})>1 or bool(finals and (r['state']!='warEnded' or any(x['status']!='validated_final' for x in finals) or len({x['final_signature'] for x in finals})>1))
            if conflict: raise Fault('CONFLICTING_EVIDENCE')
            r.pop('final_signature',None)
            result=dict(schema_version=1,contract_status='stage',clan_tag=clan,coverage='ARCHIVED_ONLY_PARTIAL',current_war_confirmed=False,notification_decision_eligible=False,upstream_health='unknown',freshness='unknown',archive_observation=r)
        result['ok']=True;result['coverage']='ARCHIVED_ONLY_PARTIAL';result['notification_decision_eligible']=False
        return result

def handle(conn,path,permissions,current_directory=None,operations=None):
    conn.settimeout(2)
    try:
        _,uid,_=struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,struct.calcsize('3i')))
        if uid not in permissions: raise Fault('UNAUTHORIZED')
        buf=b''; deadline=time.monotonic()+2
        while b'\n' not in buf:
            if time.monotonic()>=deadline: raise Fault('INVALID_REQUEST')
            conn.settimeout(max(.001,deadline-time.monotonic()))
            part=conn.recv(min(4097-len(buf),4096))
            if not part: raise Fault('INVALID_REQUEST')
            buf+=part
            if len(buf)>MAX_REQUEST: raise Fault('INVALID_REQUEST')
        line,tail=buf.split(b'\n',1)
        if tail: raise Fault('INVALID_REQUEST')
        request=json.loads(line.decode('utf-8'),object_pairs_hook=unique,parse_constant=invalid_constant)
        if operations is not None and (not isinstance(request,dict) or not isinstance(request.get('operation'),str) or request['operation'] not in operations):raise Fault('INVALID_REQUEST')
        result=query(path,request,permissions[uid],current_directory)
    except Fault as e: result=error(str(e))
    except (ValueError,UnicodeError,TimeoutError,RecursionError): result=error('INVALID_REQUEST')
    except (sqlite3.Error,OSError,KeyError,TypeError): result=error('QUERY_UNAVAILABLE')
    wire=(encode(result)+'\n').encode()
    if len(wire)>MAX_RESPONSE: wire=(encode(error('RESOURCE_LIMIT'))+'\n').encode()
    conn.settimeout(2)
    try: conn.sendall(wire)
    except OSError: pass

if __name__=='__main__':
    import argparse, threading
    p=argparse.ArgumentParser();p.add_argument('--stage-db',required=True);a=p.parse_args()
    path=Path(a.stage_db)
    if path.is_symlink() or path.resolve().name!='stage-live.db' or path.resolve().parent.name!='competitive-events-v1.0-live-stage':
        p.error('use existing isolated live-stage database')
    for clan in CLANS:
        for op in ('war_state','competitive_events'):
            req=dict(schema_version=1,operation=op,clan_tag=clan)
            a,b=socket.socketpair()
            with a,b:
                t=threading.Thread(target=handle,args=(b,path,{os.getuid():{clan}}));t.start()
                a.sendall((encode(req)+'\n').encode());a.settimeout(10)
                with a.makefile('rb') as f: result=json.loads(f.readline(MAX_RESPONSE+1))
                t.join()
            print(encode(dict(request=req,response=result)))
