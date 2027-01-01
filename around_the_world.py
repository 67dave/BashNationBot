"""AROUND THE WORLD: the clans Dave adds on the Covered clans page, for the newsroom report.

Reads only the files Core already writes for the website, so the report and the site say the same.
It asks the game nothing. One missing file or one bad clan never stops the others.
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

FILES = Path(os.environ.get('WORLD_FILES', '/var/lib/bnsn-cwl-players'))
OLD = timedelta(minutes=90)         # every file is written at least every 30 minutes
PLAYERS, RESULTS = 8, 5
BROKEN = (KeyError, TypeError, ValueError, AttributeError, IndexError, StopIteration, ZeroDivisionError)


def when(value):
    """Times come as 2027-01-01T18:25:01+00:00 or the game's 20270103T080000.000Z."""
    if not value:
        return None
    t = datetime.strptime(value, '%Y%m%dT%H%M%S.%fZ') if 'T' in value and '-' not in value else datetime.fromisoformat(value.replace('Z', '+00:00'))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def show(value):
    t = when(value) if isinstance(value, str) else value
    return t.astimezone(ZoneInfo('America/New_York')).strftime('%a %b %d, %I:%M %p ET') if t else 'unknown'


def clean(name):
    """Names are written by players. On one line, they can't look like a heading of the report."""
    return ' '.join(str(name or 'unknown').split()).replace('=====', '=')


def read(name, now, notes, label):
    try:
        data = json.loads((FILES / name).read_text(encoding='utf-8'))
        age = now - when(data['generated_at'])
    except (OSError, *BROKEN):
        notes.append(f'WARNING: {label} could not be read, so it is missing below.')
        return {}
    if age > OLD:
        notes.append(f"WARNING: {label} is old (from {show(data['generated_at'])}).")
    return data


def percent(value):
    return '?' if value is None else f'{value:.2f}'.rstrip('0').rstrip('.') + '%'


def outcome(mine, theirs):
    a, b = (mine['stars'], mine['destruction'] or 0), (theirs['stars'], theirs['destruction'] or 0)
    return 'WON' if a > b else 'LOST' if a < b else 'DREW'


def score(war, tag):
    """The line of one CWL war, seen from this clan."""
    mine, theirs = (war['clan'], war['opponent']) if war['clan']['tag'] == tag else (war['opponent'], war['clan'])
    head, size = f"Round {war['round']}", f"{war['team_size']}v{war['team_size']}"
    numbers = f"{mine['stars']}-{theirs['stars']} Stars, {percent(mine['destruction'])} to {percent(theirs['destruction'])} destruction"
    if war['state'] == 'warEnded':
        return f"{head}: {outcome(mine, theirs)} against {clean(theirs['name'])}, {numbers} ({size}, final)"
    if war['state'] == 'inWar':
        return f"{head}: LIVE against {clean(theirs['name'])}, {numbers} ({size}, ends {show(war['end_time'])})"
    return f"{head}: next, against {clean(theirs['name'])} ({size}, battle day starts {show(war['start_time'])})"


def cwl(clan, group, view, told):
    """Everything about one clan's CWL. view: the same group in the outlook file, or None."""
    tag, done = clan['tag'], group['last_completed_round'] or 0
    league = (view or {}).get('league') or clan.get('league') or 'league not known'
    out = [f"CWL {group['season'][:7]}, {league}, {len(group['clans'])} clans, {group['total_rounds']} rounds. Full rounds finished: {done}."]
    table = next((h['standings'] for h in group['round_history'] if h['round_number'] == done), []) if done else []
    if table:
        order = sorted(table, key=lambda r: (-r['total_stars'], -r['destruction'], r['tag']))
        place = next(i for i, r in enumerate(order, 1) if r['tag'] == tag)
        me = order[place - 1]
        out.append(f"Place after round {done}: {place} of {len(order)}, with {me['total_stars']} Stars (10 for each win included) and {percent(me['destruction'])} destruction in all.")
        row = next((r for r in (view or {}).get('clans', []) if r['tag'] == tag), None)
        if row and view['after_round'] == done and row['up'] is not None:
            kind = 'FINAL' if view['state'] == 'final' else f'ESTIMATE after round {done}'
            out.append(f"{kind}: up {row['up']}%, stay {row['stay']}%, down {row['down']}%." + (f" {clean(row['sentence'])}" if row.get('sentence') else ''))
        elif row and view['after_round'] == done and row.get('sentence'):
            out.append(clean(row['sentence']))
    else:
        out.append('No full round is finished yet, so there are no standings or chances.')
    wars = sorted((w for w in group['wars'] if tag in (w['clan']['tag'], w['opponent']['tag'])), key=lambda w: w['round'])
    if wars:
        won = [outcome(*((w['clan'], w['opponent']) if w['clan']['tag'] == tag else (w['opponent'], w['clan']))) for w in wars if w['state'] == 'warEnded']
        if won:
            out.append(f"CWL record: {won.count('WON')} won, {won.count('LOST')} lost" + (f", {won.count('DREW')} drawn" if 'DREW' in won else '') + '.')
        out += ['WARS'] + ['- ' + score(w, tag) for w in wars]
    if table:
        if group['group_id'] in told:
            out.append(f"Same group as {told[group['group_id']]}: the standings are there.")
        else:
            told[group['group_id']] = clean(clan['name'])
            out.append(f'GROUP STANDINGS AFTER ROUND {done}')
            out += [f"{i}. {clean(r['name'])}{' (covered)' if r['tag'] == tag else ''} | {r['total_stars']} Stars | {percent(r['destruction'])}" for i, r in enumerate(order, 1)]
    return out


def players(item, season):
    """Best players of finished wars. Left out when the numbers belong to another season."""
    if not item or not item['players'] or (item['season'] or '')[:7] != season[:7]:
        return []
    rows, wars = item['players'], item['through_round']
    out = [f"TOP PLAYERS, finished CWL wars only, through round {wars}" + ('' if item['complete'] else ' (some attacks are missing in the data)')]
    for p in rows[:PLAYERS]:
        if not p['attacks_used']:
            break
        out.append(f"- {clean(p['name'])} (TH{p['town_hall'] or '?'}): {p['stars']} Star{'' if p['stars'] == 1 else 's'} in {p['attacks_used']} attack{'' if p['attacks_used'] == 1 else 's'}, "
                   f"{p['three_stars']} three-star{'' if p['three_stars'] == 1 else 's'}, {percent(p['average_destruction'])} on average")
    perfect = [clean(p['name']) for p in rows if p['attacks_used'] and p['three_stars'] == p['attacks_used'] and not p['attacks_missed']]
    if perfect:
        out.append(f"Three Stars with every attack, none missed: {len(perfect)} player{'' if len(perfect) == 1 else 's'}: " + ', '.join(perfect))
    missed = sum(p['attacks_missed'] for p in rows)
    out.append(f"Attacks missed by the whole clan: {missed}.")
    return out


def regular(watch):
    """The latest regular wars, from clan-watch.json."""
    if not watch:
        return []
    out, war = [], watch.get('current_war')
    if war and war['state'] in ('inWar', 'preparation'):
        text = f"against {clean(war['opponent_name'])} ({war['war_size']}v{war['war_size']}"
        if war['state'] == 'inWar':
            out.append(f"- LIVE {text}, ends {show(war['end_time'])}): {war['clan_stars']}-{war['opponent_stars']} Stars, {percent(war['clan_destruction'])} to {percent(war['opponent_destruction'])} destruction, "
                       f"seen {show(war['observed_at'])}")
        else:
            out.append(f"- Next {text}), battle day starts {show(war['start_time'])}")
    words = {'WIN': 'Won', 'LOSS': 'Lost', 'DRAW': 'Drew'}
    for r in watch.get('recent_results', [])[:RESULTS]:
        out.append(f"- {words.get(r['outcome'], 'Finished')} against {clean(r['opponent_name'])}, {r['clan_stars']}-{r['opponent_stars']} Stars, "
                   f"{percent(r['clan_destruction'])} to {percent(r['opponent_destruction'])} ({r['war_size']}v{r['war_size']}, ended {show(r['end_time'])})")
    return ['REGULAR WARS'] + out if out else []


def report(now=None):
    now, notes = now or datetime.now(timezone.utc), []
    covered = read('covered-cwl.json', now, notes, 'CWL of the added clans')
    outlook = {g.get('group_id'): g for g in read('cwl-outlook.json', now, notes, 'The chances to go up or down').get('groups', [])}
    people = {c.get('tag'): c for c in read('covered-cwl-players.json', now, notes, 'The player numbers').get('clans', [])}
    watch = {c.get('tag'): c for c in read('clan-watch.json', now, notes, 'Regular wars of the added clans').get('clans', [])}
    groups, clans = {g.get('group_id'): g for g in covered.get('groups', [])}, covered.get('clans', [])
    out = ['Clans from outside our family that BNSN covers, added by Dave. They are not BashNation family clans.',
           'Chances are estimates unless they say FINAL. Live scores can still change. Player numbers count finished wars only.', *notes]
    if covered and not clans:
        out.append('No clans are added right now.')
    parts, waiting, told = [], [], {}
    for clan in clans:
        name = clean(clan.get('name'))
        try:
            group = groups.get(clan.get('group_id'))
            lines = (cwl(clan, group, outlook.get(clan['group_id']), told) + players(people.get(clan['tag']), group['season'])) if group else []
        except BROKEN as error:
            group, lines = None, [f'WARNING: the CWL of this clan could not be written ({type(error).__name__}).']
        if not lines:
            if clan.get('state') == 'collecting':
                lines = ['CWL: the group is known, and Core is still collecting its wars.']
            else:
                waiting.append(name)
        try:
            lines = lines + regular(watch.get(clan.get('tag')))
        except BROKEN as error:
            lines = lines + [f'WARNING: the regular wars of this clan could not be written ({type(error).__name__}).']
        if lines:
            parts.append((0 if group else 1, ['', f"--- {name} | {clan.get('league') or 'league not known'} now ---", *lines]))
    for _, lines in sorted(parts, key=lambda item: item[0]):        # clans with a CWL group first
        out += lines
    if waiting:
        out += ['', 'No CWL group seen yet this season: ' + ', '.join(waiting) + '.']
    return out


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    print('\n'.join(report()))
