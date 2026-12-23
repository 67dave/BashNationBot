"""Read-only home regular-war staging engine. No production installation."""
import argparse,json,sqlite3,sys,time
from pathlib import Path
from datetime import datetime,timezone
from contextlib import closing
from player_war_intelligence import normalize_war,stamp,require,HOME,tag
from war_intelligence import analyze

def reconstruct(w,clan,*,observed_state=None,war_type=None):
    require(w.get('attacksPerMember')==2,'regular attack allowance not verified')
    sides,rosters,attacks=normalize_war(w,2)
    require(clan in [s['tag'] for s in sides],'clan absent')
    analysis_war=dict(w,state=observed_state) if observed_state is not None else w
    result=analyze(analysis_war,clan,war_type=war_type)
    require(result['score_verified'],'timeline score mismatch')
    scores=[0,0]; names={t:m.get('name',t) for r in rosters for t,m in r.items()}
    for a,row in zip(attacks,result['timeline']):
        require(a['order']==row['order'],'timeline order mismatch')
        row.update(a,attacker_name=names[a['attacker_tag']],score_before=scores.copy())
        scores=[row['our_score'],row['enemy_score']]; row['score_after']=scores.copy()
    for side in ('own','opponent'):
        s=result[side]; s['attack_allowance']=w['teamSize']*2; s['unused_attack_slots']=s['attack_allowance']-s['attacks']
    result['players']=[dict(player_tag=t,name=names[t],opportunities=2,attacks_used=sum(a['attacker_tag']==t for a in attacks),missed_attacks=2-sum(a['attacker_tag']==t for a in attacks),offense=[a for a in result['timeline'] if a['attacker_tag']==t],defense=[a for a in result['timeline'] if a['defender_tag']==t]) for r,s in zip(rosters,sides) if s['tag']==clan for t in sorted(r)]
    return result

def read_history(db,limit=5):
    require(type(limit) is int and 1<=limit<=20,'invalid limit')
    db.execute('PRAGMA query_only=ON'); db.execute('BEGIN'); deadline=time.monotonic()+20
    db.set_progress_handler(lambda: int(time.monotonic()>deadline),10000)
    rows=db.execute("SELECT war_id,raw_json,updated_at FROM wars WHERE war_id LIKE ? AND state='warEnded' ORDER BY end_time DESC,war_id LIMIT ?",('Regular:'+HOME+':%',limit)).fetchall()
    result=[]; seen=set(); now=datetime.now(timezone.utc)
    for wid,raw,obs in rows:
        try:
            require(len(raw.encode())<=2*1024*1024,'oversized payload'); w=json.loads(raw)
            start,end,observed=stamp(w['startTime']),stamp(w['endTime']),stamp(obs)
            require(start<end<=observed<=now,'invalid final timing')
            identity=(tuple(sorted([w['clan']['tag'],w['opponent']['tag']])),start,end)
            require(identity not in seen,'duplicate war identity'); seen.add(identity)
            r=reconstruct(w,HOME); canonical={a['order']:a for a in r['timeline']}
            for order,attacker,defender,side,stars,destruction,duration,first,last in db.execute('SELECT attack_order,attacker_tag,defender_tag,attacker_clan,stars,destruction,duration,first_observed,last_observed FROM war_attacks WHERE war_id=?',(wid,)):
                a=canonical.get(order); require(a is not None and (attacker,defender,side,stars,destruction,duration)==tuple(a[k] for k in ('attacker_tag','defender_tag','attacker_clan','stars','destruction','duration')),'attack archive conflict')
                require(start<=stamp(first)<=stamp(last)<=now,'invalid observation timing'); a['first_observed']=first; a['last_observed']=last
            result.append(dict(war_id=wid,start_time=start.isoformat(),end_time=end.isoformat(),observed_at=observed.isoformat(),status='validated_final',analysis=r))
        except (ValueError,KeyError,TypeError,AttributeError,OverflowError) as e: result.append(dict(war_id=wid,status='unverified',reason=str(e)))
    return dict(schema_version=1,scope='home archived finalized regular wars; bounded recent selection, not career coverage',wars=result)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--db',required=True); p.add_argument('--limit',type=int,default=5); args=p.parse_args()
    with closing(sqlite3.connect(Path(args.db).resolve().as_uri()+'?mode=ro',uri=True,timeout=5)) as db: r=read_history(db,args.limit)
    out=json.dumps(r,ensure_ascii=False,allow_nan=False,indent=2); require(len(out.encode())<=16*1024*1024,'output limit'); print(out)
if __name__=='__main__': main()
