"""War facts and due times for the future notification sender, five full-coverage clans.

Every war gets a permanent ID and, per clan, a permanent number the first time Core
sees it. Those are kept in data/war_alerts/alerts.db. No API calls; nothing is sent.
"""
import argparse
import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import newsroom_wars as nw
from clan_watch_export import OUT, reading, write
from player_war_intelligence import normalize_war
from regular_history import CLANS, ROOT
from unified_regular import stamp
from war_outcome_export import BROKEN, facts
from war_streak_export import iso

NAME = 'war-alerts.json'
SCHEMA = 1
KEEP = timedelta(hours=72)          # finished wars stay listed this long
HOUR = timedelta(hours=1)
SAME_WAR = timedelta(hours=12)
EVERY, EACH, OTHER = 'every_message', 'each_war', 'every_other_war'
TABLES = '''
CREATE TABLE IF NOT EXISTS meta(name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS alert_wars(
    war_id TEXT PRIMARY KEY, clan_tag TEXT NOT NULL, war_number INTEGER NOT NULL, competition TEXT NOT NULL,
    season TEXT, round INTEGER, clan_name TEXT, opponent_tag TEXT, opponent_name TEXT, start_time TEXT NOT NULL,
    end_time TEXT NOT NULL, observed_at TEXT NOT NULL, first_seen TEXT NOT NULL, final_at TEXT, clan_stars INTEGER,
    opponent_stars INTEGER, clan_destruction REAL, opponent_destruction REAL, result TEXT, UNIQUE(clan_tag, war_number));
'''


def key(kind, clan, identity):
    return hashlib.sha256('|'.join((kind, clan, identity)).encode()).hexdigest()[:20]


def seen_war(kind, clan, raw, seen, now, **extra):
    ours, theirs = nw.oriented(raw, clan)
    start, end, seen = stamp(raw['startTime']), stamp(raw['endTime']), stamp(seen)
    # Preparation start never moves; battle times can move after game maintenance.
    identity = extra.get('war_tag') or f"{theirs['tag']}|{iso(stamp(raw.get('preparationStartTime') or raw['startTime']))}"
    row = dict(war_id=key(kind, clan, identity), clan_tag=clan, competition=kind, season=extra.get('season'), round=extra.get('round'),
               clan_name=ours.get('name'), opponent_tag=theirs['tag'], opponent_name=theirs.get('name'),
               start_time=iso(start), end_time=iso(end), observed_at=iso(seen), final=None)
    if raw.get('state') == 'warEnded' and end <= seen <= now:
        try:
            normalize_war(raw, 1 if kind == 'CWL' else 2)
            proof = facts(raw, clan, kind, False)
            if proof['status'] == 'VERIFIED':
                row['final'] = proof
        except BROKEN:
            pass                    # stays "awaiting_final" until a result can be proven
    return row


def observations(root, now):
    """Newest sighting of each current war, plus what each clan's regular-war check last showed."""
    wars, regular = [], {}
    for clan in CLANS:
        path = root / 'regular_wars' / f'{clan[1:]}-latest.json'
        try:
            record = json.loads(path.read_text(encoding='utf-8'))
            raw, seen = record['raw'], record['observed_at']
            if record['clan_tag'] != clan:
                continue
            row = None
            if raw.get('state') != 'notInWar' and raw.get('attacksPerMember') == 2:
                row = seen_war('REGULAR', clan, raw, seen, now)
                wars.append(row)
            regular[clan] = (stamp(seen), row and row['war_id'])
        except (OSError, *BROKEN):
            continue
    since = (now - KEEP).strftime('%Y%m%dT%H%M%S')
    for source in ('clan.db', 'special/bash_cwl.db'):
        if not (root / source).exists():
            continue
        with reading(root / source) as db:
            clans = {t for t, in db.execute('SELECT clan_tag FROM family_clans')}
            for war_tag, season, number, seen, text in db.execute(
                    'SELECT war_tag,season,round_number,observed_at,raw_json FROM family_wars WHERE end_time>?', (since,)):
                raw = json.loads(text)
                for clan in clans & {(raw.get(s) or {}).get('tag') for s in ('clan', 'opponent')}:
                    try:
                        wars.append(seen_war('CWL', clan, raw, seen, now, war_tag=war_tag, season=season[:7], round=number))
                    except BROKEN:
                        continue
    return wars, regular


def coverage(root):
    """Which clans this file covers, so readers need not guess from the wars that happen to be listed."""
    names = {}
    for source in ('clan.db', 'special/bash_cwl.db'):
        if (root / source).exists():
            with reading(root / source) as db:
                names.update(db.execute('SELECT clan_tag,clan_name FROM family_clans'))
    return [dict(clan_tag=tag, clan_name=names.get(tag), regular=tag in CLANS, cwl=tag in names)
            for tag in [*CLANS, *sorted(set(names) - set(CLANS))]]


def older_finals(folder):
    """Results Core proved elsewhere, for a war whose final score was already replaced by the next war."""
    try:
        clans = json.loads((folder / 'war-outcomes.json').read_text(encoding='utf-8'))['clans']
        return [dict(w, clan_tag=c['clan_tag']) for c in clans for w in c['completed'] if w['status'] == 'VERIFIED']
    except (OSError, *BROKEN):
        return []


def finish(db, war_id, proof, now):
    db.execute('UPDATE alert_wars SET final_at=COALESCE(final_at,?),clan_stars=?,opponent_stars=?,clan_destruction=?,'
               'opponent_destruction=?,result=? WHERE war_id=?',
               (iso(now), proof['own']['stars'], proof['opponent']['stars'], proof['own']['destruction'],
                proof['opponent']['destruction'], proof['result'], war_id))


def record(db, root, folder, now):
    wars, regular = observations(root, now)
    with db:
        db.execute("INSERT OR IGNORE INTO meta VALUES('started',?)", (iso(now),))
        started = db.execute("SELECT value FROM meta WHERE name='started'").fetchone()[0]
        for w in sorted(wars, key=lambda w: (w['start_time'], w['war_id'])):
            old = db.execute('SELECT observed_at FROM alert_wars WHERE war_id=?', (w['war_id'],)).fetchone()
            if old is None:
                if w['end_time'] < started:
                    continue        # finished before this file existed
                last = db.execute('SELECT COALESCE(MAX(war_number),0) FROM alert_wars WHERE clan_tag=?', (w['clan_tag'],)).fetchone()[0]
                row = {k: v for k, v in w.items() if k != 'final'} | dict(war_number=last + 1, first_seen=iso(now))
                db.execute(f"INSERT INTO alert_wars({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
            elif w['observed_at'] >= old[0]:
                db.execute('UPDATE alert_wars SET start_time=?,end_time=?,observed_at=?,clan_name=?,opponent_name=? WHERE war_id=?',
                           (w['start_time'], w['end_time'], w['observed_at'], w['clan_name'], w['opponent_name'], w['war_id']))
            if w['final']:
                finish(db, w['war_id'], w['final'], now)
        waiting = db.execute('SELECT war_id,clan_tag,competition,opponent_tag,start_time FROM alert_wars '
                             'WHERE final_at IS NULL AND end_time<=? AND end_time>?', (iso(now), iso(now - KEEP))).fetchall()
        for war_id, clan, kind, enemy, start in waiting if waiting else ():
            for f in older_finals(folder):
                if (f['clan_tag'], f['competition'], f['opponent_tag']) == (clan, kind, enemy) \
                        and abs(stamp(f['start_time']) - stamp(start)) < SAME_WAR:
                    finish(db, war_id, f, now)
    return regular


def messages(w, start, end):
    levels = [EVERY, EACH] + ([OTHER] if w['war_number'] % 2 else [])
    rows = [('battle_started', start, [EVERY])]
    if end - HOUR > start:
        rows.append(('one_hour_left', end - HOUR, [EVERY]))
    if w['final_at']:
        rows.append(('final', stamp(w['final_at']), levels))
    return [dict(message_id=f"{w['war_id']}-{kind}", type=kind, due_at=iso(due), levels=who) for kind, due, who in rows]


def payload(db, regular, now):
    db.row_factory = sqlite3.Row
    wars = []
    for w in db.execute('SELECT * FROM alert_wars WHERE end_time>? ORDER BY start_time,clan_tag', (iso(now - KEEP),)):
        start, end = stamp(w['start_time']), stamp(w['end_time'])
        checked, showing = regular.get(w['clan_tag'], (None, None))
        if w['competition'] == 'REGULAR' and start > now and checked and checked > stamp(w['observed_at']) and showing != w['war_id']:
            continue                # the game no longer shows this war, so do not announce it
        state = 'final' if w['final_at'] else 'preparation' if now < start else 'live' if now < end else 'awaiting_final'
        wars.append({k: w[k] for k in ('war_id', 'war_number', 'clan_tag', 'clan_name', 'opponent_tag', 'opponent_name', 'competition',
                                       'season', 'round', 'start_time', 'end_time', 'observed_at')}
                    | dict(state=state, clan_stars=w['clan_stars'], opponent_stars=w['opponent_stars'],
                           clan_destruction=w['clan_destruction'], opponent_destruction=w['opponent_destruction'],
                           result=w['result'], messages=messages(w, start, end)))
    return dict(schema_version=SCHEMA, generated_at=iso(now), wars=wars)


def run(root, folder, registry, now, results=None):
    registry.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(registry, timeout=15)) as db:
        db.executescript(TABLES)
        data = payload(db, record(db, root, results or folder, now), now)
    data['clans'] = coverage(root)
    write(folder, NAME, data)
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path, default=ROOT)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--registry', type=Path, help='where war numbers are kept')
    parser.add_argument('--show', action='store_true', help='print a short summary')
    args = parser.parse_args()
    data = run(args.data, args.out, args.registry or args.data / 'war_alerts/alerts.db', datetime.now(timezone.utc), OUT)
    if args.show:
        for w in data['wars']:
            print(f"{w['clan_name']} war {w['war_number']} | {w['competition']} vs {w['opponent_name']} | {w['state']} | "
                  f"{w['clan_stars']}-{w['opponent_stars']} | "
                  + ', '.join(f"{m['type']} {m['due_at'][5:16]}" for m in w['messages']))
        for c in data['clans']:
            print('covered:', c['clan_name'] or c['clan_tag'], '|', ' and '.join(k for k in ('regular', 'cwl') if c[k]))
        print(len(data['wars']), 'wars listed; nothing was sent')
    return 0


if __name__ == '__main__':
    sys.exit(main())
