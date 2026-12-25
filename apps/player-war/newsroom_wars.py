"""Newsroom regular-war detail: streaks, Town Hall matchups and play-by-play.

Includes the perfect-streak player breakdown. Read-only and archive-only: no API requests, database writes or delivery.
Attack validation and scoring stay in unified_regular.reconstruct, the shared
engine. This module only finds older finalized wars and formats evidence.
"""
import hashlib
import json
import sqlite3
import time
from collections import Counter
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from regular_history import HOME
from unified_regular import reconstruct, require, stamp

EASTERN = ZoneInfo('America/New_York')
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_FILES_PER_CLAN = 6000
MAX_WARS_PER_CLAN = 40
SECONDS_PER_CLAN = 2.0
BASE_DETAIL_WARS = 3      # play-by-play for at least this many wars
DETAIL_DAYS = 14          # and for every war that ended this recently, in the full report
MAX_DETAIL_WARS = 10      # ceiling when a streak extends the window
SUMMARY_WARS = 10         # results listed per clan
GAP_HOURS = 96            # gaps longer than this are called out
FINAL_GRACE = timedelta(hours=6)


def safe(value):
    return ' '.join(str(value if value is not None else 'unknown').split())


def eastern(value):
    return stamp(value).astimezone(EASTERN).strftime('%a %b %d, %Y %I:%M %p %Z')


def oriented(raw, clan):
    sides = [raw.get('clan') or {}, raw.get('opponent') or {}]
    if sides[1].get('tag') == clan:
        sides.reverse()
    require(sides[0].get('tag') == clan, 'clan absent')
    return sides


def identity(row):
    return row['clan_tag'], row['opponent_tag'], row['start_time']


def signature(analysis):
    keys = ('order', 'attacker_tag', 'defender_tag', 'stars', 'destruction', 'duration')
    return ([tuple(r[k] for k in keys) for r in analysis['timeline']],
            analysis['own']['score'], analysis['opponent']['score'],
            analysis['own']['destruction_percentage'],
            analysis['opponent']['destruction_percentage'])


# ---------------------------------------------------------------- archive

def _family_finals(directory, clan, now):
    """Finalized snapshots, newest first, beyond regular_history's 250 files."""
    key = clan[1:]
    folder = Path(directory) / 'observations'
    names = sorted(folder.glob(key + '-*.json'), reverse=True) if folder.is_dir() else []
    latest = Path(directory) / (key + '-latest.json')
    paths = ([latest] if latest.is_file() else []) + names
    deadline = time.monotonic() + SECONDS_PER_CLAN
    finals, wars, newest, complete, invalid = [], set(), None, True, 0
    if len(paths) > MAX_FILES_PER_CLAN:
        paths, complete = paths[:MAX_FILES_PER_CLAN], False
    for path in paths:
        if time.monotonic() > deadline:
            complete = False
            break
        try:
            require(not path.is_symlink(), 'unsafe file')
            with path.open('rb') as handle:
                data = handle.read(MAX_FILE_BYTES + 1)
            require(len(data) <= MAX_FILE_BYTES, 'oversized file')
            # Live snapshots are the bulk of the archive; skip parsing them.
            if newest is not None and b'"warEnded"' not in data:
                continue
            record = json.loads(data)
            require(record['clan_tag'] == clan, 'wrong collector clan')
            observed, raw = stamp(record['observed_at']), record['raw']
            if observed > now:
                continue
            if newest is None:
                newest = (observed, raw)
            if raw.get('state') != 'warEnded' or raw.get('attacksPerMember') != 2:
                continue
            war = (raw['startTime'], raw['endTime'])
            if war not in wars and len(wars) >= MAX_WARS_PER_CLAN:
                complete = False
                break
            wars.add(war)
            finals.append((observed, raw))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            invalid += 1
    return finals, newest, complete, invalid


def _home_finals(db_path, now):
    finals, newest, invalid, ids = [], None, 0, {}
    uri = Path(db_path).resolve().as_uri() + '?mode=ro'
    deadline = time.monotonic() + SECONDS_PER_CLAN
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db:
        db.execute('PRAGMA query_only=ON')
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        rows = db.execute(
            'SELECT war_id,raw_json,updated_at FROM wars WHERE war_id LIKE ? '
            'AND length(raw_json)<=? ORDER BY end_time DESC LIMIT ?',
            ('Regular:' + HOME + ':%', MAX_FILE_BYTES, MAX_WARS_PER_CLAN))
        for stored_id, text, updated in rows:
            try:
                raw, observed = json.loads(text), stamp(updated)
                if observed > now:
                    continue
                if newest is None:
                    newest = (observed, raw)
                if raw.get('state') == 'warEnded' and raw.get('attacksPerMember') == 2:
                    finals.append((observed, raw))
                    enemy = oriented(raw, HOME)[1]['tag']
                    ids[HOME, enemy, stamp(raw['startTime']).isoformat()] = stored_id
            except (ValueError, KeyError, TypeError, AttributeError):
                invalid += 1
    return finals, newest, invalid, ids


def _final_row(clan, opponent, start, end, group):
    row = dict(clan_tag=clan, opponent_tag=opponent, start_time=start, end_time=end,
               sources=['extended-archive'], state='warEnded')
    try:
        first = min(item[0] for item in group)
        observed, raw = max(group, key=lambda item: item[0])
        require(stamp(start) < stamp(end) <= first, 'final observation before end')
        analysis = reconstruct(raw, clan)
        expected, seen = signature(analysis), set()
        for _, other in group:
            digest = hashlib.sha256(json.dumps(other, sort_keys=True).encode()).digest()
            if digest in seen:
                continue
            seen.add(digest)
            require(signature(reconstruct(other, clan)) == expected,
                    'conflicting finalized observations')
        row.update(status='validated_final', analysis=analysis,
                   observed_at=observed.isoformat(), first_final_observed=first.isoformat())
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as error:
        row.update(status='unverified', reason=str(error))
    return row


def extend(data, db_path, directory, clans, now):
    """Merge older finalized wars into regular_history output.

    Rows regular_history already produced always win; only war identities it
    did not reach are added. Returns wars, rosters by identity, the newest raw
    observation per clan and whether each clan's archive was read to its start.
    """
    rows, raws, newest, complete = list(data['wars']), {}, {}, {}
    warnings, stored_ids = [], {}
    for clan in clans:
        candidates = []
        finals, first, complete[clan], invalid = _family_finals(directory, clan, now)
        candidates.append(first)
        if clan == HOME:
            try:
                home, first, bad, stored_ids = _home_finals(db_path, now)
                finals, invalid = finals + home, invalid + bad
                candidates.append(first)
            except sqlite3.Error:
                complete[clan] = False
                warnings.append('Home war database unavailable for extended history')
        if invalid:
            warnings.append(f'{clan} extended history skipped {invalid} unreadable observation(s)')
        newest[clan] = max((c for c in candidates if c), key=lambda c: c[0], default=None)
        groups = {}
        for observed, raw in finals:
            try:
                own, enemy = oriented(raw, clan)
                key = (clan, enemy['tag'], stamp(raw['startTime']).isoformat())
                groups.setdefault(key, []).append(
                    (observed, raw, stamp(raw['endTime']).isoformat()))
            except (ValueError, KeyError, TypeError, AttributeError):
                warnings.append(clan + ' extended history skipped an invalid war')
        known = {identity(row) for row in rows}
        for key, group in groups.items():
            raws[key] = max(group, key=lambda item: item[0])[1]
            if key in known:
                continue
            ends = {item[2] for item in group}
            if len(ends) > 1:
                rows.append(dict(clan_tag=clan, opponent_tag=key[1], start_time=key[2],
                                 end_time=max(ends), sources=['extended-archive'],
                                 state='warEnded', status='unverified',
                                 reason='multiple finalized deadlines for one war identity'))
            else:
                rows.append(_final_row(clan, key[1], key[2], ends.pop(),
                                       [item[:2] for item in group]))
    rows = [dict(row, war_id=stored_ids[identity(row)]) if identity(row) in stored_ids else row for row in rows]
    return dict(wars=rows, raws=raws, newest=newest, complete=complete,
                warnings=sorted(set(warnings)))


# ---------------------------------------------------------------- streaks

def result(row):
    own, enemy = (row['analysis'][k] for k in ('own', 'opponent'))
    left, right = ((s['score'], s['destruction_percentage']) for s in (own, enemy))
    return 'WIN' if left > right else 'LOSS' if left < right else 'DRAW'


def perfect(row):
    own = row['analysis']['own']
    return own['score'] == 3 * (own['attack_allowance'] // 2)


def streaks(wars, clan, now, complete, days=0):
    """Current consecutive perfect-war and win counts, newest war backwards.

    Perfect means every opposing base was tripled, whatever the result, so a
    perfect draw extends the perfect streak and ends the win streak.
    """
    finished, notes = [], []
    for row in sorted((w for w in wars if w['clan_tag'] == clan),
                      key=lambda w: w['end_time'], reverse=True):
        if stamp(row['end_time']) > now:
            continue
        pending = row['status'] == 'observed_not_validated'
        if pending and not finished and now - stamp(row['end_time']) <= FINAL_GRACE:
            notes.append('The war vs ' + safe(row['opponent_tag'])
                         + ' just ended and has no validated final yet; it is not counted.')
            continue
        finished.append(row)
    out = {}
    for name, test in (('perfect', perfect), ('win', lambda r: result(r) == 'WIN')):
        run, ended = [], None
        for row in finished:
            if row['status'] != 'validated_final':
                ended = 'unverified'
                break
            if not test(row):
                ended = 'result'
                break
            run.append(row)
        # Without a war that broke the run, the archive only proves a minimum.
        out[name] = dict(count=len(run), exact=ended == 'result',
                         ended=ended, wars=run)
    longest = max(out.values(), key=lambda s: s['count'])['wars']
    for newer, older in zip(longest, longest[1:]):
        hours = (stamp(newer['start_time']) - stamp(older['end_time'])).total_seconds() / 3600
        if hours > GAP_HOURS:
            notes.append(f"{hours / 24:.1f} days between the wars ending {eastern(older['end_time'])} "
                         f"and starting {eastern(newer['start_time'])}; confirm no war is missing "
                         '(CWL is tracked separately).')
    if not complete:
        notes.append('Archive scan reached a safety limit; older wars may exist.')
    finals = [r for r in finished if r['status'] == 'validated_final']
    recent = sum(now - stamp(r['end_time']) <= timedelta(days=days) for r in finals)
    wanted = max(BASE_DETAIL_WARS, recent, out['perfect']['count'], out['win']['count'])
    if wanted > MAX_DETAIL_WARS:
        notes.append(f'Play-by-play is limited to the latest {MAX_DETAIL_WARS} wars.')
    return dict(perfect=out['perfect'], win=out['win'], notes=notes, finals=finals,
                detail=finals[:min(wanted, MAX_DETAIL_WARS)])


def streak_text(streak, label):
    if not streak['count'] and streak['ended'] == 'unverified':
        return f'{label}: UNKNOWN (most recent finished war is not validated)'
    if not streak['count'] and streak['ended'] is None:
        return f'{label}: UNKNOWN (no finished war in the archive)'
    text = f"{label}: {'' if streak['exact'] else 'AT LEAST '}{streak['count']}"
    if streak['ended'] == 'unverified':
        text += ' (an earlier war is not validated)'
    elif not streak['exact']:
        text += ' (runs to the start of the validated archive)'
    return text


# ---------------------------------------------------------------- perfect streak

def war_id(row):
    # Home rows use the archive's own ID; family snapshots have none stored.
    return row.get('war_id') or f"REGULAR:{row['clan_tag']}:{row['start_time']}"


def war_breakdown(row):
    clan, analysis = row['clan_tag'], row['analysis']
    target = 3 * (analysis['own']['attack_allowance'] // 2)
    attacks = [r for r in analysis['timeline'] if r['attacker_clan'] == clan]
    kinds = Counter(triple_kind(r, clan, target) for r in attacks)
    require(len(attacks) == analysis['own']['attacks'], 'attack count mismatch')
    require(sum(r['new_stars'] for r in attacks) == analysis['own']['score'], 'star total mismatch')
    hits = [r for r in attacks if r['score_before'][0] < target == r['score_after'][0]]
    require(len(hits) == (1 if perfect(row) else 0), 'ambiguous completion')
    return dict(attacks=len(attacks), triples=sum(r['stars'] == 3 for r in attacks),
                scoring=kinds['scoring'], repeat=kinds['repeat'], after=kinds['after'],
                target=target, hit=hits[0] if hits else None)


def player_breakdown(rows):
    """Totals across the given validated wars, newest war first."""
    players = {}
    for row in rows:
        clan = row['clan_tag']
        target = 3 * (row['analysis']['own']['attack_allowance'] // 2)
        for member in row['analysis']['players']:
            p = players.setdefault(member['player_tag'], dict(
                tag=member['player_tag'], name=member['name'], wars=0, attacks=0, available=0,
                triples=0, scoring=0, repeat=0, after=0, triple_stars=0, stars=0))
            p['wars'] += 1
            p['available'] += member['opportunities']
            p['attacks'] += len(member['offense'])
            for r in member['offense']:
                p['stars'] += r['new_stars']
                kind = triple_kind(r, clan, target)
                if kind:
                    p['triples'] += 1
                    p[kind] += 1
                    p['triple_stars'] += r['new_stars']
    return sorted(players.values(), key=lambda p: (
        -p['triples'], p['attacks'], -p['stars'], safe(p['name']).casefold(), p['tag']))


def print_streak_breakdown(clan, name, info, detect=None):
    print('\nCLAN:', name, clan)
    streak = info['perfect']
    print(streak_text(streak, 'PERFECT-WAR STREAK'))
    for note in info['notes']:
        if not note.startswith('Play-by-play'):
            print('NOTE:', note)
    rows = streak['wars'][::-1]
    if not rows:
        print('No current validated perfect-war streak; no totals to report.')
        return
    if not streak['exact']:
        print('COVERAGE: VERIFIED MINIMUM. Totals are exact for the wars listed, '
              'but earlier streak wars may be missing.')
    else:
        print('COVERAGE: COMPLETE for the current streak; every attack reconciles with the final score.')
    # Everything is computed before printing so a mismatch withholds the clan.
    facts = [war_breakdown(row) for row in rows]
    if detect is not None:
        for row, war in zip(rows, facts):
            events = [e for e in detect(row) if e['event_type'] == 'perfect_war_completion_attack']
            require(len(events) == 1 and events[0]['attack_order'] == war['hit']['order']
                    and events[0]['player_tag'] == war['hit']['attacker_tag'], 'completion event mismatch')
    players = player_breakdown(info['perfect']['wars'])
    for key in ('attacks', 'triples', 'scoring', 'repeat', 'after'):
        require(sum(p[key] for p in players) == sum(war[key] for war in facts), 'player total mismatch')
    stars = sum(row['analysis']['own']['score'] for row in rows)
    require(sum(p['stars'] for p in players) == stars, 'player star total mismatch')
    print('PER WAR (oldest first): opponent | result | attacks | triples | scoring | repeat before perfect | after perfect')
    for row, war in zip(rows, facts):
        own, enemy = row['analysis']['own'], row['analysis']['opponent']
        print(f"{safe(enemy['name'])} {row['opponent_tag']} | {result(row)} {own['score']}-{enemy['score']} | "
              f"{war['attacks']} | {war['triples']} | {war['scoring']} | {war['repeat']} | {war['after']}")
    totals = {k: sum(war[k] for war in facts) for k in ('attacks', 'triples', 'scoring', 'repeat', 'after')}
    print(f"TOTAL | {stars} stars | " + ' | '.join(str(v) for v in totals.values()))
    print('COMPLETION HITS (oldest first)')
    for row, war in zip(rows, facts):
        hit, target = war['hit'], war['target']
        print(f"- vs {safe(row['analysis']['opponent']['name'])}: {safe(hit['attacker_name'])} "
              f"{hit['attacker_tag']}, attack #{hit['order']} on {safe(hit['defender_name'])}, "
              f"{hit['score_before'][0]} -> {target}, +{hit['new_stars']} new")
    print('WAR DETAILS (oldest first)')
    for row, war in zip(rows, facts):
        own = row['analysis']['own']
        size = war['target'] // 3
        print(f"- {war_id(row)} | {safe(own['name'])} vs {safe(row['analysis']['opponent']['name'])} | {size}v{size} | "
              f"scheduled end {eastern(row['end_time'])} | final first seen {eastern(row['first_final_observed'])} | "
              f"{war['attacks']}/{own['attack_allowance']} attacks used | evidence COMPLETE")
    flawless = [p for p in players if p['attacks'] >= 4 and p['triples'] == p['attacks']]
    if flawless:
        print('TRIPLED EVERY ATTACK (4 or more):',
              ', '.join(f"{safe(p['name'])} {p['triples']}-for-{p['attacks']}" for p in flawless))
    print('PLAYERS: name | tag | wars | triples/attacks used | attacks available | scoring triples | '
          'repeat before perfect | after perfect | net stars from triples | net stars, all attacks')
    for p in players:
        print(f"{safe(p['name'])} | {p['tag']} | {p['wars']} | {p['triples']}/{p['attacks']} | {p['available']} | "
              f"{p['scoring']} | {p['repeat']} | {p['after']} | {p['triple_stars']} | {p['stars']}")


# ---------------------------------------------------------------- town halls

def town_hall(member):
    level = member.get('townhallLevel', member.get('townHallLevel'))
    return level if type(level) is int and 1 <= level <= 99 else None


def lineup(side, size):
    members = side.get('members')
    members = [m for m in members if isinstance(m, dict)] if isinstance(members, list) else []
    rows, tags = [], set()
    for member in members:
        if not isinstance(member.get('tag'), str) or member['tag'] in tags:
            continue
        tags.add(member['tag'])
        position = member.get('mapPosition')
        rows.append(dict(tag=member['tag'], name=member.get('name'), th=town_hall(member),
                         position=position if type(position) is int and position > 0 else None))
    rows.sort(key=lambda r: (r['position'] is None, r['position'] or 0, -(r['th'] or 0), r['tag']))
    levels = [r['th'] for r in rows if r['th'] is not None]
    sized = type(size) is int and 1 <= size <= 50
    complete = sized and len(rows) == len(members) == len(levels) == size
    return dict(tag=side.get('tag'), name=side.get('name'), rows=rows, counts=Counter(levels),
                expected=size if sized else None, observed=len(rows), known=len(levels),
                complete=complete, average=sum(levels) / len(levels) if complete else None)


def matchup(raw, clan):
    own, enemy = oriented(raw, clan)
    size = raw.get('teamSize')
    ours, theirs = lineup(own, size), lineup(enemy, size)
    overlap = {r['tag'] for r in ours['rows']} & {r['tag'] for r in theirs['rows']}
    both = ours['complete'] and theirs['complete'] and not overlap
    edge = None
    if both:
        edge = ('EVEN' if ours['average'] == theirs['average'] else
                'OWN' if ours['average'] > theirs['average'] else 'OPPONENT')
    differences = []
    if both:
        pairs = zip(sorted((r['th'] for r in ours['rows']), reverse=True),
                    sorted((r['th'] for r in theirs['rows']), reverse=True))
        differences = [(n, a, b) for n, (a, b) in enumerate(pairs, 1) if a != b]
    return dict(size=size, own=ours, opponent=theirs, complete=both, edge=edge,
                differences=differences, overlap=bool(overlap))


def count_text(side, level):
    count = side['counts'].get(level, 0)
    return str(count) if count or side['complete'] else 'none seen (partial)'


def print_matchup(clan, name, observation, now):
    print('\nCLAN:', name, clan)
    if observation is None:
        print('No roster observation available; do not infer that there is no war.')
        return
    observed, raw = observation
    state = raw.get('state')
    print('Roster source observed:', eastern(observed.isoformat()), '|', observed.isoformat())
    age = (now - observed).total_seconds() / 60
    if age > 15:
        print(f'NOTE: this snapshot was {age / 60:.1f} hours old when the report ran.'
              if age >= 120 else f'NOTE: this snapshot was {age:.0f} minutes old when the report ran.')
    if state == 'notInWar':
        print('No regular war at that observation (CWL is not covered here).')
        return
    if raw.get('attacksPerMember') != 2:
        print('The current war is not a two-attack regular war; matchup not shown.')
        return
    start, end = raw['startTime'], raw['endTime']
    facts = matchup(raw, clan)
    ours, theirs = facts['own'], facts['opponent']
    print('MATCHUP:', safe(ours['name']), 'vs', safe(theirs['name']), safe(theirs['tag']),
          '|', f"{safe(facts['size'])}v{safe(facts['size'])}", '| state:', safe(state))
    print('Battle day starts:', eastern(start), '|', stamp(start).isoformat())
    print('Battle day ends:  ', eastern(end), '|', stamp(end).isoformat())
    if state == 'preparation' and stamp(start) <= now:
        print('NOTE: battle day has started since this snapshot.')
    if state in ('preparation', 'inWar') and stamp(end) <= now:
        print('NOTE: the scheduled end has passed; this snapshot is not a final result.')
    for side in (ours, theirs):
        print('Coverage', safe(side['name']) + ':', f"{side['observed']}/{safe(side['expected'])} "
              f"bases observed, {side['known']} Town Halls known |",
              'COMPLETE' if side['complete'] else 'PARTIAL')
    if facts['overlap']:
        print('WARNING: a player appears on both rosters; comparison withheld.')
    print('TOWN HALL |', safe(ours['name']), '|', safe(theirs['name']))
    for level in sorted(set(ours['counts']) | set(theirs['counts']), reverse=True):
        print(f'TH{level} |', count_text(ours, level), '|', count_text(theirs, level))
    if facts['complete']:
        print('AVERAGE |', f"{ours['average']:.2f} | {theirs['average']:.2f}")
        leader = {'OWN': ours['name'], 'OPPONENT': theirs['name']}.get(facts['edge'])
        print('TOWN HALL EDGE:', safe(leader) if leader else 'Even', '(by average Town Hall)')
        if facts['differences']:
            print('LINEUP DIFFERENCES (each side sorted highest Town Hall first):',
                  '; '.join(f'#{n} TH{a} vs TH{b}' for n, a, b in facts['differences']))
        else:
            print('LINEUP DIFFERENCES: none; Town Hall lineups are identical.')
    else:
        print('AVERAGE AND EDGE: withheld because a roster is partial.')
    for side in (ours, theirs):
        print('ROSTER', safe(side['name']) + ':')
        for row in side['rows']:
            print(f"  {'#' + str(row['position']) if row['position'] else '#?'} "
                  f"TH{row['th'] if row['th'] is not None else '?'} {safe(row['name'])} {row['tag']}")


# ---------------------------------------------------------------- play-by-play

def moments(row):
    """Broadcast facts computed from the validated, ordered timeline."""
    clan, analysis = row['clan_tag'], row['analysis']
    timeline = analysis['timeline']
    own, enemy = safe(analysis['own']['name']), safe(analysis['opponent']['name'])
    out = [f"Lead changes: {analysis['lead_changes']} | ties after a lead: {analysis['equalizers']}"]
    if not timeline:
        return out + ['No attacks were recorded.']
    final = timeline[-1]['score_after']
    margins = [r['score_after'][0] - r['score_after'][1] for r in timeline]
    low, high = min(margins), max(margins)
    if low < 0:
        # The last time the deficit was at its largest starts the comeback.
        index = len(margins) - 1 - margins[::-1].index(low)
        score = timeline[index]['score_after']
        line = (f"{own}'s largest deficit: {-low}, at {score[0]}-{score[1]} "
                f"after attack #{timeline[index]['order']}")
        if margins[-1] >= 0:
            line += (f"; outscored {enemy} {final[0] - score[0]}-{final[1] - score[1]} "
                     f"from there to finish {final[0]}-{final[1]}")
        out.append(line)
    if high > 0:
        index = margins.index(high)
        score = timeline[index]['score_after']
        out.append(f"{own}'s largest lead: {high}, at {score[0]}-{score[1]} "
                   f"after attack #{timeline[index]['order']}")
    for side, label in ((clan, own), (None, enemy)):
        best, run = (0, 0, 0), None
        for r in timeline:
            mine = (r['attacker_clan'] == clan) == (side == clan)
            if mine:
                run = [run[0] + r['new_stars'], run[1], r['order']] if run else \
                      [r['new_stars'], r['order'], r['order']]
                if run[0] > best[0]:
                    best = tuple(run)
            elif r['new_stars']:
                run = None
        if best[0]:
            out.append(f'{label} longest unanswered run: {best[0]} stars, attacks #{best[1]}-#{best[2]}')
    if margins[-1] > 0:
        index = next((i for i in range(len(margins) - 1, 0, -1) if margins[i - 1] <= 0), 0)
        r = timeline[index]
        out.append(f"{own} led for good from attack #{r['order']} "
                   f"({r['score_after'][0]}-{r['score_after'][1]}, {safe(r['attacker_name'])})")
    elif margins[-1] == 0:
        out.append('Level on stars at the end; destruction decided the result.'
                   if result(row) != 'DRAW' else 'Level on stars and destruction at the end.')
    if perfect(row):
        target = analysis['own']['score']
        r = next(r for r in timeline if r['attacker_clan'] == clan and r['score_after'][0] == target)
        out.append(f"{own} completed {target} of {target} on attack #{r['order']}: "
                   f"{safe(r['attacker_name'])} vs {safe(r['defender_name'])}")
    return out


def triple_kind(r, clan, target):
    """scoring: added war stars. repeat: added none while the board was open.
    after: added none once the attacker's clan already had every star."""
    if r['stars'] != 3:
        return None
    if r['new_stars']:
        return 'scoring'
    side = 0 if r['attacker_clan'] == clan else 1
    return 'after' if r['score_before'][side] >= target else 'repeat'


def tags(r, clan, target):
    out = []
    if r['stars'] == 3:
        out.append({'scoring': 'TRIPLE', 'repeat': 'REPEAT TRIPLE',
                    'after': 'TRIPLE AFTER PERFECTION'}[triple_kind(r, clan, target)])
    if 'scoring_cleanup' in r['events']:
        out.append('CLEANUP')
    if not r['new_stars'] and r['stars'] != 3:
        out.append('NO NEW STARS')
    for event, text in (('takes_lead', 'TAKES THE LEAD'), ('lead_change', 'LEAD CHANGE'),
                        ('equalizer', 'TIES THE WAR')):
        if event in r['events']:
            out.append(text)
    a, d = r['attacker_th'], r['defender_th']
    if a is not None and d is not None and a != d:
        out.append(f"HITS {'UP' if a < d else 'DOWN'} {abs(a - d)} TH")
    if (r['attacker_clan'] == clan and r['score_before'][0] < target == r['score_after'][0]):
        out.append('COMPLETES PERFECT WAR')
    return out


def print_war(row, raw, number, total, badges):
    analysis, clan = row['analysis'], row['clan_tag']
    own, enemy = analysis['own'], analysis['opponent']
    size = own['attack_allowance'] // 2
    positions, members = {}, {}
    if raw is not None:
        for key, side in zip(('own', 'opponent'), oriented(raw, clan)):
            members[key] = side['members']
            positions.update({m['tag']: m.get('mapPosition') for m in side['members']})
    print(f'\n--- WAR {number} OF {total} (newest first) ---')
    print(f"{result(row)} | {safe(own['name'])} {own['score']}-{enemy['score']} "
          f"{safe(enemy['name'])} {row['opponent_tag']} | {size}v{size}"
          + ''.join(' | ' + badge for badge in badges))
    print('Battle day:', eastern(row['start_time']), 'to', eastern(row['end_time']))
    for side in (own, enemy):
        print(f"{safe(side['name'])}: {side['score']}/{3 * size} stars | "
              f"{side['destruction_percentage']}% destruction | "
              f"{side['attacks']}/{side['attack_allowance']} attacks used | "
              f"{side['triples']} triples | average {side['average_stars']} stars per attack")
    print('KEY MOMENTS')
    for line in moments(row):
        print('-', line)
    by_player = {}
    for r in analysis['timeline']:
        by_player.setdefault((r['attacker_clan'] == clan, r['attacker_tag']), []).append(r)
    for ours, side in ((True, own), (False, enemy)):
        doubles = [safe(rows[0]['attacker_name']) for (mine, _), rows in by_player.items()
                   if mine == ours and len(rows) == 2 and all(r['stars'] == 3 for r in rows)]
        if doubles:
            print(f"- {safe(side['name'])} two-for-two on triples:", ', '.join(doubles))
        ups = [r for r in analysis['timeline'] if (r['attacker_clan'] == clan) == ours
               and r['stars'] == 3 and None not in (r['attacker_th'], r['defender_th'])
               and r['attacker_th'] < r['defender_th']]
        if ups:
            print(f"- {safe(side['name'])} triples against a higher Town Hall:",
                  ', '.join(f"{safe(r['attacker_name'])} TH{r['attacker_th']} over "
                            f"{safe(r['defender_name'])} TH{r['defender_th']} (#{r['order']})" for r in ups))
        missed = []
        for member in members.get('own' if ours else 'opponent', []):
            left = 2 - len(by_player.get((ours, member['tag']), []))
            if left:
                missed.append(f"{safe(member.get('name'))} ({left})")
        if missed:
            print(f"- {safe(side['name'])} unused attacks:", ', '.join(missed))

    def label(tag, name, th):
        position = positions.get(tag)
        return (f"{'#' + str(position) + ' ' if type(position) is int else ''}{safe(name)} "
                f"TH{th if th is not None else '?'}")

    for key, side in (('own', own), ('opponent', enemy)):
        if members.get(key):
            print(f"- {safe(side['name'])} player tags:",
                  ', '.join(f"{safe(m.get('name'))} {m['tag']}" for m in members[key]))

    print(f"PLAY-BY-PLAY (score is {safe(own['name'])}-{safe(enemy['name'])}; "
          'time is attack length, not clock time)')
    for r in analysis['timeline']:
        side = own if r['attacker_clan'] == clan else enemy
        clock = f"{r['duration'] // 60}:{r['duration'] % 60:02d}" if r['duration'] is not None else 'time unknown'
        notes = tags(r, clan, 3 * size)
        print(f"{r['order']}. [{safe(side['name'])}] "
              f"{label(r['attacker_tag'], r['attacker_name'], r['attacker_th'])} vs "
              f"{label(r['defender_tag'], r['defender_name'], r['defender_th'])} | "
              f"{r['stars']} star{'' if r['stars'] == 1 else 's'} {r['destruction']}% | {clock} | +{r['new_stars']} | "
              f"{r['score_after'][0]}-{r['score_after'][1]}"
              + (' | ' + ', '.join(notes) if notes else ''))


def print_play_by_play(clan, name, archive, info, extra=()):
    chosen = {identity(r): r for r in list(info['detail']) + list(extra)}
    rows = sorted(chosen.values(), key=lambda r: r['end_time'], reverse=True)
    print('\nCLAN:', name, clan)
    print(streak_text(info['perfect'], 'PERFECT-WAR STREAK'), '|',
          streak_text(info['win'], 'WIN STREAK'))
    for note in info['notes']:
        print('NOTE:', note)
    if not rows:
        print('No validated finished war available.')
    streaking = [{identity(r) for r in info[k]['wars']} for k in ('perfect', 'win')]
    for number, row in enumerate(rows, 1):
        badges = ['PERFECT WAR'] if perfect(row) else []
        for key, members, label in zip(('perfect', 'win'), streaking, ('perfect', 'win')):
            if identity(row) in members and info[key]['count'] > 1:
                badges.append(f'part of current {label} streak')
        print_war(row, archive['raws'].get(identity(row)), number, len(rows), badges)
