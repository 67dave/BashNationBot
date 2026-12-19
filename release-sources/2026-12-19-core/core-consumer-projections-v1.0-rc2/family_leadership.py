"""Core-owned, read-only roster leadership projection. No API, account grant or live delivery."""
import argparse, json, sqlite3, time
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import family_directory as directory
from player_war_intelligence import FAMILY, HOME, tag
import member_activity_intelligence as activity

ENGINE='1.0-stage'
TZ=ZoneInfo('America/New_York')
ROOT=Path('/opt/bash-nation-bot/data')
MAX_ROWS=20000
MAX_RAW=2*1024*1024
MAX_BYTES=96*1024*1024
MAX_OUTPUT=4*1024*1024
ROSTER_FIELDS={'donations':'donated','donationsReceived':'received'}
PROFILE_FIELDS={'attackWins':'attack_wins','clanCapitalContributions':'capital_contributions','expLevel':'experience_gains'}
FIELDS={**ROSTER_FIELDS,**PROFILE_FIELDS}
WAR_FIELDS=('lineup_appearances','attack_opportunities','attacks_used','missed_attacks','attack_stars','net_new_stars','triples','higher_th_triples','average_destruction','defenses_received')

def require(ok,message):
    if not ok:raise ValueError(message)
def read_only(path,deadline):
    db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=3)
    db.execute('PRAGMA query_only=ON')
    # The accepted home pilot sorts retained raw profile history. Keep
    # SQLite temporary sort data in RAM rather than hitting the projection
    # worker's 20 MiB per-file ceiling. Overall process memory is still capped.
    db.execute('PRAGMA temp_store=MEMORY')
    db.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
    db.execute('BEGIN')
    return db
def date_stamp(s):return activity.stamp(s)
def dtstr(s):return activity.iso(s)
def integer(v):return type(v) is int and v>=0

class Bounded:
    def __init__(self,db,deadline):self.db=db; self.deadline=deadline;self.rows=0;self.bytes=0
    def query(self,sql,args):
        for row in self.db.execute(sql,args):
            self.rows+=1
            self.bytes+=sum(len(v.encode()) for v in row if isinstance(v,str))
            require(time.monotonic()<self.deadline and self.rows<=MAX_ROWS and self.bytes<=MAX_BYTES,'Family source bound')
            yield row

def roster_members(raw,clan):
    data=json.loads(raw)
    if isinstance(data,dict) and 'tag' in data:require(data['tag']==clan,'Roster clan mismatch')
    rows=activity.roster(data)
    require(isinstance(rows,list) and 0<len(rows)<=50,'Invalid roster count')
    found={}
    for m in rows:
        t=m.get('tag');n=m.get('name')
        require(tag(t) and t not in found and isinstance(n,str) and 0<len(n)<=100,'Invalid roster member identity')
        found[t]=m
    return found

def profile(raw,tag_value,clan):
    data=json.loads(raw)
    require(isinstance(data,dict) and data.get('tag')==tag_value,'Profile tag disagreement')
    if not isinstance(data.get('clan'),dict) or data['clan'].get('tag')!=clan:return None
    return data

def coverage(times):
    return {'retained_observations':len(times),'first':dtstr(min(times)) if times else None,'latest':dtstr(max(times)) if times else None}

def diff_intervals(samples,field,player,category,rosters,source):
    """Positive deltas only across consecutive usable observations. Missing/reset breaks.
    A known roster absence blocks a bridge; intervals remain account-level observations."""
    previous=None; compared=[]; positives=[]; resets=0; gaps=0
    for t,data in samples:
        if data is None or not integer(data.get(field)):
            previous=None; gaps+=1; continue
        v=data[field]
        if previous is not None:
            a,x=previous
            if t<=a:
                gaps+=1
            elif any(a<r<=t and player not in present for r,present in rosters):
                gaps+=1
            elif v<x:
                resets+=1
            else:
                compared.append((a,t))
                if v>x:
                    positives.append(activity.event(player,category,v-x,a,t,source,
                        f'{source}:{field}:{player}:{dtstr(t)}',scope='account_observation_clan_at_endpoints'))
        previous=(t,v)
    return compared,positives,resets,gaps

def family_activity(db,clan,month,selected,observed,now):
    """Family observations for the exact latest roster, no reads across clans by name."""
    require(clan in FAMILY and clan!=HOME,'Away family scope required')
    require(0<len(selected)<=50 and all(tag(t) for t in selected),'Roster scope')
    windows=activity.windows(month,now)
    reader=Bounded(db,time.monotonic()+20)
    roster_samples=[]; roster_history=[]; seen_snapshot=set()
    # Read only the authorized clan's observations and bound oversized JSON before retrieval.
    for ts,raw in reader.query('SELECT observed_at,CASE WHEN length(raw_json)<=? THEN raw_json END FROM roster_history WHERE clan_tag=? ORDER BY observed_at',(MAX_RAW,clan)):
        dt=date_stamp(ts)
        if dt>now: raise ValueError('Future roster observation')
        if dt>observed:continue
        require(dt not in seen_snapshot and raw is not None,'Ambiguous or oversized roster history')
        seen_snapshot.add(dt); members=roster_members(raw,clan)
        roster_samples.append((dt,{t:m for t,m in members.items() if t in selected}))
        roster_history.append((dt,set(members)))
    require(roster_samples and roster_samples[-1][0]==observed and roster_history[-1][1]==set(selected),'Latest roster source changed; retry')
    profiles=defaultdict(list); seen_profiles=set(); rejected_profile=0
    for player,ts,raw in reader.query('SELECT player_tag,observed_at,CASE WHEN length(raw_json)<=? THEN raw_json END FROM player_history WHERE clan_tag=? ORDER BY observed_at',(MAX_RAW,clan)):
        if player not in selected:continue
        dt=date_stamp(ts)
        require(dt<=now and (player,dt) not in seen_profiles and raw is not None,'Ambiguous/future/oversized profile')
        seen_profiles.add((player,dt))
        p=profile(raw,player,clan)
        if p is None:rejected_profile+=1
        # Keep only used scalar fields; don't retain full game profile.
        profiles[player].append((dt,{k:p.get(k) for k in PROFILE_FIELDS} if p is not None else None))
    upgrades=defaultdict(dict); conflicting=set(); invalid_upgrades=0
    for player,cat,village,item,old,new,lo,hi in reader.query('SELECT player_tag,category,village,item,old_level,new_level,previous_observation,detected_at FROM upgrades WHERE clan_tag=? ORDER BY detected_at',(clan,)):
        if player not in selected:continue
        if item=='Experience Level':continue
        try:
            a,b=date_stamp(lo),date_stamp(hi)
            require(a<=b<=now and integer(old) and integer(new) and new>old,'Invalid upgrade evidence')
            require(all(isinstance(x,str) and 0<len(x)<=150 for x in (cat,village,item)),'Invalid upgrade fields')
            key=(player,cat,village,item,dtstr(b))
            e=activity.event(player,'upgrade',new-old,a,b,'family_upgrades','upgrade:'+':'.join(key),item=item,item_category=cat,village=village,previous_level=old,new_level=new,scope='account_history')
            old_event=upgrades[player].get(key)
            if old_event is not None and old_event!=e:conflicting.add(key)
            upgrades[player][key]=e
        except (ValueError,TypeError,KeyError,AttributeError):invalid_upgrades+=1
    out={}
    for t in sorted(selected):
        rs=[(dt,ms.get(t)) for dt,ms in roster_samples]; ps=profiles[t]
        all_events=[]; comparisons={}; resets={}; gaps={}; cov={}; counters={}
        for k,cat in FIELDS.items():
            seq=rs if k in ROSTER_FIELDS else ps; source='family_roster_history' if k in ROSTER_FIELDS else 'family_player_history'
            values=[(dt,m[k]) for dt,m in seq if m is not None and integer(m.get(k))]
            cov[k]=coverage([dt for dt,v in values])
            counters[k]={'value':values[-1][1],'observed_at':dtstr(values[-1][0]),'source':source} if values else None
            cmp,positive,res,gap=diff_intervals(seq,k,t,cat,roster_history,source)
            comparisons[cat]=cmp;resets[cat]=res;gaps[cat]=gap;all_events+=positive
        all_events += [e for key,e in upgrades[t].items() if key not in conflicting]
        all_events.sort(key=lambda e:(date_stamp(e['interval_end']),e['evidence_key']))
        # Existing Core summarizer implements the same conservative same-day/overlap rule.
        summaries={}
        for k,(lo,hi) in windows.items():
            s=activity.summarize(all_events,lo,hi)
            comparable={cat:sum(lo<=a.date()<=b.date()<=hi for a,b in intervals) for cat,intervals in comparisons.items()}
            amounts={cat:s['observed_amounts_contained'].get(cat,0) if comparable[cat] else None for cat in comparable}
            # Upgrade observations are positive-only records: absence is never a known zero.
            amounts['upgrade']=s['observed_amounts_contained'].get('upgrade')
            gameplay_comparable=any(comparable.get(cat,0) for cat in activity.ACTIVE)
            confirmed=s['active_dates']
            summaries[k]={'start':s['start'],'end':s['end'],'comparable_intervals':comparable,
                          'observed_positive_amounts':amounts,
                          'boundary_overlap_amounts_not_included':s['boundary_overlap_amounts_not_included'],
                          'uncertain_gameplay_intervals':s['uncertain_gameplay_intervals'],
                          'confirmed_counter_change_dates':confirmed if confirmed or gameplay_comparable else None,
                          'confirmed_counter_change_days_lower_bound':len(confirmed) if confirmed or gameplay_comparable else None,
                          'progression_detection_dates':s['progression_detection_dates'] or None}
        gameplay=[e for e in all_events if e['category'] in activity.ACTIVE]
        prog=[e for e in all_events if e['category'] in ('upgrade','experience_gains')]
        out[t]={'basis':'FAMILY_RETAINED_COUNTER_INTERVALS','coverage_status':'PARTIAL',
                'roster_coverage':coverage([dt for dt,ms in roster_samples if t in ms]),
                'profile_coverage':coverage([dt for dt,p in ps if p is not None]),'field_coverage':cov,
                'latest_retained_counters':counters,'windows':summaries,'reset_intervals_excluded':resets,
                'gap_or_missing_intervals_excluded':gaps,'last_counter_gameplay_evidence':gameplay[-1] if gameplay else None,
                'last_progression_evidence':prog[-1] if prog else None,
                'active_days':None,'active_days_reason':'Counter-only observations are not equivalent to established home activity pilot; wars separate',
                'giveaway_eligibility':None}
    return out,{'roster_observations':len(roster_samples),'valid_profile_observations':sum(sum(p is not None for _,p in rows) for rows in profiles.values()),
               'profile_scope_rejected':rejected_profile,'invalid_upgrades':invalid_upgrades,'conflicting_upgrade_keys_withheld':len(conflicting),
               'scope':'LATEST_OBSERVED_ROSTER_ONLY','roster_first_observed_at':dtstr(roster_samples[0][0]),'roster_last_observed_at':dtstr(observed)}

def home_activity(db_path,clan,month,selected,now):
    with closing(read_only(db_path,time.monotonic()+30)) as db:
        # project() itself is read-only and reuses its existing home-clan evidence engine.
        result=activity.project(db,clan,month,sorted(selected),False,now)
    require(result['schema_version']==1 and result['engine_version']=='1.0.1-pilot' and result['clan_tag']==clan,'Home pilot parity')
    require({p['player_tag'] for p in result['players']}==set(selected) and all(p['in_latest_archived_roster'] is True for p in result['players']),'Home scope mismatch; retry after roster refresh')
    return {p['player_tag']:{'basis':'EXISTING_HOME_ACTIVITY_PILOT','coverage_status':result['coverage_status'],'home_pilot':p,'giveaway_eligibility':None}
             for p in result['players']},{'engine_version':result['engine_version'],'coverage_status':result['coverage_status'],
                         'war_coverage':result['war_coverage']['status'],'warning_count':len(result['warnings'])}

def summarize_war(data,clan,month,kind,selected):
    require(data['schema_version']==1 and data['clan_tag']==clan and data['season']==month and data['war_type']==kind,'War source scope mismatch')
    members={}
    for p in data['players']:
        t=p['player_tag']
        if t not in selected:continue
        require(t not in members,'Duplicate player in archive')
        row={k:p.get(k) for k in WAR_FIELDS}
        require(all(integer(row[k]) for k in ('lineup_appearances','attack_opportunities','attacks_used','missed_attacks')),'Invalid participation')
        require(row['attack_opportunities']==row['attacks_used']+row['missed_attacks'],'Participation arithmetic')
        # Latest missed lineup by logical CWL round, or existing archived REGULAR end time;
        # no attack timestamp is inferred.
        missed=[r for r in p.get('rounds' if kind=='CWL' else 'wars',[]) if integer(r.get('missed_attacks')) and r['missed_attacks']>0]
        if kind=='CWL':
            last=max(missed,key=lambda r:r['round'],default=None)
            detail={k:last.get(k) for k in ('round','war_id','opponent_tag','observed_at','missed_attacks')} if last else None
        else:
            last=max(missed,key=lambda r:date_stamp(r['end_time']),default=None)
            detail={k:last.get(k) for k in ('end_time','opponent_tag','observed_at','missed_attacks')} if last else None
        row['last_missed_archived_lineup']=detail
        row['coverage']='VALIDATED_ARCHIVED_LINEUPS_ONLY'
        members[t]=row
    meta={k:data.get(k) for k in ('coverage','validated_finalized_wars','expected_wars','season_finalized','source_observed_at')}
    meta['warning_count']=len(data.get('warnings',[]))
    meta['period_basis']='CWL_SEASON' if kind=='CWL' else 'UTC_WAR_END_MONTH'
    return members,meta

def project(root,clan,month,now=None):
    require(clan in FAMILY,'Unsupported clan')
    now=now or datetime.now(TZ)
    activity.windows(month,now)
    db_path=root/'clan.db'
    ro=directory.roster(db_path,clan)
    require(ro['roster_status'] in ('RECENT_OBSERVATION','STALE_OBSERVATION'),'No validated latest roster')
    members={p['player_tag']:p['observed_name'] for p in ro['roster_members']}
    require(len(members)==len(ro['roster_members']) and 0<len(members)<=50,'Roster bound')
    seen=date_stamp(ro['roster_observed_at'])
    # Use the existing canonical sources. No current API calls and no invented roster.
    if clan==HOME:
        a,am=home_activity(db_path,clan,month,members,now)
    else:
        with closing(read_only(root/'family/players.db',time.monotonic()+22)) as db:
            a,am=family_activity(db,clan,month,members,seen,now)
    war={}; war_meta={}
    for kind in ('CWL','REGULAR'):
        data=directory.historical(db_path,clan,kind,month,directory=root/'regular_wars')
        war[kind],war_meta[kind]=summarize_war(data,clan,month,kind,members)
    players=[{'player_tag':t,'player_name':members[t],'in_latest_observed_roster':True,
              'activity':a[t], 'war_participation':{kind:war[kind].get(t) for kind in war},
              'giveaway_eligibility':None} for t in sorted(members)]
    return {'schema_version':1,'engine_version':ENGINE,'visibility':'PRIVATE_BACKEND','clan_tag':clan,'month':month,
            'timezone':str(TZ),'generated_at':dtstr(datetime.now(TZ)),'coverage_status':'PARTIAL',
            'roster':{k:v for k,v in ro.items() if k!='roster_members'},'activity_source':am,'war_coverage':war_meta,
            'players':players,'notes':['Latest observed roster is not live membership. Current-roster only; historical participants outside roster not ranked.',
            'No claim of full collection, actual gameplay days, exact attack timestamps or inactivity. Missing personal war lineups are null.',
            'Away clan counter comparisons are account observations; no continuous membership inference. No giveaway eligibility calculation.',
            'CWL season and UTC regular-war end month differ from ET activity windows. No cross-clan name matching. Home activity uses unchanged pilot.']}

def encode(p):
    data=json.dumps(p,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()
    require(len(data)<=MAX_OUTPUT,'Response bound');return data

def main():
    p=argparse.ArgumentParser();p.add_argument('--clan',required=True);p.add_argument('--month',required=True)
    args=p.parse_args()
    print(encode(project(ROOT,args.clan,args.month)).decode())
if __name__=='__main__':main()
