"""Full CWL coverage for the clans Dave adds on the website's Covered clans page.

Reads the website's list by itself, so a new clan never needs a release. Each run walks
every round of the clan's league group, so a clan added in the middle of CWL still gets the
earlier rounds. Finished wars are asked for once. Uses its own database and never touches
the family clans or Bash CWL.

  python covered_cwl.py            collect, then write the file
  python covered_cwl.py --export   only write the file, no API calls
"""
import argparse
import fcntl
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote

import family_intelligence as engine

BASE = Path(__file__).resolve().parent
DB = BASE / 'data/covered/covered_cwl.db'
LIST = Path('/var/lib/bnsn-followed-clans/covered-clans.json')
OUT = Path('/var/lib/bnsn-cwl-players/covered-cwl.json')
LIMIT = 20                      # the same number as the Covered clans page
BUDGET = 230                    # seconds for one run; cron stops it at 300, and the file must still be written
PAUSE = 0.15
TAG = re.compile(r'#[0289PYLQGRJCUV]{3,15}')
STATES = ('preparation', 'inWar', 'warEnded')


def reason(exc):
    return f'HTTP {exc.code}' if isinstance(exc, HTTPError) else type(exc).__name__


def now():
    return datetime.now(timezone.utc).isoformat()


def connect():
    db = sqlite3.connect(DB, timeout=30)
    db.row_factory = sqlite3.Row
    return db


def initialize():
    DB.parent.mkdir(parents=True, exist_ok=True)
    engine.DB = DB              # this process only, the way special_intelligence does it
    engine.initialize()
    with closing(connect()) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS covered_status '
                   '(clan_tag TEXT PRIMARY KEY, name TEXT, state TEXT, group_id TEXT, checked_at TEXT)')


def covered(path=None):
    """The clans on the page. A missing or broken list is an error, never "no clans"."""
    data = json.loads((path or LIST).read_text(encoding='utf-8'))
    if data.get('schema_version') != 1 or not isinstance(data.get('clans'), list):
        raise ValueError('covered-clans.json has an unknown layout')
    clans = {}
    for item in data['clans']:
        tag = str((item or {}).get('tag') or '').upper()
        if not TAG.fullmatch(tag):
            print('Skipped a clan with an invalid tag')
            continue
        clans.setdefault(tag, str(item.get('name') or tag))
    if len(clans) > LIMIT:
        print(f'{len(clans)} clans on the list; only the first {LIMIT} are covered')
    return dict(list(clans.items())[:LIMIT])


def set_status(tag, name, state, group_id=None):
    with closing(connect()) as db, db:
        old = db.execute('SELECT group_id FROM covered_status WHERE clan_tag=?', (tag,)).fetchone()
        db.execute('INSERT OR REPLACE INTO covered_status VALUES (?,?,?,?,?)',
                   (tag, name, state, group_id or (old['group_id'] if old else None), now()))


def war_tags(group):
    for number, item in enumerate(group.get('rounds') or [], 1):
        for tag in item.get('warTags') or []:
            if tag != '#0':
                yield number, tag


def oldest_first(clans):
    """New clans, then the one checked longest ago, so a run that is short of time never skips the same clans."""
    with closing(connect()) as db:
        seen = dict(db.execute('SELECT clan_tag, checked_at FROM covered_status').fetchall())
    return sorted(clans.items(), key=lambda item: seen.get(item[0]) or '')


def collect_clan(tag, name, token, get, done, end=float('inf')):
    clan = get('/clans/' + quote(tag, safe=''), token)
    name = clan.get('name') or name
    with closing(connect()) as db, db:
        db.execute('INSERT OR REPLACE INTO family_clans VALUES (?,?,?,?,?,?)',
                   (tag, name, 'Covered', (clan.get('warLeague') or {}).get('name'), now(), '{}'))
    try:
        group = get('/clans/' + quote(tag, safe='') + '/currentwar/leaguegroup', token)
    except HTTPError as exc:
        if exc.code != 404:
            raise
        group = {}
    if not group.get('season') or not group.get('clans'):
        # Between seasons the game lists no group. Keep the last season we have in full.
        with closing(connect()) as db:
            old = db.execute('SELECT state FROM covered_status WHERE clan_tag=?', (tag,)).fetchone()
        set_status(tag, name, 'ready' if old and old['state'] == 'ready' else 'no_group')
        return
    group_id = engine.fingerprint([group['season'], sorted(c['tag'] for c in group['clans'])])
    raw = json.dumps(group)
    with closing(connect()) as db, db:
        db.execute('INSERT OR REPLACE INTO family_groups VALUES (?,?,?,?,?)',
                   (group_id, group['season'], group.get('state'), now(), raw))
        ended = {r['war_tag'] for r in db.execute(
            "SELECT war_tag FROM family_wars WHERE group_id=? AND state='warEnded'", (group_id,))}
    if group_id not in done:
        for number, war_tag in war_tags(group):
            if war_tag in ended:
                continue
            if time.monotonic() > end:          # the next run goes on from here
                break
            try:
                try:
                    war = get('/clanwarleagues/wars/' + quote(war_tag, safe=''), token)
                except Exception:               # once more: one missing war hides the whole group
                    time.sleep(PAUSE * 10)
                    war = get('/clanwarleagues/wars/' + quote(war_tag, safe=''), token)
                if war.get('state') not in STATES:
                    raise ValueError('unknown war state')
                if {war['clan']['tag'], war['opponent']['tag']} - {c['tag'] for c in group['clans']}:
                    raise ValueError('a clan from another group')
                with closing(connect()) as db, db:
                    db.execute('INSERT OR REPLACE INTO family_wars VALUES (?,?,?,?,?,?,?,?,?)',
                               (war_tag, group_id, group['season'], number, war['state'],
                                war.get('startTime'), war.get('endTime'), now(), json.dumps(war)))
            except Exception as exc:
                print('War not collected this time:', reason(exc))
            time.sleep(PAUSE)
        done.add(group_id)
    with closing(connect()) as db:
        have = {r['war_tag'] for r in db.execute('SELECT war_tag FROM family_wars WHERE group_id=?', (group_id,))}
    whole = {t for _, t in war_tags(group)} <= have
    set_status(tag, name, 'ready' if whole else 'collecting', group_id)


def collect(get=None, token=None):
    initialize()
    clans = covered()
    if token is None:
        from dotenv import dotenv_values
        token = dotenv_values(BASE / '.env').get('COC_API_TOKEN')
    if not token:
        raise RuntimeError('COC_API_TOKEN missing')
    done, failed, start = set(), 0, time.monotonic()
    for place, (tag, name) in enumerate(oldest_first(clans)):
        if time.monotonic() - start > BUDGET:
            print(f'Out of time: {len(clans) - place} clans wait for the next run')
            break
        try:
            collect_clan(tag, name, token, get or engine.api_get, done, start + BUDGET)
        except Exception as exc:                 # one clan never stops the others
            failed += 1
            print('Clan not collected this time:', tag, reason(exc))
            with closing(connect()) as db:
                known = db.execute('SELECT 1 FROM covered_status WHERE clan_tag=?', (tag,)).fetchone()
            if not known:
                set_status(tag, name, 'waiting')
    print(f'Covered clans: {len(clans)}, failed: {failed}, {time.monotonic() - start:.0f} seconds')
    return failed


def side(team):
    return {'tag': team.get('tag'), 'name': team.get('name'), 'stars': team.get('stars', 0),
            'destruction': team.get('destructionPercentage', 0),
            'attacks_used': sum(len(m.get('attacks') or []) for m in team.get('members') or [])}


def table(clans, wars, through=None):
    """Same rules as the family standings: Stars plus 10 for a win; destruction breaks ties."""
    rows = {c['tag']: {'tag': c['tag'], 'name': c.get('name'), 'battle_stars': 0, 'bonus_stars': 0, 'total_stars': 0,
                       'destruction': 0, 'wins': 0, 'losses': 0, 'draws': 0, 'completed_wars': 0, 'in_progress_wars': 0}
            for c in clans}
    for war in wars:
        if war['state'] == 'preparation' or (through and (war['round'] > through or war['state'] != 'warEnded')):
            continue
        a, b = war['clan'], war['opponent']
        for team in (a, b):
            row = rows[team['tag']]
            row['battle_stars'] += team['stars']
            row['destruction'] += team['destruction']
            row['completed_wars' if war['state'] == 'warEnded' else 'in_progress_wars'] += 1
        if war['state'] != 'warEnded':
            continue
        x, y = (a['stars'], a['destruction']), (b['stars'], b['destruction'])
        if x == y:
            rows[a['tag']]['draws'] += 1
            rows[b['tag']]['draws'] += 1
        else:
            won, lost = (a, b) if x > y else (b, a)
            rows[won['tag']]['wins'] += 1
            rows[won['tag']]['bonus_stars'] += 10
            rows[lost['tag']]['losses'] += 1
    for row in rows.values():
        row['total_stars'] = row['battle_stars'] + row['bonus_stars']
        row['destruction'] = round(row['destruction'], 6)
    order = sorted(rows.values(), key=lambda r: (-r['total_stars'], -r['destruction'], r['tag']))
    last = None
    for place, row in enumerate(order, 1):
        score = (row['total_stars'], row['destruction'])
        row['rank'] = order[place - 2]['rank'] if score == last else place
        last = score
    return order


def group_payload(db, group_id):
    row = db.execute('SELECT * FROM family_groups WHERE group_id=?', (group_id,)).fetchone()
    group = json.loads(row['raw_json'])
    wars = []
    for item in db.execute('SELECT * FROM family_wars WHERE group_id=? ORDER BY round_number, war_tag', (group_id,)):
        war = json.loads(item['raw_json'])
        wars.append({'war_tag': item['war_tag'], 'round': item['round_number'], 'state': item['state'],
                     'team_size': war.get('teamSize'), 'preparation_start_time': war.get('preparationStartTime'), 'start_time': item['start_time'], 'end_time': item['end_time'],
                     'observed_at': item['observed_at'], 'clan': side(war['clan']), 'opponent': side(war['opponent'])})
    clans = [{'tag': c['tag'], 'name': c.get('name')} for c in group['clans']]
    per_round = len(clans) // 2
    finished = 0
    for number in range(1, len(group.get('rounds') or []) + 1):
        if sum(w['round'] == number and w['state'] == 'warEnded' for w in wars) < per_round:
            break
        finished = number
    return {'group_id': group_id, 'season': row['season'], 'state': row['state'], 'observed_at': row['observed_at'],
            'total_rounds': len(group.get('rounds') or []), 'last_completed_round': finished or None,
            'clans': clans, 'wars': wars, 'standings': table(clans, wars),
            'round_history': [{'round_number': n, 'standings': table(clans, wars, n)} for n in range(1, finished + 1)]}


def payload():
    names = covered()
    clans, wanted = [], []
    with closing(connect()) as db:
        for tag, name in names.items():
            row = db.execute('SELECT * FROM covered_status WHERE clan_tag=?', (tag,)).fetchone()
            league = db.execute('SELECT league FROM family_clans WHERE clan_tag=?', (tag,)).fetchone()
            # A clan Core can't cover fully gets a status, but no numbers.
            ready = bool(row and row['state'] == 'ready' and row['group_id'])
            clans.append({'tag': tag, 'name': row['name'] if row else name, 'league': league['league'] if league else None,
                          'state': row['state'] if row else 'waiting', 'checked_at': row['checked_at'] if row else None,
                          'group_id': row['group_id'] if ready else None})
            if ready and row['group_id'] not in wanted:
                wanted.append(row['group_id'])
        groups = []
        for group_id in wanted:
            try:
                groups.append(group_payload(db, group_id))
            except Exception as exc:            # one bad group never stops the others
                print('Group left out this time:', type(exc).__name__)
                for clan in clans:
                    if clan['group_id'] == group_id:
                        clan.update(state='collecting', group_id=None)
    return {'schema_version': 1, 'kind': 'BNSN_COVERED_CWL', 'generated_at': now(), 'clans': clans, 'groups': groups}


def export(path=None):
    path = path or OUT
    text = json.dumps(payload(), ensure_ascii=False, separators=(',', ':'))
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(temp, 0o640)
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise
    print(f'Wrote {path.name}: {len(text.encode())} bytes')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--export', action='store_true')
    args = parser.parse_args()
    initialize()
    with (DB.parent / 'covered_cwl.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Already running')
            return 0
        failed = 0 if args.export else collect()
        export()
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
