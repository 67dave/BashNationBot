"""Read-only projections on existing family archives; no API requests."""
import json, sqlite3, time, re
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from player_war_intelligence import project,FAMILY,HOME,tag,stamp,require
from regular_history import history,player_history,ROOT

SEASON=re.compile(r'\d{4}-(0[1-9]|1[0-2])\Z')
ROSTER_AGE=12*3600 # proposed interpretation only; as-of never real-time
def open_read(path,deadline):
    db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=2)
    db.execute('PRAGMA query_only=ON')
    db.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
    return db

def roster(db_path,clan):
    require(clan in FAMILY,'unsupported clan')
    deadline=time.monotonic()+3
    out=dict(roster_status='UNAVAILABLE',roster_observed_at=None,roster_age_seconds=None,roster_members=[],latest_roster_not_live=True)
    try:
        table='clan_roster_history' if clan==HOME else 'roster_history'
        source=Path(db_path) if clan==HOME else Path(db_path).parent/'family'/'players.db'
        with closing(open_read(source,deadline)) as db:
            count='member_count' if clan==HOME else 'NULL'
            row=db.execute(f'SELECT observed_at,CASE WHEN length(raw_json)<=1048576 THEN raw_json END,{count} FROM {table} WHERE clan_tag=? ORDER BY observed_at DESC LIMIT 1',(clan,)).fetchone()
        if not row: return out
        observed=stamp(row[0]); age=(datetime.now(timezone.utc)-observed).total_seconds()
        require(age>=0 and isinstance(row[1],str),'invalid roster observation')
        raw=json.loads(row[1])
        if isinstance(raw,dict):
            raw=next((raw[k] for k in ('items','memberList','members') if k in raw),None)
        require(isinstance(raw,list) and 0<len(raw)<=50,'unverified roster size')
        require(row[2] is None or row[2]==len(raw),'roster count mismatch')
        members={}
        for m in raw:
            t=m['tag']; n=m.get('name')
            require(tag(t) and t not in members and isinstance(n,str) and 0<len(n)<=100,'invalid roster identity')
            members[t]=dict(player_tag=t,observed_name=n)
        out.update(roster_status='RECENT_OBSERVATION' if age<=ROSTER_AGE else 'STALE_OBSERVATION',
                   roster_observed_at=observed.isoformat(),roster_age_seconds=int(age),
                   roster_members=[members[t] for t in sorted(members)])
    except (OSError,sqlite3.Error,ValueError,TypeError,AttributeError,KeyError,OverflowError,RecursionError):
        pass
    return out

def log_visibility(db_path,clan):
    # Public WAR LOG visibility is not evidence of current-war API permissions.
    out=dict(war_log_public=None,war_log_visibility_observed_at=None)
    try:
        with closing(open_read(db_path,time.monotonic()+2)) as db:
            row=db.execute('SELECT observed_at,CASE WHEN length(raw_json)<=1048576 THEN raw_json END FROM family_clans WHERE clan_tag=?',(clan,)).fetchone()
        if row and row[1]:
            raw=json.loads(row[1]);dt=stamp(row[0]);v=raw.get('isWarLogPublic')
            if raw.get('tag')==clan and type(v) is bool and dt<=datetime.now(timezone.utc):
                out.update(war_log_public=v,war_log_visibility_observed_at=dt.isoformat())
    except (OSError,sqlite3.Error,ValueError,TypeError,AttributeError,KeyError):pass
    return out

def historical(db_path,clan,kind,season,player=None,name=None,directory=ROOT/'regular_wars'):
    if kind=='REGULAR':
        r=player_history(db_path,season,player,name,directory,clan)
    else:
        with closing(open_read(db_path,time.monotonic()+35)) as db:
            r=project(db,season,clan,player,name)
    return r

def directory(db_path,clan,kind,season,archive_dir=ROOT/'regular_wars'):
    result=historical(db_path,clan,kind,season,directory=archive_dir)
    recent=roster(db_path,clan); members={m['player_tag']:m['observed_name'] for m in recent.pop('roster_members')}
    historical_players={p['player_tag']:p for p in result['players']}
    players=[]
    for t in sorted(set(members)|set(historical_players)):
        h=historical_players.get(t); n=members.get(t)
        players.append(dict(player_tag=t,observed_names=sorted(set(h['observed_names'] if h else [])|({n} if n else set())),
                            historical_participation=True if h else None,
                            observed_roster_membership=(t in members if recent['roster_status']!='UNAVAILABLE' else None),
                            roster_observed_name=n,lineup_appearances=h['lineup_appearances'] if h else None))
    return dict(schema_version=1,clan_tag=clan,war_type=kind,season=season,coverage=result['coverage'],
                warnings=result['warnings'],validated_finalized_wars=result['validated_finalized_wars'],
                war_outcomes=result.get('war_outcomes',[]),
                players=players,**recent,**log_visibility(db_path,clan))

def seasons(db_path,clan,kind,archive_dir=ROOT/'regular_wars'):
    require(clan in FAMILY,'unsupported clan')
    out=[]; warnings=[]; deadline=time.monotonic()+35
    if kind=='REGULAR':
        data=history(db_path,archive_dir,(clan,))
        seen={}
        for w in data['wars']:
            month=w['end_time'][:7]
            row=seen.setdefault(month,dict(season=month,coverage='ARCHIVED_ONLY_PARTIAL',validated_finalized_wars=0,expected_wars=None,season_finalized=None,observed_wars=0))
            row['observed_wars']+=1
            if w['status']=='validated_final':row['validated_finalized_wars']+=1
        out=sorted(seen.values(),key=lambda r:r['season'],reverse=True);warnings=data['warnings']
    else:
        months=set(); budget=0
        with closing(open_read(db_path,deadline)) as db:
            rows=db.execute('SELECT season,CASE WHEN length(raw_json)<=2097152 THEN raw_json END FROM family_groups ORDER BY season DESC LIMIT 101')
            for i,(s,raw) in enumerate(rows):
                require(i<100 and time.monotonic()<deadline,'season inventory bound')
                require(isinstance(raw,str),'oversized schedule')
                budget+=len(raw.encode());require(budget<=16*1024*1024,'season inventory byte bound')
                g=json.loads(raw);month=s[:7]
                if clan in [c['tag'] for c in g['clans']]:
                    require(bool(SEASON.fullmatch(month)),'invalid season');months.add(month)
        if len(months)>12: warnings.append('Recent 12 matching seasons only')
        for month in sorted(months,reverse=True)[:12]:
            require(time.monotonic()<deadline,'season inventory deadline')
            with closing(open_read(db_path,deadline)) as db:
                r=project(db,month,clan,deadline=deadline)
            out.append({k:r[k] for k in ('season','coverage','validated_finalized_wars','expected_wars','season_finalized')})
    return dict(schema_version=1,clan_tag=clan,war_type=kind,coverage='BOUNDED_ARCHIVE_INVENTORY',seasons=out,
                latest_validated_season=next((r['season'] for r in out if r['validated_finalized_wars']>0),None),
                latest_finalized_season=next((r['season'] for r in out if r['season_finalized'] is True),None),
                warnings=warnings,**log_visibility(db_path,clan))
