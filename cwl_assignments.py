"""Record each tracked clan's CWL league for the current season.

Uses only leagues Core already collected from the game's clan profile, and only
while that season's group is preparing or fighting: after a season ends the
profile shows the NEXT season's league. Existing verified records are never
changed. Makes no API calls. Run with --dry-run to change nothing.
"""
import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from cwl_league_rules import hierarchy, normalize_league

ROOT = Path(__file__).resolve().parent
SOURCES = ('data/clan.db', 'data/special/bash_cwl.db')
ACTIVE = ('preparation', 'inWar')
MAX_AGE = 900


def readonly(path):
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=10)
    db.execute('PRAGMA query_only=ON')
    return db


def age(value, now):
    return (now - datetime.fromisoformat(value.replace('Z', '+00:00'))).total_seconds()


def candidates(root, season, now):
    """Yield (tag, name, league, evidence) or (tag, name, None, reason)."""
    for source in SOURCES:
        path = root / source
        if not path.exists():
            continue
        with closing(readonly(path)) as db:
            db.execute('BEGIN')
            groups = db.execute('SELECT group_id,state,observed_at,raw_json FROM family_groups '
                                'WHERE substr(season,1,7)=?', (season,)).fetchall()
            clans = db.execute('SELECT clan_tag,clan_name,observed_at,raw_json FROM family_clans').fetchall()
        for tag, name, observed, raw in clans:
            mine = [g for g in groups if tag in {c.get('tag') for c in json.loads(g[3]).get('clans', [])}]
            if not mine:
                continue
            if len(mine) > 1:
                yield tag, name, None, 'clan appears in more than one group'
                continue
            group_id, state, group_observed, _ = mine[0]
            if state not in ACTIVE:
                continue
            if not (0 <= age(observed, now) <= MAX_AGE and 0 <= age(group_observed, now) <= MAX_AGE):
                yield tag, name, None, 'collected data is not fresh'
                continue
            profile = json.loads(raw).get('warLeague') or {}
            try:
                league = normalize_league(profile.get('name'))
                if league not in hierarchy(season):
                    raise ValueError('League not present in season')
            except ValueError as error:
                yield tag, name, None, str(error)
                continue
            yield tag, name, league, dict(
                clan_tag=tag, league=league, league_id=profile.get('id'), name=name,
                observed_at=observed, season=season, group_id=group_id, group_state=state,
                source=source + ':family_clans.raw_json.warLeague', status='VERIFIED')


def run(root, season, now, dry_run=False):
    """Returns counts. Messages print only when something changed or needs review."""
    counts = dict(recorded=0, unchanged=0, review=0)
    found = list(candidates(root, season, now))
    if not found:
        return counts
    registry = root / 'data/cwl_rules/league_history.db'
    with closing(sqlite3.connect(registry.resolve().as_uri() + '?mode=rw', uri=True, timeout=30,
                                 isolation_level=None)) as db:
        db.execute('PRAGMA foreign_keys=ON')
        if db.execute('SELECT version FROM schema_migrations').fetchall() != [(1,)]:
            raise ValueError('Unsupported registry schema')
        db.execute('BEGIN IMMEDIATE')
        try:
            for tag, name, league, detail in found:
                if league is None:
                    counts['review'] += 1
                    print('REVIEW:', season, name, tag, '|', detail)
                    continue
                row = db.execute('SELECT league,status FROM season_assignments WHERE season=? AND clan_tag=?',
                                 (season, tag)).fetchone()
                if row and row[1] == 'VERIFIED':
                    if normalize_league(row[0]) == league:
                        counts['unchanged'] += 1
                    else:
                        counts['review'] += 1
                        print('REVIEW:', season, name, tag, '| recorded', row[0], 'but the game shows', league,
                              '| record not changed')
                    continue
                if row:
                    db.execute("UPDATE season_assignments SET league=?,status='VERIFIED' WHERE season=? AND clan_tag=?",
                               (league, season, tag))
                else:
                    db.execute("INSERT INTO season_assignments VALUES(?,?,?,'VERIFIED')", (season, tag, league))
                db.execute('INSERT INTO assignment_evidence VALUES(?,?,?,?)',
                           (season, tag, detail['source'], json.dumps(detail, ensure_ascii=False, sort_keys=True)))
                counts['recorded'] += 1
                print('WOULD RECORD:' if dry_run else 'RECORDED:', season, name, tag, league)
            db.execute('ROLLBACK' if dry_run else 'COMMIT')
        except BaseException:
            db.execute('ROLLBACK')
            raise
    return counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--season')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    now = datetime.now(timezone.utc)
    season = args.season or now.astimezone(ZoneInfo('America/New_York')).strftime('%Y-%m')
    counts = run(ROOT, season, now, args.dry_run)
    # Safety net: a finished season whose league was never recorded.
    import cwl_season_results
    cwl_season_results.record_missing(args.dry_run)
    if args.dry_run:
        print('Season', season, counts)
    return 0


if __name__ == '__main__':
    sys.exit(main())
