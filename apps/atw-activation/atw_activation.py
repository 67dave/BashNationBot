"""ATW activation candidate. Separate mutation socket; no startup or polling."""
import contextlib
import time
from datetime import datetime, timezone, timedelta
import sqlite3
from pathlib import Path
import atw_gateway as gateway
import atw_operations as ops
import atw_policy as policy
import atw_management as management

# Measured December 25, 2026: 34 clans take 38 of 180 seconds. Measure again before raising.
CAP = 80
MAX_NEW_OPERATIONS_PER_UTC_DAY = 100
MAX_VERIFICATIONS_PER_UTC_DAY = 12
REASON = 'around_the_world'
PAST_OPPONENT = ' CWL opponent'        # origin is '<month> <year> CWL opponent'
LOCK_NAME = '.activation.lock'


def init(db):
    # RC3 already created base tables. Do not seed or update legacy rows here.
    for table in ('clans','atw_activation_v1','atw_verification_budget_v1'):
        db.execute(f'SELECT 1 FROM {table} LIMIT 1')
    with db:
        db.execute('''CREATE TABLE IF NOT EXISTS atw_tracking_reasons_v1 (
            clan_tag TEXT NOT NULL, reason TEXT NOT NULL,
            created_at TEXT NOT NULL, operation_id TEXT,
            PRIMARY KEY(clan_tag,reason), FOREIGN KEY(clan_tag) REFERENCES clans(clan_tag))''')
        db.execute('''CREATE TABLE IF NOT EXISTS atw_activation_revisions_v1 (
            revision INTEGER PRIMARY KEY AUTOINCREMENT,
            operation_id TEXT UNIQUE NOT NULL, clan_tag TEXT NOT NULL,
            reason TEXT NOT NULL, acknowledged_at TEXT NOT NULL,
            FOREIGN KEY(operation_id) REFERENCES atw_activation_v1(operation_id))''')
        db.execute('CREATE INDEX IF NOT EXISTS atw_activation_created_v1 ON atw_activation_v1(created_at)')
        db.execute('''CREATE TABLE IF NOT EXISTS atw_daily_verifications_v1 (
            utc_day TEXT PRIMARY KEY, attempts INTEGER NOT NULL CHECK(attempts>=0))''')
        # RC3 should have no terminal successful activation operations. Fail closed
        # rather than invent missing reasons/revisions for a prior manual mutation.
        if db.execute("""SELECT 1 FROM atw_activation_v1 a
            LEFT JOIN atw_activation_revisions_v1 r USING(operation_id)
            WHERE a.state IN ('accepted','already_registered') AND r.revision IS NULL LIMIT 1""").fetchone():
            raise ValueError('unreconciled_legacy_activation')
        for tag,origin,added in db.execute('SELECT clan_tag,origin,added_at FROM clans').fetchall():
            reason = {'independent': REASON, 'December 2026 CWL opponent': 'former_cwl_opponent'}.get(origin)
            if reason:
                db.execute('INSERT OR IGNORE INTO atw_tracking_reasons_v1 VALUES (?,?,?,NULL)',(tag,reason,added))


def reserve_verification(db,now=None):
    """Consume persistent global cooldown and daily budget atomically, even on failure."""
    now=time.time() if now is None else now
    day=datetime.fromtimestamp(now,timezone.utc).date().isoformat()
    db.execute('BEGIN IMMEDIATE')
    try:
        last=db.execute('SELECT last_attempt FROM atw_verification_budget_v1 WHERE id=1').fetchone()
        if last and now-last[0]<60: raise ops.VerificationError('verification_cooldown',True)
        count=db.execute('SELECT attempts FROM atw_daily_verifications_v1 WHERE utc_day=?',(day,)).fetchone()
        if count and count[0]>=MAX_VERIFICATIONS_PER_UTC_DAY: raise ops.VerificationError('verification_daily_limit',True)
        db.execute('INSERT OR REPLACE INTO atw_verification_budget_v1 VALUES (1,?)',(now,))
        db.execute('INSERT INTO atw_daily_verifications_v1 VALUES (?,1) ON CONFLICT(utc_day) DO UPDATE SET attempts=attempts+1',(day,))
        db.commit()
    except BaseException:
        db.rollback(); raise


def enriched(db,oid):
    result=ops.lookup(db,oid)
    if result['outcome']=='not_found': return result
    row=db.execute('SELECT revision FROM atw_activation_revisions_v1 WHERE operation_id=?',(oid,)).fetchone()
    result['activation_revision']=row[0] if row else None
    result['tracking_reasons']=[r[0] for r in db.execute('SELECT reason FROM atw_tracking_reasons_v1 WHERE clan_tag=? ORDER BY reason',(result['clan_tag'],))]
    result['registry']=gateway.status(db,result['clan_tag'])
    return result


def ensure(db,req,verify,protected,lockpath,*,reserve=reserve_verification):
    # gateway.decode has strict fields and canonicalized IDs. Revalidate on entry.
    import json
    req=gateway.decode(json.dumps(req).encode())
    if req['operation']!='ensure_independent_tracking': raise ValueError('invalid_operation')
    oid,tag=req['operation_id'],req['clan_tag']
    with ops.lock(lockpath):
        old=enriched(db,oid)
        if old['outcome']!='not_found':
            if old['clan_tag']!=tag: raise ops.VerificationError('operation_conflict',False)
            if not old['retryable']: return old
        else:
            stamp=ops.w.now()
            day=stamp[:10]
            tomorrow=(datetime.fromisoformat(stamp).date()+timedelta(days=1)).isoformat()
            # Serialized by flock. Terminal errors also consume an admission slot.
            if db.execute('SELECT COUNT(*) FROM atw_activation_v1 WHERE created_at>=? AND created_at<?',(day+'T00:00:00',tomorrow+'T00:00:00')).fetchone()[0]>=MAX_NEW_OPERATIONS_PER_UTC_DAY:
                raise ops.VerificationError('operation_daily_limit',True)
            with db:
                db.execute("INSERT INTO atw_activation_v1 VALUES (?,?,'pending',NULL,NULL,?,?)",(oid,tag,stamp,stamp))
        def finish(state,code=None,name=None):
            db.execute('UPDATE atw_activation_v1 SET state=?,code=?,verified_name=?,updated_at=? WHERE operation_id=?',(state,code,name,ops.w.now(),oid))
        def check():
            # Re-read authoritative protected registries; fail closed if unavailable.
            if tag in protected(): return 'protected_clan'
            row=db.execute('SELECT origin,enabled FROM clans WHERE clan_tag=?',(tag,)).fetchone()
            opponent = bool(row) and row[0].endswith(PAST_OPPONENT)
            if row and row[0]!='independent' and not opponent: return 'unsupported_origin'
            # A past opponent that made room for a newer one may come back when a member asks.
            if row and not row[1] and not opponent: return 'disabled_requires_review'
            if (not row or not row[1]) and db.execute('SELECT COUNT(*) FROM clans WHERE enabled=1').fetchone()[0]>=CAP: return 'capacity_rejected'
            return None
        try:
            code=check()
        except (ValueError,sqlite3.Error,OSError):
            with db: finish('retryable','protected_registry_unavailable')
            return enriched(db,oid)
        if code:
            with db: finish('rejected',code)
            return enriched(db,oid)
        # Already registered and verified via stored profile: do not spend an API call.
        # A cached name is not evidence of a fresh lookup or a successful new collection.
        cached=gateway.status(db,tag)
        name=cached.get('verified_name')
        if not name:
            try:
                reserve(db)
                raw=verify(tag)
                ops.w.validate(tag,'profile',raw)
                name=raw.get('name')
                if not isinstance(name,str) or not name.strip() or len(name)>100: raise ValueError('invalid_profile')
            except ops.VerificationError as exc:
                with db: finish('retryable' if exc.retryable else 'rejected',exc.code)
                return enriched(db,oid)
            except Exception:
                with db: finish('retryable','invalid_profile')
                return enriched(db,oid)
        # No network I/O while SQLite holds the writer lock. Revalidate before commit.
        db.execute('BEGIN IMMEDIATE')
        try:
            try: code=check()
            except (ValueError,sqlite3.Error,OSError):
                finish('retryable','protected_registry_unavailable'); db.commit(); return enriched(db,oid)
            if code: finish('rejected',code)
            else:
                row=db.execute('SELECT enabled FROM clans WHERE clan_tag=?',(tag,)).fetchone()
                stamp=ops.w.now()
                if not row: db.execute('INSERT INTO clans VALUES (?,?,1,?)',(tag,'independent',stamp))
                elif not row[0]: db.execute('UPDATE clans SET enabled=1 WHERE clan_tag=?',(tag,))
                db.execute('INSERT OR IGNORE INTO atw_tracking_reasons_v1 VALUES (?,?,?,?)',(tag,REASON,stamp,oid))
                finish('already_registered' if row and row[0] else 'accepted',name=name)
                db.execute('INSERT INTO atw_activation_revisions_v1(operation_id,clan_tag,reason,acknowledged_at) VALUES (?,?,?,?)',(oid,tag,REASON,stamp))
            db.commit()
        except BaseException:
            db.rollback(); raise
        return enriched(db,oid)


def activate(req,dbpath=ops.DB,verify=ops.live_verify,protected=policy.protected):
    dbpath=Path(dbpath)
    with contextlib.closing(sqlite3.connect(dbpath,timeout=3)) as db:
        db.execute('PRAGMA foreign_keys=ON')
        return ensure(db,req,verify,protected,dbpath.parent/LOCK_NAME)
