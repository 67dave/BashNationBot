"""Exercise the real summary function with fixture dependencies and compare every preexisting field."""
import copy, hashlib, importlib.machinery, importlib.util, sys, types, unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from test_website_outcome import sample, TAG

HERE=Path(__file__).resolve().parent
ADDITIONS={'final_rank','outcome','next_league','next_league_display_name','season_outcome'}
HEALTH=('scoring_valid','qualification_rules_valid','qualification_event_eligible')

def load(name,path):
    loader=importlib.machinery.SourceFileLoader(name,str(path))
    spec=importlib.util.spec_from_loader(name,loader)
    m=importlib.util.module_from_spec(spec); loader.exec_module(m)
    m.utcnow=lambda:datetime(2026,12,18,tzinfo=timezone.utc)
    m.event_history=lambda season:{'available':False,'events':[],'states':[]}
    return m

class BaselineParity(unittest.TestCase):
    def test_exact_production_source_and_additive_diff(self):
        base=(HERE/'bnsn_intelligence.baseline').read_text()
        self.assertEqual(hashlib.sha256(base.encode()).hexdigest(),
                         '9531eef9f70b719e200ed6db6f8542da4df27c79558f410f58dbbd642ce85275')
        cand=(HERE/'bnsn_intelligence.candidate.py').read_text()
        restored=cand.replace('from cwl_season_outcome import extend_payload\n','').replace('VERSION = "0.19K-E2"','VERSION = "0.19K-E1"').replace('    return extend_payload({\n','    return {\n').replace('        "qualification_ledger": ledger\n    })','        "qualification_ledger": ledger\n    }')
        self.assertEqual(restored,base)
    def compare(self, present, invalid_event=False):
        c=sample()
        c.update(data_valid=True,qualification_rules_valid=True,first_place={'status':'CLINCHED'},
                 relegation_safety={'status':'CLINCHED'},finalized_points=100,live_battle_stars=0,
                 secured_live_bonus=0,effective_points=100,maximum_points=100,projected_points=100)
        group={'tracked':[TAG],'teams':{TAG:{}}}
        historical=c['finalized_round_standings']
        race=types.SimpleNamespace(CLANS={TAG:('Fixture',)},collect=lambda s:[group] if present else [])
        paths=types.SimpleNamespace(summarize=lambda g,t:copy.deepcopy(c))
        final=types.SimpleNamespace(collect=lambda s:[historical] if present else [])
        events=types.SimpleNamespace(validate=lambda c,now:'fixture invalid' if invalid_event else None)
        with patch.dict(sys.modules,{'cwl_race_intelligence':race,'cwl_qualification_paths':paths,
                                     'cwl_finalized_standings':final,'cwl_qualification_events':events}):
            baseline=load('fixture_baseline',HERE/'bnsn_intelligence.baseline')
            candidate=load('fixture_candidate',HERE/'bnsn_intelligence.candidate.py')
            old=baseline.collect('2026-12')
            new=candidate.collect('2026-12')
        self.assertEqual(new['interface_version'],'0.19K-E2')
        self.assertTrue(ADDITIONS<=new['clans'][TAG].keys())
        for key in ADDITIONS: del new['clans'][TAG][key]
        new['interface_version']=old['interface_version']
        self.assertEqual(new,old)
        for field in HEALTH: self.assertIn(field,new)
        return old
    def test_valid_group(self):
        p=self.compare(True)
        self.assertTrue(all(p[k] for k in HEALTH))
    def test_missing_group(self):
        p=self.compare(False)
        self.assertFalse(any(p[k] for k in HEALTH))
    def test_validation_failure(self):
        p=self.compare(True,True)
        self.assertFalse(p['scoring_valid'])
        self.assertFalse(p['qualification_event_eligible'])
