"""Private operator interface candidate; no public transport or publication."""
import argparse
import json
import re
import sqlite3
import uuid
from pathlib import Path
from urllib.parse import quote
import world_collector as world

# Conservative pilot ceiling; raising requires explicit capacity review.
CAP = 40
PROTECTED = {'#YOURCLANTAG', '#FAMILYCLAN_2', '#FAMILYCLAN_3', '#FAMILYCLAN_4', '#FAMILYCLAN_5'}

def canonical(tag):
    if not isinstance(tag, str):
        raise ValueError('invalid_tag')
    tag = '#' + tag.strip().upper().lstrip('#')
    if not re.fullmatch(r'#[0289PYLQGRJCUV]{3,15}', tag):
        raise ValueError('invalid_tag')
    return tag

def initialize(db):
    world.initialize(db)
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS atw_operations_v1 (
          operation_id TEXT PRIMARY KEY, clan_tag TEXT NOT NULL,
          outcome TEXT NOT NULL, acknowledged_at TEXT NOT NULL,
          verified_name TEXT)''')

def status(db, tag):
    row = db.execute('SELECT origin,enabled,added_at FROM clans WHERE clan_tag=?',(tag,)).fetchone()
    if not row:
        return {'clan_tag':tag,'tracking_state':'not_registered'}
    cats = {}
    for category, observed in db.execute('SELECT category,observed_at FROM latest WHERE clan_tag=?',(tag,)):
        cats[category] = {'last_successful_observation':observed}
    for category, checked, success in db.execute('SELECT category,checked_at,success FROM health WHERE clan_tag=?',(tag,)):
        cats.setdefault(category,{}).update(last_check=checked,latest_check_success=bool(success))
    first = db.execute('SELECT MIN(observed_at) FROM observations WHERE clan_tag=?',(tag,)).fetchone()[0]
    return {'clan_tag':tag,'origin':row[0],'enabled':bool(row[1]),'added_at':row[2],
            'tracking_state':('disabled' if not row[1] else 'observed' if first else 'awaiting_first_collection'),
            'first_successful_observation':first,'categories':cats}

def ensure(db, operation_id, tag, verify):
    tag=canonical(tag)
    operation_id=str(uuid.UUID(operation_id))
    # Serialize registry mutation and idempotency checks. Verification is bounded by the supplied API helper.
    db.execute('BEGIN IMMEDIATE')
    try:
        prev=db.execute('SELECT clan_tag,outcome,acknowledged_at,verified_name FROM atw_operations_v1 WHERE operation_id=?',(operation_id,)).fetchone()
        if prev:
            if prev[0]!=tag: raise ValueError('operation_conflict')
            result=prev[1:]
        else:
            if tag in PROTECTED: raise ValueError('protected_family')
            existing=db.execute('SELECT origin,enabled FROM clans WHERE clan_tag=?',(tag,)).fetchone()
            if existing and existing[0] not in ('independent','December 2026 CWL opponent'):
                raise ValueError('unsupported_origin')
            if existing and not existing[1]: raise ValueError('disabled_requires_review')
            if not existing and db.execute('SELECT COUNT(*) FROM clans WHERE enabled=1').fetchone()[0]>=CAP:
                raise ValueError('capacity_rejected')
            raw=verify(tag)
            world.validate(tag,'profile',raw)
            name=raw.get('name')
            if not isinstance(name,str) or not name.strip(): raise ValueError('invalid_profile')
            result=('already_registered' if existing else 'accepted',world.now(),name)
            if not existing:
                db.execute('INSERT INTO clans VALUES (?, ?, 1, ?)',(tag,'independent',result[1]))
            db.execute('INSERT INTO atw_operations_v1 VALUES (?,?,?,?,?)',(operation_id,tag,*result))
        db.commit()
    except BaseException:
        db.rollback(); raise
    return {'schema_version':1,'operation_id':operation_id,'outcome':result[0], 'acknowledged_at':result[1], 'verified_name':result[2], 'registry':status(db,tag)}

def main():
    p=argparse.ArgumentParser(); p.add_argument('--db',type=Path,required=True)
    sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('list'); q=sub.add_parser('status'); q.add_argument('tag')
    a=p.parse_args()
    if not a.db.is_file(): p.error('database must exist')
    with sqlite3.connect(a.db.resolve().as_uri()+'?mode=ro',uri=True,timeout=5) as db:
        db.execute('PRAGMA query_only=ON')
        result=status(db,canonical(a.tag)) if a.command=='status' else [status(db,r[0]) for r in db.execute('SELECT clan_tag FROM clans ORDER BY clan_tag')]
    print(json.dumps(result,indent=2)); db.close()
if __name__=='__main__': main()
