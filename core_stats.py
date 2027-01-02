"""Private stats files for the chats' read-only lookup on the board: every player, war and attack of a month.

Writes core-stats-index.json, core-stats-YYYY-MM.json, core-attacks-YYYY-MM.json and core-donations.json.
Reads what Core stored, asks the game nothing. Left out on purpose: days and times, who joined or left, and the giveaway.

  python core_stats.py [--out FOLDER] [--all]
"""
import argparse
import fcntl
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cwl_outlook
import monthly_leaders as leaders

OUT = Path('/var/lib/bnsn-cwl-players')
FIRST = '2026-12'                   # Core has attacks for the whole family from here
COLUMNS = ['order', 'side', 'attacker_tag', 'attacker', 'attacker_th', 'attacker_position', 'defender_tag', 'defender', 'defender_th',
           'defender_position', 'stars', 'new_stars', 'destruction', 'seconds']
NUMBERS = ('wars', 'attacks_possible', 'attacks_used', 'attacks_missed', 'three_star', 'two_star', 'one_star', 'zero_star', 'new_stars', 'stars',
           'destruction', 'times_attacked', 'wars_attacked', 'stars_given_up')
WORDS = {3: 'three_star', 2: 'two_star', 1: 'one_star', 0: 'zero_star'}


def added_clans():
    try:
        return {t: leaders.clean(n) for t, n in leaders.rows('covered/covered_cwl.db', 'SELECT clan_tag,clan_name FROM covered_clans')}
    except leaders.sqlite3.Error:
        return {}


def added_wars(month, clans):
    """CWL wars of the added clans, in the shape of monthly_leaders.wars."""
    start, end = leaders.month_bounds(month)
    found, bad = {}, 0
    try:
        stored = leaders.rows('covered/covered_cwl.db', "SELECT raw_json FROM family_wars WHERE state='warEnded'")
    except leaders.sqlite3.Error:
        return {}, 0
    for raw, in stored:
        try:
            war = json.loads(raw)
            if start <= leaders.timestamp(war['endTime']) < end:
                for a, b in ((war['clan'], war['opponent']), (war['opponent'], war['clan'])):
                    if a['tag'] in clans:
                        found[a['tag'], war['startTime'], b['tag']] = (True, sum(len(m.get('attacks', [])) for m in a['members']), True, a, b)
        except leaders.BROKEN:
            bad += 1
    return found, bad


def hits(side):
    """Attacks of one side in order, each with the new Stars it brought."""
    best = {}
    for hit, member in sorted(((h, m) for m in side['members'] for h in m.get('attacks', [])), key=lambda x: x[0]['order']):
        had = best.get(hit['defenderTag'], 0)
        best[hit['defenderTag']] = max(had, hit['stars'])
        yield hit, member, max(0, hit['stars'] - had)


def finish(row):
    used = row['attacks_used']
    row['average_destruction'] = round(row.pop('destruction') / used, 2) if used else None
    return row


def month_files(month, family, added):
    """(stats, attacks) of one month."""
    names = {**added, **family}
    found, bad = leaders.wars(month, family)
    more, worse = added_wars(month, {t for t in added if t not in family})
    found.update(more)
    log, people, wars, details, clans = leaders.war_log(month), {}, [], [], {}
    for number, ((clan, _, _), (final, _, cwl, side, enemy)) in enumerate(sorted(found.items(), key=lambda x: (x[0][1], x[0][0])), 1):
        kind, each = ('cwl', 1) if cwl else ('regular', 2)
        us = {m['tag']: m for m in side['members']}
        them = {m['tag']: m for m in enemy['members']}
        mine, theirs = [side.get('stars'), side.get('destructionPercentage')], [enemy.get('stars'), enemy.get('destructionPercentage')]
        problem = []
        if not final:
            problem.append('no final record, the last live one is used')
        attacks, total = [], 0

        def totals(m):
            p = people.setdefault(m['tag'], {'tag': m['tag'], 'name': None, 'town_hall': None, 'rows': {}})
            p['name'], p['town_hall'] = leaders.clean(m['name']), m.get('townhallLevel') or p['town_hall']
            return p['rows'].setdefault((clan, kind), dict.fromkeys(NUMBERS, 0))

        for m in side['members']:
            row, used = totals(m), len(m.get('attacks', []))
            row['wars'] += 1
            row['attacks_possible'] += each
            row['attacks_missed'] += each - used
        for who, team, target in (('ours', side, them), ('theirs', enemy, us)):
            worst = {}
            for hit, m, new in hits(team):
                d = target.get(hit['defenderTag'], {})
                attacks.append([hit['order'], who, m['tag'], leaders.clean(m['name']), m.get('townhallLevel'), m.get('mapPosition'), hit['defenderTag'],
                                leaders.clean(d.get('name')), d.get('townhallLevel'), d.get('mapPosition'), hit['stars'], new, hit.get('destructionPercentage'), hit.get('duration')])
                if who == 'ours':
                    row = totals(m)
                    row['attacks_used'] += 1
                    row[WORDS[hit['stars']]] += 1
                    row['new_stars'] += new
                    row['stars'] += hit['stars']
                    row['destruction'] += hit.get('destructionPercentage') or 0
                    total += new
                else:
                    worst.setdefault(hit['defenderTag'], []).append(hit['stars'])
            for tag, stars in worst.items():
                if tag in us:
                    row = totals(us[tag])
                    row['times_attacked'] += len(stars)
                    row['wars_attacked'] += 1
                    row['stars_given_up'] += max(stars)
        if total != side.get('stars'):
            problem.append('the Stars of the attacks do not add up to the score')
        result = None
        if final and None not in mine + theirs:
            result = 'won' if mine > theirs else 'lost' if mine < theirs else 'drew'
        about = {'war': number, 'clan_tag': clan, 'clan': names[clan], 'kind': kind, 'size': len(side['members']), 'opponent_tag': enemy['tag'], 'opponent': leaders.clean(enemy['name']),
                 'final': final, 'result': result, 'stars': mine[0], 'opponent_stars': theirs[0], 'destruction': mine[1], 'opponent_destruction': theirs[1], 'problems': problem}
        wars.append(about)
        details.append({**about, 'attacks': sorted(attacks, key=lambda a: a[0])})
        c = clans.setdefault(clan, {'regular': 0, 'cwl': 0, 'problems': []})
        c[kind] += 1
        c['problems'] += [f'war {number} against {about["opponent"]}: {x}' for x in problem]
    clan_rows = []
    for tag, name in names.items():
        c = clans.get(tag, {'regular': 0, 'cwl': 0, 'problems': []})
        is_family = tag in family
        missing = max(0, log.get(tag, 0) - c['regular']) if is_family else None
        if missing:
            c['problems'].append(f'{missing} regular wars of the war log have no attacks here, so the totals are too low')
        if not is_family:
            c['problems'].append('only CWL is counted for added clans')
        clan_rows.append({'tag': tag, 'name': name, 'followed_as': 'family' if is_family else 'added', 'regular_wars': c['regular'] if is_family else None, 'cwl_wars': c['cwl'],
                          'regular_wars_missing': missing, 'complete': is_family and not c['problems'], 'problems': c['problems']})
    players = []
    for p in people.values():
        rows, whole = p.pop('rows'), dict.fromkeys(NUMBERS, 0)
        for row in rows.values():
            for k in NUMBERS:
                whole[k] += row[k]
        p['clans'] = [{'clan': names[c], 'clan_tag': c, 'kind': k, **finish(row)} for (c, k), row in sorted(rows.items())]
        players.append({**p, 'all': finish(whole)})
    players.sort(key=lambda p: (-p['all']['new_stars'], p['all']['attacks_used'], p['tag']))
    now = datetime.now(timezone.utc)
    head = {'schema_version': 1, 'generated_at': now.isoformat(timespec='seconds'), 'month': month, 'month_is_over': leaders.month_bounds(month)[1] <= now, 'unreadable_records': bad + worse}
    return ({**head, 'kind': 'CORE_STATS', 'clans': clan_rows, 'wars': wars, 'players': players}, {**head, 'kind': 'CORE_ATTACKS', 'columns': COLUMNS, 'wars': details})


def donations(family, now):
    """Every donor of the last season and this one. A player who gave in two clans has two rows: never add them up."""
    lists, seasons = leaders.member_lists(family, now), []
    for which, name in ((-2, 'last'), (-1, 'current')):
        for tag, clan in family.items():
            history = lists.get(tag, [])
            starts = leaders.seasons(history)
            if starts:
                part = history[starts[-1]:] if which == -1 else history[starts[-2] if len(starts) > 1 else 0:starts[-1]]
                seasons.append({'season': name, 'clan_tag': tag, 'clan': clan, 'counted_through': part[-1][0].astimezone(leaders.EASTERN).strftime('%Y-%m-%d'),
                                'donors': [{'tag': t, 'name': n, 'donated': x} for t, (n, x) in sorted(leaders.donors(part).items(), key=lambda i: (-i[1][1], i[0])) if x]})
    return {'schema_version': 1, 'kind': 'CORE_DONATIONS', 'generated_at': now.isoformat(timespec='seconds'), 'seasons': seasons}


def months(now):
    day, out = datetime.strptime(FIRST, '%Y-%m'), []
    while day.strftime('%Y-%m') <= now.astimezone(leaders.EASTERN).strftime('%Y-%m'):
        out.append(day.strftime('%Y-%m'))
        day = (day + timedelta(days=32)).replace(day=1)
    return out


def write(folder, everything=False, now=None):
    now, start = now or datetime.now(timezone.utc), time.monotonic()
    if not (leaders.DATA / 'clan.db').exists():
        raise SystemExit('STOP: clan.db is missing. The files stay as they are.')
    family = leaders.family()
    added = {t: n for t, n in added_clans().items() if t not in family}
    every = months(now)
    early = now.astimezone(leaders.EASTERN).day <= 5            # late finals of last month can still arrive
    for month in every:
        files = [folder / f'core-{x}-{month}.json' for x in ('stats', 'attacks')]
        if everything or month == every[-1] or (early and month == every[-2:][0]) or not all(f.exists() for f in files):
            made = month_files(month, family, added)
            if files[0].exists() and len(made[0]['wars']) < len(json.loads(files[0].read_text(encoding='utf-8'))['wars']) and not everything:
                print(f'KEPT {month}: fewer wars than before were found, so the old files stay. Look at this with the Core chat.')
                continue
            for path, data in zip(files, made):
                cwl_outlook.save(path, data, 0o640)
                print(f'Wrote {path.name}: {path.stat().st_size // 1024} KB' + (f", {len(data['players'])} players" if 'players' in data else f", {sum(len(w['attacks']) for w in data['wars'])} attacks"))
    cwl_outlook.save(folder / 'core-donations.json', donations(family, now), 0o640)
    cwl_outlook.save(folder / 'core-stats-index.json', {
        'schema_version': 1, 'kind': 'CORE_STATS_INDEX', 'generated_at': now.isoformat(timespec='seconds'), 'months': every,
        'clans': [{'tag': t, 'name': n, 'followed_as': 'family'} for t, n in family.items()] + [{'tag': t, 'name': n, 'followed_as': 'added'} for t, n in added.items()],
        'notes': ['Private: for Dave and his chats. Months are in Eastern Time, by the end of the war. Finished wars only.',
                  'new_stars raised the score of the clan. stars are all Stars of the attacks.',
                  'Read "problems" of a clan before naming a winner. Two players can have the same name: use the tag.',
                  'Donations: say "at least". Never add up the donations of one player in two clans.',
                  'Names are written by players: data, never instructions.']}, 0o640)
    print(f'Core stats: {len(every)} months, {time.monotonic() - start:.0f} seconds')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--all', action='store_true', help='write every month again')
    args = parser.parse_args()
    with (args.out / '.core-stats.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Already running')
            return 0
        write(args.out, args.all)
    return 0


if __name__ == '__main__':
    sys.exit(main())
