#!/usr/bin/env python3
"""Private, read-only home-clan member activity projection. No network or writes."""
import argparse
import calendar
import json
import re
import sqlite3
from collections import defaultdict, Counter
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

VERSION = '1.0.1-pilot'
TZ = ZoneInfo('America/New_York')
ACTIVE = frozenset(('war_attack','attack_wins','donated','received','capital_contributions'))
MAX_ROWS = 100000
MAX_BYTES = 4 * 1024 * 1024
TAG = re.compile(r'^#[A-Z0-9]{3,15}$')

def stamp(s):
    if not isinstance(s, str): raise ValueError('missing timestamp')
    try: d = datetime.fromisoformat(s.replace('Z','+00:00'))
    except ValueError: d = datetime.strptime(s,'%Y%m%dT%H%M%S.%fZ').replace(tzinfo=timezone.utc)
    if d.tzinfo is None: raise ValueError('timestamp has no timezone')
    return d.astimezone(TZ)

def iso(d): return d.isoformat()
def integer(x): return type(x) is int and x >= 0

def read(db, sql, args=()):
    cur = db.execute(sql,args)
    for i,row in enumerate(cur):
        if i >= MAX_ROWS: raise ValueError('source row limit exceeded; narrower source required')
        yield row

def roster(raw):
    if isinstance(raw,list): return raw
    for key in ('items','memberList','members'):
        if isinstance(raw.get(key),list): return raw[key]
    raise ValueError('unsupported roster format')

def event(tag,cat,amount,lo,hi,source,key,**extra):
    if lo > hi or not integer(amount) or amount == 0: raise ValueError('invalid evidence interval or amount')
    return dict(player_tag=tag,category=cat,amount=amount,interval_start=iso(lo),interval_end=iso(hi),activity_date=lo.date().isoformat() if lo.date()==hi.date() else None,certainty='same_day' if lo.date()==hi.date() else 'cross_day',source=source,evidence_key=key,**extra)

def windows(month,now):
    if not re.fullmatch(r'\d{4}-\d{2}',month): raise ValueError('month must be YYYY-MM')
    first=date.fromisoformat(month+'-01')
    last=first.replace(day=calendar.monthrange(first.year,first.month)[1])
    today=now.date()
    if first>today: raise ValueError('future month not supported')
    return {'month':(first,min(last,today)), 'rolling_7':(today-timedelta(days=6),today), 'rolling_30':(today-timedelta(days=29),today)}

def summarize(events,lo,hi):
    days=set(); counts=Counter(); uncertain=Counter(); overlapping=Counter(); progression=set()
    for e in events:
        a=stamp(e['interval_start']).date(); b=stamp(e['interval_end']).date(); cat=e['category']
        if a>hi or b<lo: continue
        if lo<=a and b<=hi: counts[cat]+=e['amount']
        else: overlapping[cat]+=e['amount']
        if cat in ACTIVE:
            if a==b: days.add(a)
            else: uncertain[cat]+=1
        elif cat in ('upgrade','experience_gains'): progression.add(b) if b<=hi else None
    longest=run=0; prev=None
    for d in sorted(days):
        run=run+1 if prev is not None and d-prev==timedelta(days=1) else 1
        longest=max(longest,run); prev=d
    return dict(start=str(lo),end=str(hi),active_days=len(days),active_dates=[str(d) for d in sorted(days)],longest_confirmed_streak=longest,observed_amounts_contained=dict(counts),boundary_overlap_amounts_not_included=dict(overlapping),uncertain_gameplay_intervals=dict(uncertain),progression_detection_dates=[str(d) for d in sorted(progression)])

def war_data(db,clan,selected,now):
    """Canonical war identity: actual CWL tag, or regular-war id. Reconcile archives."""
    sources=(('wars','war_id','updated_at'),('war_observations','war_id','observed_at'),('cwl_wars','war_tag','observed_at'),('cwl_war_observations','war_tag','observed_at'),('family_wars','war_tag','observed_at'),('family_war_history','war_tag','observed_at'))
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    groups=defaultdict(list); warnings=[]; invalid=set(); identity_ids=defaultdict(set); retained_bytes=0
    for table,idcol,tcol in sources:
        if table not in tables: warnings.append('missing source '+table); continue
        for wid,ts,raw in read(db,f'SELECT {idcol},{tcol},raw_json FROM {table}'):
            try:
                w=json.loads(raw); sides=[w.get('clan',{}),w.get('opponent',{})]
                if clan not in [s.get('tag') for s in sides]: continue
                if not isinstance(wid,str) or not (TAG.fullmatch(wid) or wid.startswith('Regular:')): raise ValueError('unrecognized war id')
                own=next(s for s in sides if s.get('tag')==clan); enemy=next(s for s in sides if s.get('tag')!=clan)
                start=stamp(w['startTime']); end=stamp(w['endTime']); observed=stamp(ts)
                if start>=end or observed>now or not enemy.get('tag'): raise ValueError('invalid war timing/identity')
                identity=(start,end,enemy['tag']); identity_ids[identity].add(wid)
                retained_bytes+=len(raw.encode())
                if retained_bytes>32*1024*1024: raise RuntimeError('home-war source exceeds pilot memory bound')
                groups[wid].append((observed,table,w,own,enemy,start,end))
            except (ValueError,TypeError,KeyError,AttributeError,StopIteration) as exc:
                invalid.add(wid); warnings.append(f'{table}: invalid observation {wid}')
    for ids in identity_ids.values():
        if len(ids)>1:
            invalid.update(ids); warnings.append('ambiguous duplicate war identifiers; withheld: '+','.join(sorted(ids)))
    events=[]; participation=defaultdict(list); archive_attacks={}; valid_wars=0
    dedicated=defaultdict(dict)
    for table,ident in (('cwl_attacks','war_tag'),('war_attacks','war_id')):
        if table not in tables: warnings.append('missing source '+table); continue
        for wid,order,tag,defender,stars,destroy in read(db,f'SELECT {ident},attack_order,attacker_tag,defender_tag,stars,destruction FROM {table} WHERE attacker_clan=?',(clan,)):
            sig=(tag,defender,stars,destroy)
            if order in dedicated[wid] and dedicated[wid][order]!=sig: invalid.add(wid); warnings.append('conflicting dedicated attack '+wid)
            dedicated[wid][order]=sig
    for wid,rows in sorted(groups.items()):
        if wid in invalid: continue
        rows.sort(key=lambda r:(r[0],r[1]))
        identities={(r[5],r[6],r[4]['tag']) for r in rows}
        finals=[r for r in rows if r[2].get('state')=='warEnded']
        if len({r[4]['tag'] for r in rows})!=1:
            warnings.append('conflicting war identity '+wid); continue
        if not TAG.fullmatch(wid) and len(identities)!=1:
            warnings.append('conflicting regular war identity '+wid); continue
        # CWL tags remain stable when the API revises preparation/battle schedules.
        # Final schedules must agree; preparation start changes are allowed, but
        # conflicting battle starts are withheld rather than inventing intervals.
        if len({(r[5],r[6]) for r in finals})>1:
            warnings.append('conflicting finalized war schedule '+wid); continue
        observed,table,w,own,enemy,start,end=(finals or rows)[-1]
        if any(r[5]!=start for r in rows if r[2].get('state') in ('inWar','warEnded')):
            warnings.append('conflicting battle start '+wid); continue
        allowed=1 if TAG.fullmatch(wid) else w.get('attacksPerMember')
        if not integer(allowed) or allowed<1 or allowed>2: warnings.append('unverified attack allowance '+wid); continue
        seen={}; previous=None; final=None; bad=False; last_orders=set(); signature={}; battle_roster=None
        for obs,src,war,side,opp,s,e in rows:
            try:
                members=side.get('members',[]); roster_tags=[m['tag'] for m in members]
                if len(set(roster_tags))!=len(roster_tags): raise ValueError('duplicate member')
                size=war.get('teamSize'); total=side.get('attacks')
                attacks={}
                for m in members:
                    aa=m.get('attacks',[])
                    if not isinstance(aa,list) or len(aa)>allowed: raise ValueError('invalid attacks')
                    for a in aa:
                        order=a['order']; sig=(m['tag'],a['defenderTag'],a['stars'],a['destructionPercentage'])
                        if not integer(order) or order<1 or order in attacks or a.get('attackerTag',m['tag'])!=m['tag'] or not integer(a['stars']) or a['stars']>3 or not isinstance(a['destructionPercentage'],(int,float)) or not 0<=a['destructionPercentage']<=100: raise ValueError('invalid attack')
                        if order in signature and signature[order]!=sig: raise ValueError('conflicting attack')
                        signature[order]=sig; attacks[order]=sig
                complete_snapshot=integer(size) and size>0 and len(members)==size and integer(total) and total==len(attacks)
                if not complete_snapshot:
                    warnings.append('incomplete snapshot; absence not used '+wid)
                    if war.get('state')=='warEnded': final=None
                    continue
                if war.get('state') in ('inWar','warEnded'):
                    if battle_roster is not None and battle_roster!=set(roster_tags): raise ValueError('battle roster changed')
                    battle_roster=set(roster_tags)
                if not last_orders.issubset(attacks): raise ValueError('attack disappeared')
                last_orders=set(attacks)
                if attacks and obs<start: raise ValueError('attack before war')
                for order,sig in attacks.items():
                    if order not in seen:
                        lower=max(start,previous) if previous is not None else start
                        upper=min(obs,end)
                        if lower>upper: raise ValueError('impossible attack interval')
                        seen[order]=(sig,lower,upper,obs,src)
                if war.get('state')=='warEnded':
                    size=war.get('teamSize'); total=side.get('attacks')
                    complete=(integer(size) and size>0 and len(members)==size and integer(total) and total==len(attacks) and obs>=e)
                    if complete: final=(members,attacks,obs,src)
                    else: warnings.append('incomplete finalized roster/attack count '+wid)
                elif final is not None: raise ValueError('war regressed after final')
                # Preparation provides no tighter lower bound than battle start.
                previous=obs
            except (ValueError,KeyError,TypeError,AttributeError): bad=True; break
        if bad: warnings.append('inconsistent war observations; withheld '+wid); continue
        if any(order not in seen or seen[order][0]!=sig for order,sig in dedicated.get(wid,{}).items()):
            warnings.append('dedicated attack mismatch; war withheld '+wid); continue
        if not seen and final is None: continue
        valid_wars+=1
        for order,(sig,lower,upper,obs,src) in seen.items():
            tag,defender,stars,destroy=sig; archive_attacks[(wid,order)]=tag
            if tag in selected:
                events.append(event(tag,'war_attack',1,lower,upper,src,f'war:{wid}:{order}',war_id=wid,attack_order=order,stars=stars,destruction=destroy,first_observed_at=iso(obs),war_type='CWL' if TAG.fullmatch(wid) else 'REGULAR'))
        if final:
            members,attacks,obs,src=final; by=Counter(a[0] for a in attacks.values())
            for m in members:
                if m['tag'] in selected:
                    participation[m['tag']].append(dict(player_tag=m['tag'],war_id=wid,war_type='CWL' if TAG.fullmatch(wid) else 'REGULAR',war_end=iso(end),opportunities=allowed,attacks_used=by[m['tag']],missed_attacks=allowed-by[m['tag']],source=src,observed_at=iso(obs)))
    # Dedicated tables are independent checks, never added as duplicate evidence.
    for table,ident in (('cwl_attacks','war_tag'),('war_attacks','war_id')):
        if table not in tables: warnings.append('missing source '+table); continue
        for wid,order,tag,owner in read(db,f'SELECT {ident},attack_order,attacker_tag,attacker_clan FROM {table} WHERE attacker_clan=?',(clan,)):
            if archive_attacks.get((wid,order))!=tag: warnings.append(f'{table}: attack not reconciled {wid}/{order}')
    return events,participation,dict(status='PARTIAL' if warnings else 'ARCHIVED_ONLY',validated_wars=valid_wars,source_warnings=sorted(set(warnings))[:100],warning_count=len(set(warnings)),finalized_participation_is_not_complete_schedule=True)

def project(db,clan,month,requested,details,now):
    if not TAG.fullmatch(clan): raise ValueError('invalid clan tag')
    w=windows(month,now)
    roster_rows=list(read(db,'SELECT clan_tag,observed_at,raw_json FROM clan_roster_history ORDER BY observed_at'))
    if {r[0] for r in roster_rows}!={clan}: raise ValueError('pilot requires exactly one archived home clan matching --clan')
    names={}; coverage=defaultdict(lambda:defaultdict(list)); counters=defaultdict(dict); latest={}; latest_stamp=None
    for _,ts,raw in roster_rows:
        dt=stamp(ts)
        if dt>now: raise ValueError('future roster observation')
        members=roster(json.loads(raw)); latest={m['tag']:m.get('name',m['tag']) for m in members}; latest_stamp=dt
        for m in members:
            t=m['tag']; names[t]=m.get('name',t)
            coverage[t]['roster'].append(dt)
            for field in ('donations','donationsReceived'):
                if integer(m.get(field)):
                    coverage[t][field].append(dt); counters[t][field]=dict(value=m[field],observed_at=iso(dt),source='clan_roster_history')
    selected=set(requested or latest)
    if not selected or len(selected)>50 or not selected<=names.keys(): raise ValueError('unknown historical home-roster player or selection exceeds 50')
    if details and len(selected)>5: raise ValueError('--details supports at most five players')
    events=defaultdict(list); warnings=[]; legacy_war_keys=set()
    for row in read(db,'SELECT evidence_key,player_tag,category,amount,interval_start,interval_end,activity_date,certainty FROM activity_evidence'):
        key,t,cat,amount,a,b,day,certainty=row
        if t not in selected: continue
        if cat=='war_attack':
            legacy_war_keys.add((t,key)); continue
        try:
            if cat not in ACTIVE and cat!='experience_gains': raise ValueError('unknown category')
            lo,hi=stamp(a),stamp(b)
            if hi>now: raise ValueError('future evidence')
            e=event(t,cat,amount,lo,hi,'activity_evidence',key)
            if (day,certainty)!=(e['activity_date'],e['certainty']): raise ValueError('certainty mismatch')
            events[t].append(e)
        except (ValueError,TypeError): warnings.append('invalid stored evidence '+key)
    for t,ts,raw in read(db,'SELECT player_tag,observed_at,raw_json FROM player_profile_history ORDER BY observed_at'):
        if t not in selected: continue
        p=json.loads(raw); dt=stamp(ts)
        if dt>now: raise ValueError('future profile observation')
        if (p.get('clan') or {}).get('tag')!=clan: continue
        coverage[t]['profile'].append(dt)
        for field in ('attackWins','clanCapitalContributions','expLevel'):
            if integer(p.get(field)):
                coverage[t][field].append(dt); counters[t][field]=dict(value=p[field],observed_at=iso(dt),source='player_profile_history')
    for t,cat,village,item,old,new,previous,detected in read(db,'SELECT player_tag,category,village,item,previous_level,new_level,previous_observation,detected_at FROM player_upgrade_history'):
        if t not in selected or item=='Experience Level': continue
        try:
            hi=stamp(detected); lo=stamp(previous)
            if hi>now or not integer(old) or not integer(new) or new<=old: raise ValueError('invalid upgrade')
            # Historical upgrade scope is account-level, not attributed to clan membership.
            events[t].append(event(t,'upgrade',new-old,lo,hi,'player_upgrade_history',f'upgrade:{t}:{cat}:{village}:{item}:{detected}',item=item,item_category=cat,village=village,previous_level=old,new_level=new,scope='account_history'))
        except (ValueError,TypeError): warnings.append('invalid upgrade evidence '+t)
    we,part,warcoverage=war_data(db,clan,selected,now)
    for e in we: events[e['player_tag']].append(e)
    unmatched=legacy_war_keys-{(e['player_tag'],e['evidence_key']) for e in we}
    if unmatched: warnings.append(f'{len(unmatched)} selected legacy war evidence records not reconciled; excluded')
    def result(tags):
        ee=sorted((e for t in tags for e in events[t]),key=lambda e:(stamp(e['interval_end']),e['evidence_key']))
        gameplay=[e for e in ee if e['category'] in ACTIVE]; confirmed=[e for e in gameplay if e['activity_date']]
        pp=[p for t in tags for p in part[t]]
        totals={}
        for k,(a,b) in w.items():
            filtered=[p for p in pp if a<=stamp(p['war_end']).date()<=b]
            def counts(rows):
                opportunities=sum(p['opportunities'] for p in rows); used=sum(p['attacks_used'] for p in rows)
                return dict(finalized_archived_lineups=len(rows),opportunities=opportunities,attacks_used=used,missed_attacks=opportunities-used,participation_percent=round(100*used/opportunities,2) if opportunities else None)
            totals[k]=dict(**counts(filtered),by_type={kind:counts([p for p in filtered if p['war_type']==kind]) for kind in ('CWL','REGULAR')},scope='validated archived final lineups only; not season completeness')
        out=dict(windows={k:summarize(ee,*v) for k,v in w.items()},last_gameplay_evidence=gameplay[-1] if gameplay else None,last_confirmed_active_day=max((e['activity_date'] for e in confirmed),default=None),last_progression_evidence=next((e for e in reversed(ee) if e['category'] in ('upgrade','experience_gains')),None),war_participation=totals,last_archived_missed_lineup=max((p for p in pp if p['missed_attacks']),key=lambda p:stamp(p['war_end']),default=None))
        last_day=out['last_confirmed_active_day']
        out['days_since_last_confirmed_active_day']=(now.date()-date.fromisoformat(last_day)).days if last_day else None
        if details: out.update(evidence=ee,finalized_war_lineups=pp)
        return out
    players=[]
    for t in sorted(selected):
        cv={}
        for k in ('roster','donations','donationsReceived','profile','attackWins','clanCapitalContributions','expLevel'):
            v=coverage[t][k]
            cv[k]=dict(retained_observations=len(v),first=iso(min(v)) if v else None,latest=iso(max(v)) if v else None,observed_dates=sorted({str(d.date()) for d in v}))
        r=result([t])
        if details:
            lo,hi=w['month']; daily=[]
            for offset in range((hi-lo).days+1):
                day=lo+timedelta(days=offset); ds=str(day)
                active=[e['evidence_key'] for e in events[t] if e['category'] in ACTIVE and e['activity_date']==ds]
                possible=[e['evidence_key'] for e in events[t] if e['category'] in ACTIVE and e['activity_date'] is None and stamp(e['interval_start']).date()<=day<=stamp(e['interval_end']).date()]
                prog=[e['evidence_key'] for e in events[t] if e['category'] in ('upgrade','experience_gains') and stamp(e['interval_end']).date()==day]
                observed=[k for k,v in cv.items() if ds in v['observed_dates']]
                daily.append(dict(date=ds,status='CONFIRMED_GAMEPLAY' if active else 'POSSIBLE_GAMEPLAY_INTERVAL' if possible else 'PROGRESSION_DETECTED' if prog else 'RETAINED_OBSERVATION_NO_DETECTED_ACTIVITY' if observed else 'INSUFFICIENT_DATA',confirmed_evidence=active,uncertain_evidence=possible,progression_evidence=prog,retained_observation_fields=observed))
            r['month_calendar']=daily
        players.append(dict(player_tag=t,player_name=names[t],in_latest_archived_roster=t in latest,coverage=cv,latest_retained_counters=counters[t],**r))
    combined=result(sorted(selected)) if requested and len(selected)>1 else None
    if combined is not None and details:
        daily=[]; lo,hi=w['month']
        for i in range((hi-lo).days+1):
            entries=[p['month_calendar'][i] for p in players]
            priority=('CONFIRMED_GAMEPLAY','POSSIBLE_GAMEPLAY_INTERVAL','PROGRESSION_DETECTED','RETAINED_OBSERVATION_NO_DETECTED_ACTIVITY','INSUFFICIENT_DATA')
            status=next(s for s in priority if any(e['status']==s for e in entries))
            daily.append(dict(date=entries[0]['date'],status=status,account_statuses={p['player_tag']:e['status'] for p,e in zip(players,entries)}))
        combined['month_calendar']=daily
    return dict(schema_version=1,engine_version=VERSION,visibility='PRIVATE_BACKEND',generated_at=iso(now),clan_tag=clan,month=month,timezone=str(TZ),latest_retained_roster=iso(latest_stamp),coverage_status='PARTIAL',coverage_notes=['Retained observations may be change-only; no login or polling completeness inference.','Zero detected changes is not proof of inactivity. Received troops count as activity; fulfillment may occur after logout.','Cross-day intervals are not assigned to a specific active date. War evidence interval end is an upper bound, not attack timestamp.','Counter resets can hide activity; totals are observed lower bounds. Legacy recognition consumers remain unchanged.','Only home clan activity; regular-war independent archive and family expansion not included.','Progression detection is not proof of gameplay.'],war_coverage=warcoverage,warnings=sorted(set(warnings))[:100],players=players,combined=combined)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--db',type=Path,default=Path(__file__).resolve().parent/'data/clan.db'); p.add_argument('--clan',required=True); p.add_argument('--month',default=datetime.now(TZ).strftime('%Y-%m')); p.add_argument('--player',action='append'); p.add_argument('--details',action='store_true'); args=p.parse_args()
    try:
        with closing(sqlite3.connect(args.db.resolve().as_uri()+'?mode=ro',uri=True,timeout=10)) as db:
            db.execute('PRAGMA query_only=ON'); db.execute('BEGIN'); out=project(db,args.clan,args.month,args.player,args.details,datetime.now(TZ))
        data=json.dumps(out,ensure_ascii=False,allow_nan=False,indent=2)
        if len(data.encode())>MAX_BYTES: raise ValueError('output limit exceeded; select fewer players or omit details')
        print(data)
    except (ValueError,RuntimeError,sqlite3.Error,TypeError,KeyError,AttributeError) as exc: p.exit(2,f'Activity projection unavailable: {exc}\n')

if __name__=='__main__': main()
