"""Private standalone BNSN recognition archive foundation; no live integration."""
import argparse, csv, hashlib, io, json, os, re, sqlite3
from datetime import datetime, timezone
from pathlib import Path

ATTRS = ('name_displayed','name_spoken','individual_analysis','offensive_replay','defensive_replay','featured','primary_subject')
MAX = 8*1024*1024
SCHEMA = '''
CREATE TABLE IF NOT EXISTS legacy_sources(digest TEXT PRIMARY KEY, filename TEXT NOT NULL, content BLOB NOT NULL, imported_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS legacy_rows(digest TEXT REFERENCES legacy_sources(digest), row_id TEXT, record TEXT NOT NULL, PRIMARY KEY(digest,row_id));
CREATE TABLE IF NOT EXISTS episodes(id TEXT PRIMARY KEY, title TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS scripts(episode_id TEXT REFERENCES episodes(id), digest TEXT, filename TEXT NOT NULL, content BLOB NOT NULL, imported_at TEXT NOT NULL, PRIMARY KEY(episode_id,digest));
CREATE TABLE IF NOT EXISTS manifests(episode_id TEXT REFERENCES episodes(id), revision INTEGER, digest TEXT NOT NULL, document TEXT NOT NULL, imported_at TEXT NOT NULL, PRIMARY KEY(episode_id,revision), UNIQUE(episode_id,digest));
'''
def now(): return datetime.now(timezone.utc).isoformat()
def require(ok, message):
    if not ok: raise ValueError(message)
def canonical(x): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def digest(b): return hashlib.sha256(b).hexdigest()
def load(path):
    with open(path,'rb') as f: b=f.read(MAX+1)
    require(len(b)<=MAX,'file exceeds size limit'); return b
def connect(path, write=False):
    p=Path(path).resolve()
    if write:
        os.umask(0o077); db=sqlite3.connect(str(p),timeout=15)
    else: db=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=15)
    db.execute('PRAGMA foreign_keys=ON')
    if write: db.executescript(SCHEMA)
    else: db.execute('PRAGMA query_only=ON')
    return db

def legacy(db,path):
    b=load(path); h=digest(b); name=Path(path).name
    rows=[]
    if Path(path).suffix.lower()=='.csv':
        rows=list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))
        require(rows and all(set(('season','clan','player','player_tag','round','coverage_type','status','details'))<=set(r) and None not in r for r in rows),'invalid legacy CSV')
        for i,r in enumerate(rows): r['source_row_number']=i+2
        require(all(r['status'] in ('aired','not aired','candidate') for r in rows),'unknown legacy status')
    with db:
        db.execute('INSERT OR IGNORE INTO legacy_sources VALUES(?,?,?,?)',(h,name,b,now()))
        for r in rows: db.execute('INSERT OR IGNORE INTO legacy_rows VALUES(?,?,?)',(h,str(r['source_row_number']),canonical(r)))
    return {'source':h,'rows':len(rows),'status':'HISTORICAL_UNRECONCILED'}

def attach_script(db,eid,title,path):
    require(bool(re.fullmatch(r'[A-Za-z0-9_-]{1,100}',eid)) and bool(title.strip()),'invalid episode')
    require(Path(path).suffix.lower() in ('.txt','.md','.docx','.pdf'),'unsupported script format')
    b=load(path); h=digest(b)
    with db:
        db.execute('INSERT OR IGNORE INTO episodes VALUES(?,?)',(eid,title))
        require(db.execute('SELECT title FROM episodes WHERE id=?',(eid,)).fetchone()[0]==title,'episode title mismatch')
        db.execute('INSERT OR IGNORE INTO scripts VALUES(?,?,?,?,?)',(eid,h,Path(path).name,b,now()))
    return {'episode_id':eid,'script_sha256':h,'recognition_status':'PENDING_REVIEW'}

def validate(m):
    require(m.get('schema_version')==1,'unsupported schema')
    require(bool(re.fullmatch(r'[A-Za-z0-9_-]{1,100}',m.get('episode_id',''))),'invalid episode id')
    require(isinstance(m.get('season'),str) and re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])',m['season']),'season required')
    require(m.get('status')=='PUBLISHED_REVIEWED','only reviewed published manifests accepted')
    require(isinstance(m.get('reviewer'),str) and m['reviewer'].strip(),'reviewer required')
    require(isinstance(m.get('review_basis'),str) and m['review_basis'].strip(),'review evidence required')
    d=datetime.fromisoformat(m['published_at']); require(d.tzinfo is not None,'publication offset required')
    require(d<=datetime.now(timezone.utc),'future publication')
    require(type(m.get('revision')) is int and m['revision']>=1,'invalid revision')
    require(isinstance(m.get('stories'),list) and len(m['stories'])<=500,'invalid stories')
    seen=set()
    for s in m['stories']:
        key=s['story_id']; require(isinstance(key,str) and key and key not in seen,'duplicate/invalid story id'); seen.add(key)
        require(isinstance(s.get('segment'),str) and s['segment'].strip(),'segment required')
        n=s.get('story_subject_count'); require(n is None or type(n) is int and n>=1,'invalid subject count')
        p=s['recognitions']; require(isinstance(p,list) and len(p)<=500,'invalid recognitions')
        tags=set(); focus=0
        for r in p:
            tag=r['player_tag']; require(bool(re.fullmatch(r'#[A-Z0-9]{3,20}',tag)) and tag not in tags,'duplicate/invalid player tag'); tags.add(tag)
            require(isinstance(r.get('player_name'),str) and r['player_name'].strip(),'player name required')
            require(r.get('clan_tag') is None or bool(re.fullmatch(r'#[A-Z0-9]{3,20}',r['clan_tag'])),'invalid clan tag')
            require(r.get('status') in ('AIRED','NOT_AIRED','CANDIDATE'),'invalid recognition status')
            a=r['attributes']; require(set(a)==set(ATTRS) and all(v is None or type(v) is bool for v in a.values()),'attributes must be true/false/null')
            if r['status']=='AIRED':
                require(any(a[k] is True for k in ('name_displayed','name_spoken','featured','offensive_replay','defensive_replay')),'no recognition evidence')
                focus+=int(a['featured'] is True)
                if r.get('individual_replay') is True: require(n==1 and a['featured'] is True and (a['offensive_replay'] is True or a['defensive_replay'] is True),'individual replay must be its own story')
        require(n is None or focus<=n,'featured subjects exceed declared story size')
        seg=s.get('segment_subject_count'); require(seg is None or type(seg) is int and seg>=1 and (n is None or seg>=n),'invalid segment subject count')
    return m

def commit(db,m):
    validate(m); eid=m['episode_id']; rev=m['revision']; raw=canonical(m); h=digest(raw.encode())
    with db:
        db.execute('BEGIN IMMEDIATE')
        prev=db.execute('SELECT revision,digest FROM manifests WHERE episode_id=? ORDER BY revision DESC LIMIT 1',(eid,)).fetchone()
        existing=db.execute('SELECT digest FROM manifests WHERE episode_id=? AND revision=?',(eid,rev)).fetchone()
        if existing:
            require(existing[0]==h,'revision conflict'); return 'UNCHANGED'
        require(rev==(prev[0]+1 if prev else 1),'revision must be sequential')
        require(m.get('supersedes_sha256')==(prev[1] if prev else None),'previous revision mismatch')
        require(db.execute('SELECT 1 FROM scripts WHERE episode_id=? AND digest=?',(eid,m['script_sha256'])).fetchone() is not None,'unknown archived script')
        db.execute('INSERT INTO manifests VALUES(?,?,?,?,?)',(eid,rev,h,raw,now()))
    return h

def report(db):
    legacy_rows=[json.loads(x[0]) for x in db.execute('SELECT record FROM legacy_rows ORDER BY digest,CAST(row_id AS INTEGER)')]
    episodes=[]; active=[]
    for eid,title in db.execute('SELECT id,title FROM episodes ORDER BY id'):
        row=db.execute('SELECT revision,digest,document FROM manifests WHERE episode_id=? ORDER BY revision DESC LIMIT 1',(eid,)).fetchone()
        scripts=[{'sha256':h,'filename':n,'imported_at':t} for h,n,t in db.execute('SELECT digest,filename,imported_at FROM scripts WHERE episode_id=? ORDER BY imported_at',(eid,))]
        episodes.append({'episode_id':eid,'title':title,'scripts':scripts,'recognition_status':'REVIEWED' if row else 'PENDING_REVIEW','revision':row[0] if row else None,'manifest_sha256':row[1] if row else None})
        if row:
            m=json.loads(row[2])
            for s in m['stories']:
                for r in s['recognitions']:
                    if r['status']=='AIRED': active.append(dict(r,episode_id=eid,season=m['season'],published_at=m['published_at'],story_id=s['story_id'],segment=s['segment'],segment_subject_count=s.get('segment_subject_count'),story_subject_count=s.get('story_subject_count')))
    return {'schema_version':1,'visibility':'PRIVATE_BACKEND','historical_unreconciled':{'rows':len(legacy_rows),'reported_aired':sum(r['status']=='aired' for r in legacy_rows),'records':legacy_rows},'episodes':episodes,'reviewed_aired_occurrences':active}

def main():
    p=argparse.ArgumentParser(); p.add_argument('--db',required=True); sub=p.add_subparsers(dest='action',required=True)
    a=sub.add_parser('import-legacy'); a.add_argument('path')
    a=sub.add_parser('archive-script'); a.add_argument('episode'); a.add_argument('title'); a.add_argument('path')
    a=sub.add_parser('commit-reviewed'); a.add_argument('manifest')
    sub.add_parser('report')
    a=sub.add_parser('get-script'); a.add_argument('episode'); a.add_argument('sha256'); a.add_argument('output')
    a=p.parse_args(); db=connect(a.db,a.action not in ('report','get-script'))
    try:
        if a.action=='import-legacy': result=legacy(db,a.path)
        elif a.action=='archive-script': result=attach_script(db,a.episode,a.title,a.path)
        elif a.action=='commit-reviewed': result=commit(db,json.loads(load(a.manifest)))
        elif a.action=='report': result=report(db)
        else:
            row=db.execute('SELECT content FROM scripts WHERE episode_id=? AND digest=?',(a.episode,a.sha256)).fetchone(); require(row is not None,'script not found'); require(digest(row[0])==a.sha256,'script integrity mismatch')
            os.umask(0o077)
            with open(a.output,'xb') as f: f.write(row[0])
            result={'written':a.output}
        print(json.dumps(result,ensure_ascii=False,indent=2))
    finally: db.close()
if __name__=='__main__': main()
