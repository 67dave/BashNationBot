"""Bounded archive-only regular-war projection; no API requests."""
import json,sqlite3,time,os,hashlib
from pathlib import Path
from contextlib import closing
from collections import defaultdict
from datetime import datetime,timezone
from unified_regular import reconstruct,stamp,require,HOME
CLANS=(HOME,'#FAMILYCLAN_2','#FAMILYCLAN_3','#FAMILYCLAN_4')
ROOT=Path('/opt/bash-nation-bot/data')
SCAN_BYTES=128*1024*1024
RETAIN_BYTES=12*1024*1024
DEADLINE_SECONDS=25
MAX_WAR_GROUPS=100

def history(db_path=ROOT/'clan.db',directory=ROOT/'regular_wars',clans=CLANS,cutoff=None,now=None):
    now=now or datetime.now(timezone.utc); deadline=time.monotonic()+DEADLINE_SECONDS
    groups={}; warnings=[]; budget=0; retained=0
    def check_deadline():
        if time.monotonic()>=deadline:raise RuntimeError('regular archive execution deadline exceeded')
    def retain(delta):
        nonlocal retained
        if retained+delta>RETAIN_BYTES:raise RuntimeError('regular archive retained payload budget exceeded')
        retained+=delta
    def add(raw,observed,clan,source):
        if raw.get('state')=='notInWar' or raw.get('attacksPerMember')!=2: return
        start,end,obs=map(stamp,(raw['startTime'],raw['endTime'],observed))
        require(start<end,'invalid timing')
        if obs>now:return
        tags=tuple(sorted((raw['clan']['tag'],raw['opponent']['tag'])))
        require(clan in tags,'wrong clan')
        check_deadline()
        key=(clan,tags,start,end)
        if key not in groups:
            if len(groups)>=MAX_WAR_GROUPS:raise RuntimeError('regular archive war identity limit exceeded')
            groups[key]={'live':None,'finals':{},'sources':set()}
        g=groups[key];g['sources'].add(source.split(':')[0])
        if raw['state']=='warEnded':
            encoded=json.dumps(raw,sort_keys=True,separators=(',',':')).encode();size=len(encoded)
            fingerprint=hashlib.sha256(encoded).digest()
            if g['live'] is not None:
                retain(-g['live'][3]);g['live']=None
            if fingerprint in g['finals']:
                first,last,w,src=g['finals'][fingerprint]
                g['finals'][fingerprint]=(min(first,obs),max(last,obs),w,source if obs>=last else src)
            else:
                retain(size);g['finals'][fingerprint]=(obs,obs,raw,source)
        elif not g['finals'] and (g['live'] is None or obs>g['live'][0]):
            size=len(json.dumps(raw,separators=(',',':')).encode())
            retain(size-(g['live'][3] if g['live'] else 0));g['live']=(obs,raw,source,size)
    def parse(data,source,clan=None,expected_clan=None):
        nonlocal budget
        budget+=len(data)
        if budget>SCAN_BYTES:raise RuntimeError('regular archive scan byte budget exceeded')
        check_deadline()
        require(len(data)<=2*1024*1024,'source bound')
        if clan: return json.loads(data)
        r=json.loads(data); c=r['clan_tag'];require(c in clans and c==expected_clan,'wrong collector clan');add(r['raw'],r['observed_at'],c,source)
    if HOME in clans:
        with closing(sqlite3.connect(Path(db_path).resolve().as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
            db.execute('PRAGMA query_only=ON');db.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
            rows=db.execute("SELECT war_id, CASE WHEN length(raw_json)<=2097152 THEN raw_json ELSE NULL END,updated_at FROM wars WHERE war_id LIKE ? ORDER BY end_time DESC LIMIT 101",('Regular:'+HOME+':%',))
            for i,(wid,raw,obs) in enumerate(rows):
                if i>=100:warnings.append('SQLite selection truncated');break
                try:
                    require(isinstance(raw,str),'oversized SQLite observation');add(parse(raw.encode(),wid,HOME),obs,HOME,'sqlite:'+wid)
                except (ValueError,KeyError,TypeError,AttributeError):warnings.append('Invalid or bounded SQLite observation')
    for clan in clans:
        key=clan[1:]; folder=Path(directory)/'observations'; paths=[]
        if folder.is_dir():
            for i,p in enumerate(folder.glob(key+'-*.json')):
                check_deadline()
                if i>=10000:raise RuntimeError('regular archive file inventory limit exceeded')
                paths.append(p)
        else:warnings.append('Historical observation directory unavailable')
        paths=sorted(paths,reverse=True)
        if len(paths)>250:warnings.append(clan+' observation selection truncated')
        for p in [Path(directory)/(key+'-latest.json')]+paths[:250]:
            if not p.is_file():continue
            try:
                require(not p.is_symlink() and p.stat().st_size<=2*1024*1024,'unsafe file')
                with p.open('rb') as f:parse(f.read(2*1024*1024+1),'family:'+p.name,expected_clan=clan)
            except (ValueError,KeyError,TypeError,AttributeError,OSError):warnings.append(clan+' invalid or bounded observation')
    wars=[]
    for (clan,tags,start,end),g in sorted(groups.items(),key=lambda x:x[0][3],reverse=True):
        check_deadline()
        row=dict(clan_tag=clan,opponent_tag=next(t for t in tags if t!=clan),start_time=start.isoformat(),end_time=end.isoformat(),sources=sorted(g['sources']))
        try:
            finals=list(g['finals'].values()); first_final=min((f[0] for f in finals),default=None)
            if finals:
                _,obs,w,source=max(finals,key=lambda r:r[1])
            else:
                obs,w,source,_=g['live']
            row['observed_at']=obs.isoformat();row['state']=w['state']
            if cutoff and end<cutoff and (not finals or first_final<cutoff):continue
            row['period_classification']=('newly_completed' if finals and cutoff and end>=cutoff else 'historical_final_discovery' if finals and cutoff else 'active_at_cutoff_or_new' if cutoff else 'archive_context')
            if not finals:
                row.update(status='observed_not_validated',score={s['tag']:s.get('stars') for s in (w['clan'],w['opponent'])},observed_teams=[{k:s.get(k) for k in ('tag','name','stars','destructionPercentage','attacks')} for s in (w['clan'],w['opponent'])]);wars.append(row);continue
            require(end<=obs,'final observation before end')
            a=reconstruct(w,clan)
            def signature(a):return [(r['order'],r['attacker_tag'],r['defender_tag'],r['stars'],r['destruction'],r['duration']) for r in a['timeline']],a['own']['score'],a['opponent']['score'],a['own']['destruction_percentage'],a['opponent']['destruction_percentage']
            for first,last,other,s in finals:
                check_deadline()
                require(end<=first and (other is w or signature(reconstruct(other,clan))==signature(a)),'conflicting finalized observations')
            check_deadline()
            row.update(status='validated_final',analysis=a,first_final_observed=first_final.isoformat())
        except (ValueError,KeyError,TypeError,AttributeError,OverflowError) as e:row.update(status='unverified',reason=str(e))
        wars.append(row)
    # A revised scheduled end time is not a second completed war.
    final_identities=defaultdict(list)
    for row in wars:
        if row['status']=='validated_final':
            final_identities[(row['clan_tag'],row['opponent_tag'],row['start_time'])].append(row)
    for rows in final_identities.values():
        if len(rows)>1:
            for row in rows:
                row.update(status='unverified',reason='multiple finalized deadlines for one war identity')
                row.pop('analysis',None)
    check_deadline()
    return dict(schema_version=1,coverage='ARCHIVED_ONLY_PARTIAL',warnings=sorted(set(warnings)),wars=wars)

def player_history(db_path,season,player=None,name=None,directory=ROOT/'regular_wars',clan=HOME,data=None):
    require(clan in CLANS,'unsupported family clan')
    data=history(db_path,directory,(clan,)) if data is None else data;players=defaultdict(list);names=defaultdict(set)
    for w in data['wars']:
        if w['clan_tag']!=clan or w['status']!='validated_final' or w['end_time'][:7]!=season:continue
        for p in w['analysis']['players']:
            t=p['player_tag'];names[t].add(p['name'] or t);players[t].append(dict(p,start_time=w['start_time'],end_time=w['end_time'],opponent_tag=w['opponent_tag'],opponent_name=w['analysis']['opponent']['name'],observed_at=w['observed_at'],first_final_observed=w['first_final_observed'],sources=w['sources']))
    matches=[t for t in sorted(players) if (not player or player==t) and (not name or any(n.casefold()==name.casefold() for n in names[t]))]
    out=[]
    for t in matches:
        rr=players[t];aa=[a for r in rr for a in r['offense']];out.append(dict(player_tag=t,observed_names=sorted(names[t]),lineup_appearances=len(rr),attack_opportunities=sum(r['opportunities'] for r in rr),attacks_used=len(aa),missed_attacks=sum(r['missed_attacks'] for r in rr),attack_stars=sum(a['stars'] for a in aa),net_new_stars=sum(a['new_stars'] for a in aa),triples=sum(a['stars']==3 for a in aa),first_clear_triples=sum(bool(a.get('first_clear_triple')) for a in aa),repeat_triples=sum(bool(a.get('repeat_triple')) for a in aa),unique_bases_cleared=len({a['defender_tag'] for a in aa if a['stars']==3}),higher_th_triples=sum(a['stars']==3 and a['attacker_th'] is not None and a['defender_th'] is not None and a['attacker_th']<a['defender_th'] for a in aa),average_destruction=sum(a['destruction'] for a in aa)/len(aa) if aa else None,defenses_received=sum(len(r['defense']) for r in rr),wars=rr))
    war_outcomes=[dict(war_id=w.get('war_id') or 'REGULAR:'+w['clan_tag']+':'+w['start_time'],opponent_tag=w['opponent_tag'],start_time=w['start_time'],end_time=w['end_time'],outcome_intelligence=w['analysis']['outcome_intelligence']) for w in data['wars'] if w['clan_tag']==clan and w['status']=='validated_final' and w['end_time'][:7]==season]
    return dict(schema_version=1,war_type='REGULAR',season=season,clan_tag=clan,validated_finalized_wars=sum(w['clan_tag']==clan and w['status']=='validated_final' and w['end_time'][:7]==season for w in data['wars']),coverage=data['coverage'],warnings=data['warnings'],match_status='AMBIGUOUS' if name and len(matches)>1 else 'MATCHED' if matches else 'NOT_FOUND_IN_VALIDATED_WARS',war_outcomes=war_outcomes,players=out)
