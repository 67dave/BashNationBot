"""Score-only results of past wars, from the game's own war log.

Kept apart from the attack-by-attack archive: these rows have no player detail and never
feed player stats. A clan's owner can hide its war log; those clans are skipped.
  python war_results.py             pull every followed clan and save anything new
  python war_results.py --show      print each clan's saved record; no API calls
"""
import argparse
import json
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

BASE = Path(__file__).resolve().parent
DATA = BASE / 'data'
PAGE, MAX_PAGES = 50, 40
SAID = {'win': 'WIN', 'lose': 'LOSS', 'tie': 'DRAW'}
TABLES = '''
CREATE TABLE IF NOT EXISTS war_results(
    clan_tag TEXT NOT NULL, competition TEXT NOT NULL CHECK(competition IN ('REGULAR','CWL_SEASON')),
    end_time TEXT NOT NULL, end_is_exact INTEGER NOT NULL, clan_name TEXT, opponent_tag TEXT, opponent_name TEXT,
    war_size INTEGER, attacks_per_member INTEGER, clan_stars INTEGER, opponent_stars INTEGER, clan_destruction REAL,
    opponent_destruction REAL, clan_attacks INTEGER, result TEXT CHECK(result IN ('WIN','LOSS','DRAW')),
    source TEXT NOT NULL CHECK(source IN ('GAME_WAR_LOG','GAME_SCREENSHOT')), saved_at TEXT NOT NULL,
    PRIMARY KEY(clan_tag, competition, end_time));
CREATE TABLE IF NOT EXISTS war_log_checks(clan_tag TEXT PRIMARY KEY, clan_name TEXT, checked_at TEXT NOT NULL,
    status TEXT NOT NULL, entries INTEGER NOT NULL);
'''


def iso(when):
    return when.astimezone(timezone.utc).isoformat(timespec='seconds')


def stamp(text):
    return datetime.strptime(text[:15], '%Y%m%dT%H%M%S').replace(tzinfo=timezone.utc)


def outcome(stars, theirs, damage, their_damage):
    if None in (stars, theirs, damage, their_damage):
        return None
    ours, enemy = (stars, damage), (theirs, their_damage)
    return 'WIN' if ours > enemy else 'LOSS' if ours < enemy else 'DRAW'


def clans(data):
    """{tag: name or None} for every clan Core already follows, the clan family first."""
    found = {}
    for source, sql in (('clan.db', 'SELECT clan_tag,clan_name FROM family_clans'),
                        ('special/bash_cwl.db', 'SELECT clan_tag,clan_name FROM family_clans'),
                        ('world_collection/world.db', 'SELECT clan_tag,NULL FROM clans WHERE enabled=1')):
        path = data / source
        if path.exists():
            with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)) as db:
                for tag, name in db.execute(sql):
                    found.setdefault(tag, name)
    return found


def fetch(get, tag, pause):
    """Every page the game still has, newest first."""
    items, after = [], None
    for _ in range(MAX_PAGES):
        page = get(f"/clans/{quote(tag, safe='')}/warlog?limit={PAGE}" + (f'&after={quote(after, safe="")}' if after else ''))
        if not isinstance(page.get('items'), list):
            raise ValueError('no war log in the reply')
        items += page['items']
        after = ((page.get('paging') or {}).get('cursors') or {}).get('after')
        time.sleep(pause)
        if not after or not page['items']:
            break
    return items


def row(tag, item):
    ours, theirs = item['clan'], item['opponent']
    # A CWL entry is the whole season added together, with no opponent and no result.
    regular = bool(theirs.get('tag'))
    said = SAID.get(item.get('result'))
    return dict(clan_tag=tag, competition='REGULAR' if regular else 'CWL_SEASON', end_time=iso(stamp(item['endTime'])), end_is_exact=1,
                clan_name=ours.get('name'), opponent_tag=theirs.get('tag'), opponent_name=theirs.get('name'), war_size=item.get('teamSize'),
                attacks_per_member=item.get('attacksPerMember'), clan_stars=ours.get('stars'), opponent_stars=theirs.get('stars'),
                clan_destruction=ours.get('destructionPercentage'), opponent_destruction=theirs.get('destructionPercentage'),
                clan_attacks=ours.get('attacks'), source='GAME_WAR_LOG',
                result=(said or outcome(ours.get('stars'), theirs.get('stars'), ours.get('destructionPercentage'),
                                        theirs.get('destructionPercentage'))) if regular else None)


def same(db, r, hours):
    """A saved regular war with the same score and size that ended close to this one."""
    end = datetime.fromisoformat(r['end_time'])
    for key, saved, exact in db.execute(
            "SELECT rowid,end_time,end_is_exact FROM war_results WHERE clan_tag=? AND competition='REGULAR' AND war_size=? "
            'AND clan_stars=? AND opponent_stars=? AND ABS(clan_destruction-?)<0.02 AND ABS(opponent_destruction-?)<0.02',
            (r['clan_tag'], r['war_size'], r['clan_stars'], r['opponent_stars'], r['clan_destruction'], r['opponent_destruction'])):
        if abs(datetime.fromisoformat(saved) - end) <= timedelta(hours=hours):
            return key, exact
    return None, None


def save(db, r, now):
    r = dict(r, saved_at=iso(now))
    if r['competition'] == 'REGULAR' and r['clan_destruction'] is not None and r['opponent_destruction'] is not None:
        key, exact = same(db, r, 20)
        if key and not r['end_is_exact']:
            return False                                    # the exact record is already here
        if key and not exact:
            db.execute('DELETE FROM war_results WHERE rowid=?', (key,))     # exact data replaces a screenshot row
    return db.execute(f"INSERT OR IGNORE INTO war_results({','.join(r)}) VALUES({','.join('?' * len(r))})", tuple(r.values())).rowcount == 1


def pull(db, get, found, now, pause=0.5):
    errors = 0
    for tag, name in found.items():
        entries, status = 0, 'OK'
        try:
            items = fetch(get, tag, pause)
            entries, errors = len(items), 0
            with db:
                for item in items:
                    try:
                        r = row(tag, item)
                    except (KeyError, TypeError, ValueError, AttributeError):
                        status = 'SOME ENTRIES UNREADABLE'
                        continue
                    name = name or r['clan_name']
                    save(db, r, now)
        except Exception as error:
            code = getattr(error, 'code', None)
            status = 'PRIVATE' if code == 403 else f'HTTP {code}' if code else type(error).__name__
            errors += code != 403
        with db:
            db.execute('INSERT OR REPLACE INTO war_log_checks VALUES(?,?,?,?,?)', (tag, name, iso(now), status, entries))
        if status == 'HTTP 429' or errors >= 3:
            print('STOP: the game API is refusing requests; the rest will be tried tomorrow')
            return False
    return True


def seed(db, path, tag, now):
    """Rows read from in-game screenshots. "N days ago" means the war ended N to N+1 days before."""
    book = json.loads(path.read_text(encoding='utf-8'))
    taken = datetime.fromisoformat(book['taken_at'])
    added = 0
    with db:
        for days, name, size, stars, theirs, damage, their_damage in book['wars']:
            added += save(db, dict(clan_tag=tag, competition='REGULAR', end_time=iso(taken - timedelta(days=days, hours=12)), end_is_exact=0,
                                   opponent_name=name, war_size=size, clan_stars=stars, opponent_stars=theirs, clan_destruction=damage,
                                   opponent_destruction=their_damage, result=outcome(stars, theirs, damage, their_damage),
                                   source='GAME_SCREENSHOT'), now)
    return added, len(book['wars'])


def show(db, first=()):
    print('CLAN | REGULAR WARS | RECORD (W-L-D) | OLDEST | CWL SEASON TOTALS | WAR LOG')
    rows = db.execute('SELECT clan_tag,clan_name,status FROM war_log_checks').fetchall()
    order = {t: n for n, t in enumerate(first)}
    for tag, name, status in sorted(rows, key=lambda r: (order.get(r[0], 99), (r[1] or r[0]).casefold())):
        total, win, loss, draw, oldest = db.execute(
            "SELECT COUNT(*),SUM(result='WIN'),SUM(result='LOSS'),SUM(result='DRAW'),MIN(end_time) FROM war_results "
            "WHERE clan_tag=? AND competition='REGULAR'", (tag,)).fetchone()
        league = db.execute("SELECT COUNT(*) FROM war_results WHERE clan_tag=? AND competition='CWL_SEASON'", (tag,)).fetchone()[0]
        print(f"{name or tag} | {total} | {win or 0}-{loss or 0}-{draw or 0} | {(oldest or 'none')[:10]} | {league} | {status}")
    counts = dict(db.execute('SELECT source,COUNT(*) FROM war_results GROUP BY source'))
    print('SAVED:', counts.get('GAME_WAR_LOG', 0), 'from the game,', counts.get('GAME_SCREENSHOT', 0), 'from screenshots')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path, default=DATA)
    parser.add_argument('--db', type=Path)
    parser.add_argument('--show', action='store_true')
    parser.add_argument('--seed', type=Path, help='screenshot results for the home clan')
    args = parser.parse_args()
    path = args.db or args.data / 'war_results/results.db'
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    now, found = datetime.now(timezone.utc), clans(args.data)
    from dotenv import dotenv_values
    settings, done = dotenv_values(BASE / '.env'), True
    with closing(sqlite3.connect(path, timeout=15)) as db:
        db.executescript(TABLES)
        if not args.show:
            from family_intelligence import api_get
            done = pull(db, lambda endpoint: api_get(endpoint, settings['COC_API_TOKEN']), found, now)
        if args.seed:
            added, total = seed(db, args.seed, settings['CLAN_TAG'], now)
            print(f'Screenshots: {total} wars read, {total - added} already in the game\'s log, {added} added from the screenshots')
        if args.show or args.seed:
            show(db, [settings['CLAN_TAG'], *found])
        print(iso(now), '| war results |', db.execute('SELECT COUNT(*) FROM war_results').fetchone()[0], 'saved')
    return 0 if done else 1


if __name__ == '__main__':
    sys.exit(main())
