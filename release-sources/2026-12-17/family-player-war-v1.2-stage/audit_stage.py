"""Exercise candidate through peer-authenticated socketpairs, never installed socket."""
import socket, threading, os, json, time
from player_war_gateway import serve,encode,DB
from player_war_intelligence import FAMILY,MAX_OUTPUT

def exchange(request):
    a,b=socket.socketpair()
    with a,b:
        t=threading.Thread(target=serve,args=(a,os.getuid(),DB));t.start()
        b.settimeout(48);b.sendall(encode(request));b.shutdown(socket.SHUT_WR)
        try:
            with b.makefile('rb') as f:reply=json.loads(f.readline(MAX_OUTPUT+1))
        finally:t.join(5)
    return reply

def call(clan,op,**kw):
    req=dict(schema_version=1,operation=op,clan_tag=clan,**kw)
    start=time.monotonic();r=exchange(req)
    return r,round(time.monotonic()-start,3)

def main():
    failures=0
    for clan in FAMILY:
        r,elapsed=call(clan,'current_roster')
        x=r.get('result',{})
        print(json.dumps(dict(clan=clan,operation='current_roster',ok=r['ok'],error=r.get('error'),roster_status=x.get('roster_status'),observed_at=x.get('roster_observed_at'),members=len(x.get('roster_members',[])),seconds=elapsed)),flush=True)
        failures+=not r['ok']
        for kind in ('CWL','REGULAR'):
            r,elapsed=call(clan,'season_list',war_type=kind);x=r.get('result',{})
            print(json.dumps(dict(clan=clan,war_type=kind,operation='season_list',ok=r['ok'],error=r.get('error'),seasons=x.get('seasons'),latest_validated_season=x.get('latest_validated_season'),war_log_public=x.get('war_log_public'),warnings=x.get('warnings'),seconds=elapsed)),flush=True)
            failures+=not r['ok']
            month=x.get('latest_validated_season')
            if not month:
                print(json.dumps(dict(clan=clan,war_type=kind,operation='history_acceptance',status='NO_VALIDATED_SEASON_OR_QUERY_UNAVAILABLE')),flush=True)
                continue
            r,elapsed=call(clan,'player_directory',war_type=kind,season=month);x=r.get('result',{})
            tags=[p['player_tag'] for p in x.get('players',[]) if p['historical_participation'] is True]
            print(json.dumps(dict(clan=clan,war_type=kind,season=month,operation='player_directory',ok=r['ok'],error=r.get('error'),historical_participants=len(tags),directory_members=len(x.get('players',[])),coverage=x.get('coverage'),validated_finalized_wars=x.get('validated_finalized_wars'),seconds=elapsed)),flush=True)
            failures+=not r['ok']
            if not tags:
                print(json.dumps(dict(clan=clan,war_type=kind,operation='history_acceptance',status='NO_VALIDATED_PARTICIPANT')),flush=True);failures+=1;continue
            # Deterministic representative tag rather than exposing the whole directory.
            r,elapsed=call(clan,'player_history',war_type=kind,season=month,player_tag=tags[0]);x=r.get('result',{});p=x.get('players',[{}])[0] if x.get('players') else {}
            matched=r['ok'] and x.get('clan_tag')==clan and x.get('match_status')=='MATCHED' and p.get('player_tag')==tags[0]
            print(json.dumps(dict(clan=clan,war_type=kind,season=month,operation='player_history',ok=r['ok'],error=r.get('error'),matched=matched,coverage=x.get('coverage'),player_tag=tags[0],appearances=p.get('lineup_appearances'),attacks=p.get('attacks_used'),stars=p.get('attack_stars'),missed=p.get('missed_attacks'),seconds=elapsed)),flush=True)
            failures+=not matched
    print('AUDIT QUERY FAILURES:',failures,flush=True)
    return bool(failures)
if __name__=='__main__':raise SystemExit(main())
