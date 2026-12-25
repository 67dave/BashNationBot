"""Newsroom section: each family clan's regular-war record, streaks and losses.

Score-only results from data/war_results/results.db (the game's war log, pulled daily),
plus any newer war Core has already proved. Read-only; no API calls. No player detail.
"""
import argparse
import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
WEB = Path('/var/lib/bnsn-cwl-players')
EASTERN = ZoneInfo('America/New_York')
GAP = timedelta(days=30)            # a longer break means the game's log may be missing wars
SAME_WAR = timedelta(hours=12)
LOSSES, LATEST = 12, 10


def when(text):
    return datetime.fromisoformat(text)


def day(war):
    return ('' if war['exact'] else 'about ') + war['end'].astimezone(EASTERN).strftime('%b %-d, %Y')


def load_json(name):
    try:
        return json.loads((WEB / name).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def saved(db, clan):
    keys = ('name', 'tag', 'end', 'exact', 'size', 'us', 'them', 'our_damage', 'their_damage', 'result')
    rows = [dict(zip(keys, r)) for r in db.execute(
        'SELECT opponent_name,opponent_tag,end_time,end_is_exact,war_size,clan_stars,opponent_stars,clan_destruction,opponent_destruction,result '
        "FROM war_results WHERE clan_tag=? AND competition='REGULAR' AND result IS NOT NULL", (clan,))]
    return [dict(r, end=when(r['end'])) for r in rows]


def proved(outcomes, clan):
    """Verified finals from war-outcomes.json, minutes old rather than up to a day old."""
    out = []
    for c in outcomes.get('clans', []):
        for w in c['completed'] if c['clan_tag'] == clan else ():
            if w['competition'] == 'REGULAR' and w['status'] == 'VERIFIED':
                out.append(dict(name=w['opponent']['name'], tag=w['opponent_tag'], end=when(w['end_time']), exact=1, size=w['team_size'],
                                us=w['own']['stars'], them=w['opponent']['stars'], our_damage=w['own']['destruction'],
                                their_damage=w['opponent']['destruction'], result=w['result']))
    return out


def merge(rows, newer):
    for w in newer:
        if not any(r['tag'] == w['tag'] and abs(r['end'] - w['end']) < SAME_WAR for r in rows):
            rows.append(w)
    return sorted(rows, key=lambda r: r['end'], reverse=True)


def unbroken(wars):
    """The newest wars with no break over 30 days; older ones are only used for past meetings."""
    out = wars[:1]
    for w in wars[1:]:
        if out[-1]['end'] - w['end'] > GAP:
            break
        out.append(w)
    return out


def record(wars):
    n = Counter(w['result'] for w in wars)
    return f"{n['WIN']}-{n['LOSS']}-{n['DRAW']}"


def perfect(w):
    return w['us'] == 3 * w['size']


def beaten_by_perfection(w):
    return w['them'] == 3 * w['size']


def run(wars, test):
    """(current, longest, current run reaches the oldest war, longest run does)."""
    lengths, n = [], 0
    for w in wars:
        if test(w):
            n += 1
        else:
            lengths.append(n); n = 0
    lengths.append(n)
    return lengths[0], max(lengths), len(lengths) == 1 and n > 0, n > 0 and n == max(lengths)


def damage(value):
    return 'unknown' if value is None else f'{value:.2f}'.rstrip('0').rstrip('.') + '%'


def margin(w):
    stars = w['them'] - w['us']
    if stars:
        return f"{stars} star{'s' * (stars != 1)}"
    return f"{w['their_damage'] - w['our_damage']:.2f}% destruction"


def line(w):
    return (f"{day(w)} | {w['result']} {w['us']}-{w['them']} vs {w['name']} | {w['size']}v{w['size']} | "
            f"{damage(w['our_damage'])} to {damage(w['their_damage'])}")


def facts(wars):
    lost = [w for w in wars if w['result'] == 'LOSS']
    hard, rest = [w for w in wars if beaten_by_perfection(w)], [w for w in wars if not beaten_by_perfection(w)]
    out = []
    recent = lost[:LOSSES]
    if len(recent) >= 3:
        n = sum(map(beaten_by_perfection, recent))
        out.append(f'{n} of the last {len(recent)} losses came against a perfect score.')
        close = sum(w['them'] - w['us'] <= 2 for w in recent)
        out.append(f'{close} of those {len(recent)} losses were by two stars or fewer.')
    out.append(f'Opponent perfect: {record(hard)}. Opponent not perfect: {record(rest)}.')
    return out


def clan_section(name, tag, wars, opponents, now):
    print(f'\nCLAN: {name} {tag}')
    if not wars:
        print('No regular-war results saved.')
        return
    solid = unbroken(wars)
    since = day(solid[-1])
    print(f'COVERAGE: {len(solid)} wars in a row since {since}.' + (
        f' {len(wars) - len(solid)} older wars are on file after a break of more than 30 days, and are not counted below.' if len(wars) > len(solid) else ''))
    print('RECORD (W-L-D): ' + ' | '.join(
        f"{label} {record(rows)}" for label, rows in (
            ('last 30 days', [w for w in solid if now - w['end'] <= timedelta(days=30)]),
            ('last 90 days', [w for w in solid if now - w['end'] <= timedelta(days=90)]), (f'since {since}', solid))))
    for label, test in (('WIN STREAK', lambda w: w['result'] == 'WIN'), ('UNBEATEN STREAK', lambda w: w['result'] != 'LOSS'), ('PERFECT-WAR STREAK', perfect)):
        current, longest, edge, longest_edge = run(solid, test)
        print(f"{label}: {'at least ' if edge else ''}{current} now | longest since {since}: {'at least ' if longest_edge else ''}{longest}")
    full = [w for w in solid if perfect(w)]
    print(f'PERFECT WARS: {len(full)} of {len(solid)} | record in them {record(full)}')
    stars, available = sum(w['us'] for w in solid), sum(3 * w['size'] for w in solid)
    print(f'STARS: {stars:,} of {available:,} ({100 * stars / available:.1f}%)')
    by_stars = [w for w in solid if 1 <= abs(w['us'] - w['them']) <= 2]
    level = [w for w in solid if w['us'] == w['them'] and w['result'] != 'DRAW']
    print(f'CLOSE WARS: decided by one or two stars {record(by_stars)} | level on stars, decided by destruction {record(level)}')
    print('BY WAR SIZE: ' + ' | '.join(f'{s}v{s} {record([w for w in solid if w["size"] == s])}' for s in sorted({w['size'] for w in solid})))
    print('STORY FACTS:')
    for text in facts(solid):
        print('-', text)
    for other, title in opponents:
        met = [w for w in wars if w['tag'] == other and now - w['end'] > timedelta(days=1)]
        print(f'PAST MEETINGS WITH {title}: ' + (f'{len(met)} on file, {record(met)}' if met else 'none on file'))
        for w in met[:5]:
            print('-', line(w))
    print(f'LAST {min(LATEST, len(solid))} WARS:')
    for w in solid[:LATEST]:
        print('-', line(w))
    lost = [w for w in solid if w['result'] == 'LOSS'][:LOSSES]
    if lost:
        print(f'LAST {len(lost)} LOSSES:' if len(lost) > 1 else 'ONLY LOSS:')
        for w in lost:
            print('-', line(w), '| lost by', margin(w), '| opponent perfect' if beaten_by_perfection(w) else '| opponent not perfect')


def report(data, home, now):
    path = data / 'war_results/results.db'
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)) as db, \
            closing(sqlite3.connect((data / 'clan.db').resolve().as_uri() + '?mode=ro', uri=True, timeout=15)) as core:
        clans = sorted(core.execute('SELECT clan_tag,clan_name FROM family_clans'), key=lambda c: (c[0] != home, c[1].casefold()))
        checked = db.execute('SELECT MAX(checked_at) FROM war_log_checks').fetchone()[0]
        print('Regular wars only. Final scores from the game\'s war log, so there is no player detail before Core began tracking attacks.')
        print('Perfect means every opposing base was three-starred. CWL is not included. W-L-D = wins, losses, draws.')
        print('War logs last read:', when(checked).astimezone(EASTERN).strftime('%b %-d, %Y %-I:%M %p ET') if checked else 'never',
              '| newer finals come from Core\'s verified results.')
        outcomes, alerts = load_json('war-outcomes.json'), load_json('war-alerts.json').get('wars', [])
        for tag, name in clans:
            opponents = {w['opponent_tag']: w['opponent_name'] for w in alerts
                         if w['clan_tag'] == tag and w['competition'] == 'REGULAR' and w['state'] != 'final'}
            clan_section(name, tag, merge(saved(db, tag), proved(outcomes, tag)), opponents.items(), now)
    print('\n===== END REGULAR WAR HISTORY =====')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path, default=BASE / 'data')
    args = parser.parse_args()
    from dotenv import dotenv_values
    report(args.data, dotenv_values(BASE / '.env')['CLAN_TAG'], datetime.now(timezone.utc))


if __name__ == '__main__':
    sys.exit(main())
