"""CWL season numbers of every player of every followed clan, for the Bonus Medal Helper.

Counts finished wars only, from what the collectors already stored. It never asks the game anything.
Core only counts: ranking the players and choosing who gets a bonus happens on the website, by the leader.

  python covered_cwl_players.py [--out FILE]
"""
import argparse
import json
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import covered_cwl as cwl
import cwl_outlook
from cwl_player_export import war_rows

OUT = Path('/var/lib/bnsn-cwl-players/covered-cwl-players.json')


def best_hit(war, enemy_side, tag):
    """The best attack against one player in one war: most Stars, then most destruction."""
    hits = [(h['stars'], h['destructionPercentage']) for m in war[enemy_side].get('members') or [] for h in m.get('attacks') or []
            if h.get('defenderTag') == tag]
    return max(hits, default=None), len(hits)


def season(clan_tag, wars):
    """(players, complete) for one clan. wars: (round, war as the game sent it), finished ones only."""
    players, complete = {}, True
    for _, war in sorted(wars, key=lambda item: item[0]):
        mine, enemy = ('clan', 'opponent') if war['clan']['tag'] == clan_tag else ('opponent', 'clan')
        rows, problems, _ = war_rows(war, None, datetime.now(timezone.utc))
        complete = complete and not problems
        for row in rows:
            if row['side'] != mine:
                continue
            p = players.setdefault(row['player_tag'], {
                'tag': row['player_tag'], 'name': None, 'town_hall': None, 'wars_in_lineup': 0, 'attacks_used': 0, 'attacks_missed': 0,
                'stars': 0, 'destruction': 0, 'average_destruction': None, 'three_stars': 0,
                'times_attacked': 0, 'wars_attacked': 0, 'stars_given_up': None, 'destruction_given_up': None})
            p['name'], p['town_hall'] = row['player_name'] or p['name'], row['town_hall'] or p['town_hall']
            p['wars_in_lineup'] += 1
            if row['attacks_used']:
                p['attacks_used'] += 1
                p['stars'] += row['stars']
                p['destruction'] += row['destruction']
                p['three_stars'] += row['stars'] == 3
            else:
                p['attacks_missed'] += 1
            best, times = best_hit(war, enemy, row['player_tag'])
            if best:
                p['times_attacked'] += times
                p['wars_attacked'] += 1
                p['stars_given_up'] = (p['stars_given_up'] or 0) + best[0]
                p['destruction_given_up'] = (p['destruction_given_up'] or 0) + best[1]
    for p in players.values():
        if p['attacks_used']:
            p['average_destruction'] = round(p['destruction'] / p['attacks_used'], 2)
    order = lambda p: (-p['stars'], p['attacks_missed'], -p['destruction'], p['tag'])
    return sorted(players.values(), key=order), complete


def stored_wars(group_id):
    for path in (cwl.DB, *cwl_outlook.FAMILY):
        if path.exists():
            with closing(cwl_outlook.read_only(path)) as db:
                rows = db.execute('SELECT round_number, state, raw_json FROM family_wars WHERE group_id=?', (group_id,)).fetchall()
            if rows:
                return [(r['round_number'], r['state'], json.loads(r['raw_json'])) for r in rows]
    return []


def payload():
    clans, groups, _ = cwl_outlook.followed()
    stored, out = {}, []
    for c in clans:
        item = {'tag': c['tag'], 'name': c['name'], 'followed_as': c['followed_as'], 'season': None, 'group_id': c['group_id'],
                'through_round': None, 'total_rounds': None, 'complete': False, 'players': []}
        try:
            if c['group_id']:
                g = groups[c['group_id']]
                if c['group_id'] not in stored:
                    stored[c['group_id']] = stored_wars(c['group_id'])
                own = [(n, war) for n, state, war in stored[c['group_id']] if state == 'warEnded' and c['tag'] in (war['clan']['tag'], war['opponent']['tag'])]
                through = max((n for n, _ in own), default=None)
                players, complete = season(c['tag'], own)
                item.update(season=g['season'], total_rounds=g['total_rounds'], through_round=through, players=players,
                            complete=complete and sorted(n for n, _ in own) == list(range(1, (through or 0) + 1)))
        except Exception as exc:                # one clan never stops the others
            print('Clan left out this time:', c['tag'], type(exc).__name__)
            item['group_id'] = None
        out.append(item)
    print(f"CWL players: {len(out)} clans, {sum(bool(x['players']) for x in out)} with finished wars, {sum(len(x['players']) for x in out)} players, "
          f"{sum(bool(x['players']) and not x['complete'] for x in out)} not complete")
    return {'schema_version': 1, 'kind': 'BNSN_COVERED_CWL_PLAYERS', 'generated_at': cwl.now(), 'clans': out}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    cwl_outlook.save(args.out, payload(), 0o640)
    print(f'Wrote {args.out.name}: {args.out.stat().st_size} bytes')
    return 0


if __name__ == '__main__':
    sys.exit(main())
