"""Current regular-war collector adapter; isolated read-only stage."""
import hashlib
import json
import os
import stat
from datetime import datetime, timezone
from pathlib import Path
from index_stage import project
from regular_history import ROOT, CLANS
from unified_regular import stamp, require
from gateway_stage import unique, invalid_constant
from ledger import encode

MAX_AGE = 600
MAX_PAYLOAD = 2 * 1024 * 1024

def read(path, limit):
    # Open only regular files, without following a final symlink or blocking
    # on a substituted FIFO. The collector normally uses atomic replacement.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        s = os.fstat(f.fileno())
        require(stat.S_ISREG(s.st_mode) and s.st_size <= limit, 'unsafe source')
        data = f.read(limit + 1)
        require(len(data) <= limit, 'oversized source')
        return data

def decode(data):
    obj = json.loads(data, object_pairs_hook=unique, parse_constant=invalid_constant)
    require(isinstance(obj, dict), 'invalid envelope')
    return obj

def current(directory, clan, now=None):
    require(clan in CLANS, 'unknown clan')
    now = now or datetime.now(timezone.utc)
    key = clan[1:]
    out = dict(schema_version=1, contract_status='stage', ok=True,
               clan_tag=clan, coverage='CURRENT_REGULAR_COLLECTOR_ONLY',
               evaluated_at=now.isoformat(), upstream_health='unknown',
               freshness='unknown', current_state_confirmed=False,
               current_war_confirmed=False, notification_decision_eligible=False,
               state=None, observed_state=None, observed_at=None, checked_at=None,
               age_seconds=None, reason=None, war=None)
    latest = Path(directory)/(key+'-latest.json')
    health = Path(directory)/(key+'-health.json')
    try:
        h1 = read(health, 8192)
        a = read(latest, MAX_PAYLOAD)
        h2 = read(health, 8192)
        b = read(latest, MAX_PAYLOAD)
        if h1 != h2 or a != b:
            out['reason']='COLLECTOR_CHANGED_DURING_READ'
            return out
        h, r = decode(h1), decode(a)
        obs, checked = stamp(r['observed_at']), stamp(h['checked_at'])
        require(r['clan_tag']==clan and r['source']=='currentwar', 'wrong observation source')
        raw=r['raw']
        require(isinstance(raw,dict), 'invalid war payload')
        fingerprint=hashlib.sha256(json.dumps(raw,sort_keys=True).encode()).hexdigest()
        require(r['fingerprint']==fingerprint, 'fingerprint mismatch')
        require(type(h['success']) is bool, 'invalid health')
        age=(now-obs).total_seconds()
        out.update(observed_at=obs.isoformat(), checked_at=checked.isoformat(),
                   age_seconds=round(age,3), observed_state=raw.get('state'))
        if obs>now or checked>now:
            out['reason']='FUTURE_TIMESTAMP'; return out
        if not h['success']:
            out.update(upstream_health='failed',reason='COLLECTION_FAILED');return out
        # Current collector writes the exact same timestamp into both files
        # on success. A newer successful check alone cannot validate old data.
        if checked != obs:
            out['reason']='HEALTH_OBSERVATION_MISMATCH'; return out
        out['upstream_health']='success_reported'
        if age>MAX_AGE:
            out.update(freshness='stale',reason='OBSERVATION_TOO_OLD');return out
        out['freshness']='fresh'
        state=raw.get('state')
        if state=='notInWar':
            out.update(state=state,current_state_confirmed=True,reason='NO_REGULAR_WAR_REPORTED')
            return out
        require(state in ('preparation','inWar','warEnded'), 'invalid war state')
        if raw.get('attacksPerMember')!=2:
            out['reason']='UNSUPPORTED_WAR_TYPE';return out
        row=project(raw,clan,obs.isoformat())
        require(row is not None, 'unavailable projection')
        start,end=stamp(row['start_time']),stamp(row['end_time'])
        if state=='preparation' and now>=start or state=='inWar' and now>=end:
            out.update(freshness='stale',reason='SCHEDULE_TRANSITION_UNCONFIRMED');return out
        if state=='preparation' and obs>=start:
            out['reason']='INVALID_PREPARATION_TIMING';return out
        if state!='preparation' and row['status'] not in ('validated_final','validated_live_observation'):
            out['reason']='UNVALIDATED_WAR';return out
        out['projection_digest']=hashlib.sha256(encode(row).encode()).hexdigest()
        row.pop('final_signature',None)
        row['war_type']='REGULAR'
        row['unused_attack_slots']=row['remaining_attacks']
        if state=='warEnded':
            row['remaining_attacks']={'own':0,'opponent':0}
            row['players']=[dict(p,unused_attack_slots=p['remaining'],remaining=0) for p in row['players']]
        elif state=='inWar':
            row['players']=[dict(p,unused_attack_slots=p['remaining']) for p in row['players']]
        # No schedule revision counter is invented here: this is one latest snapshot.
        row['schedule_revision_count']=None
        out.update(state=state,war=row,current_state_confirmed=True,
                   current_war_confirmed=state in ('preparation','inWar'),
                   reason='VALIDATED_OBSERVATION' if state!='preparation' else 'PREPARATION_METADATA_ONLY')
        return out
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        out.update(reason='SOURCE_UNAVAILABLE_OR_INVALID', upstream_health='unknown',
                   freshness='unknown',state=None,war=None,current_state_confirmed=False,
                   current_war_confirmed=False)
        return out

def main():
    # Same Linux peer-authenticated socketpair harness, but no listener or DB.
    import socket, threading
    from gateway_stage import handle, MAX_RESPONSE
    from ledger import encode
    for clan in CLANS:
        req=dict(schema_version=1,operation='current_war',clan_tag=clan)
        a,b=socket.socketpair()
        with a,b:
            t=threading.Thread(target=handle,args=(b,None,{os.getuid():{clan}},ROOT/'regular_wars'))
            t.start()
            a.sendall((encode(req)+'\n').encode());a.settimeout(10)
            with a.makefile('rb') as f: result=json.loads(f.readline(MAX_RESPONSE+1))
            t.join()
        print(encode(dict(request=req,response=result)))

if __name__=='__main__':main()
