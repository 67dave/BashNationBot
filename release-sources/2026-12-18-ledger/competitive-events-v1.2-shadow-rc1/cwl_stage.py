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
    sides,rosters,attacks=normalize_war(raw,1)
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

def ingest(db,source_db,season):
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
        query='SELECT group_id,war_tag,round_number,observed_at,CASE WHEN length(raw_json)<=2097152 THEN raw_json END FROM family_wars WHERE substr(season,1,7)=? ORDER BY group_id,round_number,war_tag LIMIT 501'
        for i,(gid,wid,rnd,obs,raw) in enumerate(src.execute(query,(season,))):
            check();require(i<500,'CWL war row budget')
            scoped=[]
            try:
                w,b=load(raw)
                scoped=[c for c in CLANS if c in (w['clan']['tag'],w['opponent']['tag'])]
                if not scoped:continue
                counts['tracked_archive_rows']+=1
                if w.get('state')!='warEnded':
                    counts['nonfinal_rows_skipped']+=1
                    # A newer nonfinal observation after a known final is evidence conflict.
                    for c in scoped:
                        key=sha(encode(['CWL',c,wid]).encode())
                        if db.execute('SELECT 1 FROM evidence WHERE war_id=? AND observed_at<=?',(key,stamp(obs).isoformat())).fetchone():
                            block(c,wid,'LATER_NONFINAL_CWL',stamp(obs).isoformat())
                    continue
                require(gid in groups and groups[gid] is not None,'group unavailable')
                members,mapping=groups[gid]
                sides={w['clan']['tag'],w['opponent']['tag']}
                require(len(sides)==2 and sides<=members and tag(wid) and mapping.get(wid)==rnd and type(rnd) is int,'schedule mismatch')
                require(stamp(w['startTime'])<stamp(w['endTime'])<=stamp(obs)<=now,'invalid final timing')
                signature=canonical(w)
                # Reconcile dedicated home CWL archive and canonical attack rows where present.
                if CLANS[0] in scoped:
                    dedicated=src.execute('SELECT w.round_number,w.observed_at,CASE WHEN length(w.raw_json)<=2097152 THEN w.raw_json END FROM cwl_wars w JOIN cwl_seasons s ON s.season_id=w.season_id WHERE substr(s.season,1,7)=? AND s.clan_tag=? AND w.war_tag=? LIMIT 17',(season,CLANS[0],wid)).fetchall()
                    require(len(dedicated)<=16,'dedicated row bound')
                    for rn,ho,hr in dedicated:
                        hw,_=load(hr);require(rn==rnd,'dedicated round mismatch')
                        if hw.get('state')=='warEnded':require(canonical(hw)==signature,'dedicated evidence conflict')
                        else:require(stamp(ho)<=stamp(obs),'later dedicated nonfinal observation')
                    aa={a['order']:(a['attacker_tag'],a['defender_tag'],a['attacker_clan'],a['stars'],a['destruction'],a['duration']) for a in signature[1]}
                    rows=src.execute('SELECT attack_order,attacker_tag,defender_tag,attacker_clan,stars,destruction,duration FROM cwl_attacks WHERE war_tag=? LIMIT 102',(wid,)).fetchall()
                    require(len(rows)<=100 and all(aa.get(r[0])==tuple(r[1:]) for r in rows),'dedicated attack conflict')
                for c in scoped:
                    r=project(w,c,obs,war_type='CWL',war_tag=wid,season=season,round_number=rnd)
                    require(r and r['status']=='validated_final','unvalidated projection')
                    round_seen[(gid,rnd,c)].add(wid)
                    candidates.append((gid,wid,rnd,c,r,sha(b)))
            except (ValueError,KeyError,TypeError,AttributeError,OverflowError):
                counts['invalid_rows']+=1; reasons['INVALID_OR_CONFLICTING_FINAL_CWL']+=1
                for c in scoped:block(c,wid,'INVALID_OR_CONFLICTING_FINAL_CWL',str(obs))
        # A group/round cannot contain two distinct wars for the same tracked side.
    with db:
        db.execute('BEGIN IMMEDIATE')
        for gid,wid,rnd,c,r,raw_hash in candidates:
            if len(round_seen[(gid,rnd,c)])>1:
                block(c,wid,'AMBIGUOUS_CWL_ROUND',r['observed_at'])
                counts['ambiguous_round_rows']+=1
                continue
            key=r['war_id'];payload=encode(r);d=sha(encode([raw_hash,gid,wid,rnd,c,r['observed_at']]).encode())
            ref='sqlite:family_wars:'+str(gid)+':'+wid
            inserted=db.execute('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?)',(key,r['observed_at'],d,payload)).rowcount
            db.execute('INSERT OR IGNORE INTO evidence_sources VALUES(?,?,?,?,?,?)',(key,r['observed_at'],d,ref,raw_hash,sha(payload.encode())))
            counts['validated_perspectives']+=1;counts['inserted_evidence']+=inserted
        for key,(c,reason,obs) in blocks.items():
            db.execute('INSERT OR IGNORE INTO war_review VALUES(?,?,?,?)',(key,c,reason,obs))
    counts.update({'group_records':len(groups),'raw_bytes_read':read_bytes,'blocked_wars':len(blocks)})
    return dict(season=season,coverage='ARCHIVED_FINALIZED_CWL_PARTIAL',counts=dict(counts),warnings=dict(reasons))
