"""Operator-only RC: durable activation, no website dispatch or public endpoint."""
import argparse
import contextlib
import fcntl
import json
import os
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import quote
import atw_management as m
import world_collector as w

SCHEMA=1
BASE=Path('/opt/bash-nation-bot')
DB=BASE/'data/world_collection/world.db'

def init(db):
    m.initialize(db)
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS atw_activation_v1 (
          operation_id TEXT PRIMARY KEY, clan_tag TEXT NOT NULL,
          state TEXT NOT NULL CHECK(state IN ('pending','accepted','already_registered','rejected','retryable')),
          code TEXT, verified_name TEXT, created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL)''')

def lookup(db, oid):
    oid=str(uuid.UUID(oid))
    row=db.execute('SELECT * FROM atw_activation_v1 WHERE operation_id=?',(oid,)).fetchone()
    if row is None: return {'schema_version':SCHEMA,'operation_id':oid,'outcome':'not_found'}
    _,tag,state,code,name,created,updated=row
    return {'schema_version':SCHEMA,'operation_id':oid,'clan_tag':tag,'outcome':state,'error_code':code,
            'retryable':state in ('pending','retryable'),'verified_name':name,'created_at':created,
            'updated_at':updated,'acknowledged_at':updated if state in ('accepted','already_registered','rejected') else None,
            'registry':m.status(db,tag)}

class VerificationError(Exception):
    def __init__(self,code,retryable):
        super().__init__(code); self.code=code; self.retryable=retryable

@contextlib.contextmanager
def lock(path):
    # Serialize verification outside SQLite; process death releases flock.
    with open(path,'a',encoding='ascii') as f:
        try: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise VerificationError('operation_busy',True)
        yield

def ensure(db,oid,tag,verify,protected,lockpath):
    oid=str(uuid.UUID(oid)); tag=m.canonical(tag)
    with lock(lockpath):
        with db:
            old=lookup(db,oid)
            if old['outcome']!='not_found':
                if old['clan_tag']!=tag: raise VerificationError('operation_conflict',False)
                if not old['retryable']: return old
            else:
                stamp=w.now()
                db.execute('INSERT INTO atw_activation_v1 VALUES (?,?,\'pending\',NULL,NULL,?,?)',(oid,tag,stamp,stamp))
        def finish(state,code=None,name=None):
            db.execute('UPDATE atw_activation_v1 SET state=?,code=?,verified_name=?,updated_at=? WHERE operation_id=?',(state,code,name,w.now(),oid))
        def check():
            if tag in protected: return 'protected_clan'
            row=db.execute('SELECT origin,enabled FROM clans WHERE clan_tag=?',(tag,)).fetchone()
            if row and row[0] not in ('independent','December 2026 CWL opponent'): return 'unsupported_origin'
            if row and not row[1]: return 'disabled_requires_review'
            if not row and db.execute('SELECT COUNT(*) FROM clans WHERE enabled=1').fetchone()[0]>=m.CAP: return 'capacity_rejected'
            return None
        reason=check()
        if reason:
            with db: finish('rejected',reason)
            return lookup(db,oid)
        try:
            raw=verify(tag)
            w.validate(tag,'profile',raw)
            name=raw.get('name')
            if not isinstance(name,str) or not name.strip() or len(name)>100: raise ValueError('invalid_profile')
        except VerificationError as exc:
            with db: finish('retryable' if exc.retryable else 'rejected',exc.code)
            return lookup(db,oid)
        except Exception:
            with db: finish('retryable','invalid_profile')
            return lookup(db,oid)
        # Recheck policy under a short write lock after network I/O.
        db.execute('BEGIN IMMEDIATE')
        try:
            reason=check()
            if reason: finish('rejected',reason)
            else:
                exists=db.execute('SELECT 1 FROM clans WHERE clan_tag=?',(tag,)).fetchone()
                if not exists: db.execute('INSERT INTO clans VALUES (?,?,1,?)',(tag,'independent',w.now()))
                finish('already_registered' if exists else 'accepted',name=name)
            db.commit()
        except BaseException:
            db.rollback(); raise
        return lookup(db,oid)

# Run established helper in a separate process, with an outer hard deadline.
# No token in argv/stdout; helper failures reduced to safe codes.
WORKER=r'''
import contextlib,io,json,sys
from pathlib import Path
from urllib.parse import quote
from dotenv import dotenv_values
from family_intelligence import api_get
try:
    token=dotenv_values(Path('/opt/bash-nation-bot/.env')).get('COC_API_TOKEN')
    if not token: raise RuntimeError('missing token')
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        raw=api_get('/clans/'+quote(sys.argv[1],safe=''),token)
    print(json.dumps({'tag':raw.get('tag'),'name':raw.get('name')}))
except Exception as e:
    code=getattr(e,'code',None)
    if type(code) is not int:
        code=getattr(getattr(e,'response',None),'status_code',None)
    print(json.dumps({'error':code if type(code) is int else None}))
'''
def live_verify(tag):
    try:
        p=subprocess.run([str(BASE/'.venv/bin/python'),'-c',WORKER,tag],cwd=BASE, capture_output=True,timeout=20,check=True)
        if len(p.stdout)>4096: raise ValueError('oversize')
        obj=json.loads(p.stdout)
    except (subprocess.TimeoutExpired,subprocess.CalledProcessError,ValueError,OSError):
        raise VerificationError('upstream_unavailable',True) from None
    if 'error' in obj:
        code=obj['error']
        raise VerificationError('unknown_tag' if code==404 else 'rate_limited' if code==429 else 'upstream_unavailable',code!=404)
    return obj

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',type=Path,default=DB)
    sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('list'); s=sub.add_parser('status');s.add_argument('tag')
    s=sub.add_parser('operation');s.add_argument('operation_id')
    # Deliberately no live mutation CLI in RC; adapter verified separately.
    a=p.parse_args()
    with sqlite3.connect(a.db.resolve().as_uri()+'?mode=ro',uri=True,timeout=5) as db:
        db.execute('PRAGMA query_only=ON')
        if a.command=='operation': out=lookup(db,a.operation_id)
        elif a.command=='status': out=m.status(db,m.canonical(a.tag))
        else: out=[m.status(db,r[0]) for r in db.execute('SELECT clan_tag FROM clans ORDER BY clan_tag')]
        print(json.dumps(out,indent=2))
if __name__=='__main__': main()
