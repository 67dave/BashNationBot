"""Follow the clans Dave adds on the Covered clans page, and each new CWL season's opponents.

Covered clans come from covered-cwl.json, so the game has confirmed that each one exists.
They may use every place and never make room. Taking a clan off the page stops its CWL
collection, not its regular wars. Opponents come from the league groups Core already saved.

Adds them to the world collector's list. When space runs out, opponents from the oldest
season make room, but only once the website says which clans members follow, and never a
clan a member follows or asked for. A clan that makes room keeps its history and can come
back. No API calls.
"""
import json
import re
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from regular_war_intelligence import CLANS

DATA = Path(__file__).resolve().parent / 'data'
FOLLOWED = Path('/var/lib/bnsn-followed-clans/followed-clans.json')
COVERED = Path('/var/lib/bnsn-cwl-players/covered-cwl.json')
LIMIT = 80              # every followed clan together; the same number as the "Add a clan" service
FOR_MEMBERS = 10        # opponents never take the last 10 places
SUFFIX = ' CWL opponent'
TAG = re.compile(r'#[0289PYLQGRJCUV]{3,15}')
FRESH = timedelta(hours=48)


def reading(path):
    return closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=15))


def opponents(data, month):
    """{tag: name} of this month's opponents, and the clans Core covers in full."""
    ours, found = set(CLANS), {}
    for source in ('clan.db', 'special/bash_cwl.db'):
        if not (data / source).exists():
            continue
        with reading(data / source) as db:
            ours.update(t for t, in db.execute('SELECT clan_tag FROM family_clans'))
            for text, in db.execute('SELECT raw_json FROM family_groups WHERE substr(season,1,7)=?', (month,)):
                for clan in json.loads(text).get('clans') or []:
                    if TAG.fullmatch(clan.get('tag') or ''):
                        found[clan['tag']] = clan.get('name')
    return {t: n for t, n in found.items() if t not in ours}, ours


def member_follows(path, now):
    """Tags members follow, or None when the website has not said recently."""
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        written = datetime.fromisoformat(data['generated_at'].replace('Z', '+00:00'))
        if data['schema_version'] == 1 and timedelta(0) <= now - written + timedelta(minutes=5) <= FRESH and isinstance(data['tags'], list):
            return set(data['tags'])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def covered_clans(path):
    """{tag: name} of the added clans the game knows. None when the file can't be used."""
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if data['schema_version'] != 1:
            return None
        return {c['tag']: c.get('name') for c in data['clans'] if c['state'] != 'waiting' and TAG.fullmatch(c['tag'])}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def add_covered(db, covered, now):
    """Start regular-war tracking for covered clans. Returns (added, waiting for room)."""
    rows = {t: (o, e) for t, o, e in db.execute('SELECT clan_tag,origin,enabled FROM clans')}
    room = LIMIT - sum(bool(e) for _, e in rows.values())
    adding, waiting, stamp = [], [], now.isoformat()
    with db:
        for tag in sorted(covered):
            if not (tag in rows and rows[tag][1]):
                if len(adding) >= room:
                    waiting.append(tag)
                    continue
                db.execute("INSERT INTO clans VALUES(?,'independent',1,?) ON CONFLICT(clan_tag) DO UPDATE SET enabled=1", (tag, stamp))
                adding.append(tag)
            # The same reason as a member's request: such a clan never makes room for an opponent.
            db.execute("INSERT OR IGNORE INTO atw_tracking_reasons_v1 VALUES(?,'around_the_world',?,NULL)", (tag, stamp))
    return adding, waiting


def season_of(origin):
    try:
        return datetime.strptime(origin.removesuffix(SUFFIX), '%B %Y')
    except ValueError:
        return None


def update(db, wanted, followed, now):
    label = now.strftime('%B %Y') + SUFFIX
    rows = {t: (o, e) for t, o, e in db.execute('SELECT clan_tag,origin,enabled FROM clans')}
    asked = {t for t, in db.execute("SELECT clan_tag FROM atw_tracking_reasons_v1 WHERE reason='around_the_world'")}
    active = {t for t, (_, e) in rows.items() if e}
    new = sorted(set(wanted) - active)
    short = len(active) + len(new) - (LIMIT - FOR_MEMBERS)
    leaving = []
    if new and short > 0 and followed is not None:
        old = sorted((season_of(rows[t][0]), t) for t in active - set(wanted) - asked - followed if season_of(rows[t][0]))
        leaving = [t for _, t in old[:short]]
    room = max(0, LIMIT - FOR_MEMBERS - len(active) + len(leaving))
    adding, waiting = new[:room], new[room:]
    stamp = now.isoformat()
    with db:
        db.executemany('UPDATE clans SET enabled=0 WHERE clan_tag=?', [(t,) for t in leaving])
        for tag in adding:
            db.execute('INSERT INTO clans VALUES(?,?,1,?) ON CONFLICT(clan_tag) DO UPDATE SET enabled=1,origin=excluded.origin', (tag, label, stamp))
            db.execute("INSERT OR IGNORE INTO atw_tracking_reasons_v1 VALUES(?,'former_cwl_opponent',?,NULL)", (tag, stamp))
        for tag in set(wanted) & active:        # met again: now counts as this season's opponent
            if season_of(rows[tag][0]):
                db.execute('UPDATE clans SET origin=? WHERE clan_tag=?', (label, tag))
    return adding, leaving, waiting


def main(data=DATA, followed=FOLLOWED, now=None, covered=COVERED):
    now = now or datetime.now(timezone.utc)
    wanted, ours = opponents(data, now.strftime('%Y-%m'))
    found = covered_clans(covered)
    mine = {t: n for t, n in (found or {}).items() if t not in ours}
    with closing(sqlite3.connect(data / 'world_collection/world.db', timeout=30)) as db:
        db.execute('PRAGMA foreign_keys=ON')
        more, full = add_covered(db, mine, now)
        adding, leaving, waiting = update(db, wanted, member_follows(followed, now), now)
        total = db.execute('SELECT COUNT(*) FROM clans WHERE enabled=1').fetchone()[0]
    print(now.isoformat(timespec='seconds'), f"| {now:%B} opponents: {len(wanted)} | added {len(adding)} | made room {len(leaving)} | "
          f"waiting for room {len(waiting)} | following {total} of {LIMIT}")
    print('  Covered clans:', 'the list could not be read' if found is None else f'{len(mine)} | added {len(more)} | waiting for room {len(full)}')
    for tag in more:
        print('  COVERED CLAN ADDED', tag, mine[tag] or '')
    for tag in full:
        print('  NO ROOM FOR COVERED CLAN', tag, mine[tag] or '')
    for title, tags in (('ADDED', adding), ('MADE ROOM', leaving), ('NO ROOM', waiting)):
        for tag in tags:
            print(' ', title, tag, wanted.get(tag) or '')
    return 0


if __name__ == '__main__':
    sys.exit(main())
