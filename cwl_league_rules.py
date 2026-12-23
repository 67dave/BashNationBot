"""Isolated CWL rules foundation. No collection, writes, or consumer integration."""
import re
from dataclasses import dataclass

VERSION = '1.0'
DECEMBER = '2026-12'
JANUARY = '2027-01'
# Seasons whose slot table has been reviewed. Review each new season before adding it.
REVIEWED = (DECEMBER, JANUARY)
LEGACY = tuple(f'{tier} {rank}' for tier in ('Bronze','Silver','Gold','Crystal','Master','Champion') for rank in ('III','II','I'))
EXPANDED = LEGACY + ('Titan III','Titan II','Titan I','Legend')
# December 2026 published game table; not a blanket future-season default.
SLOTS = {name: (2,2) for name in EXPANDED}
for name in ('Titan III','Titan II','Titan I','Champion I','Champion II','Champion III','Master I'):
    SLOTS[name] = (1,2)
SLOTS.update({'Legend':(0,2),'Silver III':(2,1),'Bronze I':(3,1),'Bronze II':(3,1),'Bronze III':(3,0)})

class UnverifiedRules(ValueError): pass

def hierarchy(season):
    if not isinstance(season,str) or not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])',season):
        raise ValueError('Expected YYYY-MM')
    if not '2018-10' <= season <= REVIEWED[-1]:
        raise UnverifiedRules('Hierarchy outside supported historical window')
    return LEGACY if season < '2026-05' else EXPANDED

def normalize_league(name):
    if not isinstance(name,str): raise ValueError('League name required')
    clean = ' '.join(name.split()).lower().replace(' league','')
    for league in EXPANDED:
        if league.lower() == clean: return league
    raise ValueError('Unknown CWL league')

@dataclass(frozen=True)
class Rules:
    season: str
    league: str
    group_size: int
    promotion_slots: int
    relegation_slots: int
    promotion_target: str | None
    relegation_target: str | None
    evidence: str
    @property
    def safety_rank(self):
        return self.group_size-self.relegation_slots if self.relegation_slots else None
    @property
    def first_place(self): return 1

def get_rules(season, league, group_size=8):
    ladder = hierarchy(season)
    league = normalize_league(league)
    if league not in ladder: raise UnverifiedRules('League not present in season')
    if season not in REVIEWED: raise UnverifiedRules('Slot table not yet verified for season')
    if type(group_size) is not int or group_size not in (6,8): raise UnverifiedRules('Unsupported group size')
    up, down = SLOTS[league]
    evidence = 'December published standard-group table (corroborated, not official full matrix)'
    if group_size == 6:
        if league != 'Champion I': raise UnverifiedRules('Shortened-group rule not yet empirically validated for this league')
        down = 0
        evidence = 'December Mad RaM six-clan group: all six observed transitions match'
    if season == JANUARY:
        evidence = 'December table kept for January 2027: Supercell October 2026 notice sets the higher leagues, no later CWL change found December 23. ' + evidence
    i = ladder.index(league)
    return Rules(season,league,group_size,up,down,ladder[i+1] if up else None,ladder[i-1] if down else None,evidence)

def expected_transition(rules, rank, *, finalized, boundary_tie=False):
    if not finalized or boundary_tie: raise UnverifiedRules('Final unique boundary required')
    if type(rank) is not int or not 1 <= rank <= rules.group_size: raise ValueError('Invalid rank')
    if rank <= rules.promotion_slots: return rules.promotion_target
    if rank > rules.group_size-rules.relegation_slots: return rules.relegation_target
    return rules.league
