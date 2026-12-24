"""Triple split, leader and certain-result state for each tracked clan's wars.

All numbers come from the shared Unified War Intelligence engine, the same code as
the newsroom report. Read-only: no API calls or database writes. See CONTRACT.md.
"""
import argparse
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import newsroom_wars as nw
from player_war_intelligence import normalize_war
from regular_history import CLANS, ROOT, history
from unified_regular import stamp
from war_intelligence import war_outcome
from war_streak_export import iso

OUT = Path('/var/lib/bnsn-cwl-players')
NAME = 'war-outcomes.json'
SCHEMA = 1
BROKEN = (KeyError, TypeError, ValueError, AttributeError, OverflowError)
FINAL = {'FINAL_WIN', 'FINAL_LOSS', 'FINAL_DRAW'}
LIVE = {'WIN_LOCKED', 'LOSS_LOCKED', 'DRAW_LOCKED', 'OPEN'}
BLANK = dict(outcome_state='UNKNOWN', result=None, current_leader=None, lead_basis=None, own=None, opponent=None,
             reason=None)


def side(outcome, key, name, allowed=None):
    counts, score, bounds = outcome['sides'][key], outcome['score'][key], outcome['mathematical_bounds']
    row = dict(name=name, stars=score['stars'], destruction=score['destruction_percentage'],
               first_clear_triples=counts['first_clear_triples'], repeat_triples=counts['repeat_triples'],
               total_triples=counts['total_three_star_attacks'], bases_cleared=counts['unique_bases_cleared'])
    nw.require(row['total_triples'] == row['first_clear_triples'] + row['repeat_triples']
               and row['bases_cleared'] == row['first_clear_triples'], 'triple split does not add up')
    if allowed is not None:
        row.update(attacks_left=allowed, max_possible_stars=bounds[key + '_upper']['stars'])
    return row


def facts(raw, clan, kind, live):
    """Verified facts, or BLANK. Nothing is estimated from incomplete attack data."""
    try:
        own, enemy = nw.oriented(raw, clan)
        outcome = war_outcome(raw, clan, war_type=kind)
        state = outcome['state']
        nw.require(state in (LIVE if live else FINAL), outcome['unknown_reason'] or 'NOT_PROVEN')
        each = (1 if kind == 'CWL' else 2) * raw['teamSize']
        left = [each - s['attacks'] if live else None for s in (own, enemy)]
        return dict(status='VERIFIED', outcome_state=state, result=outcome['final_result'], reason=None,
                    current_leader=outcome['current_leader'],
                    lead_basis=None if outcome['lead_basis'] == 'neither' else outcome['lead_basis'].upper(),
                    own=side(outcome, 'own', own.get('name'), left[0]),
                    opponent=side(outcome, 'opponent', enemy.get('name'), left[1]))
    except BROKEN as error:
        return dict(BLANK, status='UNVERIFIED', reason=str(error) or type(error).__name__)


def entry(kind, clan, enemy, start, end, size, observed, **ids):
    return dict(dict(competition=kind, season=None, round=None, war_tag=None, war_id=None), clan_tag=clan,
                opponent_tag=enemy, team_size=size, start_time=iso(start), end_time=iso(end),
                observed_at=iso(observed) if observed else None, **ids)


def cwl(root, now):
    names, live, done = {}, {}, {}
    for source in ('clan.db', 'special/bash_cwl.db'):
        path = root / source
        if not path.exists():
            continue
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            tracked = dict(db.execute('SELECT clan_tag,clan_name FROM family_clans'))
            names.update(tracked)
            for war_tag, season, number, observed, raw in db.execute(
                    'SELECT w.war_tag,w.season,w.round_number,w.observed_at,w.raw_json FROM family_wars w '
                    'JOIN family_groups g ON g.group_id=w.group_id AND g.season=w.season'):
                war = json.loads(raw)
                tags = [(war.get(k) or {}).get('tag') for k in ('clan', 'opponent')]
                for clan in set(tags) & set(tracked):
                    try:
                        start, end, seen = stamp(war['startTime']), stamp(war['endTime']), stamp(observed)
                    except BROKEN:
                        continue
                    row = entry('CWL', clan, tags[1 - tags.index(clan)], start, end, war.get('teamSize'), seen,
                                season=season[:7], round=number, war_tag=war_tag, war_id=war_tag)
                    if war.get('state') == 'warEnded':
                        try:
                            nw.require(end <= seen <= now, 'not final')
                            normalize_war(war, 1)
                            row.update(facts(war, clan, 'CWL', False))
                        except BROKEN as error:
                            row.update(BLANK, status='UNVERIFIED', reason=str(error) or type(error).__name__)
                        done.setdefault(clan, []).append(row)
                    elif end > now:
                        if war.get('state') == 'inWar':
                            live.setdefault(clan, []).append(dict(row, **facts(war, clan, 'CWL', True)))
                    elif now - end <= nw.FINAL_GRACE:
                        live.setdefault(clan, []).append(dict(row, **BLANK, status='AWAITING_FINAL'))
                    else:
                        done.setdefault(clan, []).append(dict(row, **dict(BLANK, reason='NO_FINAL_RESULT'), status='UNVERIFIED'))
    return names, live, done


def regular(root, now):
    live, done = {}, {}
    archive = nw.extend(history(root / 'clan.db', root / 'regular_wars', now=now),
                        root / 'clan.db', root / 'regular_wars', CLANS, now)
    for w in archive['wars']:
        clan, start, end = w['clan_tag'], stamp(w['start_time']), stamp(w['end_time'])
        if end > now:
            continue
        seen = stamp(w['observed_at']) if w.get('observed_at') else None
        raw = archive['raws'].get(nw.identity(w))
        row = entry('REGULAR', clan, w['opponent_tag'], start, end, (raw or {}).get('teamSize'), seen, war_id=nw.war_id(w))
        if w['status'] == 'observed_not_validated' and now - end <= nw.FINAL_GRACE:
            live.setdefault(clan, []).append(dict(row, **BLANK, status='AWAITING_FINAL'))
        elif w['status'] == 'validated_final' and raw:
            done.setdefault(clan, []).append(dict(row, **facts(raw, clan, 'REGULAR', False)))
        else:
            done.setdefault(clan, []).append(dict(row, **dict(BLANK, reason='NO_FINAL_RESULT'), status='UNVERIFIED'))
    for clan, newest in archive['newest'].items():
        if not newest:
            continue
        seen, raw = newest
        try:
            if raw.get('state') != 'inWar' or raw.get('attacksPerMember') != 2 or stamp(raw['endTime']) <= now:
                continue
            row = entry('REGULAR', clan, nw.oriented(raw, clan)[1]['tag'], stamp(raw['startTime']), stamp(raw['endTime']),
                        raw.get('teamSize'), seen)
        except BROKEN:
            continue
        live.setdefault(clan, []).append(dict(row, **facts(raw, clan, 'REGULAR', True)))
    return live, done


def payload(root, now):
    names, cwl_live, cwl_done = cwl(root, now)
    live, done = regular(root, now)
    clans = []
    for tag in sorted(set(names) | set(live) | set(done), key=lambda t: names.get(t) or t):
        clans.append(dict(
            clan_tag=tag, clan_name=names.get(tag),
            live=sorted(live.get(tag, []) + cwl_live.get(tag, []), key=lambda r: r['end_time']),
            completed=sorted(done.get(tag, []) + cwl_done.get(tag, []), key=lambda r: r['end_time'], reverse=True)))
    return dict(schema_version=SCHEMA, kind='WAR_OUTCOMES', generated_at=iso(now), clans=clans)


def write(folder, data):
    handle, temp = tempfile.mkstemp(dir=folder, prefix='.' + NAME)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            json.dump(data, out, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        os.chmod(temp, 0o640)
        os.replace(temp, folder / NAME)
    except BaseException:
        if os.path.exists(temp):
            os.unlink(temp)
        raise


def compare(data, path):
    """Every verified war must have the same result here and in war-streaks.json."""
    def index(clans, field):
        return {(c['clan_tag'], w['competition'], w['opponent_tag'], w['start_time']): w
                for c in clans for w in c[field] if w['status'] == 'VERIFIED'}
    every = {(c['clan_tag'], w['competition'], w['opponent_tag'], w['start_time']): w['reason']
             for c in data['clans'] for w in c['completed']}
    ours, theirs = index(data['clans'], 'completed'), index(json.loads(path.read_text())['clans'], 'wars')
    bad = [k for k in theirs if k not in ours or (ours[k]['result'], ours[k]['own']['stars'], ours[k]['opponent']['stars'],
           ours[k]['war_id']) != (theirs[k]['result'], theirs[k]['stars'], theirs[k]['opponent_stars'], theirs[k]['war_id'])]
    print(f'Matches war-streaks.json: {len(theirs) - len(bad)} of {len(theirs)} verified wars')
    for key in bad[:10]:
        print('  DIFFERENT:', *key, (ours.get(key) or {}).get('reason') or every.get(key, 'war missing'))
    return not bad


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path, default=ROOT)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--show', action='store_true', help='print a short summary')
    parser.add_argument('--compare', type=Path, help='war-streaks.json to check against')
    args = parser.parse_args()
    data = payload(args.data, datetime.now(timezone.utc))
    write(args.out, data)
    if args.show:
        for clan in data['clans']:
            unverified = sum(w['status'] != 'VERIFIED' for w in clan['completed'])
            print(f"{clan['clan_name']} | {len(clan['completed'])} completed wars, {unverified} not verified")
            for w in clan['live'] + clan['completed'][:1]:
                if w['status'] != 'VERIFIED':
                    print(f"  {w['competition']} vs {w['opponent_tag']} | {w['status']} {w['reason'] or ''}")
                    continue
                own, enemy = w['own'], w['opponent']
                print(f"  {w['competition']} {own['stars']}-{enemy['stars']} vs {enemy['name']} | {w['outcome_state']}"
                      f" | leader {w['current_leader']} ({w['lead_basis']})")
                for s in (own, enemy):
                    print(f"    {s['name']}: {s['first_clear_triples']} first-clear + {s['repeat_triples']} repeat"
                          f" = {s['total_triples']} triples, {s['bases_cleared']} of {w['team_size']} bases cleared")
    return 0 if not args.compare or compare(data, args.compare) else 1


if __name__ == '__main__':
    sys.exit(main())
