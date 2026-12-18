"""Private scope-specific coverage summaries; no independent standings calculation."""
import json, os, sqlite3, stat, time, re
from collections import Counter,defaultdict
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
from cwl_stage import group_schedule
from index_stage import sha,require,MAX_FILE
from regular_history import CLANS,HOME
from current_stage import current,MAX_AGE
from player_war_intelligence import tag,stamp
from ledger import encode

DDL="""CREATE TABLE IF NOT EXISTS stage_reports(operation TEXT,clan_tag TEXT,season TEXT,payload TEXT,
PRIMARY KEY(operation,clan_tag,season));"""
SEASON=re.compile(r'\d{4}-(0[1-9]|1[0-2])')
SOLO='#FAMILYCLAN_5'

def ro(path,deadline):
    p=Path(path)
    require(p.is_file() and not p.is_symlink(),'source database unavailable')
    db=sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)
    db.execute('PRAGMA query_only=ON')
    db.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
    db.execute('BEGIN')
    return db

def cwl_report(source,ledger,season,scopes=CLANS,now=None):
    require(isinstance(season,str) and SEASON.fullmatch(season),'invalid season')
    now=now or datetime.now(timezone.utc); deadline=time.monotonic()+25
    bytes_read=0; groups={}; bad_group=0; observations=defaultdict(list); diagnostics=Counter();history_by_clan={}
    def load(raw):
        nonlocal bytes_read
        require(time.monotonic()<deadline,'coverage time limit')
        require(isinstance(raw,str),'missing payload')
        b=raw.encode();bytes_read+=len(b)
        if len(b)>MAX_FILE or bytes_read>64*1024*1024:raise RuntimeError('coverage byte budget')
        v=json.loads(b);require(isinstance(v,dict),'invalid payload');return v,sha(b)
    with closing(ro(source,deadline)) as db:
        for i,(gid,when,raw) in enumerate(db.execute('SELECT group_id,observed_at,CASE WHEN length(raw_json)<=2097152 THEN raw_json END FROM family_groups WHERE substr(season,1,7)=? ORDER BY group_id LIMIT 65',(season,))):
            require(i<64,'group coverage budget')
            try:
                g,_=load(raw);require(gid not in groups and stamp(when)<=now,'ambiguous group or future')
                members,mapping=group_schedule(g,season)
                groups[gid]=(g,members,mapping,stamp(when).isoformat())
            except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
                groups[gid]=None;bad_group+=1
        for i,(gid,wid,rnd,when,raw) in enumerate(db.execute('SELECT group_id,war_tag,round_number,observed_at,CASE WHEN length(raw_json)<=2097152 THEN raw_json END FROM family_wars WHERE substr(season,1,7)=? ORDER BY group_id,round_number,war_tag LIMIT 501',(season,))):
            require(i<500,'war coverage budget')
            try:
                w,digest=load(raw);seen=stamp(when)
                require(gid in groups and groups[gid] is not None,'group unavailable')
                g,members,mapping,_=groups[gid]
                sides={w['clan']['tag'],w['opponent']['tag']}
                require(len(sides)==2 and sides<=members and type(rnd) is int and mapping.get(wid)==rnd and seen<=now,'war schedule mismatch')
                require(w.get('state') in ('preparation','inWar','warEnded'),'unknown war state')
                for c in scopes:
                    if c not in sides:continue
                    key=sha(encode(['CWL',c,wid]).encode())
                    status='OBSERVED_NOT_INDEXED'; projection=None
                    if ledger is not None:
                        if ledger.execute('SELECT 1 FROM war_review WHERE war_id=?',(key,)).fetchone():
                            status='REVIEW_PENDING'
                        else:
                            refs=ledger.execute("""SELECT e.payload FROM evidence e JOIN evidence_sources s
                            USING(war_id,observed_at,digest) WHERE s.war_id=? AND s.raw_sha256=?
                            AND s.source=? AND s.observed_at<=? ORDER BY s.observed_at DESC LIMIT 2""",
                            (key,digest,'sqlite:family_wars:'+str(gid)+':'+wid,seen.isoformat())).fetchall()
                            if refs:
                                r=json.loads(refs[0][0])
                                if r.get('state')==w['state'] and r.get('season')==season and r.get('round_number')==rnd:
                                    status={'validated_final':'VALIDATED_FINAL','validated_live_observation':'VALIDATED_LIVE_OBSERVATION','observed_not_validated':'PREPARATION_METADATA_ONLY'}.get(r['status'],'UNVERIFIED')
                                    projection=r
                    age=(now-seen).total_seconds()
                    fresh='not_applicable' if w['state']=='warEnded' else ('recent_observation_only' if 0<=age<=MAX_AGE and now<stamp(w['endTime']) and (w['state']!='preparation' or now<stamp(w['startTime'])) else 'stale_or_transition_unconfirmed')
                    row=dict(round_number=rnd,war_tag=wid,opponent_tag=next(t for t in sides if t!=c),observed_at=seen.isoformat(),observed_state=w['state'],status=status,freshness=fresh,score=None,remaining_attacks=None,start_time=None,end_time=None)
                    if projection:
                        row.update(score=projection.get('score'),remaining_attacks=projection.get('remaining_attacks'),start_time=projection.get('start_time'),end_time=projection.get('end_time'),team_size=projection.get('team_size'))
                        if status=='VALIDATED_FINAL':row['unused_attack_slots']=row['remaining_attacks'];row['remaining_attacks']={'own':0,'opponent':0}
                        if status=='VALIDATED_LIVE_OBSERVATION' and fresh!='recent_observation_only':
                            row['remaining_attacks']=None
                    observations[(gid,c,rnd)].append(row)
            except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
                diagnostics['invalid_war_rows']+=1
        # The canonical collector also retains changed raw observations. Count
        # this separately; it is not silently merged into latest-only coverage.
        has_history=bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='family_war_history'").fetchone())
        for c in scopes:
            ids=sorted({r['war_tag'] for (gid,owner,n),rr in observations.items() if owner==c for r in rr})
            if has_history:
                # Count history only for mapped wars in the authorized clan's
                # perspective, never aggregate another clan's private history.
                history_by_clan[c]=db.execute('SELECT count(*) FROM family_war_history WHERE war_tag IN ('+','.join('?' for _ in ids)+')',ids).fetchone()[0] if ids else 0
            else:history_by_clan[c]=None
    results={}
    for c in scopes:
        matches=[(gid,g) for gid,g in groups.items() if g and c in g[1]]
        r=dict(schema_version=1,contract_status='stage',ok=True,clan_tag=c,season=season,
               coverage='SOURCE_ARCHIVE_PARTIAL',evaluated_at=now.isoformat(),group_status='GROUP_NOT_OBSERVED',
               expected_rounds=None,group_clan_count=None,observed_rounds=[],validated_final_rounds=0,
               current_war_confirmed=False,notification_decision_eligible=False,upstream_health='unknown',
               standings_source='EXISTING_CORE_STANDINGS_ENGINE',season_outcome=None)
        if len(matches)>1:r['group_status']='AMBIGUOUS_GROUPS'
        elif len(matches)==1:
            gid,(g,members,mapping,when)=matches[0]
            r.update(group_status='SCHEDULE_OBSERVED',expected_rounds=len(g['rounds']),group_clan_count=len(members),group_observed_at=when)
            for n,rr in enumerate(g['rounds'],1):
                candidates=observations[(gid,c,n)]
                if len(candidates)==1:row=candidates[0]
                elif len(candidates)>1:row=dict(round_number=n,status='AMBIGUOUS_MATCHUPS',score=None,remaining_attacks=None)
                else:row=dict(round_number=n,status='SCHEDULE_PLACEHOLDER' if '#0' in rr['warTags'] else 'MATCHUP_NOT_OBSERVED',score=None,remaining_attacks=None)
                r['observed_rounds'].append(row)
            r['validated_final_rounds']=sum(x['status']=='VALIDATED_FINAL' for x in r['observed_rounds'])
        r['source_scan_diagnostics']=dict(historical_observation_rows=history_by_clan[c],history_scope='MAPPED_CLAN_WARS_ONLY',source_scan_incomplete=bool(bad_group or diagnostics))
        results[c]=r
    return results

def regular_report(source,ledger,directory,now=None,per_clan_limit=350):
    now=now or datetime.now(timezone.utc); deadline=time.monotonic()+15;directory=Path(directory)
    with closing(ro(source,deadline)) as src:
        home_rows=src.execute('SELECT count(*) FROM wars WHERE war_id LIKE ?',('Regular:'+HOME+':%',)).fetchone()[0]
    results={}
    for c in CLANS:
        require(time.monotonic()<deadline,'regular inventory deadline')
        paths=directory/'observations';count=0;invalid=0
        for p in paths.glob(c[1:]+'-*.json'):
            count+=1;require(count<=10000 and time.monotonic()<deadline,'regular file inventory bound')
            s=p.lstat()
            if not stat.S_ISREG(s.st_mode) or s.st_size>MAX_FILE:invalid+=1
        row=ledger.execute("""SELECT count(DISTINCT war_id),
          count(DISTINCT CASE WHEN json_extract(payload,'$.status')='validated_final'
          AND NOT EXISTS(SELECT 1 FROM war_review r WHERE r.war_id=e.war_id) THEN war_id END),
          count(DISTINCT CASE WHEN EXISTS(SELECT 1 FROM war_review r WHERE r.war_id=e.war_id) THEN war_id END)
          FROM evidence e WHERE json_extract(payload,'$.clan_tag')=?
          AND coalesce(json_extract(payload,'$.war_type'),'REGULAR')='REGULAR'""",(c,)).fetchone()
        recent=[]
        for (payload,) in ledger.execute("""WITH matches AS (
            SELECT payload, row_number() OVER(PARTITION BY e.war_id ORDER BY observed_at DESC,digest DESC) AS rn
            FROM evidence e WHERE json_extract(payload,'$.clan_tag')=?
            AND coalesce(json_extract(payload,'$.war_type'),'REGULAR')='REGULAR'
            AND json_extract(payload,'$.status')='validated_final'
            AND NOT EXISTS(SELECT 1 FROM war_review r WHERE r.war_id=e.war_id))
            SELECT payload FROM matches WHERE rn=1
            ORDER BY json_extract(payload,'$.end_time') DESC LIMIT 5""",(c,)):
            w=json.loads(payload)
            recent.append(dict(war_id=w['war_id'],opponent_tag=w['opponent_tag'],end_time=w['end_time'],observed_at=w['observed_at'],score=w['score'],result=w['competitive_bounds']['final_result'],perfect_score=w['perfect_score_achieved'],perfect_completion_attack=w.get('completion_attack')))
        snapshot=current(directory,c,now)
        r=dict(schema_version=1,contract_status='stage',ok=True,clan_tag=c,coverage='ARCHIVED_ONLY_PARTIAL',
          evaluated_at=now.isoformat(),collector_observation_files=count,selection_cap=per_clan_limit,
          observation_directory_present=paths.is_dir(),selection_truncated=count>per_clan_limit,unsafe_or_oversized_files=invalid,
          home_sqlite_war_rows=home_rows if c==HOME else None,home_sqlite_selection_cap=100 if c==HOME else None,
          indexed_war_perspectives=row[0],validated_final_perspectives=row[1],wars_review_pending=row[2],recent_validated_finals=recent,
          collector=dict((k,snapshot[k]) for k in ('freshness','upstream_health','observed_state','observed_at','reason','current_state_confirmed')),
          notification_decision_eligible=False)
        results[c]=r
    return results

def write_reports(db,source,directory,seasons,per_clan_limit=350):
    """Replace the active coverage window in the unpublished writer copy."""
    require(1<=len(seasons)<=2 and len(set(seasons))==len(seasons)
            and all(isinstance(s,str) and SEASON.fullmatch(s) for s in seasons),'report season window')
    db.execute(DDL)
    deadline=time.monotonic()+75
    db.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
    try:
        reports=[]
        for season in seasons:
            reports.extend(('cwl_season_status',c,season,encode(r)) for c,r in cwl_report(source,db,season).items())
        reports.extend(('regular_coverage',c,'',encode(r)) for c,r in regular_report(source,db,directory,per_clan_limit=per_clan_limit).items())
        with db:
            db.execute('DELETE FROM stage_reports')
            db.executemany('INSERT INTO stage_reports VALUES(?,?,?,?)',reports)
        return [json.loads(r[-1]) for r in reports]
    finally:
        db.set_progress_handler(None,0)

def save_reports(path,source,directory,seasons):
    with closing(sqlite3.connect(path,timeout=2)) as db:
        return write_reports(db,source,directory,seasons)
