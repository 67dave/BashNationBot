"""Copy the Discord bot's tables between clan.db and its own database. The bot must be stopped.

  bot_move.py out  <clan.db> <bot.db>   first move: build bot.db and prove every row matches
  bot_move.py back <clan.db> <bot.db>   undo: put the bot's newest rows back into clan.db
  bot_move.py same <clan.db> <bot.db>   compare only; changes nothing

"out" never changes clan.db: its old tables stay as they are, unused.
"""
import hashlib
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from bot_store import READY, TABLES


def opened(path, mode):
    return closing(sqlite3.connect(f'{Path(path).resolve().as_uri()}?mode={mode}', uri=True, timeout=60, isolation_level=None))


def made(db, schema='main'):
    """{table: its CREATE statement} for the bot tables that exist."""
    marks = ','.join('?' * len(TABLES))
    return dict(db.execute(f"SELECT name,sql FROM {schema}.sqlite_master WHERE type='table' AND name IN ({marks})", TABLES))


def fingerprint(db, table, schema='main'):
    """Row count and a hash of every value and its type, in a fixed order."""
    columns = [r[1] for r in db.execute(f'PRAGMA {schema}.table_info({table})')]
    lines = sorted(repr(row) for row in db.execute(f'SELECT {",".join(columns)} FROM {schema}.{table}'))
    return len(lines), hashlib.sha256('\n'.join([','.join(columns), *lines]).encode()).hexdigest()


def counters(db, schema='main'):
    if not db.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE name='sqlite_sequence'").fetchone():
        return {}
    return {n: v for n, v in db.execute(f'SELECT name,seq FROM {schema}.sqlite_sequence') if n in TABLES}


def compare(db, one, other):
    """Tables that differ between two attached databases, and the row total."""
    a, b = made(db, one), made(db, other)
    wrong, total = sorted(set(a) ^ set(b)), 0
    for table in sorted(set(a) & set(b)):
        left, right = fingerprint(db, table, one), fingerprint(db, table, other)
        total += left[0]
        if left != right:
            wrong.append(table)
    x, y = counters(db, one), counters(db, other)
    wrong += [f'{t} numbering' for t in set(x) | set(y) if x.get(t, 0) != y.get(t, 0)]
    return wrong, total, len(a)


def refill(db, source, target):
    """Replace every bot row in target with source's rows, inside the caller's transaction."""
    for table in made(db, source):
        columns = ','.join(r[1] for r in db.execute(f'PRAGMA {source}.table_info({table})'))
        db.execute(f'DELETE FROM {target}.{table}')
        db.execute(f'INSERT INTO {target}.{table}({columns}) SELECT {columns} FROM {source}.{table}')
    for table, value in counters(db, source).items():
        db.execute(f'DELETE FROM {target}.sqlite_sequence WHERE name=?', (table,))
        db.execute(f'INSERT INTO {target}.sqlite_sequence(name,seq) VALUES(?,?)', (table, value))


def out(clan, bot):
    bot = Path(bot)
    if bot.exists():
        sys.exit(f'STOP: {bot} already exists; nothing changed')
    part = bot.with_suffix('.partial')
    part.unlink(missing_ok=True)
    with opened(part, 'rwc') as db:
        db.execute('ATTACH ? AS old', (Path(clan).resolve().as_uri() + '?mode=ro',))
        db.execute('BEGIN')
        tables = made(db, 'old')
        for sql in tables.values():
            db.execute(sql)
        for sql, in db.execute("SELECT sql FROM old.sqlite_master WHERE type IN ('index','trigger') AND sql IS NOT NULL AND tbl_name IN (%s)"
                               % ','.join('?' * len(TABLES)), TABLES).fetchall():
            db.execute(sql)
        refill(db, 'old', 'main')
        wrong, total, count = compare(db, 'old', 'main')
        if wrong:
            sys.exit('STOP: copies differ: ' + ', '.join(wrong))
        db.execute('CREATE TABLE bot_store(name TEXT PRIMARY KEY, value TEXT NOT NULL)')
        db.execute('INSERT INTO bot_store VALUES(?,?)', (READY, datetime.now(timezone.utc).isoformat(timespec='seconds')))
        db.execute('COMMIT')
        if db.execute('PRAGMA main.integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA main.foreign_key_check').fetchone():
            sys.exit('STOP: the new database failed its own check')
    os.replace(part, bot)
    print(f'Moved {count} of {len(TABLES)} tables, {total:,} rows. Every row matches.')
    for table in sorted(set(TABLES) - set(tables)):
        print(f'  {table}: not used yet; the bot creates it when it starts')


def back(clan, bot):
    with opened(clan, 'rw') as db:
        db.execute('ATTACH ? AS bot', (Path(bot).resolve().as_uri() + '?mode=ro',))
        db.execute('BEGIN IMMEDIATE')
        have = made(db)
        for table, sql in made(db, 'bot').items():
            if table not in have:
                db.execute(sql)
        refill(db, 'bot', 'main')
        wrong, total, count = compare(db, 'bot', 'main')
        if wrong:
            db.execute('ROLLBACK')
            sys.exit('STOP: copies differ, nothing changed: ' + ', '.join(wrong))
        db.execute('COMMIT')
    print(f'Put back {count} tables, {total:,} rows. Every row matches.')


def same(clan, bot):
    with opened(bot, 'ro') as db:
        db.execute('ATTACH ? AS old', (Path(clan).resolve().as_uri() + '?mode=ro',))
        wrong, total, count = compare(db, 'old', 'main')
    print(f'{count} tables, {total:,} rows compared. ' + ('Different: ' + ', '.join(wrong) if wrong else 'Every row matches.'))
    return 1 if wrong else 0


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] not in ('out', 'back', 'same'):
        sys.exit(__doc__)
    sys.exit({'out': out, 'back': back, 'same': same}[sys.argv[1]](*sys.argv[2:]))
