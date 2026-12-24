"""Adds proven results, bases cleared and honest repeat-triple wording to newsroom stories.

Uses the live Unified War Intelligence engine in the player-war app, so the website,
the reports and Discord agree. If the engine cannot prove something, nothing is said.
"""
import importlib.util
import sys
from functools import lru_cache
from pathlib import Path

ENGINE = Path('/opt/bnsn-player-war/war_intelligence.py')


@lru_cache(maxsize=1)
def engine():
    spec = importlib.util.spec_from_file_location('unified_war_engine', ENGINE)
    module = importlib.util.module_from_spec(spec)
    was, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = was
    return module


def bases(n):
    return f"{n} {'base' if n == 1 else 'bases'}"


def stars(n):
    return f"{n} {'Star' if n == 1 else 'Stars'}"


def certain(outcome, own, enemy):
    """(headline, narrative) for a result no remaining attack can change, or None."""
    state, limit = outcome['state'], outcome['mathematical_bounds']
    if state == 'DRAW_LOCKED':
        return ('This war will end in a draw', f"{own} and {enemy} are level on Stars and destruction at "
                f"{stars(outcome['score']['own']['stars'])} each, and no remaining attack can change the result.")
    if state not in ('WIN_LOCKED', 'LOSS_LOCKED'):
        return None
    winner, loser, low, high = ((own, enemy, 'own_lower', 'opponent_upper') if state == 'WIN_LOCKED'
                                else (enemy, own, 'opponent_lower', 'own_upper'))
    have, most = limit[low]['stars'], limit[high]['stars']
    why = (f"{loser} can finish with at most {stars(most)}, and {winner} already has {have}." if have > most else
           f"{loser} can still match {winner}'s {stars(have)}, but cannot match its destruction.")
    return f'{winner} has secured the win!', why


def improve(stories, war, kind, clan_tag):
    """Return the stories with wording corrected and proven facts added."""
    out = []
    for story in stories:
        facts = story['evidence']
        if story['category'] == 'perfect_attack' and facts.get('new_stars') == 0:
            story = dict(story, priority=30, headline=f"{facts['player']} three-stars a cleared base",
                         narrative=f"{facts['player']} three-starred a base that was already cleared, "
                                   'so the score did not change.')
        out.append(story)
    outcome = engine().war_outcome(war, clan_tag, war_type='CWL' if kind == 'CWL' else 'REGULAR')
    if not outcome['evidence_complete']:
        return out
    clan, other = war['clan'], war['opponent']
    if clan['tag'] != clan_tag:
        clan, other = other, clan
    own, enemy = clan['name'], other['name']
    size, sides, final = outcome['war_size'], outcome['sides'], outcome['is_final']
    if outcome['current_leader'] and outcome['lead_basis'] == 'destruction' and not final:
        leader = own if outcome['current_leader'] == 'OWN' else enemy
        out = [dict(s, narrative=s['narrative'] + f' The clans are level on Stars, and {leader} leads on destruction.')
               if s['category'] == 'battle_status' else s for s in out]
    proven = certain(outcome, own, enemy)
    if proven:
        out.append(dict(key='certain-' + outcome['state'].lower(), category='result_certain', priority=110,
                        headline=proven[0], narrative=proven[1],
                        evidence=dict(outcome_state=outcome['state'], bounds=outcome['mathematical_bounds'])))
    ours, theirs = (sides[k]['unique_bases_cleared'] for k in ('own', 'opponent'))
    if ours or theirs:
        everything = f'all {bases(size)}' if ours == size else f'{ours} of {bases(size)}'
        out.append(dict(key='final-bases' if final else f'bases-{ours}-{theirs}', category='bases_cleared',
                        priority=70 if final else 50,
                        headline=f'{own} clears every base!' if ours == size else 'Bases cleared',
                        narrative=f"{own} {'cleared' if final else 'has cleared'} {everything}. "
                                  f"{enemy} {'cleared' if final else 'has cleared'} {theirs}.",
                        evidence=dict(sides=sides, war_size=size)))
    return out
