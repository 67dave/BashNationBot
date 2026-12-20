"""Private, isolated evidence-backed candidate ledger. No actual awards or delivery."""
import argparse, hashlib, json, os, re, sqlite3, stat
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from contextlib import closing
from reference_audit import CLANS,KINDS,SUM_FIELDS,aggregate

VERSION='1.0-stage'
AUDIT_STATUS='READ_ONLY_CANDIDATES_NOT_AWARDS'
CAP=4*1024*1024
ROOT=Path(__file__).resolve().parent
MONTH=re.compile(r'\d{4}-(0[1-9]|1[0-2])\Z')
TAG=re.compile(r'#[A-Z0-9]{3,15}\Z')
DDL="""
CREATE TABLE IF NOT EXISTS runs(audit_sha TEXT PRIMARY KEY,season TEXT NOT NULL,observed_at TEXT NOT NULL,coverage TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS candidate_revisions(candidate_id TEXT NOT NULL,revision INTEGER NOT NULL,
  kind TEXT NOT NULL,period TEXT NOT NULL,player_tag TEXT NOT NULL,material_sha TEXT NOT NULL,
  payload TEXT NOT NULL,audit_sha TEXT NOT NULL REFERENCES runs(audit_sha),PRIMARY KEY(candidate_id,revision));
CREATE TABLE IF NOT EXISTS observations(audit_sha TEXT NOT NULL REFERENCES runs(audit_sha),
  candidate_id TEXT NOT NULL,revision INTEGER NOT NULL,
  PRIMARY KEY(audit_sha,candidate_id),FOREIGN KEY(candidate_id,revision) REFERENCES candidate_revisions(candidate_id,revision));
CREATE TABLE IF NOT EXISTS review_flags(audit_sha TEXT NOT NULL REFERENCES runs(audit_sha),candidate_id TEXT NOT NULL,
  reason TEXT NOT NULL,PRIMARY KEY(audit_sha,candidate_id,reason));
"""

def canonical(o):return json.dumps(o,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def digest(o):return hashlib.sha256(canonical(o).encode()).hexdigest()
def require(ok,msg):
    if not ok:raise ValueError(msg)

def valid_player(p):
    require(isinstance(p['player_tag'],str) and TAG.fullmatch(p['player_tag']),'invalid player identity')
    require(isinstance(p['observed_names'],list) and p['observed_names'] and all(isinstance(n,str) and 0<len(n)<=100 for n in p['observed_names']),'invalid player names')
    rows=p['lineups'];require(isinstance(rows,list) and 0<len(rows)<=200,'lineup bound')
    seen=set()
    for r in rows:
        kind,clan=r['war_type'],r['clan_tag'];require(kind in KINDS and clan in CLANS,'lineup scope')
        key=r['war_key'];require(isinstance(key,(list,tuple)) and all(isinstance(v,str) for v in key) and key[0]==kind,'invalid war identity')
        if kind=='CWL':
            require(len(key)==2 and TAG.fullmatch(key[1]) and type(r['round']) is int and 1<=r['round']<=15,'invalid CWL identity')
        else:
            require(len(key)==4 and key[1:3]==sorted([clan,r['opponent_tag']]) and key[3]==r['start_time'] and isinstance(r['end_time'],str),'invalid regular identity')
        require(tuple(key) not in seen,'duplicate player-war')
        seen.add(tuple(key))
        m=r['metrics'];allowance=1 if kind=='CWL' else 2
        require(set(m)==set(SUM_FIELDS)|{'largest_uphit','fastest_triple_seconds'},'invalid metrics fields')
        require(all(type(m[k]) is int and 0<=m[k]<=200 for k in SUM_FIELDS),'invalid count')
        require(m['lineups']==1 and m['opportunities']==allowance and m['attacks']+m['missed']==allowance,'invalid lineup arithmetic')
        require(m['wars_attacked']==int(m['attacks']>0) and 0<=m['net_stars']<=m['raw_stars']<=3*m['attacks'],'invalid scoring arithmetic')
        require(0<=m['triples']<=m['attacks'] and m['full_attack_lineups']==int(m['missed']==0) and m['perfect_lineups']==int(m['triples']==allowance),'invalid perfection arithmetic')
        require(m['regular_double_triples']==int(kind=='REGULAR' and m['triples']==2) and m['cwl_triples']==int(kind=='CWL' and m['triples']==1),'invalid format')
        require(m['fresh_triples']+m['cleanup_triples']<=m['triples'] and m['cleanup_stars']<=m['net_stars'],'invalid cleanup arithmetic')
        require(m['held_bases']<=m['defended_lineups']<=1 and m['multiple_attack_holds']<=m['held_bases'] and m['multiple_attack_holds']<=int(m['defenses_received']>=2),'invalid defense arithmetic')
        require(m['higher_th_triples']+m['same_th_triples']<=m['triples'] and type(m['largest_uphit']) is int and 0<=m['largest_uphit']<=98 and bool(m['largest_uphit'])==bool(m['higher_th_triples']),'invalid town hall arithmetic')
        require(m['fastest_triple_seconds'] is None or type(m['fastest_triple_seconds']) is int and 1<=m['fastest_triple_seconds']<=600 and m['triples']>0,'invalid duration')
        require(m['known_th_attacks']<=m['attacks'] and m['zero_net_attacks']<=m['attacks'],'invalid attack counts')
    require(aggregate(rows)==p['combined'],'aggregate mismatch')
    require({k:aggregate([r for r in rows if r['war_type']==k]) for k in KINDS}==p['by_format'],'format aggregate mismatch')
    require(sorted({r['clan_tag'] for r in rows})==p['clans'],'clan mismatch')
    return rows

def validate(a):
    require(a['audit_status']==AUDIT_STATUS and MONTH.fullmatch(a['season']),'not approved audit schema')
    require(a['scope_names']==CLANS,'unexpected scope')
    require(len(a['coverage'])==8 and {(c['clan_tag'],c['war_type']) for c in a['coverage']}=={(c,k) for c in CLANS for k in KINDS},'coverage scope mismatch')
    require(len(a['players'])<=1000 and len({p['player_tag'] for p in a['players']})==len(a['players']),'player bound or duplicate')
    war_sets={k:set() for k in [(c,t) for c in CLANS for t in KINDS]}
    for p in a['players']:
        for r in valid_player(p):
            war_sets[(r['clan_tag'],r['war_type'])].add(tuple(r['war_key']))
            if r['war_type']=='REGULAR':require(r['end_time'][:7]==a['season'],'regular month mismatch')
    for c in a['coverage']:
        require(c['coverage'] in ('COMPLETE','PARTIAL','UNAVAILABLE','ARCHIVED_ONLY_PARTIAL') and type(c['validated_finalized_wars']) is int,'invalid coverage')
        require(len(war_sets[(c['clan_tag'],c['war_type'])])==c['validated_finalized_wars'],'war coverage mismatch')
    return True

# Proposed discovery criteria only. No actual award policy is implied.
MONTHLY={
 'ironclad_attendance':('At least 5 observed lineups, no missed slots',lambda m,f: m['lineups']>=5 and m['missed']==0),
 'perfect_offense':('At least 5 observed attack slots, every slot tripled',lambda m,f:m['opportunities']>=5 and m['triples']==m['opportunities']),
 'maximum_efficiency':('At least 5 attacks, each added 3 net stars; no missed slots',lambda m,f:m['attacks']>=5 and m['net_stars']==3*m['attacks'] and m['missed']==0),
 'giant_slayer':('At least 3 higher-TH triples',lambda m,f:m['higher_th_triples']>=3),
 'cleanup_specialist':('At least 3 cleanup triples adding net stars',lambda m,f:m['cleanup_triples']>=3),
 'fortress':('At least 3 attacked lineups held below a triple',lambda m,f:m['held_bases']>=3),
 'unbreached_fortress':('At least 3 attacked lineups; all held below a triple',lambda m,f:m['defended_lineups']>=3 and m['held_bases']==m['defended_lineups']),
 'double_triple_specialist':('At least 3 regular-war double triples',lambda m,f:m['regular_double_triples']>=3),
 'dual_format_perfection':('At least 2 observed lineups in each format; every available slot tripled',lambda m,f:all(f[k]['lineups']>=2 and f[k]['triples']==f[k]['opportunities'] for k in KINDS)),
 'all_rounder':('At least 5 lineups, no missed slots, at least 80% triples and 3 defensive holds',lambda m,f:m['lineups']>=5 and m['missed']==0 and 5*m['triples']>=4*m['attacks'] and m['held_bases']>=3),
 'ten_war_participant':('Attacked in at least 10 distinct observed wars',lambda m,f:m['wars_attacked']>=10),
 'thirty_scoreboard_stars':('At least 30 net scoreboard stars',lambda m,f:m['net_stars']>=30),
}
WAR={
 'regular_double_triple':('Both regular-war attack slots tripled',lambda m,k:m['regular_double_triples']==1),
 'cwl_perfect_attack':('CWL attack tripled',lambda m,k:m['cwl_triples']==1),
 'higher_th_triple_lineup':('One or more higher-TH triples in this lineup',lambda m,k:m['higher_th_triples']>0),
 'two_level_upset':('Tripled a defender at least two TH levels higher',lambda m,k:m['largest_uphit']>=2),
 'cleanup_triple_lineup':('One or more net-scoring cleanup triples',lambda m,k:m['cleanup_triples']>0),
 'defensive_hold':('Base attacked but never tripled in this war',lambda m,k:m['held_bases']==1),
 'multi_attack_hold':('Base attacked at least twice and never tripled',lambda m,k:m['multiple_attack_holds']==1),
 'subminute_triple':('Reported positive triple duration at most 60 seconds',lambda m,k:m['fastest_triple_seconds'] is not None and m['fastest_triple_seconds']<=60),
 'six_net_star_regular_war':('Two regular-war attacks add six net stars',lambda m,k:k=='REGULAR' and m['net_stars']==6),
}

def material_row(r):
    # Observation timestamp/name change is provenance, not a new achievement.
    return {k:r[k] for k in ('clan_tag','war_type','war_key','round','start_time','end_time','metrics')}

def candidate(p,kind,criterion,period,rows,category):
    scope=rows[0]['war_key'] if category=='WAR' else period
    key=digest([VERSION,category,kind,p['player_tag'],scope])
    rows=sorted(rows,key=lambda r:canonical(r['war_key']))
    material={'rule_version':VERSION,'category':category,'kind':kind,'period':period,
              'player_tag':p['player_tag'],'criterion':criterion,'evidence':[material_row(r) for r in rows]}
    return dict(candidate_id=key,material_sha=digest(material),material=material,
       names=p['observed_names'],coverage_note='Validated archived lineups only; regular coverage partial. Not an award.',
       evidence_observed_at=[r['observed_at'] for r in rows],state='UNREVIEWED_CANDIDATE',delivery_eligible=False)

def discover(a):
    validate(a); out=[]
    for p in a['players']:
        rows=p['lineups']
        for kind,(rule,predicate) in MONTHLY.items():
            if predicate(p['combined'],p['by_format']):out.append(candidate(p,kind,rule,a['season'],rows,'MONTH'))
        for r in rows:
            for kind,(rule,predicate) in WAR.items():
                if predicate(r['metrics'],r['war_type']):out.append(candidate(p,kind,rule,a['season'],[r],'WAR'))
    require(len(out)<=12000 and len({c['candidate_id'] for c in out})==len(out),'candidate bound or duplicate')
    return out

def ingest(db,a,sha):
    cs=discover(a); db.executescript(DDL);db.execute('PRAGMA foreign_keys=ON')
    if db.execute('SELECT 1 FROM runs WHERE audit_sha=?',(sha,)).fetchone():return {'inserted':0,'revised':0,'review_flags':0,'replayed':True,'candidates':len(cs)}
    new=rev=flags=0
    with db:
        db.execute('INSERT INTO runs VALUES(?,?,?,?)',(sha,a['season'],a['generated_at_utc'],canonical(a['coverage'])))
        previous={i for i, in db.execute('SELECT DISTINCT candidate_id FROM candidate_revisions WHERE period=?',(a['season'],))}
        for c in cs:
            k=c['candidate_id'];m=c['material'];h=c['material_sha']
            last=db.execute('SELECT revision,material_sha FROM candidate_revisions WHERE candidate_id=? ORDER BY revision DESC LIMIT 1',(k,)).fetchone()
            if not last or last[1]!=h:
                n=last[0]+1 if last else 1
                db.execute('INSERT INTO candidate_revisions VALUES(?,?,?,?,?,?,?,?)',(k,n,m['kind'],m['period'],m['player_tag'],h,canonical(c),sha))
                if last:
                    rev+=1;flags+=1;db.execute('INSERT INTO review_flags VALUES(?,?,?)',(sha,k,'EVIDENCE_CHANGED_REVIEW'))
                else:new+=1
            else:n=last[0]
            db.execute('INSERT INTO observations VALUES(?,?,?)',(sha,k,n))
            previous.discard(k)
        for k in previous:
            flags+=1;db.execute('INSERT INTO review_flags VALUES(?,?,?)',(sha,k,'NOT_OBSERVED_IN_NEW_AUDIT_NO_RETRACTION'))
    return {'inserted':new,'revised':rev,'review_flags':flags,'replayed':False,'candidates':len(cs)}

def summary(a,cs,first,replay):
    month=Counter(c['material']['kind'] for c in cs if c['material']['category']=='MONTH')
    war=Counter(c['material']['kind'] for c in cs if c['material']['category']=='WAR')
    named={}
    for kind in MONTHLY:
        selected=[{'player':c['names'],'player_tag':c['material']['player_tag']} for c in cs if c['material']['kind']==kind]
        if selected:named[kind]=selected
    return {'status':'STAGE_CANDIDATES_ONLY','period':a['season'],'players':len(a['players']),'first':first,'replay':replay,
            'monthly_candidates':dict(month),'war_candidates':dict(war),'monthly_candidate_players':named,
            'criteria':{**{k:v[0] for k,v in MONTHLY.items()},**{k:v[0] for k,v in WAR.items()}},'coverage':a['coverage'],'delivery_enabled':False}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--audit',required=True);ap.add_argument('--sha256',required=True);ap.add_argument('--out',required=True);x=ap.parse_args()
    source=Path(x.audit);out=Path(x.out)
    require(source.is_file() and not source.is_symlink() and source.stat().st_size<=CAP and source.stat().st_uid==os.geteuid() and source.stat().st_mode&0o077==0,'unsafe private audit')
    b=source.read_bytes();h=hashlib.sha256(b).hexdigest();require(h==x.sha256,'audit SHA mismatch')
    require(out.is_dir() and not out.is_symlink() and out.resolve().parent==ROOT and out.name.startswith('private-ledger.') and out.stat().st_mode&0o077==0 and not any(out.iterdir()),'unsafe or nonempty output dir')
    a=json.loads(b);cs=discover(a)
    with closing(sqlite3.connect(out/'candidate-ledger.db')) as db:
        db.execute('PRAGMA max_page_count=16384')
        first=ingest(db,a,h);replay=ingest(db,a,h)
        require(replay['replayed'] and not replay['inserted'] and not replay['revised'],'replay changed ledger')
        require(db.execute('PRAGMA integrity_check').fetchone()[0]=='ok','integrity failure')
        require(not db.execute('PRAGMA foreign_key_check').fetchall(),'foreign key failure')
    s=summary(a,cs,first,replay)
    (out/'summary.json').write_text(json.dumps(s,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(s,ensure_ascii=False,indent=2))
if __name__=='__main__':
    os.umask(0o077);main()
