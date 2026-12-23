"""Perfect-war and perfect-draw streaks for every completed war of the tracked clans.

Regular wars use newsroom_wars, the same code as the newsroom report. CWL wars use
the shared finalized-war validator. Read-only: no API calls or database writes.
See CONTRACT.md for the fields.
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

import newsroom_wars as nw
from player_war_intelligence import normalize_war
from regular_history import CLANS, ROOT, history
from unified_regular import stamp

OUT = Path('/var/lib/bnsn-cwl-players')
NAME = 'war-streaks.json'
SCHEMA = 1
GAP = timedelta(hours=nw.GAP_HOURS)
SIGN_UP = timedelta(days=3)     # no regular wars start during CWL sign-up and first preparation


def iso(when):
    return when.astimezone(timezone.utc).isoformat(timespec='seconds')


def cwl_wars(root, now):
    """{clan: [completed CWL rows]}, and the CWL period for each clan and season."""
    rows, periods, names = {}, {}, {}
    for source in ('clan.db', 'special/bash_cwl.db'):
        path = root / source
        if not path.exists():
            continue
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            tracked = dict(db.execute('SELECT clan_tag,clan_name FROM family_clans'))
            names.update(tracked)
            for group_id, season in db.execute('SELECT group_id,season FROM family_groups').fetchall():
                for war_tag, number, observed, raw in db.execute(
                        'SELECT war_tag,round_number,observed_at,raw_json FROM family_wars WHERE group_id=? AND season=?',
                        (group_id, season)):
                    war = json.loads(raw)
                    tags = [(war.get(k) or {}).get('tag') for k in ('clan', 'opponent')]
                    for clan in set(tags) & set(tracked):
                        opponent = tags[1 - tags.index(clan)]
                        try:
                            start, end = stamp(war['startTime']), stamp(war['endTime'])
                        except (KeyError, TypeError, ValueError, AttributeError):
                            continue
                        first, last = periods.get((clan, season[:7]), (start, end))
                        periods[clan, season[:7]] = (min(first, start), max(last, end))
                        if war.get('state') != 'warEnded' and end > now:
                            continue
                        row = dict(competition='CWL', season=season[:7], round=number, war_tag=war_tag, war_id=war_tag,
                                   clan_tag=clan, opponent_tag=opponent, start=start, end=end, status='UNVERIFIED')
                        try:
                            nw.require(war.get('state') == 'warEnded' and end <= stamp(observed) <= now, 'not final')
                            sides, _, _ = normalize_war(war, 1)
                            own, enemy = sides if sides[0]['tag'] == clan else sides[::-1]
                            row.update(score(own['stars'], enemy['stars'], own['destructionPercentage'],
                                             enemy['destructionPercentage'], 3 * war['teamSize']),
                                       opponent_name=enemy.get('name'))
                        except (KeyError, TypeError, ValueError, AttributeError):
                            pass
                        rows.setdefault(clan, []).append(row)
    return rows, periods, names


def score(own, enemy, own_damage, enemy_damage, target):
    left, right = (own, own_damage), (enemy, enemy_damage)
    result = 'WIN' if left > right else 'LOSS' if left < right else 'DRAW'
    return dict(status='VERIFIED', result=result, stars=own, opponent_stars=enemy, max_stars=target,
                destruction=own_damage, opponent_destruction=enemy_damage, perfect=own == target,
                perfect_draw=own == enemy == target and result == 'DRAW')


def regular_wars(root, now):
    data = history(root / 'clan.db', root / 'regular_wars', now=now)
    archive = nw.extend(data, root / 'clan.db', root / 'regular_wars', CLANS, now)
    out = {}
    for w in archive['wars']:
        end = stamp(w['end_time'])
        if end > now:
            continue
        # A war that just ended waits for its final snapshot instead of counting as a gap.
        if w['status'] == 'observed_not_validated' and now - end <= nw.FINAL_GRACE:
            continue
        row = dict(competition='REGULAR', season=None, round=None, war_tag=None, war_id=nw.war_id(w),
                   clan_tag=w['clan_tag'], opponent_tag=w['opponent_tag'], start=stamp(w['start_time']), end=end,
                   status='UNVERIFIED')
        if w['status'] == 'validated_final':
            own, enemy = w['analysis']['own'], w['analysis']['opponent']
            row.update(score(own['score'], enemy['score'], own['destruction_percentage'], enemy['destruction_percentage'],
                             3 * (own['attack_allowance'] // 2)), opponent_name=enemy.get('name'))
        out.setdefault(w['clan_tag'], []).append(row)
    return out, archive['complete']


def uncovered(start, end, periods):
    """Time between two wars that a CWL season does not explain."""
    gap = end - start
    for first, last in periods:
        overlap = min(end, last) - max(start, first - SIGN_UP)
        if overlap > timedelta(0):
            gap -= overlap
    return gap


def add_streaks(rows, connected, first_is_start):
    """rows: one clan, one scope, oldest first. connected(a, b): no war could be hidden between them."""
    previous = None
    for row in rows:
        for flag, field in (('perfect', 'perfect_streak'), ('perfect_draw', 'perfect_draw_streak')):
            complete, note = field.replace('streak', 'streak_complete'), field.replace('streak', 'streak_note')
            if row['status'] != 'VERIFIED':
                row.update({flag: None, field: None, complete: False, note: 'WAR_NOT_VERIFIED'})
                continue
            if not row[flag]:
                row.update({field: 0, complete: True, note: None})
                continue
            if previous is None:
                known = first_is_start(row)
                row.update({field: 1, complete: known, note: None if known else 'RECORDS_START_HERE'})
            elif previous['status'] != 'VERIFIED':
                row.update({field: 1, complete: False, note: 'EARLIER_WAR_NOT_VERIFIED'})
            else:
                count = previous[field] + 1
                if not connected(previous, row):
                    row.update({field: count, complete: False, note: 'POSSIBLE_MISSING_WAR'})
                else:
                    row.update({field: count, complete: previous[complete], note: previous[note]})
        previous = row


def payload(root, now):
    cwl, periods, names = cwl_wars(root, now)
    regular, scanned = regular_wars(root, now)
    clans = []
    for tag in sorted(set(cwl) | set(regular) | set(names), key=lambda t: names.get(t) or t):
        wars = []
        for season in sorted({r['season'] for r in cwl.get(tag, [])}):
            scope = sorted((r for r in cwl[tag] if r['season'] == season), key=lambda r: r['round'])
            add_streaks(scope, lambda a, b: b['round'] == a['round'] + 1, lambda r: r['round'] == 1)
            for r in scope:
                r['streak_scope'] = 'cwl_season:' + season
            wars += scope
        mine = [p for (clan, _), p in periods.items() if clan == tag]
        scope = sorted(regular.get(tag, []), key=lambda r: r['end'])
        add_streaks(scope, lambda a, b: timedelta(0) <= uncovered(a['end'], b['start'], mine) <= GAP or b['start'] <= a['end'],
                    lambda r: False)
        for r in scope:
            r['streak_scope'] = 'regular'
        wars += scope
        for r in wars:
            r['start_time'], r['end_time'] = iso(r.pop('start')), iso(r.pop('end'))
        clans.append(dict(clan_tag=tag, clan_name=names.get(tag), regular_wars_tracked=tag in CLANS,
                          regular_history_fully_read=scanned.get(tag), wars=sorted(wars, key=lambda r: r['end_time'], reverse=True)))
    return dict(schema_version=SCHEMA, kind='WAR_STREAKS', generated_at=iso(now), gap_hours=nw.GAP_HOURS, clans=clans)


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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path, default=ROOT)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--show', action='store_true', help='print the current streaks')
    args = parser.parse_args()
    data = payload(args.data, datetime.now(timezone.utc))
    write(args.out, data)
    if args.show:
        for clan in data['clans']:
            for scope in ('regular', 'cwl_season'):
                r = next((w for w in clan['wars'] if w['streak_scope'].startswith(scope)), None)
                if r:
                    print(f"{clan['clan_name']} | {r['streak_scope']} | latest {r.get('stars')}-{r.get('opponent_stars')} vs "
                          f"{r.get('opponent_name') or r['opponent_tag']} | perfect {r['perfect_streak']} ({'complete' if r['perfect_streak_complete'] else r['perfect_streak_note']})"
                          f" | perfect draws {r['perfect_draw_streak']} ({'complete' if r['perfect_draw_streak_complete'] else r['perfect_draw_streak_note']})")
            bad = [w for w in clan['wars'] if w['status'] != 'VERIFIED']
            print(f"  {len(clan['wars'])} wars on file, {len(bad)} not verified")
    return 0


if __name__ == '__main__':
    sys.exit(main())
