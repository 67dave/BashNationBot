"""Who goes up: chances of promotion, staying and relegation for every CWL group Core follows.

Runs after the CWL collectors, once for each finished round, and writes one file for the website
and the video app. It only reads what others collected and never asks the game anything, so a
problem in here can't touch Scores or standings.

Method (from the CWL Simulator chat, outlook.py r1): CWL is a round robin, so the wars left are
the pairs that have not met. Each war left is played out RUNS times from both clans' form.
Places up and down come from cwl_league_rules, which only knows reviewed seasons. Without a
reviewed table or a sure season league there are no chances, only the Star gaps.

  python cwl_outlook.py [--out FILE]
"""
import argparse
import fcntl
import hashlib
import json
import os
import random
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import covered_cwl as cwl
import cwl_rule_provider
from cwl_league_rules import get_rules

BASE = Path(__file__).resolve().parent
OUT = Path('/var/lib/bnsn-cwl-players/cwl-outlook.json')
CACHE = BASE / 'data/covered/cwl_outlook_cache.json'
FAMILY = (BASE / 'data/clan.db', BASE / 'data/special/bash_cwl.db')
METHOD = 'r1'
RUNS = 20000
BUDGET = 100                    # seconds for one run; the next goes on from there
SPREAD = .095                   # noise in one war, as a share of all Stars, set on 15v15 and 30v30
STEADY = 3.0                    # how many average wars are mixed into each clan's form


def spread(size):
    """Fewer attacks swing more. Below 15v15 there was no season to measure, so this is the usual square-root rule."""
    return SPREAD * (15 / size) ** .5 if size < 15 else SPREAD


def game_name(league):
    """'Master III' or 'Master League III' -> 'Master League III', the way the game writes it."""
    if not league:
        return None
    tier, _, step = ' '.join(league.replace('League', ' ').split()).partition(' ')
    return f'{tier} League {step}'.strip()


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def percent(count, total, yes=False, no=False):
    return 100 if yes else 0 if no else min(99, max(1, round(100 * count / total)))


def chances(names, size, base, wars, through, slots, following, runs=RUNS, seed=1):
    """base: tag -> (Stars, destruction) after round `through`. wars: finished (round, a, b, Stars a, Stars b)."""
    dice, tags, most = random.Random(f'{seed}-{through}'), list(names), 3 * size
    n, (up, down), noise = len(tags), slots, spread(size)
    done = [w for w in wars if w[0] <= through]
    met = {frozenset(w[1:3]) for w in done}
    left = [(a, b) for i, a in enumerate(tags) for b in tags[i + 1:] if frozenset((a, b)) not in met]
    average = sum(w[3] + w[4] for w in done) / (2 * len(done)) / most
    attack, defense, played = ({t: 0 for t in tags} for _ in range(3))
    for _, a, b, x, y in done:
        attack[a] += x / most - average
        attack[b] += y / most - average
        defense[a] += y / most - average
        defense[b] += x / most - average
        played[a] += 1
        played[b] += 1
    for t in tags:
        attack[t] /= played[t] + STEADY
        defense[t] /= played[t] + STEADY
    plan = [(a, b, average + attack[a] + defense[b], average + attack[b] + defense[a], following.get(a) == b) for a, b in left]
    went = {t: [0, 0] for t in tags}
    after = {t: {True: [0, 0, 0], False: [0, 0, 0]} for t in following}     # next war won or lost: runs, up, down
    for _ in range(runs if left else 0):
        total, won = {t: base[t][0] for t in tags}, {}
        for a, b, x, y, is_next in plan:
            x = min(most, max(0, round(most * (x + dice.gauss(0, noise)))))
            y = min(most, max(0, round(most * (y + dice.gauss(0, noise)))))
            first = x > y or (x == y and dice.random() < .5)
            total[a] += x
            total[b] += y
            total[a if first else b] += 10
            if is_next:
                won[a], won[b] = first, not first
        for place, t in enumerate(sorted(tags, key=lambda t: (-total[t], dice.random()))):
            goes_up, goes_down = place < up, place >= n - down
            went[t][0] += goes_up
            went[t][1] += goes_down
            if t in won:
                cell = after[t][won[t]]
                cell[0] += 1
                cell[1] += goes_up
                cell[2] += goes_down
    order = sorted(tags, key=lambda t: (-base[t][0], -base[t][1], t))
    wars_left = {t: sum(t in pair for pair in left) for t in tags}
    top = {t: base[t][0] + wars_left[t] * (most + 10) for t in tags}
    result = {}
    for t in tags:
        over = sum(q != t and base[q][0] > top[t] for q in tags)            # sure to finish above
        could = sum(q != t and top[q] >= base[t][0] for q in tags)          # can still finish above
        if not left:
            over = could = order.index(t)
        sure_up, no_up = could < up, over >= up
        sure_down, no_down = down > 0 and over >= n - down, could < n - down
        u = percent(went[t][0], runs, sure_up, no_up)
        d = percent(went[t][1], runs, sure_down, no_down)
        if u + d >= 100 and not (sure_up or sure_down) and n - down > up:   # staying is still possible, so it can't be 0
            u, d = (99 - d, d) if u > d else (u, 99 - u)
        result[t] = {'up': u, 'stay': 100 - u - d, 'down': d, 'decided': 100 in (u, d, 100 - u - d)}
        for key, win in (('if_win', True), ('if_loss', False)):
            cell = after.get(t, {}).get(win)
            result[t][key] = {'up': percent(cell[1], cell[0], sure_up, no_up), 'down': percent(cell[2], cell[0], sure_down, no_down)} \
                if cell and cell[0] else None
    return result


def gap(base, order, tag, places):
    """Stars to the line after `places` places. Above it: how far ahead of the first clan below. Otherwise: how far behind the last one in."""
    if not 0 < places < len(order):
        return None
    inside = order.index(tag) < places
    return {'inside': inside, 'stars': abs(base[tag][0] - base[order[places if inside else places - 1]][0])}


def sentence(row, rules, league, names, final, left):
    if row['up'] is None:
        if rules is None or not final:
            return None
        return 'Level on Stars and destruction at the line, so the game decides.'
    where = 'up' if row['up'] == 100 else 'down' if row['down'] == 100 else 'stay' if row['stay'] == 100 else None
    if final:
        return f"Finished {ordinal(row['rank'])} and " + {'up': f"goes up to {game_name(rules.promotion_target)}.", 'down': f"goes down to {game_name(rules.relegation_target)}.",
                                                          'stay': f'stays in {game_name(league)}.'}[where]
    if where:
        return {'up': f"Sure to go up to {game_name(rules.promotion_target)}.", 'down': f"Sure to go down to {game_name(rules.relegation_target)}.",
                'stay': f'Sure to stay in {game_name(league)}.'}[where]
    side = 'up' if row['up'] and (row['up'] >= row['down'] or row['down'] == 0) else 'down'
    win, loss = row['if_win'], row['if_loss']
    if row['next'] and win and loss and abs(win[side] - loss[side]) >= 3:
        return (f"Beat {row['next']['name']} in round {row['next']['round']} and the chance to go {side} is about {win[side]}%. "
                f'Lose and it is about {loss[side]}%.')
    line = row['line_up'] if side == 'up' else row['line_safe']
    if not line:
        return None
    wars = f"with {left} war{'' if left == 1 else 's'} left"
    stars = f"{line['stars']} Star{'' if line['stars'] == 1 else 's'}"
    if side == 'up':
        return f"{stars} {'ahead of the next clan' if line['inside'] else 'behind the last place that goes up'}, {wars}."
    return f"{stars} {'above the places that go down' if line['inside'] else 'behind the last safe place'}, {wars}."


def round_view(group, through, league, rules, cache):
    """Every clan of the group after one finished round."""
    names = {c['tag']: c['name'] for c in group['clans']}
    table = next(h['standings'] for h in group['round_history'] if h['round_number'] == through)
    base = {r['tag']: (r['total_stars'], r['destruction']) for r in table}
    order = sorted(names, key=lambda t: (-base[t][0], -base[t][1], t))
    size, n, total = group['wars'][0]['team_size'], len(names), group['total_rounds']
    final = through == total
    wars = [(w['round'], w['clan']['tag'], w['opponent']['tag'], w['clan']['stars'], w['opponent']['stars']) for w in group['wars'] if w['round'] <= through]
    following = {}
    for w in group['wars']:
        if w['round'] == through + 1:
            following[w['clan']['tag']], following[w['opponent']['tag']] = w['opponent']['tag'], w['clan']['tag']
    round_robin = total == n - 1 and len({frozenset(w[1:3]) for w in wars}) == through * n // 2
    slots = (rules.promotion_slots, rules.relegation_slots) if rules else None
    tie = final and slots and any(0 < p < n and base[order[p - 1]] == base[order[p]] for p in (slots[0], n - slots[1]))
    found = None
    if slots and size and round_robin and not tie:
        what = [METHOD, RUNS, list(names), size, base, wars, through, slots, following]
        key = hashlib.sha256(json.dumps(what, ensure_ascii=False).encode()).hexdigest()
        found = cache.get(key) or chances(names, size, base, wars, through, slots, following)
        cache[key] = found
    rows = []
    for t in order:
        row = {'tag': t, 'name': names[t], 'rank': order.index(t) + 1, 'total_stars': base[t][0], 'destruction': base[t][1],
               'wars_left': total - through, 'up': None, 'stay': None, 'down': None, 'decided': False, 'if_win': None, 'if_loss': None,
               'line_up': gap(base, order, t, slots[0]) if slots else None, 'line_safe': gap(base, order, t, n - slots[1]) if slots else None,
               'next': {'tag': following[t], 'name': names[following[t]], 'round': through + 1} if t in following else None}
        row.update(found[t] if found else {})
        row['sentence'] = sentence(row, rules, league, names, final, total - through)
        rows.append(row)
    return rows


def read_only(path):
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=30)
    db.row_factory = sqlite3.Row
    return db


def season_league(group, tags, seen):
    """The league this season is played in. A clan's own league changes when CWL ends, so it is written down while the season runs."""
    for tag in tags:
        found = cwl_rule_provider.resolve(group['season'][:7], tag, len(group['clans']))
        if found['league']:
            return found['league']
    cwl.DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(cwl.connect()) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS season_leagues (group_id TEXT PRIMARY KEY, league TEXT, seen_at TEXT)')
        if seen and group['state'] in ('preparation', 'inWar'):
            db.execute('INSERT OR IGNORE INTO season_leagues VALUES (?,?,?)', (group['group_id'], seen, cwl.now()))
        row = db.execute('SELECT league FROM season_leagues WHERE group_id=?', (group['group_id'],)).fetchone()
    return row['league'] if row else None


def followed():
    """(clans, groups, whose): every followed clan with its group, the added clans first."""
    clans, groups, whose = [], {}, {}
    listed = cwl.payload()
    for g in listed['groups']:
        groups[g['group_id']] = g
    for c in listed['clans']:
        clans.append({'tag': c['tag'], 'name': c['name'], 'followed_as': 'added', 'state': c['state'], 'group_id': c['group_id']})
        if c['group_id']:
            whose.setdefault(c['group_id'], []).append((c['tag'], c['league']))
    known = {c['tag'] for c in clans}
    for path in FAMILY:
        if not path.exists():
            continue
        try:
            with closing(read_only(path)) as db:
                newest = {}
                for row in db.execute('SELECT group_id, raw_json FROM family_groups ORDER BY season, observed_at'):
                    for c in json.loads(row['raw_json']).get('clans') or []:
                        newest[c['tag']] = row['group_id']
                for c in db.execute('SELECT clan_tag, clan_name, league FROM family_clans').fetchall():
                    group_id = newest.get(c['clan_tag'])
                    if c['clan_tag'] in known:
                        continue
                    known.add(c['clan_tag'])
                    if group_id and group_id not in groups:
                        groups[group_id] = cwl.group_payload(db, group_id)
                    clans.append({'tag': c['clan_tag'], 'name': c['clan_name'], 'followed_as': 'family', 'state': 'ready' if group_id else 'no_group', 'group_id': group_id})
                    if group_id:
                        whose.setdefault(group_id, []).append((c['clan_tag'], c['league']))
        except Exception as exc:                # one bad source never stops the others
            print('Left out this time:', path.name, type(exc).__name__)
    return clans, groups, whose


def payload():
    start = time.monotonic()
    try:
        old = json.loads(CACHE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        old = {}
    clans, groups, whose = followed()
    out, used, late = [], {}, 0
    for group_id, g in groups.items():
        try:
            league = season_league(g, [t for t, _ in whose.get(group_id, [])], next((x for _, x in whose.get(group_id, []) if x), None))
            rules = why = None
            try:
                rules = get_rules(g['season'][:7], league, len(g['clans'])) if league else None
            except ValueError as exc:
                why = str(exc)
            last, history, rows = g['last_completed_round'], [], []
            for number in range(last or 0, 0, -1):          # the newest round first, in case time runs out
                if time.monotonic() - start > BUDGET:
                    late += 1
                    break
                cache = {k: v for k, v in old.items()}
                view = round_view(g, number, league, rules, cache)
                used.update({k: v for k, v in cache.items() if k not in old})
                rows = rows or view
                history.append({'round': number, 'clans': [{k: r[k] for k in ('tag', 'rank', 'total_stars', 'up', 'stay', 'down')} for r in view]})
            state = 'not_started' if not last else 'calculating' if not rows else 'final' if last == g['total_rounds'] else 'estimate'
            out.append({'group_id': group_id, 'season': g['season'], 'league': game_name(league), 'team_size': g['wars'][0]['team_size'] if g['wars'] else None,
                        'total_rounds': g['total_rounds'], 'after_round': last if rows else None, 'state': state, 'chances': any(r['up'] is not None for r in rows),
                        'why_no_chances': None if any(r['up'] is not None for r in rows) or not rows else why or ('season league not known for sure' if not rules else 'group is not complete enough'),
                        'places_up': rules.promotion_slots if rules else None, 'places_down': rules.relegation_slots if rules else None,
                        'league_up': game_name(rules.promotion_target) if rules else None, 'league_down': game_name(rules.relegation_target) if rules else None,
                        'clans': rows, 'history': history[::-1]})
        except Exception as exc:
            print('Group left out this time:', group_id[:8], type(exc).__name__, exc)
            for c in clans:
                if c['group_id'] == group_id:
                    c.update(group_id=None, state='no_outlook')
    keep = {**old, **used}
    save(CACHE, dict(list(keep.items())[-600:]), 0o640)
    print(f'CWL outlook: {len(clans)} clans, {len(out)} groups, {len(used)} rounds worked out, {time.monotonic() - start:.0f} seconds' + (f', {late} groups wait for the next run' if late else ''))
    return {'schema_version': 1, 'kind': 'BNSN_CWL_OUTLOOK', 'generated_at': cwl.now(), 'method': METHOD, 'runs': RUNS, 'clans': clans, 'groups': out}


def save(path, data, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            json.dump(data, out, ensure_ascii=False, separators=(',', ':'))
            out.flush()
            os.fsync(out.fileno())
        os.chmod(temp, mode)
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    with (CACHE.parent / 'cwl_outlook.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Already running')
            return 0
        save(args.out, payload(), 0o640)
    print(f'Wrote {args.out.name}: {args.out.stat().st_size} bytes')
    return 0


if __name__ == '__main__':
    sys.exit(main())
