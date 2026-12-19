"""Socketpair preview tests on actual private stage projections, aggregate receipts only."""
import argparse, datetime as dt, hashlib, os, socket, threading
from pathlib import Path
import projection as p
import gateway as g

def exchange(kind,path,request,uid=None):
    a,b=socket.socketpair()
    with a,b:
        t=threading.Thread(target=g.handle,args=(b,kind,path,os.getuid() if uid is None else uid),daemon=True)
        t.start()
        if request is not None:a.sendall(p.encode(request).encode()+b'\n')
        a.settimeout(8)
        cap=p.REPORT_CAP+1 if kind=='leadership' else p.EVENT_RESPONSE
        with a.makefile('rb') as f:raw=f.readline(cap+1)
        t.join(8);assert not t.is_alive() and raw.endswith(b'\n') and len(raw)<=cap
        return p.decode(raw),len(raw)
def verify(kind,path):
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    now=p.clock()
    base=dict(schema_version=1,clan_tag=p.HOME)
    if kind=='leadership':
        req=dict(base,operation='leadership_summary',month=p.month_et(now));results=[]
        for clan in p.FAMILY:
            r,n=exchange(kind,path,dict(req,clan_tag=clan))
            assert r['ok'] and r['clan_tag']==clan and r['month']==p.month_et(now)
            assert r['delivery_enabled'] is False and r['notification_decision_eligible'] is False
            results.append(dict(clan_tag=clan,players=len(r['players']),bytes=n,coverage=r['coverage_status'],roster_observed_at=r['roster']['roster_observed_at']))
        denied=dict(req,clan_tag='#FAMILYCLAN_5')
    else:
        req=dict(base,operation='ledger_events',limit=50);r,n=exchange(kind,path,req)
        assert r['ok'] and r['notification_decision_eligible'] is False
        total=0;cursor=0;g0=r['generation'];types={};review=0
        while True:
            assert r['generation']==g0 and r['clan_tag']==p.HOME and r['delivery_enabled'] is False
            for e in r['events']:
                assert e['clan_tag']==p.HOME and not e['delivery_eligible'] and e['sequence']>cursor and 'sources' not in e
                cursor=e['sequence'];total+=1;review+=int(e['review_pending'] or e['war_review_pending'])
                types[e['event_type']]=types.get(e['event_type'],0)+1
            assert r['next_cursor']==cursor
            if not r['has_more']:break
            assert total<=p.MAX_EVENTS
            r,n=exchange(kind,path,dict(req,after=cursor,generation=g0))
            assert r['ok']
        different='0'*32 if g0!='0'*32 else '1'*32
        assert exchange(kind,path,dict(req,generation=different))[0]['error']=='CURSOR_GENERATION_MISMATCH'
        results=[dict(events=total,types=types,review_flagged_revisions=review,generation=g0)]
        for op,season in [('regular_coverage',None)]+[('cwl_season_status',s) for s in p.months(now)]:
            r,n=exchange(kind,path,dict(base,operation=op,**({'season':season} if season else {})))
            assert r['ok'] and r['clan_tag']==p.HOME and r['notification_decision_eligible'] is False
            results.append(dict(operation=op,season=season,bytes=n,coverage=r.get('coverage'),group_status=r.get('group_status')))
        denied=dict(req,clan_tag=p.FAMILY[1])
    assert exchange(kind,path,denied)[0]['error']=='UNAUTHORIZED'
    assert exchange(kind,path,dict(req,sql='SELECT 1'))[0]['error']=='INVALID_REQUEST'
    assert exchange(kind,path,None,uid=os.getuid()+1)[0]['error']=='UNAUTHORIZED'
    try:g.query(kind,path,req,now+dt.timedelta(seconds=901))
    except p.Fault as e:assert str(e) in ('STALE_PROJECTION','PERIOD_UNAVAILABLE')
    else:raise AssertionError('stale response accepted')
    assert hashlib.sha256(path.read_bytes()).hexdigest()==digest
    print(p.encode(dict(kind=kind,results=results,wrong_peer='PASS',cross_clan='PASS',sql='PASS',stale='PASS',read_only='PASS')))
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('kind',choices=p.NAMES);a.add_argument('path',type=Path);x=a.parse_args();verify(x.kind,x.path)
