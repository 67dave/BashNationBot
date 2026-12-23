"""Live war status for the newsroom: is the result already certain?

Uses the shared Unified War Intelligence outcome bounds. Read-only.
"""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import newsroom_wars as nw
from unified_regular import stamp
from war_intelligence import war_outcome

LABELS = {'WIN_LOCKED': 'WIN CERTAIN', 'LOSS_LOCKED': 'LOSS CERTAIN', 'DRAW_LOCKED': 'DRAW CERTAIN', 'OPEN': 'STILL OPEN'}


def cwl_live(root, clan):
    """Newest unfinished CWL war for a clan, or None."""
    found = None
    for source in ('clan.db', 'special/bash_cwl.db'):
        path = Path(root) / source
        if not path.exists():
            continue
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
            db.execute('PRAGMA query_only=ON')
            for observed, raw in db.execute("SELECT observed_at,raw_json FROM family_wars WHERE state='inWar'"):
                war = json.loads(raw)
                if clan in ((war.get('clan') or {}).get('tag'), (war.get('opponent') or {}).get('tag')):
                    item = (stamp(observed), war)
                    if found is None or item[0] > found[0]:
                        found = item
    return found


def describe(kind, clan, observed, war, now):
    own, enemy = nw.oriented(war, clan)
    end = stamp(war['endTime'])
    us, them = nw.safe(own.get('name')), nw.safe(enemy.get('name'))
    lines = [f"{kind} | {us} {nw.safe(own.get('stars'))}-{nw.safe(enemy.get('stars'))} {them} | "
             f"{nw.safe(war.get('teamSize'))}v{nw.safe(war.get('teamSize'))} | ends {nw.eastern(war['endTime'])}"]
    if end <= now:
        return lines + ['STATUS: time is up; waiting for the final result.']
    outcome = war_outcome(war, clan, war_type=kind)
    state, bounds = outcome['state'], outcome['mathematical_bounds']
    if state not in LABELS or not bounds:
        return lines + [f"STATUS: UNKNOWN ({outcome['unknown_reason']}); do not call this war."]
    allowed = (1 if kind == 'CWL' else 2) * war['teamSize']
    lines.append('STATUS: ' + LABELS[state] + {'WIN_LOCKED': f' for {us}', 'LOSS_LOCKED': f' for {us}'}.get(state, ''))
    lines.append(f"Attacks left: {us} {allowed - own['attacks']}, {them} {allowed - enemy['attacks']} | Can still finish with: "
                 f"{us} {bounds['own_lower']['stars']} to {bounds['own_upper']['stars']}, "
                 f"{them} {bounds['opponent_lower']['stars']} to {bounds['opponent_upper']['stars']} stars")
    age = (now - observed).total_seconds() / 60
    lines.append(f'Checked {nw.eastern(observed.isoformat())}'
                 + (f' ({age:.0f} minutes before this report; an open war may have changed)' if age > 15 else ''))
    return lines


def show(clans, latest, root, now):
    print('===== LIVE WAR STATUS =====')
    print('CERTAIN means no remaining attack can change the result. It is not a final score.')
    for clan, name in clans.items():
        wars = []
        observation = latest.get(clan)
        if observation and observation[1].get('state') == 'inWar' and observation[1].get('attacksPerMember') == 2:
            wars.append(('REGULAR',) + tuple(observation))
        try:
            cwl = cwl_live(root, clan)
            if cwl:
                wars.append(('CWL',) + cwl)
        except (sqlite3.Error, ValueError, TypeError):
            print('\nCLAN:', name, clan, '\nWARNING: CWL status unavailable.')
        print('\nCLAN:', name, clan)
        if not wars:
            print('No war in progress at the latest observation.')
        for kind, observed, war in wars:
            try:
                print('\n'.join(describe(kind, clan, observed, war, now)))
            except (ValueError, KeyError, TypeError, AttributeError):
                print('STATUS: UNKNOWN; do not call this war.')
    print('===== END LIVE WAR STATUS =====')
