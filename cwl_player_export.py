"""CWL player stats and clan rosters for the website. Core calculates; the website displays.

  cwl_player_export.py --players   per-round player rows and season totals (every 5 minutes)
  cwl_player_export.py --rosters   rosters and 30-day departures, ADMIN ONLY (hourly)

Reads only what Core already archived. No API calls and no database writes.
Unknown stays null; nothing is guessed. See CONTRACT.md for every field.
"""
import argparse
import json
import os
import sqlite3
import sys
import tempfile
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = Path('/var/lib/bnsn-cwl-players')
SCHEMA = 1
STALE_SECONDS = 900
WINDOW_DAYS = 60          # roster history examined
DEPARTURE_DAYS = 30       # departures reported
GAP_HOURS = 24            # longer blind spots are flagged
ROLES = {'leader': 'Leader', 'coLeader': 'Co-leader', 'admin': 'Elder', 'member': 'Member'}


def parse(value):
    if not isinstance(value, str):
        return None
    try:
        when = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        try:
            when = datetime.strptime(value, '%Y%m%dT%H%M%S.%fZ').replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return when.astimezone(timezone.utc) if when.tzinfo else None


def iso(value):
    when = value if isinstance(value, datetime) else parse(value)
    return when.isoformat(timespec='seconds') if when else None


def integer(value, low, high):
    return value if type(value) is int and low <= value <= high else None


def text(value):
    return value if isinstance(value, str) and value else None


def readonly(path):
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=15)
    db.execute('PRAGMA query_only=ON')
    return db


# ---------------------------------------------------------------- player rows

def percent(value):
    return value if type(value) in (int, float) and 0 <= value <= 100 else None


def war_rows(war, observed, now):
    """One row per lineup player on both sides, plus any evidence problems."""
    issues, state = [], war.get('state')
    sides = [war.get('clan') or {}, war.get('opponent') or {}]
    size, rosters, attacks = integer(war.get('teamSize'), 1, 50), [], []
    for side in sides:
        members = side.get('members')
        members = [m for m in members if isinstance(m, dict) and text(m.get('tag'))] if isinstance(members, list) else []
        if len({m['tag'] for m in members}) != len(members) or len(members) != size:
            issues.append('LINEUP_INCOMPLETE')
        rosters.append(members)
    for index, members in enumerate(rosters):
        enemy = {m['tag'] for m in rosters[1 - index]}
        for member in members:
            hits = member.get('attacks') or []
            if len(hits) > 1:
                issues.append('MORE_THAN_ONE_ATTACK')
            for hit in hits:
                stars, damage = integer(hit.get('stars'), 0, 3), percent(hit.get('destructionPercentage'))
                if stars is None or damage is None or hit.get('defenderTag') not in enemy:
                    issues.append('ATTACK_INVALID')
                    continue
                attacks.append(dict(side=index, attacker=member['tag'], defender=hit['defenderTag'], stars=stars,
                                    destruction=damage, order=integer(hit.get('order'), 1, 200)))
    for index, side in enumerate(sides):
        mine = [a for a in attacks if a['side'] == index]
        best = defaultdict(int)
        for a in mine:
            best[a['defender']] = max(best[a['defender']], a['stars'])
        if state != 'preparation' and (side.get('attacks') != len(mine) or side.get('stars') != sum(best.values())):
            issues.append('SCORE_MISMATCH')
    offense = {a['attacker']: a for a in attacks}
    defense = defaultdict(list)
    for a in attacks:
        defense[a['defender']].append(a)
    age = (now - observed).total_seconds() if observed else None
    stale = state != 'warEnded' and (age is None or not 0 <= age <= STALE_SECONDS)
    positions = {}
    for members in rosters:
        raw = [integer(m.get('mapPosition'), 1, 200) for m in members]
        if None not in raw and len(set(raw)) == len(raw):
            # The game leaves gaps in CWL map numbers; publish 1..N lineup order.
            for n, m in enumerate(sorted(members, key=lambda m: m['mapPosition']), 1):
                positions[m['tag']] = n
    rows = []
    for index, members in enumerate(rosters):
        for member in sorted(members, key=lambda m: (positions.get(m['tag'], 999), m['tag'])):
            tag, hit, received = member['tag'], offense.get(member['tag']), defense.get(member['tag'], [])
            started = state in ('inWar', 'warEnded')
            rows.append(dict(
                player_tag=tag, player_name=text(member.get('name')),
                side=('clan', 'opponent')[index], clan_tag=sides[index].get('tag'),
                map_position=positions.get(tag),
                town_hall=integer(member.get('townhallLevel', member.get('townHallLevel')), 1, 99),
                attacks_allowed=1, attacks_used=(1 if hit else 0) if started else None,
                stars=hit['stars'] if hit else None, destruction=hit['destruction'] if hit else None,
                three_star=hit['stars'] == 3 if hit else None,
                attack_order=hit['order'] if hit else None,
                defender_tag=hit['defender'] if hit else None,
                defender_position=positions.get(hit['defender']) if hit else None,
                defenses_received=len(received) if started else None,
                defense_stars_conceded=max(a['stars'] for a in received) if received else None,
                observed_at=iso(observed), stale=stale))
    return rows, sorted(set(issues)), stale


def totals(wars):
    """Season totals per player per clan. Missed attacks count only after a war ends."""
    players = {}
    for war in sorted(wars, key=lambda w: w['round']):
        if war['state'] not in ('inWar', 'warEnded'):
            continue
        for row in war['members']:
            p = players.setdefault((row['clan_tag'], row['player_tag']), dict(
                clan_tag=row['clan_tag'], player_tag=row['player_tag'], player_name=None, town_hall=None,
                wars_in_lineup=0, attacks_used=0, attacks_missed=0, attacks_pending=0, stars=0, three_stars=0,
                average_destruction=None, defense_stars_conceded=0, defenses_received=0, rounds=[],
                complete=True, _damage=0))
            p['player_name'] = row['player_name'] or p['player_name']
            p['town_hall'] = row['town_hall'] or p['town_hall']
            p['wars_in_lineup'] += 1
            p['rounds'].append(war['round'])
            p['complete'] &= war['reconciled'] and war['state'] == 'warEnded'
            if row['attacks_used']:
                p['attacks_used'] += 1
                p['stars'] += row['stars']
                p['three_stars'] += int(row['three_star'])
                p['_damage'] += row['destruction']
            elif war['state'] == 'warEnded':
                p['attacks_missed'] += 1
            else:
                p['attacks_pending'] += 1
            p['defenses_received'] += row['defenses_received']
            p['defense_stars_conceded'] += row['defense_stars_conceded'] or 0
    out = []
    for p in players.values():
        damage = p.pop('_damage')
        if p['attacks_used']:
            p['average_destruction'] = round(damage / p['attacks_used'], 2)
        out.append(p)
    return sorted(out, key=lambda p: (p['clan_tag'], -p['stars'], -p['three_stars'],
                                      -(p['average_destruction'] or 0), p['player_tag']))


def league_info(season, tag, size):
    """Core's verified league and slots for the season, or an explicit UNVERIFIED."""
    import cwl_rule_provider
    found = cwl_rule_provider.resolve(season, tag, size)
    rules = found['rules'] or {}
    return dict(clan_tag=tag, status=found['status'], league=found['league'],
                promotion_slots=rules.get('promotion_slots'), relegation_slots=rules.get('relegation_slots'),
                promotion_target=rules.get('promotion_target'), relegation_target=rules.get('relegation_target'))


def players_payload(root, now, leagues=league_info):
    """{season: payload} for every season in the CWL archives."""
    seasons = defaultdict(list)
    for source in ('data/clan.db', 'data/special/bash_cwl.db'):
        path = root / source
        if not path.exists():
            continue
        with closing(readonly(path)) as db:
            db.execute('BEGIN')
            tracked = {t for t, in db.execute('SELECT clan_tag FROM family_clans')}
            groups = db.execute('SELECT group_id,season,state,observed_at,raw_json FROM family_groups').fetchall()
            for group_id, season, state, observed, raw in groups:
                group = json.loads(raw)
                clans = {c['tag']: text(c.get('name')) for c in group.get('clans', [])}
                mine = sorted(tracked & set(clans))
                if not mine:
                    continue
                expected = {t for r in group.get('rounds', []) for t in r.get('warTags', []) if t != '#0'}
                wars = []
                for war_tag, number, seen, war_raw in db.execute(
                        'SELECT war_tag,round_number,observed_at,raw_json FROM family_wars '
                        'WHERE group_id=? AND season=? ORDER BY round_number,war_tag', (group_id, season)):
                    war = json.loads(war_raw)
                    rows, issues, stale = war_rows(war, parse(seen), now)
                    wars.append(dict(
                        war_tag=war_tag, round=number, state=war.get('state'), team_size=integer(war.get('teamSize'), 1, 50),
                        start_time=iso(war.get('startTime')), end_time=iso(war.get('endTime')),
                        clan_tag=(war.get('clan') or {}).get('tag'), opponent_tag=(war.get('opponent') or {}).get('tag'),
                        observed_at=iso(seen), stale=stale, reconciled=not issues, issues=issues, members=rows))
                missing = sorted(expected - {w['war_tag'] for w in wars})
                seasons[season[:7]].append(dict(
                    group_id=group_id, state=state, observed_at=iso(observed),
                    tracked_clans=[leagues(season[:7], t, len(clans)) for t in mine],
                    clans=[dict(tag=t, name=n) for t, n in sorted(clans.items())],
                    total_rounds=len(group.get('rounds', [])),
                    coverage=dict(released_wars=len(expected), archived_wars=len(wars), missing_wars=missing,
                                  unreconciled_wars=[w['war_tag'] for w in wars if not w['reconciled']]),
                    wars=wars, player_totals=totals(wars)))
    return {season: dict(schema_version=SCHEMA, kind='CWL_PLAYERS', visibility='PRIVATE_UNTIL_OWNER_APPROVES_PUBLIC',
                         season=season, stale_after_seconds=STALE_SECONDS, groups=groups)
            for season, groups in sorted(seasons.items())}


# ---------------------------------------------------------------- rosters

def member_list(raw):
    data = json.loads(raw)
    if isinstance(data, dict):
        data = data.get('items', data.get('memberList', data.get('members', [])))
    return {m['tag']: m for m in data if isinstance(m, dict) and text(m.get('tag'))} if isinstance(data, list) else {}


def role(member):
    value = member.get('role')
    return ROLES.get(value, value) if isinstance(value, str) else None


def clan_roster(history, latest, now):
    """history: [(when, {tag: member})] oldest first. latest: newest profile or None."""
    snapshots = [(when, members) for when, members in history if members and when <= now]
    if latest and latest[1] and latest[0] <= now and (not snapshots or latest[0] > snapshots[-1][0]):
        snapshots.append(latest)
    if not snapshots:
        return None
    first, last, gone, info = {}, {}, {}, {}
    previous = None
    for when, members in snapshots:
        for tag, member in members.items():
            first.setdefault(tag, when)
            last[tag] = when
            info[tag] = member
            if tag in gone and gone[tag][-1]['rejoined_at'] is None:
                gone[tag][-1]['rejoined_at'] = when
        if previous:
            for tag in previous[1].keys() - members.keys():
                gone.setdefault(tag, []).append(dict(last_seen=previous[0], left=when, rejoined_at=None,
                                                     role=role(previous[1][tag]), name=previous[1][tag].get('name')))
        previous = (when, members)
    start, (end, current) = snapshots[0][0], snapshots[-1]
    roster = [dict(player_tag=t, player_name=text(m.get('name')), role=role(m),
                   town_hall=integer(m.get('townHallLevel', m.get('townhallLevel')), 1, 99),
                   first_seen_at=iso(first[t]), first_seen_is_history_start=first[t] == start,
                   last_seen_at=iso(last[t])) for t, m in current.items()]
    departures = []
    for tag, events in gone.items():
        for e in events:
            if e['left'] < now - timedelta(days=DEPARTURE_DAYS):
                continue
            blind = (e['left'] - e['last_seen']).total_seconds() / 3600
            departures.append(dict(
                player_tag=tag, player_name=text(e['name']), last_role=e['role'],
                last_seen_at=iso(e['last_seen']), left_observed_at=iso(e['left']),
                unobserved_hours=round(blind, 1), timing_uncertain=blind > GAP_HOURS,
                rejoined=e['rejoined_at'] is not None, rejoined_at=iso(e['rejoined_at']),
                currently_member=tag in current))
    longest = max(((b[0] - a[0]).total_seconds() / 3600 for a, b in zip(snapshots, snapshots[1:])), default=0)
    return dict(observed_at=iso(end), stale=(now - end).total_seconds() > 6.5 * 3600,
                history_from=iso(start), departures_window_covered=start <= now - timedelta(days=DEPARTURE_DAYS),
                longest_unchanged_or_unobserved_hours=round(longest, 1), member_count=len(roster),
                roster=sorted(roster, key=lambda r: (list(ROLES.values()).index(r['role']) if r['role'] in ROLES.values() else 9,
                                                     (r['player_name'] or '').casefold(), r['player_tag'])),
                departures=sorted(departures, key=lambda d: (d['left_observed_at'], d['player_tag']), reverse=True))


def rosters_payload(root, now):
    since = (now - timedelta(days=WINDOW_DAYS)).isoformat()
    history, latest, names, warnings = defaultdict(list), {}, {}, []
    for source in ('data/clan.db', 'data/special/bash_cwl.db'):
        path = root / source
        if not path.exists():
            continue
        with closing(readonly(path)) as db:
            for tag, name, observed, raw in db.execute('SELECT clan_tag,clan_name,observed_at,raw_json FROM family_clans'):
                names[tag] = name
                when = parse(observed)
                if when:
                    latest[tag] = (when, member_list(raw))
    special = root / 'data/special/bash_cwl.db'
    special_tag = None
    if special.exists():
        with closing(readonly(special)) as db:
            special_tag = next((t for t, in db.execute('SELECT clan_tag FROM family_clans')), None)
    queries = [('data/clan.db', 'SELECT clan_tag,observed_at,raw_json FROM clan_roster_history WHERE observed_at>=? ORDER BY observed_at', (since,)),
               ('data/family/players.db', 'SELECT clan_tag,observed_at,raw_json FROM roster_history WHERE observed_at>=? ORDER BY observed_at', (since,)),
               ('data/special/bash_cwl.db', 'SELECT ?,observed_at,raw_json FROM special_roster_history WHERE observed_at>=? ORDER BY observed_at', (special_tag, since))]
    for source, sql, args in queries:
        path = root / source
        if not path.exists():
            warnings.append(source + ' unavailable')
            continue
        try:
            with closing(readonly(path)) as db:
                for tag, observed, raw in db.execute(sql, args):
                    when = parse(observed)
                    if tag in names and when:
                        history[tag].append((when, member_list(raw)))
        except (sqlite3.Error, ValueError) as error:
            warnings.append(f'{source}: {type(error).__name__}')
    clans = []
    for tag, name in names.items():
        found = clan_roster(sorted(history[tag], key=lambda h: h[0]), latest.get(tag), now)
        clans.append(dict(clan_tag=tag, clan_name=name, status='OK' if found else 'UNAVAILABLE', **(found or {})))
    where = {m['player_tag']: c['clan_tag'] for c in clans for m in c.get('roster', [])}
    for clan in clans:
        for d in clan.get('departures', []):
            d['now_in_tracked_clan'] = where.get(d['player_tag']) if not d['currently_member'] else None
    return dict(schema_version=SCHEMA, kind='CLAN_ROSTERS', visibility='ADMIN_ONLY',
                departure_days=DEPARTURE_DAYS, history_days=WINDOW_DAYS, warnings=warnings,
                clans=sorted(clans, key=lambda c: c['clan_name'] or ''))


# ---------------------------------------------------------------- output

def write(folder, name, payload, now):
    """Atomic replace, so a reader never sees a partial file."""
    payload = dict(payload, generated_at=iso(now))
    handle, temp = tempfile.mkstemp(dir=folder, prefix='.' + name)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            json.dump(payload, out, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        os.chmod(temp, 0o640)
        os.replace(temp, folder / name)
    except BaseException:
        if os.path.exists(temp):
            os.unlink(temp)
        raise
    return (folder / name).stat().st_size


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--players', action='store_true')
    mode.add_argument('--rosters', action='store_true')
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--verbose', action='store_true')
    args = parser.parse_args()
    now, sizes = datetime.now(timezone.utc), {}
    if args.rosters:
        sizes['rosters.json'] = write(args.out, 'rosters.json', rosters_payload(args.root, now), now)
    else:
        seasons = players_payload(args.root, now)
        latest = max(seasons, default=None)
        for season, payload in seasons.items():
            name = f'cwl-players-{season}.json'
            # Finished seasons do not change; rewrite only the newest one.
            if season == latest or not (args.out / name).exists():
                sizes[name] = write(args.out, name, payload, now)
        sizes['index.json'] = write(args.out, 'index.json', dict(
            schema_version=SCHEMA, kind='CWL_PLAYERS_INDEX', latest_season=latest,
            seasons=[dict(season=s, file=f'cwl-players-{s}.json') for s in seasons]), now)
    if args.verbose:
        for name, size in sizes.items():
            print(name, size, 'bytes')
    return 0


if __name__ == '__main__':
    sys.exit(main())
