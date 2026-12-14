"""Read-only season rule resolution; never substitutes the latest clan league."""
from pathlib import Path
import sqlite3
from contextlib import closing
from dataclasses import asdict
from cwl_league_rules import get_rules, normalize_league, UnverifiedRules, VERSION

DB = Path(__file__).resolve().parent / 'data/cwl_rules/league_history.db'

def resolve(season, tag, size):
    info = {'version': VERSION, 'season': season, 'clan_tag': tag, 'group_size': size,
            'league': None, 'status': 'UNVERIFIED', 'rules': None}
    try:
        with closing(sqlite3.connect(DB.resolve().as_uri()+'?mode=ro', uri=True, timeout=5)) as db:
            if db.execute('SELECT version FROM schema_migrations').fetchall() != [(1,)]:
                raise UnverifiedRules('Unsupported registry schema')
            row = db.execute('SELECT league,status FROM season_assignments WHERE season=? AND clan_tag=?',(season,tag)).fetchone()
            if not row or row[1] != 'VERIFIED':
                raise UnverifiedRules('Missing or provisional season assignment')
            info['league'] = normalize_league(row[0])
            info['assignment_sources'] = [r[0] for r in db.execute('SELECT source FROM assignment_evidence WHERE season=? AND clan_tag=? ORDER BY source',(season,tag))]
            if not info['assignment_sources']:
                raise UnverifiedRules('Missing assignment evidence')
        info['rules'] = asdict(get_rules(season,info['league'],size))
        info['status'] = 'VERIFIED'
    except (sqlite3.Error, ValueError, OSError) as exc:
        info['reason'] = str(exc)
    return info
