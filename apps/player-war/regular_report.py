import argparse,json,hashlib
from datetime import datetime,timezone
from pathlib import Path
from regular_history import CLANS as CLAN_TAGS,history,ROOT,stamp
import newsroom_wars as nw
# Tags come from the installed regular_history so this file carries none of its own.
CLANS=dict(zip(CLAN_TAGS,('#BashNation','Mad RaM','I Hawks','The Shadow Gate')))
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

def safe(v):
    return ' '.join(str(v if v is not None else 'unknown').split())
def read_latest(directory,tag,now):
    def read(suffix):
        p=Path(directory)/(tag[1:]+'-'+suffix+'.json')
        if p.is_symlink(): raise ValueError('unsafe source')
        with p.open('rb') as f: raw=f.read(2097153)
        if len(raw)>2097152: raise ValueError('oversized source')
        return json.loads(raw)
    try:
        r=read('latest'); obs=stamp(r['observed_at']); w=r['raw']
        if r['clan_tag']!=tag or obs>now or not isinstance(w,dict): return None
        # Health is current-only; avoid applying future health to historical reports.
        try: h=read('health'); ok=h.get('success') is True and obs<=stamp(h['checked_at'])<=now
        except (OSError,ValueError,KeyError,TypeError,AttributeError): ok=False
        return w,obs,('recent observation; collector success reported' if 0<=(now-obs).total_seconds()<=900 and ok else 'stale or collection health unconfirmed')
    except (OSError,ValueError,KeyError,TypeError,AttributeError): return None

def in_period(w,cutoff):
    if cutoff is None:return True
    return stamp(w['end_time'])>=cutoff or (w.get('first_final_observed') is not None and stamp(w['first_final_observed'])>=cutoff)

def newsroom_sections(archive,info,latest,cutoff,now,data_root=ROOT):
    try:
        import war_status
        war_status.show(CLANS,{t:((latest or {}).get(t) or (None,None))[1::-1] if (latest or {}).get(t) else archive['newest'].get(t) for t in CLANS},data_root,now)
    except (OSError,ValueError,KeyError,TypeError,AttributeError,ImportError):print('WARNING: Live war status unavailable.')
    print('===== TOWN HALL MATCHUPS =====')
    print('Rosters from the newest archived regular-war observation. A zero is shown only when that roster is complete.')
    for tag,name in CLANS.items():
        try:
            seen=[x for x in (archive['newest'].get(tag),((latest or {}).get(tag) or (None,None))[1::-1]) if x and x[0]]
            nw.print_matchup(tag,name,max(seen,key=lambda x:x[0]) if seen else None,now)
        except (ValueError,KeyError,TypeError,AttributeError):print('WARNING: Town Hall matchup unavailable for',name)
    print('===== END TOWN HALL MATCHUPS =====')
    print('===== PERFECT-WAR STREAK BREAKDOWN =====')
    print('Current streak per clan, regular wars only. A perfect war is every star for that clan, whatever the result; perfect draws count but are not wins.')
    print('Scoring triple: added new war stars. Repeat before perfect: added none while bases were open. After perfect: added none once every star was won.')
    for tag,name in CLANS.items():
        try:nw.print_streak_breakdown(tag,name,info[tag],detect)
        except (ValueError,KeyError,TypeError,AttributeError):print('WARNING: Streak breakdown withheld for',name,'- attack evidence did not reconcile.')
    print('===== END PERFECT-WAR STREAK BREAKDOWN =====')
    print('===== RECENT WAR PLAY-BY-PLAY =====')
    window='' if cutoff else f'every war from the last {nw.DETAIL_DAYS} days and '
    print(f'Latest {nw.BASE_DETAIL_WARS} validated wars per clan, extended to cover {window}a current perfect-war or win streak (up to {nw.MAX_DETAIL_WARS}). Regular wars only.')
    for tag,name in CLANS.items():
        try:
            extra=[w for w in info[tag]['finals'] if cutoff and in_period(w,cutoff)]
            nw.print_play_by_play(tag,name,archive,info[tag],extra)
        except (ValueError,KeyError,TypeError,AttributeError):print('WARNING: Play-by-play unavailable for',name)
    print('===== END RECENT WAR PLAY-BY-PLAY =====')

def render(data,limit=3,cutoff=None,latest=None,archive=None,info=None,now=None,include_json=True,data_root=ROOT):
    print('===== AROUND THE FAMILY — WAR RESULTS & LATEST DEVELOPMENTS =====')
    print('Archived-only partial coverage; UTC. Historical context is not automatically new since broadcast. Exact attack times unknown.')
    if cutoff:print('Broadcast cutoff UTC:',cutoff.isoformat())
    for warning in data['warnings']:print('WARNING:',warning)
    try: achievements=discover(dict(data,wars=(archive or data)['wars']))
    except (ValueError,KeyError,TypeError,AttributeError):
        achievements={'events':[],'conflicting_event_ids':[]};print('WARNING: Achievement discovery unavailable; no credit inferred.')
    if achievements['conflicting_event_ids']:print('WARNING: Conflicting achievement evidence withheld.')
    for tag,name in CLANS.items():
        print('\nCLAN:',name,tag)
        wars=sorted((w for w in (archive or data)['wars'] if w['clan_tag']==tag),key=lambda w:w['end_time'],reverse=True)
        snap=(latest or {}).get(tag)
        if snap:
            raw,obs,health=snap;state=raw.get('state','unknown');print('Latest collector state:',safe(state),'| observed UTC:',obs.isoformat(),'|',health)
            if state in ('preparation','inWar','warEnded'):
                sides=[raw.get('clan',{}),raw.get('opponent',{})]; own=next((s for s in sides if s.get('tag')==tag),None)
                if own is not None:
                    opp=sides[1] if own is sides[0] else sides[0];print('Observed scoreboard (not independently validated):',safe(own.get('stars')),'–',safe(opp.get('stars')),safe(opp.get('name')),safe(opp.get('tag')))
                    print('War end UTC:',safe(raw.get('endTime')))
                    for s in (own,opp):
                        used=s.get('attacks'); size=raw.get('teamSize'); allowance=raw.get('attacksPerMember'); remaining='unknown'
                        if all(type(v) is int for v in (used,size,allowance)) and 0<=used<=size*allowance:remaining=0 if state=='warEnded' else size*allowance-used
                        print(safe(s.get('name')),'destruction:',safe(s.get('destructionPercentage')),'| attacks used:',safe(used),'| remaining:',remaining)
        else:print('Latest collector state unavailable; do not infer no war.')
        finals=[w for w in wars if w['status']=='validated_final']; selected=[w for w in finals if in_period(w,cutoff)] if cutoff else finals[:nw.SUMMARY_WARS if info else 3]
        if info:
            print(nw.streak_text(info[tag]['perfect'],'PERFECT-WAR STREAK'),'|',nw.streak_text(info[tag]['win'],'WIN STREAK'))
            for w in info[tag]['detail']:
                if w not in selected:selected.append(w)
            selected.sort(key=lambda w:w['end_time'],reverse=True)
        if finals and finals[0] not in selected:selected.insert(0,finals[0])
        if not finals:print('No validated finalized war available in selected archive.')
        for w in selected:
            a=w['analysis'];o=a['own'];e=a['opponent']; k=lambda s:(s['score'],s['destruction_percentage']); result='WIN' if k(o)>k(e) else 'LOSS' if k(o)<k(e) else 'DRAW'
            label=('COMPLETED IN PERIOD' if stamp(w['end_time'])>=cutoff else 'FINAL FIRST OBSERVED IN PERIOD') if cutoff and in_period(w,cutoff) else 'HISTORICAL CONTEXT' if cutoff else 'FINAL'
            print(label, '|',result,'|',safe(o['name']),o['score'],'–',e['score'],safe(e['name']),w['opponent_tag'],'| end UTC:',w['end_time'])
            print('Destruction:',o['destruction_percentage'], '–',e['destruction_percentage'],'| attacks:',o['attacks'],'–',e['attacks'],'| unused slots:',o['unused_attack_slots'],'–',e['unused_attack_slots'],'| first final observed:',w.get('first_final_observed','unknown'))
            for event in achievements['events']:
                if (event['clan_tag'],event['opponent_tag'],event['start_time'],event['end_time'])!=(tag,w['opponent_tag'],w['start_time'],w['end_time']):continue
                print('ACHIEVEMENT:',event['event_type'],'|',safe(event['player_name']),event['player_tag'],'| attack',event['attack_order'],'| raw stars',event['raw_stars'],'| net stars',event['net_stars'],'| score',event['score_before'],'->',event['score_after'],'| historical discovery; not notification eligible')
        for w in wars:
            if w['status']!='validated_final' and in_period(w,cutoff):print('UNVALIDATED WAR:',safe(w.get('state')),w['opponent_tag'],'| end UTC:',w['end_time'],'| observed UTC:',w.get('observed_at','unknown'),'| score:',w.get('score','unknown'),'|',safe(w.get('reason','not a validated final result')))
    print('===== END AROUND THE FAMILY SUMMARY =====')
    if info:newsroom_sections(archive,info,latest,cutoff,now,data_root)
    print('===== DETAILED REGULAR WAR INTELLIGENCE =====')
    if not include_json:
        print('Raw JSON omitted; the sections above carry the same wars. Run regular_report.py --json to include it.')
        print('===== END DETAILED REGULAR WAR INTELLIGENCE =====')
        return
    print('Archived-only partial coverage; live observations not validated; times are UTC; full timeline is not an exact attack clock.')
    counts={}
    for w in data['wars']:
        if not in_period(w,cutoff):continue
        c=w['clan_tag'];counts[c]=counts.get(c,0)+1
        if limit and counts[c]>limit:continue
        if cutoff:
            w=dict(w,period_classification=('newly_completed' if w['status']=='validated_final' and stamp(w['end_time'])>=cutoff else 'historical_final_discovery' if w['status']=='validated_final' else 'active_at_cutoff_or_new'))
        print(json.dumps(w,ensure_ascii=False,allow_nan=False))
    print('===== END DETAILED REGULAR WAR INTELLIGENCE =====')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--since');p.add_argument('--until');p.add_argument('--db',default=str(ROOT/'clan.db'));p.add_argument('--directory',default=str(ROOT/'regular_wars'));p.add_argument('--json',action='store_true',help='include the raw JSON block');a=p.parse_args();now=stamp(a.until) if a.until else datetime.now(timezone.utc);cutoff=stamp(a.since) if a.since else None
    if cutoff and cutoff>now:p.error('cutoff after report end')
    data=history(a.db,a.directory,now=now)
    latest={t:read_latest(a.directory,t,now) for t in CLANS}
    archive=info=None
    try:
        archive=nw.extend(data,a.db,a.directory,CLAN_TAGS,now)
        info={t:nw.streaks(archive['wars'],t,now,archive['complete'][t],0 if cutoff else nw.DETAIL_DAYS) for t in CLANS}
        # The extended scan covers a truncated selection when it finished.
        covered={t+' observation selection truncated' for t in CLANS if archive['complete'][t]}
        data=dict(data,warnings=[w for w in data['warnings'] if w not in covered]+archive['warnings'])
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        archive=info=None;print('WARNING: Extended war history unavailable; showing the standard three-war report.')
    render(data,None if cutoff else 3,cutoff,latest,archive,info,now,a.json or info is None,Path(a.db).parent)
