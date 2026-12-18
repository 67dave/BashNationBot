"""Bounded archived finalized CWL observations; no API or season outcomes."""
import json,re,sqlite3,time
from pathlib import Path
from datetime import datetime,timezone
from contextlib import closing
from collections import Counter,defaultdict
from index_stage import project,sha,require,MAX_FILE
from player_war_intelligence import normalize_war,tag,stamp
from regular_history import CLANS
from ledger import encode
MAX_BYTES=64*1024*1024

def canonical(raw):
    sides,rosters,attacks=normalize_war(dict(raw,state="warEnded"),1)
    return sorted((s['tag'],s['stars'],s['destructionPercentage'],tuple(sorted(r))) for s,r in zip(sides,rosters)),attacks

def group_schedule(g,season):
    require(str(g.get('season',''))[:7]==season,'season mismatch')
    clans=[c['tag'] for c in g['clans']]
    require(2<=len(clans)<=16 and len(clans)%2==0 and len(set(clans))==len(clans) and all(tag(c) for c in clans),'invalid group clans')
    require(1<=len(g['rounds'])<=15,'invalid round count')
    mapping={}
    for n,r in enumerate(g['rounds'],1):
        ids=r['warTags'];require(isinstance(ids,list) and len(ids)==len(clans)//2,'invalid round schedule')
        for wid in ids:
            if wid=='#0':continue # explicit unavailable placeholder
            require(tag(wid) and wid not in mapping,'duplicate scheduled war')
            mapping[wid]=n
    return set(clans),mapping

def ingest(db,source_db,season,*,include_live=False):
    require(isinstance(season,str) and re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',season),'explicit season required')
    deadline=time.monotonic()+35;now=datetime.now(timezone.utc);read_bytes=0
    counts=Counter(); reasons=Counter(); groups={}; candidates=[]; blocks={}; round_seen=defaultdict(set)
    def check():
        require(time.monotonic()<deadline,'CWL scan deadline')
    def load(raw):
        nonlocal read_bytes
        require(isinstance(raw,str),'missing or oversized source')
        b=raw.encode();read_bytes+=len(b)
        if len(b)>MAX_FILE or read_bytes>MAX_BYTES: raise RuntimeError('CWL byte budget exceeded')
        return json.loads(b),b
    def block(clan,wid,reason,obs):
        if tag(wid) and clan in CLANS:
            key=sha(encode(['CWL',clan,wid]).encode())
            blocks[key]=(clan,reason,obs)
    with closing(sqlite3.connect(Path(source_db).resolve().as_uri()+'?mode=ro',uri=True,timeout=3)) as src:
        src.execute('PRAGMA query_only=ON');src.execute('BEGIN');src.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
        for i,(gid,obs,raw) in enumerate(src.execute('SELECT group_id,observed_at,CASE WHEN length(raw_json)<=2097152 THEN raw_json END FROM family_groups WHERE substr(season,1,7)=? ORDER BY group_id LIMIT 65',(season,))):
            check();require(i<64,'CWL group budget')
            try:
                g,_=load(raw);require(stamp(obs)<=now,'future group observation')
                require(gid not in groups,'ambiguous group id');groups[gid]=group_schedule(g,season)
            except (ValueError,KeyError,TypeError,AttributeError,OverflowError):
                groups[gid]=None;reasons['INVALID_GROUP']+=1
        membership=Counter(c for g in groups.values() if g for c in g[0] if c in CLANS)
        query='SELECT group_id,war_tag,round_number,observed_at,CASE WHEN length(raw_json)<=2097152 THEN raw_json END FROM family_wars WHERE substr(season,1,7)=? ORDER BY group_id,round_number,war_tag LIMIT 501'
        for i,(gid,wid,rnd,obs,raw) in enumerate(src.execute(query,(season,))):
            check();require(i<500,'CWL war row budget')
            scoped=[]
            try:
                w,b=load(raw)
                scoped=[c for c in CLANS if c in (w['clan']['tag'],w['opponent']['tag'])]
                if not scoped:continue
                counts['tracked_archive_rows']+=1
                if w.get('state')!='warEnded' and not include_live:
                    counts['nonfinal_rows_skipped']+=1
                    # A newer nonfinal observation after a known final is evidence conflict.
                    for c in scoped:
                        key=sha(encode(['CWL',c,wid]).encode())
                        if db.execute("SELECT 1 FROM evidence WHERE war_id=? AND observed_at<=? AND json_extract(payload,'$.state')='warEnded'",(key,stamp(obs).isoformat())).fetchone():
                            block(c,wid,'LATER_NONFINAL_CWL',stamp(obs).isoformat())
                    continue
                require(gid in groups and groups[gid] is not None,'group unavailable')
                members,mapping=groups[gid]
                sides={w['clan']['tag'],w['opponent']['tag']}
                require(len(sides)==2 and sides<=members and tag(wid) and mapping.get(wid)==rnd and type(rnd) is int,'schedule mismatch')
                for c in scoped:
                    round_seen[(rnd,c)].add(wid)
                require(not include_live or all(membership[c]==1 for c in scoped),'ambiguous CWL group membership')
                state=w.get('state')
                start,end,observed=map(stamp,(w['startTime'],w['endTime'],obs))
                require(start<end and observed<=now,'invalid CWL timing')
                require((state=='warEnded' and end<=observed) or (include_live and state=='preparation' and observed<start) or (include_live and state=='inWar' and start<=observed<end),'invalid CWL state timing')
                signature=canonical(w) if state!='preparation' else None
                # Reconcile dedicated home CWL archive and canonical attack rows where present.
                if CLANS[0] in scoped:
                    dedicated=src.execute('SELECT w.round_number,w.observed_at,CASE WHEN length(w.raw_json)<=2097152 THEN w.raw_json END FROM cwl_wars w JOIN cwl_seasons s ON s.season_id=w.season_id WHERE substr(s.season,1,7)=? AND s.clan_tag=? AND w.war_tag=? LIMIT 17',(season,CLANS[0],wid)).fetchall()
                    require(len(dedicated)<=16,'dedicated row bound')
                    ahead=False
                    for rn,ho,hr in dedicated:
                        hw,_=load(hr);require(rn==rnd,'dedicated round mismatch')
                        ht=stamp(ho)
                        require(ht<=now,'future home observation')
                        require({hw['clan']['tag'],hw['opponent']['tag']}==sides,'dedicated matchup mismatch')
                        if state=='warEnded':
                            if hw.get('state')=='warEnded':require(canonical(hw)==signature,'dedicated evidence conflict')
                            else:require(ht<=observed,'later dedicated nonfinal observation')
                        else:
                            hs=hw.get('state')
                            require(hs in ('preparation','inWar','warEnded'),'invalid dedicated state')
                            if hs=='warEnded':
                                require(ht>observed,'live observation after dedicated final')
                                ahead=True
                            elif ht>observed:ahead=True
                            elif ht==observed:
                                require(hs==state,'simultaneous state conflict')
                                if signature is not None:require(canonical(hw)==signature,'simultaneous dedicated conflict')
                    rows=src.execute('SELECT attack_order,attacker_tag,defender_tag,attacker_clan,stars,destruction,duration FROM cwl_attacks WHERE war_tag=? LIMIT 102',(wid,)).fetchall()
                    require(len(rows)<=100,'dedicated attack row budget')
                    aa={a['order']:(a['attacker_tag'],a['defender_tag'],a['attacker_clan'],a['stars'],a['destruction'],a['duration']) for a in signature[1]} if signature else {}
                    for row in rows:
                        if row[0] in aa:require(aa[row[0]]==tuple(row[1:]),'dedicated attack conflict')
                        elif state=='warEnded':raise ValueError('dedicated attack absent from final')
                        else:ahead=True
                    if ahead:
                        counts['home_source_ahead_skipped']+=1
                        continue
                for c in scoped:
                    r=project(w,c,obs,war_type='CWL',war_tag=wid,season=season,round_number=rnd,allow_live_cwl=include_live)
                    expected={'warEnded':'validated_final','inWar':'validated_live_observation','preparation':'observed_not_validated'}[state]
                    require(r and r['status']==expected,'unvalidated projection')
                    candidates.append((gid,wid,rnd,c,r,sha(b)))
            except (ValueError,KeyError,TypeError,AttributeError,OverflowError):
                counts['invalid_rows']+=1; reason='INVALID_OR_CONFLICTING_CWL' if include_live else 'INVALID_OR_CONFLICTING_FINAL_CWL'
                reasons[reason]+=1
                for c in scoped:block(c,wid,reason,str(obs))
        # A group/round cannot contain two distinct wars for the same tracked side.
    with db:
        db.execute('BEGIN IMMEDIATE')
        for gid,wid,rnd,c,r,raw_hash in candidates:
            if len(round_seen[(rnd,c)])>1:
                block(c,wid,'AMBIGUOUS_CWL_ROUND',r['observed_at'])
                counts['ambiguous_round_rows']+=1
                continue
            key=r['war_id'];payload=encode(r)
            identity=[raw_hash,gid,wid,rnd,c,r['observed_at']]
            # Keep the v1.2 evidence immutable; richer projections get a distinct
            # digest. The chronology validator admits only additive enrichment.
            if include_live and 'attack_facts' in r:identity.append('CWL_PROJECTION_1_3')
            d=sha(encode(identity).encode())
            ref='sqlite:family_wars:'+str(gid)+':'+wid
            # In shadow live mode, an unchanged latest raw payload is not a
            # new achievement observation. Freshness comes from the source snapshot.
            if include_live and r['state']!='warEnded':
                last=db.execute('SELECT raw_sha256,observed_at FROM evidence_sources WHERE war_id=? AND source=? ORDER BY observed_at DESC,digest DESC LIMIT 1',(key,ref)).fetchone()
                if last and last[0]==raw_hash and last[1]<=r['observed_at']:
                    counts['unchanged_live_reused']+=1
                    counts['metadata_perspectives' if r['state']=='preparation' else 'validated_perspectives']+=1
                    continue
            inserted=db.execute('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?)',(key,r['observed_at'],d,payload)).rowcount
            db.execute('INSERT OR IGNORE INTO evidence_sources VALUES(?,?,?,?,?,?)',(key,r['observed_at'],d,ref,raw_hash,sha(payload.encode())))
            counts['metadata_perspectives' if r['state']=='preparation' else 'validated_perspectives']+=1;counts['inserted_evidence']+=inserted
        for key,(c,reason,obs) in blocks.items():
            db.execute('INSERT OR IGNORE INTO war_review VALUES(?,?,?,?)',(key,c,reason,obs))
    counts.update({'group_records':len(groups),'raw_bytes_read':read_bytes,'blocked_wars':len(blocks)})
    return dict(season=season,coverage='ARCHIVED_CWL_LIVE_AND_FINAL_PARTIAL' if include_live else 'ARCHIVED_FINALIZED_CWL_PARTIAL',counts=dict(counts),warnings=dict(reasons))
