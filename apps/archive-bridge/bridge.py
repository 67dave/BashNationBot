"""Operator-only read-only newsroom query candidate; no transport or write operations."""
import argparse,json,sqlite3,re,time
from pathlib import Path
from contextlib import closing
import archive
MAX_RESPONSE=1024*1024
MAX_MANIFEST=4*1024*1024
ID=re.compile(r'[A-Za-z0-9_-]{1,100}\Z')

def request(raw):
    if len(raw)>4096: raise ValueError('request too large')
    q=archive.parse(raw)
    if not isinstance(q,dict) or type(q.get('schema_version')) is not int or q['schema_version']!=1: raise ValueError('schema')
    op=q.get('operation')
    fields={'summary':set(),'list_episodes':{'after','limit'},'episode':{'episode_id'},'recognition':{'episode_id','offset','limit'}}
    if not isinstance(op,str) or op not in fields or set(q)-fields[op]-{'schema_version','operation'}: raise ValueError('operation/fields')
    for k in ('episode_id','after'):
        if k in q and (not isinstance(q[k],str) or not ID.fullmatch(q[k])): raise ValueError(k)
    if op in ('episode','recognition') and 'episode_id' not in q: raise ValueError('episode required')
    if type(q.get('limit',20)) is not int or not 1<=q.get('limit',20)<=50: raise ValueError('limit')
    if type(q.get('offset',0)) is not int or not 0<=q.get('offset',0)<=250000: raise ValueError('offset')
    return q

def inventory(db,eid):
    r=db.execute('SELECT title,publication_status,published_at FROM archive_inventory WHERE episode_id=?',(eid,)).fetchone()
    old=db.execute('SELECT title FROM episodes WHERE id=?',(eid,)).fetchone()
    if not r and not old: return None
    e={'episode_id':eid,'title':r[0] if r else old[0],'publication_status':r[1] if r else 'UNKNOWN','published_at':r[2] if r else None,'distribution_status':'PRIVATE_ONLY','recognition_status':'PENDING','revision':None,'manifest_sha256':None,'artifact_presence':{'script':False,'as_aired_pdf':False,'manifest':False},'legacy_script_count':db.execute('SELECT count(*) FROM scripts WHERE episode_id=?',(eid,)).fetchone()[0],'legacy_schema1_revision_count':db.execute('SELECT count(*) FROM manifests WHERE episode_id=?',(eid,)).fetchone()[0]}
    row=db.execute('SELECT revision,digest,script_exception FROM archive_revisions WHERE episode_id=? ORDER BY revision DESC LIMIT 1',(eid,)).fetchone()
    if row:
        rev,h,exc=row; e.update(revision=rev,manifest_sha256=h,recognition_status='REVIEWED',script_exception=bool(exc),video_verification='OPERATOR_ATTESTED_REFERENCE_ONLY')
        e['artifact_presence']['manifest']=True
        for (kind,) in db.execute('SELECT kind FROM archive_artifacts WHERE episode_id=? AND revision=?',(eid,rev)):
            if kind in ('script','as_aired_pdf'): e['artifact_presence'][kind]=True
        e['archive_status']='ARTIFACTS_PRESENT' if e['artifact_presence']['as_aired_pdf'] and (e['artifact_presence']['script'] or exc) else 'INCOMPLETE'
    elif e['legacy_schema1_revision_count']: e['recognition_status']='LEGACY_SCHEMA1_SEPARATE'
    return e

def query(db,q):
    op=q['operation']; limit=q.get('limit',20)
    if op=='summary':
        return {'historical_unreconciled_rows':db.execute('SELECT count(*) FROM legacy_rows').fetchone()[0],'historical_reported_status_counts':dict(db.execute("SELECT CASE json_extract(record,'$.status') WHEN 'aired' THEN 'reported_aired' WHEN 'not aired' THEN 'reported_unaired' WHEN 'candidate' THEN 'candidate' ELSE 'unknown' END AS status,count(*) FROM legacy_rows GROUP BY 1")),'schema1_revisions':db.execute('SELECT count(*) FROM manifests').fetchone()[0],'schema2_revisions':db.execute('SELECT count(*) FROM archive_revisions').fetchone()[0],'episode_count':db.execute('SELECT count(*) FROM (SELECT episode_id FROM archive_inventory UNION SELECT id FROM episodes)').fetchone()[0]}
    if op=='list_episodes':
        ids=[r[0] for r in db.execute('SELECT eid FROM (SELECT episode_id AS eid FROM archive_inventory UNION SELECT id AS eid FROM episodes) WHERE eid>? ORDER BY eid LIMIT ?',(q.get('after',''),limit+1))]; page=ids[:limit]
        return {'episodes':[inventory(db,i) for i in page],'next_after':page[-1] if len(ids)>limit else None}
    e=inventory(db,q['episode_id'])
    if e is None: return {'match_status':'NOT_FOUND'}
    if op=='episode':
        return {'match_status':'MATCHED','episode':e,'revisions':[{'revision':r,'manifest_sha256':h} for r,h in db.execute('SELECT revision,digest FROM archive_revisions WHERE episode_id=? ORDER BY revision DESC LIMIT 50',(q['episode_id'],))],'revision_history_limit':50}
    if e['revision'] is None: return {'match_status':'MATCHED','recognition_status':e['recognition_status'],'occurrences':[],'next_offset':None}
    row=db.execute('SELECT length(CAST(canonical AS BLOB)),canonical FROM archive_revisions WHERE episode_id=? AND revision=? AND length(CAST(canonical AS BLOB))<=?',(q['episode_id'],e['revision'],MAX_MANIFEST)).fetchone()
    if not row: raise ValueError('manifest unavailable')
    m=archive.parse(row[1].encode()); seg={x['segment_id']:x for x in m['segments']}; offset=q.get('offset',0); out=[]; n=0
    for s in m['stories']:
        for r in s['recognitions']:
            if offset<=n<offset+limit:
                a=r['attributes']; level='FEATURED' if a['featured'] is True else 'SPOKEN' if a['name_spoken'] is True else 'VISUAL' if a['name_displayed'] is True else 'UNKNOWN'
                out.append(dict({k:r[k] for k in ('subject_id','player_tag','player_name','clan_tag','attributes','individual_replay')},level=level,story_id=s['story_id'],segment=seg[s['segment_id']]['name'],story_subject_count=s['story_subject_count'],segment_subject_count=seg[s['segment_id']]['segment_subject_count'],start_ms=s['start_ms'],end_ms=s['end_ms']))
            n+=1
    return {'match_status':'MATCHED','recognition_status':'REVIEWED','revision':e['revision'],'manifest_sha256':e['manifest_sha256'],'occurrences':out,'next_offset':offset+limit if n>offset+limit else None}

def run(path,raw):
    q=request(raw)
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
        db.execute('PRAGMA query_only=ON'); deadline=time.monotonic()+5; db.set_progress_handler(lambda: int(time.monotonic()>deadline),1000); db.execute('BEGIN')
        result=query(db,q)
    b=json.dumps({'schema_version':1,'visibility':'PRIVATE_NEWSROOM','result':result},ensure_ascii=False,allow_nan=False).encode()
    if len(b)>MAX_RESPONSE: raise ValueError('response too large')
    return b

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--db',required=True); p.add_argument('--request',required=True); a=p.parse_args(); print(run(a.db,a.request.encode()).decode())
