"""Read-only discovery of perfect regular war achievements; no delivery."""
import hashlib,json
from regular_history import history

def detect(w):
    if w['status']!='validated_final': return []
    a=w['analysis']; clan=w['clan_tag']; own=a['own']; target=3*(own['attack_allowance']//2)
    if own['score']!=target: return []
    rows=[r for r in a['timeline'] if r['attacker_clan']==clan]
    hits=[r for r in rows if r['score_before'][0]<target and r['score_after'][0]==target]
    if len(hits)!=1 or not rows: raise ValueError('ambiguous completion')
    # Exclude end time from identity so a revised end time does not duplicate an event.
    identity=[clan,w['opponent_tag'],w['start_time']]
    out=[]
    for kind,r in [('perfect_war_completion_attack',hits[0]),('final_attack_in_perfect_war',rows[-1])]:
        key=hashlib.sha256(json.dumps([identity,kind],separators=(',',':')).encode()).hexdigest()
        out.append(dict(event_id=key,event_type=kind,war_type='REGULAR',clan_tag=clan,opponent_tag=w['opponent_tag'],start_time=w['start_time'],end_time=w['end_time'],player_tag=r['attacker_tag'],player_name=r['attacker_name'],defender_tag=r['defender_tag'],attack_order=r['order'],raw_stars=r['stars'],net_stars=r['new_stars'],score_before=r['score_before'],score_after=r['score_after'],target=target,actual_event_time=None,first_final_observed=w.get('first_final_observed'),status='validated_final',delivery_eligible=False,sources=w['sources']))
    return out

def discover(data):
    events={}; conflicts=set()
    for w in data['wars']:
        for e in detect(w):
            key=e['event_id']
            if key in events and events[key]!=e: conflicts.add(key)
            events[key]=e
    return dict(coverage=data['coverage'],warnings=data['warnings'],conflicting_event_ids=sorted(conflicts),events=[e for k,e in events.items() if k not in conflicts],unvalidated_wars=sum(w['status']!='validated_final' for w in data['wars']))
if __name__=='__main__':
    print(json.dumps(discover(history()),indent=2,allow_nan=False))
