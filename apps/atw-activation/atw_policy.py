"""Policy prerequisites for a future activation release. No website mutation entrypoint."""
import contextlib,sqlite3,time
from pathlib import Path
import atw_operations as a
import atw_management as m

REQUIRED = frozenset(m.PROTECTED | {'#FAMILYCLAN_5'})

def protected(base=a.BASE):
    tags=set()
    for rel in ('data/clan.db','data/special/bash_cwl.db'):
        with contextlib.closing(sqlite3.connect((base/rel).as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
            rows=db.execute('SELECT clan_tag FROM family_clans LIMIT 101').fetchall()
            if not rows or len(rows)>100: raise ValueError('protected_registry_unavailable')
            tags.update(m.canonical(r[0]) for r in rows)
    if not REQUIRED.issubset(tags): raise ValueError('protected_registry_incomplete')
    return tags

def init(db):
    a.init(db)
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS atw_verification_budget_v1 (id INTEGER PRIMARY KEY CHECK(id=1), last_attempt REAL NOT NULL)')

def reserve(db,now=None):
    """Persist one attempt per 60 seconds, including failed attempts and restarts."""
    now=time.time() if now is None else now
    db.execute('BEGIN IMMEDIATE')
    try:
        row=db.execute('SELECT last_attempt FROM atw_verification_budget_v1 WHERE id=1').fetchone()
        if row and now-row[0]<60: raise a.VerificationError('verification_cooldown',True)
        db.execute('INSERT OR REPLACE INTO atw_verification_budget_v1 VALUES (1,?)',(now,))
        db.commit()
    except BaseException:
        db.rollback(); raise
