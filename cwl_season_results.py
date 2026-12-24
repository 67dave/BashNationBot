"""Plain-language CWL season results: who was promoted, stayed or was relegated.

Printing is read-only. `--record-missing` fills in a finished season's league when
Core never recorded it, and only when final rank, the reviewed league rules and the
league the game shows now leave exactly one possibility. Makes no API calls.
"""
import argparse
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cwl_finalized_standings as standings
import cwl_rule_provider as provider
from cwl_league_rules import expected_transition, get_rules, hierarchy, normalize_league
from cwl_season_outcome import display, final_result

ROOT = Path(__file__).resolve().parent
SOURCES = ('data/clan.db', 'data/special/bash_cwl.db')
DERIVED = 'derived:final_rank+rules+current_league'
SETTLED = timedelta(days=3)     # leagues change shortly after the last war; wait well past that


def when(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def month(season):
    return datetime.strptime(season, '%Y-%m').strftime('%B %Y')


def query(source, sql, args=()):
    path = ROOT / source
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)) as db:
        return db.execute(sql, args).fetchall()


def seasons():
    return sorted({r[0] for s in SOURCES for r in query(s, 'SELECT DISTINCT substr(season,1,7) FROM family_groups')}, reverse=True)


def game_league(source, tag):
    """(league in the clan profile now, when Core saw it), or (None, None)."""
    for raw, observed in query(source, 'SELECT raw_json,observed_at FROM family_clans WHERE clan_tag=?', (tag,)):
        try:
            return normalize_league((json.loads(raw).get('warLeague') or {}).get('name')), when(observed)
        except (ValueError, TypeError, AttributeError):
            pass
    return None, None


def last_war_end(group):
    ends = [r[0] for r in query(group['source_database'], 'SELECT end_time FROM family_wars WHERE group_id=? AND substr(season,1,7)=?',
                                (group['group_id'], group['season'])) if r[0]]
    return max(datetime.strptime(e, '%Y%m%dT%H%M%S.%fZ').replace(tzinfo=timezone.utc) for e in ends) if ends else None


def collect(season):
    """{tag: result} for every tracked clan with a CWL group that season."""
    out = {}
    for group in standings.collect(season):
        size = len(group['standings'])
        for row in group['standings']:
            tag = row['tag']
            if tag not in standings.TRACKED:
                continue
            finished = group['valid'] and group['total_rounds'] > 0 and group['through_round'] == group['total_rounds']
            rules = provider.resolve(season, tag, size)
            final = final_result(group, tag, rules) if finished else None
            league, seen = game_league(group['source_database'], tag)
            end = last_war_end(group) if finished else None
            out[tag] = dict(tag=tag, name=standings.TRACKED[tag].lstrip('#'), season=season, group=group, row=row, size=size,
                            finished=finished, final=final, league=rules['league'], sources=rules.get('assignment_sources') or [],
                            now_league=league, settled=bool(seen and end and seen - end >= SETTLED))
    return out


def describe(r):
    row, final = r['row'], r['final']
    score = f"{row['league_points']} stars, {row['wins']}-{row['losses']}-{row['draws']}"
    if not r['finished']:
        return [f"{r['name']}: {month(r['season'])} CWL in progress, round {r['group']['latest_complete_round']} of "
                f"{r['group']['total_rounds']} complete. No final result yet."]
    rank = final['final_rank'] or row['rank']
    place = f"finished {ordinal(rank)} of {r['size']}"
    if final['outcome'] == 'UNKNOWN':
        return [f"{r['name']}: {place} ({score}). PROMOTION RESULT NOT PROVEN: {final['reason']}."]
    league, after = display(r['league']), final['next_league_display_name']
    move = f'STAYED in {after}' if final['outcome'] == 'STAYED' else f"{final['outcome']} from {league} to {after}"
    lines = [f"{r['name']}: {move}. {place[0].upper() + place[1:]} ({score})."]
    if r['settled'] and r['now_league']:
        if r['now_league'] == final['next_league']:
            lines.append(f"  The game now shows {after}.")
        else:
            lines.append(f"  REVIEW: the game now shows {display(r['now_league'])}, which does not match. Do not publish.")
    if DERIVED in r['sources']:
        lines.append(f"  {league} was worked out from the final rank, the league rules and the league the game shows now.")
    return lines


def latest():
    """Newest finished result per clan, plus any season still being played."""
    done, active = {}, {}
    for season in seasons()[:3]:
        for tag, r in collect(season).items():
            if r['finished']:
                done.setdefault(tag, r)
            elif tag not in done:
                active.setdefault(tag, r)
    return done, active


def lines_for(tag, season=None):
    """Result lines for one clan; empty when there is nothing on file."""
    if season:
        r = collect(season).get(tag)
        return describe(r) if r else []
    done, active = latest()
    return [line for r in (done.get(tag), active.get(tag)) if r for line in describe(r)]


def render():
    out = ['===== CWL FINAL RESULTS: PROMOTED, STAYED OR RELEGATED =====',
           'The final word on each clan. Use this over any other section.']
    done, active = latest()
    for season in sorted({r['season'] for r in done.values()}, reverse=True):
        out += ['', f'{month(season)} CWL']
        out += [line for tag in standings.TRACKED if tag in done and done[tag]['season'] == season for line in describe(done[tag])]
    if active:
        out += ['', 'STILL PLAYING']
        out += [line for tag in standings.TRACKED if tag in active for line in describe(active[tag])]
    if not done and not active:
        out.append('No CWL season on file.')
    return '\n'.join(out + ['===== END CWL FINAL RESULTS ====='])


def work_out(season, size, rank, now_league):
    """Every league that season from which this rank leads to the league shown now."""
    found = []
    for league in hierarchy(season):
        try:
            if expected_transition(get_rules(season, league, size), rank, finalized=True) == now_league:
                found.append(league)
        except ValueError:
            continue
    return found


def record_missing(dry_run=False, verbose=False):
    recorded = 0
    known = seasons()
    for season in known[:1]:        # an older season's league cannot be read from today's profile
        with closing(sqlite3.connect(provider.DB.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)) as db:
            have = dict(db.execute("SELECT clan_tag,status||':'||league FROM season_assignments WHERE season=?", (season,)))
        if all(have.get(tag, '').startswith('VERIFIED') for tag in standings.TRACKED):
            continue
        for tag, r in collect(season).items():
            old = have.get(tag, '')
            if old.startswith('VERIFIED') or not r['finished']:
                continue
            rows = r['group']['standings']
            tied = sum(x['rank'] == r['row']['rank'] for x in rows) != 1
            options = [] if tied or not r['settled'] or not r['now_league'] else work_out(season, r['size'], r['row']['rank'], r['now_league'])
            if len(options) != 1 or (old and normalize_league(old.split(':', 1)[1]) != options[0]):
                if verbose:
                    print('NOT RECORDED:', season, r['name'], '| possible leagues:', options or 'none proven', '| on file:', old or 'nothing')
                continue
            league = options[0]
            evidence = dict(season=season, clan_tag=tag, group_id=r['group']['group_id'], final_rank=r['row']['rank'], group_size=r['size'],
                            league=league, league_shown_after_season=r['now_league'], recorded_at=datetime.now(timezone.utc).isoformat(),
                            method='only league whose rules lead from this final rank to the league shown after the season', previous_record=old or None)
            print('WOULD RECORD:' if dry_run else 'RECORDED:', season, r['name'], league)
            recorded += 1
            if dry_run:
                continue
            with closing(sqlite3.connect(provider.DB, timeout=30, isolation_level=None)) as db:
                db.execute('PRAGMA foreign_keys=ON')
                db.execute('BEGIN IMMEDIATE')
                db.execute("INSERT INTO season_assignments VALUES(?,?,?,'VERIFIED') ON CONFLICT(season,clan_tag) DO UPDATE SET "
                           "league=excluded.league,status='VERIFIED' WHERE status<>'VERIFIED'", (season, tag, league))
                db.execute('INSERT INTO assignment_evidence VALUES(?,?,?,?)', (season, tag, DERIVED, json.dumps(evidence, sort_keys=True)))
                db.execute('COMMIT')
    return recorded


def self_check():
    """The same method must reproduce every league Core recorded during the season."""
    good = 0
    for tag, r in collect(seasons()[0]).items():
        if r['finished'] and r['league'] and DERIVED not in r['sources']:
            options = work_out(r['season'], r['size'], r['row']['rank'], r['now_league']) if r['settled'] else []
            print(f"{r['name']}: recorded {r['league']}, worked out {', '.join(options) or 'nothing'}")
            if options != [r['league']]:
                sys.exit('STOP: the method does not reproduce a recorded league')
            good += 1
    if not good:
        sys.exit('STOP: nothing to check the method against')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--record-missing', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--self-check', action='store_true')
    args = parser.parse_args()
    if args.self_check:
        self_check()
    elif args.record_missing:
        record_missing(args.dry_run, verbose=True)
    else:
        print(render())
