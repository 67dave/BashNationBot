"""Private, operator-only schema-2 archive candidate. No web or publication actions."""
import argparse, hashlib, json, re, sqlite3, os
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict
import recognition_ledger as old
import jsonschema

SCHEMA='''CREATE TABLE IF NOT EXISTS archive_inventory(episode_id TEXT PRIMARY KEY,title TEXT NOT NULL,publication_status TEXT NOT NULL,published_at TEXT,publication_evidence TEXT,actor TEXT NOT NULL,updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS archive_revisions(episode_id TEXT NOT NULL REFERENCES archive_inventory(episode_id),revision INTEGER NOT NULL,digest TEXT NOT NULL,canonical TEXT NOT NULL,original BLOB NOT NULL,actor TEXT NOT NULL,reviewed_at TEXT NOT NULL,script_exception INTEGER NOT NULL,PRIMARY KEY(episode_id,revision),UNIQUE(episode_id,digest));
CREATE TABLE IF NOT EXISTS archive_artifacts(episode_id TEXT NOT NULL,revision INTEGER NOT NULL,kind TEXT NOT NULL,filename TEXT NOT NULL,digest TEXT NOT NULL,content BLOB NOT NULL,PRIMARY KEY(episode_id,revision,kind),FOREIGN KEY(episode_id,revision) REFERENCES archive_revisions(episode_id,revision));
CREATE TABLE IF NOT EXISTS archive_audit(id INTEGER PRIMARY KEY,episode_id TEXT NOT NULL,action TEXT NOT NULL,actor TEXT NOT NULL,at TEXT NOT NULL,detail TEXT NOT NULL);'''
req=old.require

def canon(m): return json.dumps(m,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def sha(b): return hashlib.sha256(b).hexdigest()
def read(p,cap):
    with open(p,'rb') as f: b=f.read(cap+1)
    req(len(b)<=cap,'artifact exceeds cap'); return b

def unique(pairs):
    d={}
    for k,v in pairs:
        req(k not in d,'duplicate JSON key'); d[k]=v
    return d

def parse(raw):
    return json.loads(raw.decode('utf-8'),object_pairs_hook=unique,parse_constant=lambda x: (_ for _ in ()).throw(ValueError('nonfinite JSON')))

def timestamp(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00')); req(d.tzinfo is not None and d<=datetime.now(timezone.utc),'invalid publication time'); return d

def name_ok(s):
    req(s not in ('.','..') and not any(c in s for c in '/\\') and not any(ord(c)<32 or ord(c)==127 for c in s),'unsafe filename')

def validate(m):
    schema=json.loads(Path(__file__).with_name('recognition-manifest.schema.json').read_text())
    jsonschema.Draft202012Validator(schema,format_checker=jsonschema.FormatChecker()).validate(m)
    req(m['title'].strip(),'empty title')
    for a in (m['video'],m['script'],m['as_aired_pdf']):
        if a: name_ok(a['filename'])
    if m['publication_status']=='PUBLISHED':
        req(m['published_at'] and m['publication_evidence'] and m['publication_evidence'].strip(),'publication evidence required'); timestamp(m['published_at'])
    else: req(m['published_at'] is None,'unverified publication timestamp')
    if m['review_status']=='REVIEWED': req(m['review_basis'] and m['review_basis'].strip(),'review basis required')
    req((m['script'] is None)==bool(m['missing_script_reason'] and m['missing_script_reason'].strip()),'script exception inconsistent')
    req((m['revision']==1)==(m['supersedes_sha256'] is None),'invalid revision chain')
    def interval(x): req(type(x['start_ms']) is int and type(x['end_ms']) is int and 0<=x['start_ms']<x['end_ms']<=m['runtime_ms'],'invalid interval')
    def index(items,key):
        out={}
        for x in items:
            req(x[key] not in out,'duplicate '+key); interval(x); out[x[key]]=x
        return out
    segments=index(m['segments'],'segment_id'); stories=index(m['stories'],'story_id'); evidence=index(m['evidence'],'evidence_id')
    prev=0
    for s in sorted(segments.values(),key=lambda x:x['start_ms']):
        req(s['start_ms']==prev,'segment timeline gap or overlap'); prev=s['end_ms']
    req(prev==m['runtime_ms'],'incomplete segment timeline')
    subjects={}; tags={}; by_segment=defaultdict(set); anonymous=defaultdict(list); unknown_count=set()
    for st in stories.values():
        seg=segments.get(st['segment_id']); req(seg is not None,'unknown segment'); req(seg['start_ms']<=st['start_ms']<st['end_ms']<=seg['end_ms'],'story outside segment')
        sid=st['segment_id']; n=st['story_subject_count']; a=st['anonymous_subject_count']; rs=st['recognitions']; seen=set()
        if n is not None: req(a is not None and n==len(rs)+a,'story count mismatch')
        else: unknown_count.add(sid)
        anonymous[sid].append(a)
        for r in rs:
            k=r['subject_id']; tag=r['player_tag']; attr=r['attributes']; req(k not in seen,'duplicate subject in story'); seen.add(k); by_segment[sid].add(k)
            if k in subjects and tag and subjects[k]: req(subjects[k]==tag,'subject tag conflict')
            if tag: req(tag not in tags or tags[tag]==k,'tag assigned to multiple subjects'); tags[tag]=k; subjects[k]=tag
            else: subjects.setdefault(k,None)
            req(r['player_name'].strip(),'blank subject name')
            req(any(attr[x] is True for x in ('name_displayed','name_spoken','featured','offensive_replay','defensive_replay')),'no positive recognition')
            refs=r['evidence_ids']; req(refs and len(refs)==len(set(refs)),'missing or duplicate evidence')
            for ref in refs:
                ev=evidence.get(ref); req(ev is not None,'unknown evidence'); req(st['start_ms']<=ev['start_ms']<ev['end_ms']<=st['end_ms'],'evidence outside story')
            for key in ('screen_time_ms','replay_duration_ms'):
                v=r[key]; req(v is None or type(v) is int and v<=st['end_ms']-st['start_ms'],'duration exceeds story')
            if r['individual_replay']:
                req(n==1 and len(rs)==1 and a==0 and attr['featured'] is True and (attr['offensive_replay'] is True or attr['defensive_replay'] is True),'individual replay requires solo story')
                req(any(evidence[x]['kind']=='REPLAY' for x in refs),'missing replay evidence')
    for sid,s in segments.items():
        n=s['segment_subject_count']; counts=anonymous[sid]; named=len(by_segment[sid]); positive=[x for x in counts if x]
        if n is not None:
            req(sid not in unknown_count and None not in counts,'unknown story count requires unknown segment count')
            # Anonymous overlap cannot be established with this interchange format.
            req(not positive or (len(counts)==1),'anonymous overlap unresolved; segment count must be null')
            req(n==named+sum(positive),'segment count mismatch')
    return m

def connect(p,write=False):
    db=old.connect(p,write)
    if write: db.executescript(SCHEMA)
    return db

def register(db,eid,title,status,at,evidence,actor):
    req(re.fullmatch('[A-Za-z0-9_-]{1,100}',eid) and title.strip() and actor.strip(),'invalid inventory')
    req(status in ('PUBLISHED','UNPUBLISHED','UNKNOWN'),'invalid publication state')
    if status=='PUBLISHED': req(at and evidence and evidence.strip(),'publication proof required'); timestamp(at)
    else: req(at is None,'unexpected publication date')
    with db:
        db.execute('BEGIN IMMEDIATE'); prev=db.execute('SELECT title,publication_status,published_at,publication_evidence FROM archive_inventory WHERE episode_id=?',(eid,)).fetchone()
        values=(title,status,at,evidence)
        if prev:
            req(prev==values,'inventory conflict; correction requires reviewed revision'); return 'UNCHANGED'
        db.execute('INSERT INTO archive_inventory VALUES(?,?,?,?,?,?,?)',(eid,*values,actor,old.now()))
        db.execute('INSERT INTO archive_audit(episode_id,action,actor,at,detail) VALUES(?,?,?,?,?)',(eid,'REGISTER',actor,old.now(),canon(values)))
    return 'REGISTERED'

def bundle(db,manifest,script,pdf,actor,exception=False):
    req(actor.strip() and pdf is not None,'operator identity and PDF required'); raw=read(manifest,4*1024**2); m=validate(parse(raw)); req(m['review_status']=='REVIEWED','review required'); req(m['publication_status']=='PUBLISHED','publication required for this commit operation')
    req(not m['episode_id'].startswith('SYNTHETIC_'),'synthetic episode prohibited')
    if m['script'] is None: req(exception and script is None,'explicit missing-script exception required')
    else: req(script is not None and not exception,'script required')
    artifacts=[]
    for kind,path,cap in [('script',script,8*1024**2),('as_aired_pdf',pdf,32*1024**2)]:
        if path is None: continue
        b=read(path,cap); meta=m[kind]; req(Path(path).name==meta['filename'] and sha(b)==meta['sha256'],'artifact filename/hash mismatch: '+kind)
        if kind=='as_aired_pdf': req(b.startswith(b'%PDF-') and b'%%EOF' in b[-2048:],'invalid PDF envelope')
        else: req(Path(path).suffix.lower() in ('.md','.txt','.docx','.pdf'),'unsupported script extension')
        artifacts.append((kind,meta['filename'],meta['sha256'],b))
    eid=m['episode_id']; rev=m['revision']; h=sha(canon(m).encode('utf-8'))
    with db:
        db.execute('BEGIN IMMEDIATE')
        # Do not silently merge schema-1 reviewed records into a new chain.
        req(not db.execute('SELECT 1 FROM manifests WHERE episode_id=?',(eid,)).fetchone(),'schema-1 episode requires explicit migration')
        existing=db.execute('SELECT digest FROM archive_revisions WHERE episode_id=? AND revision=?',(eid,rev)).fetchone()
        if existing: req(existing[0]==h,'revision conflict'); return 'UNCHANGED'
        prev=db.execute('SELECT revision,digest FROM archive_revisions WHERE episode_id=? ORDER BY revision DESC LIMIT 1',(eid,)).fetchone()
        req(rev==(prev[0]+1 if prev else 1) and m['supersedes_sha256']==(prev[1] if prev else None),'revision chain mismatch')
        vals=(m['title'],m['publication_status'],m['published_at'],m['publication_evidence'],actor,old.now())
        db.execute('INSERT INTO archive_inventory VALUES(?,?,?,?,?,?,?) ON CONFLICT(episode_id) DO UPDATE SET title=excluded.title,publication_status=excluded.publication_status,published_at=excluded.published_at,publication_evidence=excluded.publication_evidence,actor=excluded.actor,updated_at=excluded.updated_at',(eid,*vals))
        db.execute('INSERT INTO archive_revisions VALUES(?,?,?,?,?,?,?,?)',(eid,rev,h,canon(m),raw,actor,old.now(),int(exception)))
        for a in artifacts: db.execute('INSERT INTO archive_artifacts VALUES(?,?,?,?,?,?)',(eid,rev,*a))
        db.execute('INSERT INTO archive_audit(episode_id,action,actor,at,detail) VALUES(?,?,?,?,?)',(eid,'REVIEWED_COMMIT',actor,old.now(),h))
    return h

def report(db):
    base=old.report(db); result={'schema_version':2,'visibility':'PRIVATE_BACKEND','historical_unreconciled':base['historical_unreconciled'],'legacy_schema1':{'episodes':base['episodes'],'reviewed_aired_occurrences':base['reviewed_aired_occurrences']},'episodes':[],'reviewed_tagged_occurrences':[],'reviewed_unresolved_occurrences':[]}
    for eid,title,status,at in db.execute('SELECT episode_id,title,publication_status,published_at FROM archive_inventory ORDER BY episode_id'):
        row=db.execute('SELECT revision,digest,canonical,script_exception FROM archive_revisions WHERE episode_id=? ORDER BY revision DESC LIMIT 1',(eid,)).fetchone()
        e={'episode_id':eid,'title':title,'publication_status':status,'published_at':at,'recognition_status':'PENDING' if not row else 'REVIEWED','distribution_status':'PRIVATE_ONLY'}; result['episodes'].append(e)
        if not row: continue
        rev,h,raw,exc=row; m=json.loads(raw); e.update(revision=rev,manifest_sha256=h,archive_status='SCRIPT_EXCEPTION' if exc else 'ARTIFACTS_PRESENT',video_verification='OPERATOR_ATTESTED_REFERENCE_ONLY')
        segs={s['segment_id']:s for s in m['segments']}
        for s in m['stories']:
            for r in s['recognitions']:
                a=r['attributes']; level='FEATURED' if a['featured'] is True else 'SPOKEN' if a['name_spoken'] is True else 'VISUAL' if a['name_displayed'] is True else 'UNKNOWN'
                record=dict(r,episode_id=eid,revision=rev,published_at=at,season=m['season'],story_id=s['story_id'],segment=segs[s['segment_id']]['name'],story_subject_count=s['story_subject_count'],segment_subject_count=segs[s['segment_id']]['segment_subject_count'],level=level)
                result['reviewed_tagged_occurrences' if r['player_tag'] else 'reviewed_unresolved_occurrences'].append(record)
    return result

def main():
    p=argparse.ArgumentParser(); p.add_argument('--db',required=True); sp=p.add_subparsers(dest='action',required=True)
    sp.add_parser('init'); sp.add_parser('report'); v=sp.add_parser('validate'); v.add_argument('manifest')
    r=sp.add_parser('register'); r.add_argument('episode'); r.add_argument('title'); r.add_argument('--status',choices=['PUBLISHED','UNPUBLISHED','UNKNOWN'],required=True); r.add_argument('--published-at'); r.add_argument('--publication-evidence'); r.add_argument('--actor',required=True)
    c=sp.add_parser('commit'); c.add_argument('manifest'); c.add_argument('--script'); c.add_argument('--pdf',required=True); c.add_argument('--actor',required=True); c.add_argument('--missing-script-exception',action='store_true')
    g=sp.add_parser('get'); g.add_argument('episode'); g.add_argument('revision',type=int); g.add_argument('kind',choices=['script','as_aired_pdf','manifest']); g.add_argument('output')
    a=p.parse_args()
    if a.action=='validate': validate(parse(read(a.manifest,4*1024**2))); print('STRUCTURAL AND CROSS-FIELD VALIDATION PASS'); return
    with connect(a.db,a.action in ('init','register','commit')) as db:
        if a.action=='init': result='INITIALIZED'
        elif a.action=='report': result=report(db)
        elif a.action=='register': result=register(db,a.episode,a.title,a.status,a.published_at,a.publication_evidence,a.actor)
        elif a.action=='commit': result=bundle(db,a.manifest,a.script,a.pdf,a.actor,a.missing_script_exception)
        else:
            if a.kind=='manifest':
                row=db.execute('SELECT original,canonical,digest FROM archive_revisions WHERE episode_id=? AND revision=?',(a.episode,a.revision)).fetchone(); req(row and sha(canon(parse(row[0])).encode())==row[2] and canon(parse(row[0]))==row[1],'manifest absent or corrupt')
            else:
                row=db.execute('SELECT content,digest FROM archive_artifacts WHERE episode_id=? AND revision=? AND kind=?',(a.episode,a.revision,a.kind)).fetchone(); req(row and sha(row[0])==row[1],'artifact absent or corrupt')
            os.umask(0o077)
            with open(a.output,'xb') as f: f.write(row[0])
            result='EXTRACTED'
        print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
