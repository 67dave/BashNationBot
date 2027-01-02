"""MONTHLY LEADERS: new war Stars of each month and top donors of each season, for the clan family and Bash CWL.

New Stars are Stars that raised the clan's score: three Stars on a base that had two are one new Star.
Reads what Core already stored and asks the game nothing. Times of play, and who joined or left, never appear.

  python monthly_leaders.py [--month 2026-12]
"""
import argparse
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import regular_war_intelligence as regular
from giveaway_eligibility import EASTERN, month_bounds, timestamp

BASE = Path(regular.__file__).resolve().parent         # Core's folder, also when a trial copy runs from elsewhere
DATA = BASE / 'data'
FAMILY_TOP, CLAN_TOP, SEASONS = 10, 5, timedelta(days=80)
BROKEN = (KeyError, TypeError, ValueError, AttributeError)


def read_only(path):
    return sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=30)


def rows(name, sql, args=()):
    path = DATA / name
    if not path.exists():
        return []
    with closing(read_only(path)) as db:
        return db.execute(sql, args).fetchall()


def clean(name):
    return ' '.join(str(name or 'unknown').split()).replace('=====', '=')


def family():
    """{tag: name}: the four family clans first, then Bash CWL."""
    found = {}
    for name in ('clan.db', 'special/bash_cwl.db'):
        found.update(rows(name, 'SELECT clan_tag,clan_name FROM family_clans'))
    return {t: clean(found.get(t) or n) for t, n in {**regular.CLANS, **found}.items()}


def best_first(items, key, top):
    """The first `top` places. Everyone level with the last place is in too."""
    items = sorted(items, key=key)
    if len(items) <= top:
        return items
    last = key(items[top - 1])[0]
    return [x for x in items if key(x)[0] <= last]


def places(items, value):
    """(place, item): level players share a place."""
    out = []
    for i, x in enumerate(items):
        out.append((out[-1][0] if i and value(x) == value(items[i - 1]) else i + 1, x))
    return out


# ------------------------------------------------------------------ new war Stars

def wars(month, clans):
    """{(clan, start, opponent): (is final, attacks, is CWL, clan side, enemy side)}, the fullest record of each war."""
    start, end = month_bounds(month)
    found, unreadable = {}, 0

    def add(war, cwl):
        if war.get('state') not in ('inWar', 'warEnded') or not war.get('endTime'):
            return
        ends = timestamp(war['endTime'])
        if not start <= ends < end or ends > datetime.now(timezone.utc):    # a war that is still on waits for its end
            return
        for a, b in ((war['clan'], war['opponent']), (war['opponent'], war['clan'])):
            if a.get('tag') in clans:
                key = (a['tag'], war['startTime'], b['tag'])
                rank = (war['state'] == 'warEnded', sum(len(m.get('attacks', [])) for m in a['members']))
                if key not in found or rank > found[key][:2]:
                    found[key] = (*rank, cwl, a, b)

    days = {(start + timedelta(days=n)).strftime('%Y%m%d') for n in range(-3, (end - start).days + 4)}
    for path in sorted((DATA / 'regular_wars/observations').glob('*.json')):
        if path.name.split('-')[1:2] and path.name.split('-')[1] in days:
            try:
                add(json.loads(path.read_text(encoding='utf-8'))['raw'], False)
            except (OSError, *BROKEN):
                unreadable += 1
    stored = [(k.upper() == 'CWL', raw) for k, raw in rows('clan.db', 'SELECT war_type,raw_json FROM wars')]
    for name in ('clan.db', 'special/bash_cwl.db'):
        stored += [(True, raw) for raw, in rows(name, 'SELECT raw_json FROM family_wars WHERE raw_json IS NOT NULL')]
    for cwl, raw in stored:
        try:
            add(json.loads(raw), cwl)
        except BROKEN:
            unreadable += 1
    return found, unreadable


def count(found):
    """(players, clans). players: tag -> totals. clans: tag -> wars, and what is not complete."""
    players, clans = {}, {}
    for (clan, _, _), (final, _, cwl, side, enemy) in sorted(found.items(), key=lambda item: item[0][1]):
        about = clans.setdefault(clan, {'regular': 0, 'cwl': 0, 'open': [], 'wrong': []})
        about['cwl' if cwl else 'regular'] += 1
        best, total = {}, 0
        for hit, m in sorted(((h, m) for m in side['members'] for h in m.get('attacks', [])), key=lambda x: x[0]['order']):
            had = best.get(hit['defenderTag'], 0)
            new = max(0, hit['stars'] - had)
            best[hit['defenderTag']] = max(had, hit['stars'])
            total += new
            p = players.setdefault(m['tag'], {'name': clean(m['name']), 'new': 0, 'cwl': 0, 'stars': 0, 'attacks': 0, 'clans': {}})
            p['name'] = clean(m['name'])
            p['new'] += new
            p['cwl'] += new * cwl
            p['stars'] += hit['stars']
            p['attacks'] += 1
            p['clans'][clan] = p['clans'].get(clan, 0) + new
        if not final:
            about['open'].append(f"{clean(enemy['name'])} ({side['stars']} Stars when last seen)")
        if total != side['stars']:
            about['wrong'].append(clean(enemy['name']))
    return players, clans


def war_log(month):
    """{clan: regular wars that ended in the month}, from the game's own war log, to notice a missing war."""
    start, end = month_bounds(month)
    try:
        found = rows(LOG, "SELECT clan_tag,end_time FROM war_results WHERE competition='REGULAR' AND source='GAME_WAR_LOG' AND end_is_exact=1")
    except sqlite3.Error:
        return {}
    out = {}
    for tag, ended in found:
        if start <= timestamp(ended) < end:
            out[tag] = out.get(tag, 0) + 1
    return out


LOG = 'war_results/results.db'


def player_line(place, p, names, one_clan=False):
    where = '' if one_clan else ' | ' + ', '.join(names[t] + (f' {n}' if len(p['clans']) > 1 else '') for t, n in sorted(p['clans'].items(), key=lambda x: -x[1]))
    return f"{place}. {p['name']}: {p['new']} new Star{'' if p['new'] == 1 else 's'} ({p['cwl']} in CWL), {p['stars']} Star{'' if p['stars'] == 1 else 's'} in all from {p['attacks']} attack{'' if p['attacks'] == 1 else 's'}{where}"


def stars_report(month, names, now):
    found, unreadable = wars(month, names)
    title = datetime.strptime(month, '%Y-%m').strftime('%B %Y')
    running = month_bounds(month)[1] > now
    out = ['', f"NEW WAR STARS, {title}" + (' SO FAR (finished wars only)' if running else '')]
    if not found:
        return out + ['No finished wars with attacks on file.']
    players, clans = count(found)
    log = war_log(month)
    out.append('THE WHOLE FAMILY')
    order = lambda p: (-p['new'], p['attacks'], p['name'])
    ranked = [p for p in players.values() if p['new']]
    out += [player_line(n, p, names) for n, p in places(best_first(ranked, order, FAMILY_TOP), lambda p: p['new'])]
    for tag, name in names.items():
        if tag not in clans:
            continue
        here, _ = count({k: v for k, v in found.items() if k[0] == tag})
        c = clans[tag]
        out.append(f"{name}: {c['regular']} regular and {c['cwl']} CWL wars counted")
        out += ['  ' + player_line(n, p, names, True) for n, p in places(best_first([p for p in here.values() if p['new']], order, CLAN_TOP), lambda p: p['new'])]
        if log.get(tag, 0) > c['regular']:
            out.append(f"  WARNING: the war log shows {log[tag]} regular wars, so {log[tag] - c['regular']} are missing here. These totals are too low.")
        if c['open']:
            out.append('  NOTE: no final record with attacks for the war against ' + ', '.join(c['open']) + '. The last live record is counted, so a late attack can be missing.')
        if c['wrong']:
            out.append('  WARNING: the Stars do not add up for the war against ' + ', '.join(c['wrong']) + '.')
    if unreadable:
        out.append(f'WARNING: {unreadable} war records could not be read.')
    return out


# ------------------------------------------------------------------ donations

def member_lists(names, now):
    """{clan: [(when, {tag: member})]}, oldest first."""
    since, out = (now - SEASONS).isoformat(), {}
    bash = next(iter(rows('special/bash_cwl.db', 'SELECT clan_tag FROM family_clans')), (None,))[0]
    for name, sql, args in (('clan.db', 'SELECT clan_tag,observed_at,raw_json FROM clan_roster_history WHERE observed_at>=?', (since,)),
                            ('family/players.db', 'SELECT clan_tag,observed_at,raw_json FROM roster_history WHERE observed_at>=?', (since,)),
                            ('special/bash_cwl.db', 'SELECT ?,observed_at,raw_json FROM special_roster_history WHERE observed_at>=?', (bash, since))):
        try:
            for tag, seen, raw in rows(name, sql, args):
                data = json.loads(raw)
                items = data if isinstance(data, list) else next((data[k] for k in ('items', 'memberList', 'members') if isinstance(data.get(k), list)), [])
                if tag in names and items:
                    out.setdefault(tag, []).append((timestamp(seen), {m['tag']: m for m in items}))
        except (sqlite3.Error, *BROKEN):
            print(f'WARNING: member lists in {name} could not be read.')
    return {t: sorted(x, key=lambda y: y[0]) for t, x in out.items()}


def given(member):
    value = member.get('donations')
    return value if type(value) is int else 0


def seasons(lists):
    """Positions where a new donation season starts: most counters went down at once."""
    starts = []
    for i in range(1, len(lists)):
        old, new = lists[i - 1][1], lists[i][1]
        both = [t for t in old if t in new and given(old[t]) > 0]
        if len(both) >= 5 and sum(given(new[t]) < given(old[t]) for t in both) * 2 > len(both):
            starts.append(i)
    return starts


def donors(lists):
    """{tag: [name, total]} within one season. A counter that starts again, after leaving and coming back, is added on."""
    total, last = {}, {}
    for _, members in lists:
        for tag, m in members.items():
            now, before = given(m), last.get(tag, 0)
            row = total.setdefault(tag, [None, 0])
            row[0], row[1], last[tag] = clean(m.get('name')), row[1] + (now - before if now >= before else now), now
    return total


def donations_report(names, now):
    lists, out = member_lists(names, now), []
    day = lambda t: t.astimezone(EASTERN).strftime('%B %d').replace(' 0', ' ')
    for which, title in ((-2, 'LAST SEASON'), (-1, 'THIS SEASON SO FAR')):
        everyone, blocks = {}, []
        for tag, name in names.items():
            history = lists.get(tag, [])
            starts = seasons(history)
            if not starts:
                if which == -1 and history:
                    blocks.append(f'{name}: no donation reset seen yet, so the seasons cannot be told apart.')
                continue
            part = history[starts[-1]:] if which == -1 else history[starts[-2] if len(starts) > 1 else 0:starts[-1]]
            found = donors(part)
            for t, (who, n) in found.items():
                row = everyone.setdefault(t, [who, 0, []])
                row[1] += n
                row[2].append(name)
            ranked = best_first([(who, n) for who, n in found.values() if n], lambda x: (-x[1], x[0]), CLAN_TOP)
            blocks.append(f"{name} (counters as of {day(part[-1][0])})")
            blocks += [f'  {p}. {who}: {n:,}' for p, (who, n) in places(ranked, lambda x: x[1])] or ['  No donations yet.']
        if blocks:
            out += ['', f'TOP DONORS, {title}', 'THE WHOLE FAMILY']
            ranked = best_first([x for x in everyone.values() if x[1]], lambda x: (-x[1], x[0]), FAMILY_TOP)
            out += [f"{p}. {who}: {n:,} | {', '.join(where)}" for p, (who, n, where) in places(ranked, lambda x: x[1])] + blocks
    return out or ['', 'TOP DONORS', 'No member lists on file.']


def report(now=None, month=None):
    now = now or datetime.now(timezone.utc)
    names = family()
    this = now.astimezone(EASTERN)
    months = [month] if month else [(this.replace(day=1) - timedelta(days=1)).strftime('%Y-%m'), this.strftime('%Y-%m')]
    out = ['New Stars raised the clan\'s score: three Stars on a base that already had two count as one. Months are in Eastern Time, by the end of the war.',
           'Donation seasons are not calendar months. Core looks every 6 hours, so the last donations of a season can be missing: say "at least", and call a small gap a near tie.',
           'Two players can have the same name. Level players share a place.']
    for m in months:
        out += stars_report(m, names, now)
    return out + ([] if month else donations_report(names, now))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('--month')
    print('\n'.join(report(month=parser.parse_args().month)))
