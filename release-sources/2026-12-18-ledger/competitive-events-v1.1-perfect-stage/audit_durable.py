"""Read-only socketpair acceptance; no listeners or consumer grants."""
import argparse,json,os,socket,threading
from pathlib import Path
from collections import Counter
from gateway_stage import handle,MAX_RESPONSE
from ledger import encode
from regular_history import CLANS,ROOT
def exchange(path,request):
    a,b=socket.socketpair()
    with a,b:
        t=threading.Thread(target=handle,args=(b,path,{os.getuid():{request['clan_tag']}},ROOT/'regular_wars'));t.start()
        a.sendall((encode(request)+'\n').encode());a.settimeout(10)
        with a.makefile('rb') as f:r=json.loads(f.readline(MAX_RESPONSE+1))
        t.join(5);assert not t.is_alive()
    return r
def main():
    p=argparse.ArgumentParser();p.add_argument('--stage-db',required=True);a=p.parse_args();path=Path(a.stage_db).resolve()
    assert path.parent==Path(__file__).resolve().parent and path.name=='stage-durable.db'
    for c in CLANS:
        req=dict(schema_version=1,operation='ledger_events',clan_tag=c,limit=25)
        gen=None;after=0;events=[]
        for _ in range(100):
            r=exchange(path,req);assert r['ok'] and not r['notification_decision_eligible'],r
            gen=r['generation'];events.extend(r['events']);after=r['next_cursor']
            assert all(not e['delivery_eligible'] for e in r['events'])
            if not r['has_more']:break
            req.update(after=after,generation=gen)
        else:raise RuntimeError('pagination bound')
        wrong=exchange(path,dict(req,after=after,generation='0'*32))
        assert wrong['error']=='CURSOR_GENERATION_MISMATCH'
        current=exchange(path,dict(schema_version=1,operation='indexed_current_war',clan_tag=c))
        assert current['ok'] and not current['notification_decision_eligible']
        print(encode(dict(clan_tag=c,generation=gen,revisions=len(events),event_types=dict(Counter(e['event_type'] for e in events)),pending_review=sum(bool(e['review_pending'] or e['war_review_pending']) for e in events),cursor_generation_rejection='PASS',current={k:current.get(k) for k in ('state','observed_state','freshness','upstream_health','index_reconciliation','current_state_confirmed','notification_decision_eligible')},schedule_revision_count=(current.get('war') or {}).get('schedule_revision_count'))))
if __name__=='__main__':main()
