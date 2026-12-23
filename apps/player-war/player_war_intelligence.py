#!/usr/bin/env python3
"""Private archived player war facts; no Discord, network or database writes."""
import argparse, json, re, sqlite3, math, time
from datetime import datetime, timezone
from pathlib import Path
from collections import defaultdict
from contextlib import closing
import war_intelligence
VERSION='1.2-family-stage'
HOME='#YOURCLANTAG'
FAMILY=(HOME,'#FAMILYCLAN_2','#FAMILYCLAN_3','#FAMILYCLAN_4')
TAG=re.compile(r'#[A-Z0-9]{3,15}\Z')
MAX_ROWS=2000
MAX_SOURCE=64*1024*1024
MAX_OUTPUT=4*1024*1024

def require(ok,msg):
    if not ok: raise ValueError(msg)
def integer(x,lo,hi): return type(x) is int and lo<=x<=hi
def tag(x): return isinstance(x,str) and bool(TAG.fullmatch(x))
def stamp(x):
    try: d=datetime.fromisoformat(x.replace('Z','+00:00'))
    except ValueError: d=datetime.strptime(x,'%Y%m%dT%H%M%S.%fZ').replace(tzinfo=timezone.utc)
    require(d.tzinfo is not None,'timezone missing'); return d.astimezone(timezone.utc)
def pct(x): return type(x) in (int,float) and math.isfinite(x) and 0<=x<=100

def normalize_war(w,allowance):
    """Shared validation of finalized war facts, parameterized by attack allowance."""
    require(w['state']=='warEnded','not finalized')
    require(w.get('attacksPerMember',allowance)==allowance,'attack allowance mismatch')
    size=w['teamSize']; require(integer(size,1,50),'invalid team size')
    sides=[w['clan'],w['opponent']]; require(all(tag(s['tag']) for s in sides) and sides[0]['tag']!=sides[1]['tag'],'invalid sides')
    rosters=[]; orders=set(); attacks=[]
    for s in sides:
        members=s['members']; require(len(members)==size,'incomplete lineup')
        roster={m['tag']:m for m in members}; require(len(roster)==size and all(tag(t) for t in roster),'duplicate or invalid player')
        rosters.append(roster)
    require(not set(rosters[0])&set(rosters[1]),'player on both sides')
    for i,s in enumerate(sides):
        count=0; best={}
        for t,m in rosters[i].items():
            aa=m.get('attacks',[]); require(isinstance(aa,list) and len(aa)<=allowance,'invalid allowance')
            for a in aa:
                o=a['order']; d=a['defenderTag']; stars=a['stars']; destroy=a['destructionPercentage']
                require(integer(o,1,2*size*allowance) and o not in orders and a['attackerTag']==t and d in rosters[1-i],'invalid attack identity')
                require(integer(stars,0,3) and pct(destroy) and (stars==3)==(destroy==100),'invalid attack score')
                duration=a.get('duration'); require(duration is None or integer(duration,0,600),'invalid duration')
                orders.add(o); count+=1; best[d]=max(best.get(d,(0,0)),(stars,destroy))
                th=lambda m: m.get('townhallLevel',m.get('townHallLevel')) if integer(m.get('townhallLevel',m.get('townHallLevel')),1,99) else None
                attacks.append(dict(order=o,attacker_tag=t,defender_tag=d,attacker_clan=s['tag'],stars=stars,destruction=destroy,duration=duration,attacker_th=th(m),defender_th=th(rosters[1-i][d]),defender_name=rosters[1-i][d].get('name'),attacker_name=m.get('name')))
        require(type(s['attacks']) is int and count==s['attacks'],'attack count mismatch')
        require(type(s['stars']) is int and sum(x[0] for x in best.values())==s['stars'],'score mismatch')
        require(pct(s['destructionPercentage']) and abs(sum(x[1] for x in best.values())/size-s['destructionPercentage'])<=0.011,'destruction mismatch')
    require(orders==set(range(1,len(orders)+1)),'attack order gap')
    return sides,rosters,sorted(attacks,key=lambda a:a['order'])

def project(db,season,clan=HOME,player=None,name=None,deadline=None):
    require(bool(re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',season)),'invalid season')
    require(clan in FAMILY,'unsupported family clan'); require(player is None or tag(player),'invalid player tag')
    require(name is None or (isinstance(name,str) and 0<len(name)<=100),'invalid name'); require(not(player and name),'choose player tag or name')
    db.execute('PRAGMA query_only=ON'); db.execute('BEGIN')
    now=datetime.now(timezone.utc); deadline=min(deadline if deadline is not None else float('inf'),time.monotonic()+35)
    db.set_progress_handler(lambda: int(time.monotonic()>deadline),10000)
    total=0
    def read(sql,args):
        nonlocal total
        out=[]
        for i,r in enumerate(db.execute(sql,args)):
            require(time.monotonic()<deadline,'source deadline'); require(i<MAX_ROWS,'source row limit'); total+=sum(len(x.encode()) for x in r if isinstance(x,str)); require(total<=MAX_SOURCE,'source byte limit'); out.append(r)
        return out
    warnings=[]; groups=[]; war_outcomes=[]
    for gid,obs,raw in read('SELECT group_id,observed_at,raw_json FROM family_groups WHERE substr(season,1,7)=?',(season,)):
        require(time.monotonic()<deadline,'source deadline'); g=json.loads(raw)
        if clan in [c['tag'] for c in g['clans']]: groups.append((gid,obs,g))
    require(len(groups)<=1,'ambiguous archived group')
    players=defaultdict(list); names=defaultdict(set); valid=[]; rounds=[]; latest=None; expected=None; finalized=False
    if not groups: warnings.append('No matching archived family league schedule')
    else:
        gid,gobs,g=groups[0]; expected=len(g['rounds']); require(1<=expected<=15,'invalid schedule size')
        require(str(g.get('season',''))[:7]==season,'schedule season mismatch')
        all_clans={c['tag'] for c in g['clans']}; require(len(all_clans)==len(g['clans']) and all(tag(t) for t in all_clans),'invalid group clans')
        latest=stamp(gobs); require(latest<=now,'future group observation')
        rows={r[0]:r[1:] for r in read('SELECT war_tag,round_number,observed_at,raw_json FROM family_wars WHERE group_id=? AND substr(season,1,7)=?',(gid,season))}
        home=defaultdict(list)
        for wid,rnd,obs,raw in read('SELECT w.war_tag,w.round_number,w.observed_at,w.raw_json FROM cwl_wars w JOIN cwl_seasons s ON s.season_id=w.season_id WHERE substr(s.season,1,7)=? AND s.clan_tag=?',(season,clan)): home[wid].append((rnd,obs,json.loads(raw)))
        seen=set(); home_opponents=set()
        for n,r in enumerate(g['rounds'],1):
            require(time.monotonic()<deadline,'source deadline')
            ids=r.get('warTags',[]); status='unverified'; own=[]; participants=set()
            try:
                require(len(ids)==len(all_clans)//2 and len(all_clans)%2==0 and len(set(ids))==len(ids) and all(tag(t) and t!='#0' and t not in seen for t in ids),'incomplete schedule')
                seen.update(ids)
                for wid in ids:
                    require(wid in rows,'missing scheduled war')
                    rnd,obs,raw=rows[wid]; w=json.loads(raw); sides=[w['clan']['tag'],w['opponent']['tag']]
                    require(rnd==n and len(set(sides))==2 and set(sides)<=all_clans and not participants.intersection(sides),'schedule matchup mismatch')
                    participants.update(sides)
                    if clan in sides: own.append((wid,obs,w))
                require(participants==all_clans and len(own)==1,'incomplete round matchups')
                wid,obs,w=own[0]; observed=stamp(obs); require(stamp(w['startTime'])<stamp(w['endTime'])<=observed<=now,'unverified final timing')
                sides,rosters,attacks=normalize_war(w,1)
                def signature(w):
                    ss,rr,aa=normalize_war(w,1)
                    return sorted((s['tag'],s['stars'],s['destructionPercentage'],tuple(sorted(r))) for s,r in zip(ss,rr)),[tuple(a[k] for k in ('order','attacker_tag','defender_tag','attacker_clan','stars','destruction','duration')) for a in aa]
                for rn,ho,hw in home[wid]:
                    require(rn==n,'home round conflict')
                    if hw.get('state')=='warEnded': require(signature(hw)==signature(w),'home archive conflict')
                    else: require(stamp(ho)<=observed,'later nonfinal home observation')
                dedicated=read('SELECT attack_order,attacker_tag,defender_tag,attacker_clan,stars,destruction,duration FROM cwl_attacks WHERE war_tag=?',(wid,))
                canonical={a['order']:(a['attacker_tag'],a['defender_tag'],a['attacker_clan'],a['stars'],a['destruction'],a['duration']) for a in attacks}
                require(all(canonical.get(row[0])==tuple(row[1:]) for row in dedicated),'dedicated attack archive conflict')
                unified=war_intelligence.analyze(w,clan,war_type='CWL')
                outcome=unified['outcome_intelligence']
                triple_by_order={r['order']:r.get('triple_kind') for r in unified['timeline']}
                best={}
                for a in attacks:
                    kind=triple_by_order.get(a['order'])
                    a['triple_kind']=kind; a['first_clear_triple']=kind=='first_clear'; a['repeat_triple']=kind=='repeat'
                    d=a['defender_tag']; previous=best.get(d,0); a['new_stars']=max(0,a['stars']-previous); best[d]=max(previous,a['stars'])
                idx=0 if sides[0]['tag']==clan else 1; enemy=sides[1-idx]
                require(enemy['tag'] not in home_opponents,'repeated season opponent')
                home_opponents.add(enemy['tag'])
                for t,m in rosters[idx].items():
                    names[t].add(m.get('name') or t)
                    off=[a for a in attacks if a['attacker_tag']==t]; defense=[a for a in attacks if a['defender_tag']==t]
                    players[t].append(dict(round=n,lineup_state='present',war_id=wid,war_type='CWL',opponent_tag=enemy['tag'],opponent_name=enemy.get('name'),source='family_wars',observed_at=observed.isoformat(),opportunities=1,attacks_used=len(off),missed_attacks=1-len(off),attacks=off,defenses=defense))
                latest=max(latest,observed); valid.append(n); status='finalized_validated'
                war_outcomes.append(dict(round=n,war_id=wid,opponent_tag=enemy['tag'],outcome_intelligence=outcome))
            except (ValueError,KeyError,TypeError,AttributeError) as e: warnings.append(f'Round {n}: {e}')
            rounds.append(dict(round=n,status=status))
        finalized=g.get('state')=='ended' and len(valid)==expected and expected==len(all_clans)-1
        if not finalized: warnings.append('Full finalized season not established')
    selected=sorted(players)
    if player: selected=[t for t in selected if t==player]
    if name: selected=[t for t in selected if name.casefold() in {n.casefold() for n in names[t]}]
    ambiguous=bool(name and len(selected)>1); results=[]
    for t in selected:
        rr=players[t]; aa=[a for r in rr for a in r['attacks']]; triples=sum(a['stars']==3 for a in aa)
        results.append(dict(player_tag=t,observed_names=sorted(names[t]),lineup_appearances=len(rr),attack_opportunities=len(rr),attacks_used=len(aa),missed_attacks=len(rr)-len(aa),attack_stars=sum(a['stars'] for a in aa),net_new_stars=sum(a['new_stars'] for a in aa),higher_th_triples=sum(a['stars']==3 and a['attacker_th'] is not None and a['defender_th'] is not None and a['attacker_th']<a['defender_th'] for a in aa),defenses_received=sum(len(r['defenses']) for r in rr),triples=triples,first_clear_triples=sum(bool(a.get('first_clear_triple')) for a in aa),repeat_triples=sum(bool(a.get('repeat_triple')) for a in aa),unique_bases_cleared=len({a['defender_tag'] for a in aa if a['stars']==3}),triple_rate=triples/len(aa) if aa else None,average_destruction=sum(a['destruction'] for a in aa)/len(aa) if aa else None,perfect_full_season=(len(rr)==expected and triples==expected) if finalized else None,rounds=[next((r for r in rr if r['round']==entry['round']),dict(round=entry['round'],lineup_state='absent' if entry['status']=='finalized_validated' else 'unknown',opportunities=0 if entry['status']=='finalized_validated' else None,attacks_used=0 if entry['status']=='finalized_validated' else None,missed_attacks=0 if entry['status']=='finalized_validated' else None)) for entry in rounds]))
    return dict(schema_version=1,engine_version=VERSION,visibility='PRIVATE_BACKEND',war_type='CWL',season=season,clan_tag=clan,generated_at=now.isoformat(),source_observed_at=latest.isoformat() if latest else None,coverage='COMPLETE' if finalized else 'PARTIAL' if valid else 'UNAVAILABLE',expected_wars=expected,validated_finalized_wars=len(valid),season_finalized=finalized,scoring_valid=bool(valid),warnings=warnings,rounds=rounds,match_status='AMBIGUOUS' if ambiguous else 'MATCHED' if results else 'NOT_FOUND_IN_VALIDATED_WARS',war_outcomes=war_outcomes,players=results)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--db',required=True); p.add_argument('--season',required=True); p.add_argument('--clan',default=HOME); p.add_argument('--player'); p.add_argument('--name'); a=p.parse_args()
    try:
        with closing(sqlite3.connect(Path(a.db).resolve().as_uri()+'?mode=ro',uri=True,timeout=5)) as db: result=project(db,a.season,a.clan,a.player,a.name)
        out=json.dumps(result,ensure_ascii=False,allow_nan=False); require(len(out.encode())<=MAX_OUTPUT,'output limit'); print(out)
    except (ValueError,KeyError,TypeError,sqlite3.Error,AttributeError): raise SystemExit('Player war query failed validation or resource bounds')
if __name__=='__main__': main()
