"""Move older world-collector history into a compressed archive. Nothing is thrown away.

world.db keeps the last 3 days, plus each clan's first and newest record of every kind.
Every payload's fingerprint is the SHA-256 of its text, so each archived copy is unpacked
and checked against it before the original is removed. No API calls.
  world_archive.py            move older records
  world_archive.py --show     sizes and counts
  world_archive.py --restore  put everything back into world.db
"""
import argparse
import hashlib
import sqlite3
import sys
import zlib
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / 'data/world_collection'
KEEP = timedelta(days=3)
BATCH = 200
TABLES = '''
CREATE TABLE IF NOT EXISTS payloads(fingerprint TEXT PRIMARY KEY, packed BLOB NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS observations(id INTEGER PRIMARY KEY, clan_tag TEXT NOT NULL, category TEXT NOT NULL,
    observed_at TEXT NOT NULL, fingerprint TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS archive_lookup ON observations(clan_tag, category, observed_at);
'''
OLD = '''SELECT o.id,o.clan_tag,o.category,o.observed_at,o.fingerprint FROM observations o WHERE o.observed_at<?
  AND o.id NOT IN (SELECT MIN(id) FROM observations GROUP BY clan_tag,category)
  AND o.id NOT IN (SELECT MAX(id) FROM observations GROUP BY clan_tag,category) ORDER BY o.id LIMIT ?'''


def unpack(blob):
    return zlib.decompress(blob).decode('utf-8')


def fingerprint(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def move(world, archive, now):
    """Copy, prove, then remove, in small batches. Safe to stop and run again at any point."""
    total = 0
    while rows := world.execute(OLD, ((now - KEEP).isoformat(), BATCH)).fetchall():
        prints = sorted({r[4] for r in rows})
        with archive:
            for key in prints:
                if not archive.execute('SELECT 1 FROM payloads WHERE fingerprint=?', (key,)).fetchone():
                    text = world.execute('SELECT raw_json FROM payloads WHERE fingerprint=?', (key,)).fetchone()[0]
                    archive.execute('INSERT INTO payloads VALUES(?,?)', (key, zlib.compress(text.encode('utf-8'), 9)))
            archive.executemany('INSERT OR IGNORE INTO observations VALUES(?,?,?,?,?)', rows)
        for key in prints:
            if fingerprint(unpack(archive.execute('SELECT packed FROM payloads WHERE fingerprint=?', (key,)).fetchone()[0])) != key:
                raise SystemExit('STOP: an archived copy does not match its original; nothing more was removed')
        for row in rows:
            if archive.execute('SELECT * FROM observations WHERE id=?', (row[0],)).fetchone() != row:
                raise SystemExit('STOP: the archive has a different record under the same number; nothing more was removed')
        with world:
            world.executemany('DELETE FROM observations WHERE id=?', [(r[0],) for r in rows])
            world.executemany('DELETE FROM payloads WHERE fingerprint=? AND NOT EXISTS(SELECT 1 FROM observations o WHERE o.fingerprint=payloads.fingerprint) '
                              'AND NOT EXISTS(SELECT 1 FROM latest l WHERE l.fingerprint=payloads.fingerprint)', [(k,) for k in prints])
        total += len(rows)
    return total


def shrink(world):
    free, pages = (world.execute(f'PRAGMA {p}').fetchone()[0] for p in ('freelist_count', 'page_count'))
    if free * 4 > pages:
        world.execute('VACUUM')


def restore(world, archive):
    with world:
        for key, blob in archive.execute('SELECT fingerprint,packed FROM payloads'):
            text = unpack(blob)
            if fingerprint(text) != key:
                raise SystemExit('STOP: an archived copy is damaged; nothing was restored')
            world.execute('INSERT OR IGNORE INTO payloads VALUES(?,?)', (key, text))
        world.executemany('INSERT OR IGNORE INTO observations VALUES(?,?,?,?,?)', archive.execute('SELECT * FROM observations'))
    print('Restored', archive.execute('SELECT COUNT(*) FROM observations').fetchone()[0], 'records to world.db')


def show(folder, world, archive):
    size = lambda name: (folder / name).stat().st_size / 1e6
    count = lambda db: db.execute('SELECT COUNT(*) FROM observations').fetchone()[0]
    print(f"world.db {size('world.db'):.0f} MB, {count(world)} records | archive.db {size('archive.db'):.0f} MB, {count(archive)} records")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--folder', type=Path, default=FOLDER)
    parser.add_argument('--show', action='store_true')
    parser.add_argument('--restore', action='store_true')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    if not (args.folder / 'world.db').is_file():
        raise SystemExit('STOP: world.db not found')
    with closing(sqlite3.connect(args.folder / 'world.db', timeout=30)) as world, closing(sqlite3.connect(args.folder / 'archive.db', timeout=30)) as archive:
        world.execute('PRAGMA foreign_keys=ON')
        archive.executescript(TABLES)
        if args.restore:
            restore(world, archive)
        elif not args.show:
            moved = move(world, archive, now)
            shrink(world)
            if world.execute('PRAGMA foreign_key_check').fetchone() or world.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise SystemExit('STOP: world.db did not pass its check')
            print(now.isoformat(timespec='seconds'), '| moved', moved, 'older records')
        show(args.folder, world, archive)
    return 0


if __name__ == '__main__':
    sys.exit(main())
