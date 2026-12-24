"""Remove old BNSN archive copies that hold no history the newest copy lacks.

Each copy is a full copy of clan.db plus a JSON export of it. Kept: the newest
KEEP pairs, the newest pair of every month, and any copy that cannot be proven
redundant. Run with --dry-run to change nothing.
"""
import argparse
import json
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / 'data/bnsn'
KEEP = 5
NAME = re.compile(r'bnsn-(\d{4}-\d{2})-\d{2}_\d{6}_\d{6}')
# Tables that hold only the current state, settings or requests, not history.
CURRENT = re.compile(r'(_current|_channels|_requests|_guests|_links|_settings|_checks|_state)$|^sqlite_')


def pairs(folder):
    """Oldest first: {name: month} for copies that have both files."""
    return {p.stem: NAME.fullmatch(p.stem).group(1) for p in sorted(folder.glob('bnsn-*.db'))
            if NAME.fullmatch(p.stem) and p.is_file() and not p.is_symlink() and p.with_suffix('.json').is_file()}


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def missing_history(old, new):
    """[(table, rows)] that are in the old copy but not in the new one."""
    out = []
    with closing(sqlite3.connect(new.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        db.execute('ATTACH ? AS old', (old.resolve().as_uri() + '?mode=ro&immutable=1',))
        if db.execute('PRAGMA old.quick_check').fetchone()[0] != 'ok' or db.execute('PRAGMA main.quick_check').fetchone()[0] != 'ok':
            raise ValueError('a copy is damaged')
        tables = {s: {r[0] for r in db.execute(f"SELECT name FROM {s}.sqlite_master WHERE type='table'")} for s in ('old', 'main')}
        for table in sorted(tables['old']):
            if CURRENT.search(table):
                continue
            total = db.execute(f'SELECT count(*) FROM old.{quote(table)}').fetchone()[0]
            if table not in tables['main']:
                if total:
                    out.append((table, total))
                continue
            info = db.execute(f'PRAGMA old.table_info({quote(table)})').fetchall()
            have = {r[1] for r in db.execute(f'PRAGMA main.table_info({quote(table)})')}
            columns = [r[1] for r in info if r[5]] or [r[1] for r in info]
            if not set(columns) <= have:
                out.append((table, total))
                continue
            names = ','.join(map(quote, columns))
            lost = db.execute(f'SELECT count(*) FROM (SELECT {names} FROM old.{quote(table)} EXCEPT SELECT {names} FROM main.{quote(table)})').fetchone()[0]
            if lost:
                out.append((table, lost))
    return out


def prune(folder, dry_run=False, verbose=False):
    found = pairs(folder)
    names = list(found)
    latest = json.loads((folder / 'latest.json').read_text())
    newest = names[-1] if names else None
    if not newest or latest['database'] != newest + '.db' or latest['package'] != newest + '.json':
        raise ValueError('latest.json does not point at the newest copy; nothing removed')
    keep = set(names[-KEEP:]) | {max(n for n in names if found[n] == m) for m in set(found.values())}
    note = folder / 'prune-kept.json'
    reviewed = json.loads(note.read_text()) if note.is_file() else {}
    removed = freed = 0
    for name in names:
        if name in keep or (name in reviewed and not verbose):
            continue
        files = [folder / (name + end) for end in ('.db', '.json')]
        try:
            lost = missing_history(files[0], folder / (newest + '.db'))
        except (sqlite3.Error, ValueError) as error:
            lost = [(str(error), 0)]
        if lost:
            print('KEPT:', name, '| not proven redundant:', ', '.join(f'{t} ({n} rows)' for t, n in lost))
            reviewed[name] = lost
            continue
        size = sum(f.stat().st_size for f in files)
        print('WOULD REMOVE:' if dry_run else 'REMOVED:', name, f'| {size / 1e6:.0f} MB | all its history is in {newest}')
        removed, freed = removed + 1, freed + size
        if not dry_run:
            for f in files:
                f.unlink()
    if not dry_run and reviewed:
        note.write_text(json.dumps(reviewed))
    if verbose:
        for name in names:
            if name in keep:
                print('KEEPING:', name)
        print(f"{'Would free' if dry_run else 'Freed'} {freed / 1e6:.0f} MB from {removed} copies; {len(names) - removed} copies stay.")
    return removed


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--folder', type=Path, default=FOLDER)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        prune(args.folder, args.dry_run, verbose=True)
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f'STOP: {error}')
