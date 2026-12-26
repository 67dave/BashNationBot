"""Regular-war records, streaks and results for the website and app, as war-history.json.

Uses the same code as the newsroom's REGULAR WAR HISTORY section, so the numbers always
agree. Scores only: no players, attacks or activity. No API calls or database writes.
"""
import argparse
import json
import os
import sqlite3
import sys
import tempfile
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import war_history_report as h

OUT = Path('/var/lib/bnsn-cwl-players')
NAME = 'war-history.json'
SCHEMA = 1


def iso(when):
    return when.astimezone(timezone.utc).isoformat(timespec='seconds')


def tally(wars):
    n = Counter(w['result'] for w in wars)
    return dict(wins=n['WIN'], losses=n['LOSS'], draws=n['DRAW'])


def entry(w):
    return dict(opponent_tag=w['tag'], opponent_name=w['name'], end_time=iso(w['end']), end_time_exact=bool(w['exact']), war_size=w['size'],
                clan_stars=w['us'], opponent_stars=w['them'], clan_destruction=w['our_damage'], opponent_destruction=w['their_damage'],
                outcome=w['result'], perfect=h.perfect(w), opponent_perfect=h.beaten_by_perfection(w))


def streak(wars, test):
    current, longest, current_open, longest_open = h.run(wars, test)
    return dict(current=current, current_at_least=current_open, longest=longest, longest_at_least=longest_open)


def summary(solid, now):
    within = lambda days: [w for w in solid if now - w['end'] <= timedelta(days=days)]
    hard = [w for w in solid if h.beaten_by_perfection(w)]
    stars, available = sum(w['us'] for w in solid), sum(3 * w['size'] for w in solid)
    return dict(since=iso(solid[-1]['end']), wars=len(solid), record=tally(solid), last_30_days=tally(within(30)), last_90_days=tally(within(90)),
                win_streak=streak(solid, lambda w: w['result'] == 'WIN'), unbeaten_streak=streak(solid, lambda w: w['result'] != 'LOSS'),
                perfect_streak=streak(solid, h.perfect), perfect_wars=sum(map(h.perfect, solid)), stars=stars, stars_available=available,
                against_perfect=tally(hard), against_not_perfect=tally([w for w in solid if not h.beaten_by_perfection(w)]),
                decided_by_one_or_two_stars=tally([w for w in solid if 1 <= abs(w['us'] - w['them']) <= 2]),
                by_war_size=[dict(war_size=s, **tally([w for w in solid if w['size'] == s])) for s in sorted({w['size'] for w in solid})])


def profile_names(data, tags):
    """Names from the clan profiles Core already saves, for clans whose private war log gives none."""
    found = {}
    try:
        with closing(sqlite3.connect((data / 'world_collection/world.db').resolve().as_uri() + '?mode=ro', uri=True, timeout=15)) as db:
            for tag in tags:
                row = db.execute("SELECT p.raw_json FROM latest l JOIN payloads p ON p.fingerprint=l.fingerprint "
                                 "WHERE l.clan_tag=? AND l.category='profile'", (tag,)).fetchone()
                try:
                    name = json.loads(row[0]).get('name') if row else None
                except (ValueError, TypeError, AttributeError):
                    continue
                if isinstance(name, str) and name.strip():
                    found[tag] = name
    except sqlite3.Error as error:      # a missing name must never stop the results
        print(f'names not read: {type(error).__name__}', file=sys.stderr)
    return found


def payload(data, now):
    clans = []
    with h.closing(sqlite3.connect((data / 'war_results/results.db').resolve().as_uri() + '?mode=ro', uri=True, timeout=15)) as db, \
            closing(sqlite3.connect((data / 'clan.db').resolve().as_uri() + '?mode=ro', uri=True, timeout=15)) as core:
        family = dict(core.execute('SELECT clan_tag,clan_name FROM family_clans'))
        outcomes = h.load_json('war-outcomes.json')
        for tag, name, checked, status in db.execute('SELECT clan_tag,clan_name,checked_at,status FROM war_log_checks ORDER BY clan_tag').fetchall():
            private = status == 'PRIVATE' and tag not in family     # respect a log that has since been hidden
            wars = [] if private else h.merge(h.saved(db, tag), h.proved(outcomes, tag))
            solid = h.unbroken(wars)
            clans.append(dict(tag=tag, name=family.get(tag) or name, family=tag in family, war_log_public=status != 'PRIVATE', checked_at=checked,
                              summary=summary(solid, now) if solid else None, results=[entry(w) for w in solid],
                              older_results=[entry(w) for w in wars[len(solid):]] if tag in family else []))
    names = profile_names(data, [c['tag'] for c in clans if not c['name']])
    for clan in clans:
        clan['name'] = clan['name'] or names.get(clan['tag'])
    return dict(schema_version=SCHEMA, generated_at=iso(now), clans=clans)


def write(folder, data):
    handle, temp = tempfile.mkstemp(dir=folder, prefix='.' + NAME)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            json.dump(data, out, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        os.chmod(temp, 0o640)
        os.replace(temp, folder / NAME)
    except BaseException:
        if os.path.exists(temp):
            os.unlink(temp)
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path, default=h.BASE / 'data')
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--show', action='store_true')
    args = parser.parse_args()
    data = payload(args.data, datetime.now(timezone.utc))
    if not any(c['summary'] for c in data['clans']):
        raise SystemExit('STOP: no results to publish; the last file was kept')
    write(args.out, data)
    if args.show:
        for c in sorted(data['clans'], key=lambda c: (not c['family'], c['name'] or '')):
            s = c['summary']
            if s:
                r, p = s['record'], s['perfect_streak']
                print(f"{c['name']} | since {s['since'][:10]} {r['wins']}-{r['losses']}-{r['draws']} | perfect streak {p['current']}, longest "
                      f"{'at least ' if p['longest_at_least'] else ''}{p['longest']} | {len(c['results'])} + {len(c['older_results'])} results")
        print(sum(not c['name'] for c in data['clans']), 'clans without a name')
        print(len(data['clans']), 'clans,', sum(c['summary'] is not None for c in data['clans']), 'with results,', f"{(args.out / NAME).stat().st_size:,} bytes")
    return 0


if __name__ == '__main__':
    sys.exit(main())
