"""Regular wars and current rosters for followed clans outside the clan family.

Publishes what world_collector.py already saved. No API calls or database writes.
Rosters are the current list only: never join or leave history or activity times.
"""
import argparse
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from regular_history import CLANS, ROOT
from unified_regular import stamp
from war_streak_export import iso

OUT = Path('/var/lib/bnsn-cwl-players')
NAME = 'clan-watch.json'
SCHEMA = 1
OLD = timedelta(hours=3)            # an unfinished war not seen for this long is not shown
SAME_WAR = timedelta(hours=2)
RESULTS = 10
ROLES = {'leader': 'Leader', 'coLeader': 'Co-leader', 'admin': 'Elder', 'member': 'Member'}
BROKEN = (KeyError, TypeError, ValueError, AttributeError, OverflowError)


def reading(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=15))


def when(value):
    return iso(stamp(value)) if value else None


def number(value):
    return value if type(value) in (int, float) else None


def tracked(root):
    """Clans with full coverage elsewhere, which this file leaves out."""
    tags = set(CLANS)
    for source in ('clan.db', 'special/bash_cwl.db'):
        if (root / source).exists():
            with reading(root / source) as db:
                tags.update(r[0] for r in db.execute('SELECT clan_tag FROM family_clans'))
    return tags


def result(ours, theirs):
    a, b = ((s.get('stars'), s.get('destructionPercentage')) for s in (ours, theirs))
    if None in a + b:
        return None
    return 'WIN' if a > b else 'LOSS' if a < b else 'DRAW'


def base(tag, state, seen, ours, theirs, size, start, end):
    return dict(tag=tag, state=state, observed_at=seen, opponent_name=theirs.get('name'), opponent_tag=theirs.get('tag'),
                war_size=size, attacks_per_member=2, start_time=when(start), end_time=when(end),
                clan_stars=number(ours.get('stars')), opponent_stars=number(theirs.get('stars')),
                clan_destruction=number(ours.get('destructionPercentage')),
                opponent_destruction=number(theirs.get('destructionPercentage')))


def current(tag, raw, seen, now):
    """The regular war Core last saw, or None. CWL wars have no attacksPerMember."""
    state = raw.get('state')
    if now - stamp(seen) > OLD and state != 'warEnded':
        return None
    if state == 'notInWar':
        return dict.fromkeys(base(tag, state, seen, {}, {}, None, None, None)) | dict(tag=tag, state=state, observed_at=iso(stamp(seen)))
    if raw.get('attacksPerMember') != 2:
        return None
    sides = [raw['clan'], raw['opponent']]
    if sides[0].get('tag') != tag:
        sides.reverse()
    if sides[0].get('tag') != tag:
        return None
    if state != 'warEnded' and stamp(raw['endTime']) <= now:
        return None                 # over, but the final score has not been seen
    row = base(tag, state, iso(stamp(seen)), *sides, raw['teamSize'], raw['startTime'], raw['endTime'])
    left = [2 * raw['teamSize'] - s['attacks'] if type(s.get('attacks')) is int else None for s in sides]
    keys = ('clan_unused_attack_slots', 'opponent_unused_attack_slots') if state == 'warEnded' else \
           ('clan_attacks_remaining', 'opponent_attacks_remaining')
    if state == 'preparation':
        row.update(dict.fromkeys(('clan_stars', 'opponent_stars', 'clan_destruction', 'opponent_destruction')))
    else:
        row.update(zip(keys, left))
    if state == 'warEnded':
        row['outcome'] = result(*sides)
    return row


def results(tag, log, seen, war):
    """Finished regular wars, newest first. War-log CWL entries have no opponent tag."""
    rows = []
    for item in log.get('items', []):
        try:
            ours, theirs = item['clan'], item['opponent']
            if not theirs.get('tag') or item.get('attacksPerMember', 2) != 2:
                continue
            row = base(tag, 'warEnded', iso(stamp(seen)), ours, theirs, item['teamSize'], None, item['endTime'])
            said = {'win': 'WIN', 'lose': 'LOSS', 'tie': 'DRAW'}.get(item.get('result'))
            rows.append(dict(row, outcome=said or result(ours, theirs)))
        except BROKEN:
            continue
    if war and war['state'] == 'warEnded' and not any(
            r['opponent_tag'] == war['opponent_tag'] and abs(stamp(r['end_time']) - stamp(war['end_time'])) < SAME_WAR for r in rows):
        rows.append(war)
    return sorted(rows, key=lambda r: r['end_time'], reverse=True)[:RESULTS]


def roster(profile):
    rows = [dict(player_tag=m['tag'], player_name=m.get('name'), role=ROLES.get(m.get('role')), town_hall=number(m.get('townHallLevel')))
            for m in profile.get('memberList') or []]
    order = list(ROLES.values())
    return sorted(rows, key=lambda r: (order.index(r['role']) if r['role'] in order else 9, -(r['town_hall'] or 0),
                                       (r['player_name'] or '').casefold(), r['player_tag']))


def private(health, tag, profile):
    """True, False, or None when Core cannot tell. A 403 everywhere is an access problem, not a private log."""
    checked = health.get((tag, 'currentwar'))
    if not checked:
        return None
    if checked[1]:
        return False
    if 'HTTP 403' in (checked[2] or '') and health.get((tag, 'profile'), (0, 0))[1]:
        return True
    public = profile.get('isWarLogPublic')
    return None if public is None else not public


def payload(root, now):
    skip = tracked(root)
    with reading(root / 'world_collection/world.db') as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        tags = [t for t, in db.execute('SELECT clan_tag FROM clans WHERE enabled=1 ORDER BY clan_tag') if t not in skip]
        health = {(t, c): (at, ok, detail) for t, c, at, ok, detail in
                  db.execute('SELECT clan_tag,category,checked_at,success,detail FROM health')}
        latest = {(t, c): (at, json.loads(raw)) for t, c, at, raw in db.execute(
            'SELECT l.clan_tag,l.category,l.observed_at,p.raw_json FROM latest l JOIN payloads p ON p.fingerprint=l.fingerprint')}
    clans = []
    for tag in tags:
        seen, profile = latest.get((tag, 'profile'), (None, {}))
        if not seen:
            continue                # added, but not collected yet
        hidden, war, finished = private(health, tag, profile), None, []
        war_seen, raw = latest.get((tag, 'currentwar'), (None, None))
        if not hidden:
            try:
                war = current(tag, raw, war_seen, now) if raw else None
            except BROKEN:
                war = None
            log_seen, log = latest.get((tag, 'warlog'), (None, {}))
            finished = results(tag, log, log_seen, war)
        checked = health[tag, 'currentwar'][0] if hidden else war_seen
        clans.append(dict(tag=tag, name=profile.get('name'), member_count=number(profile.get('members')),
                          war_log_public=None if hidden is None else not hidden, war_checked_at=when(checked),
                          roster_checked_at=when(seen), current_war=war, recent_results=finished, roster=roster(profile)))
    return dict(schema_version=SCHEMA, generated_at=iso(now), clans=clans)


def write(folder, name, data):
    handle, temp = tempfile.mkstemp(dir=folder, prefix='.' + name)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            json.dump(data, out, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        os.chmod(temp, 0o640)
        os.replace(temp, folder / name)
    except BaseException:
        if os.path.exists(temp):
            os.unlink(temp)
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path, default=ROOT)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--show', action='store_true', help='print a short summary')
    args = parser.parse_args()
    data = payload(args.data, datetime.now(timezone.utc))
    if not data['clans']:
        raise SystemExit('STOP: no clans to publish; the last file was kept')
    write(args.out, NAME, data)
    if args.show:
        for c in data['clans']:
            war = c['current_war'] or {}
            print(f"{c['name']} {c['tag']} | roster {len(c['roster'])} of {c['member_count']} | "
                  + ('war log private' if c['war_log_public'] is False else
                     f"{war.get('state') or 'no war shown'} {war.get('clan_stars')}-{war.get('opponent_stars')}"
                     f" | {len(c['recent_results'])} results"))
        print(len(data['clans']), 'clans,', sum(c['war_log_public'] is False for c in data['clans']), 'with a private war log')
    return 0


if __name__ == '__main__':
    sys.exit(main())
