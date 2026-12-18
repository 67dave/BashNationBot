"""Regular-war mathematical bounds from structurally validated attack evidence."""
from fractions import Fraction
from datetime import datetime, timezone
from unified_regular import stamp, require

def bounds(raw, analysis, clan):
    size=raw['teamSize']; result={}
    for side in ('own','opponent'):
        s=analysis[side]; tag=s['tag']; best={}
        for a in analysis['timeline']:
            if a['attacker_clan']==tag:
                d=a['defender_tag']; best[d]=max(best.get(d,(0,Fraction(0))), (a['stars'],Fraction(str(a['destruction']))))
        scores=list(best.values())+[(0,Fraction(0))]*(size-len(best))
        lower=(sum(x[0] for x in scores),sum((x[1] for x in scores),Fraction(0)))
        slots=0 if raw['state']=='warEnded' else s['unused_attack_slots']
        gains=sorted([(3-x[0],100-x[1]) for x in scores],reverse=True)[:slots]
        upper=(lower[0]+sum(x[0] for x in gains),lower[1]+sum((x[1] for x in gains),Fraction(0)))
        result[side]=(lower,upper)
    a,A=result['own']; b,B=result['opponent']
    # Compare exact sums (same team size); reported rounded percentages are display only.
    cmp=lambda x,y:(x>y)-(x<y)
    def can_change(lo,hi,other_lo,other_hi):
        if lo==hi:return False
        # If intervals are strictly separated, no competitive outcome can change.
        if lo>other_hi or hi<other_lo:return False
        # A change against the other side's current score is theoretically possible.
        if cmp(lo,other_lo)!=cmp(hi,other_lo):return True
        # Other future scores may be relevant; bounds alone cannot establish reachability.
        return None
    def display(x):return {'stars':x[0],'destruction_percentage':float(x[1]/size),'destruction_sum_exact':str(x[1])}
    return dict(own_lower=display(a),own_upper=display(A),opponent_lower=display(b),opponent_upper=display(B),victory_secured=a>B,loss_unavoidable=A<b,draw_secured=a==A==b==B,own_remaining_attacks_can_change_outcome=can_change(a,A,b,B),opponent_remaining_attacks_can_change_outcome=can_change(b,B,a,A),final_result=({1:'victory',0:'draw',-1:'defeat'}[cmp(a,b)] if raw['state']=='warEnded' else None))

def achievement(analysis,clan,target,score_index=0):
    hits=[a for a in analysis['timeline'] if a['attacker_clan']==clan and a['score_before'][score_index]<target and a['score_after'][score_index]==target]
    if not hits:return None
    require(len(hits)==1,'ambiguous perfect completion')
    return attack_evidence(hits[0])

def attack_evidence(a):
    return dict(player_tag=a['attacker_tag'],player_name=a['attacker_name'],defender_tag=a['defender_tag'],attack_order=a['order'],raw_stars=a['stars'],net_stars=a['new_stars'],score_before=a['score_before'],score_after=a['score_after'])

def freshness(row,now=None,healthy_scan=True):
    now=now or datetime.now(timezone.utc); age=(now-stamp(row['observed_at'])).total_seconds()
    if not healthy_scan or age<0 or row['status'] not in ('validated_final','validated_live_observation'):return 'unknown'
    if row['state']!='inWar':return 'not_applicable'
    if now>=stamp(row['end_time']) or age>600:return 'stale'
    return 'fresh_observation_only'
