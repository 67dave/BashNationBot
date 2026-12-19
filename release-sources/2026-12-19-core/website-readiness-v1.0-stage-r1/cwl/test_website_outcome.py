import copy, unittest
from cwl_season_outcome import extend_payload, extend_summary
from test_season_readiness import group, info, TAG

def sample(rank=1, size=8):
    g=group(size,rank)
    g.update(group_id='abc',source_database='clan.db')
    return dict(clan_tag=TAG,league_rules=info(size),
                source_evidence=dict(group_id='abc',database='clan.db'),
                finalized_round_standings=g, promotion={'status':'CLINCHED'},
                season_finalized=True)

class OutcomeTests(unittest.TestCase):
    def test_promote_and_preserve(self):
        c=sample(); p=dict(schema_version=1,visibility='PRIVATE_BACKEND',season='2026-12',clans={TAG:c})
        original=copy.deepcopy(p); result=extend_payload(p)
        self.assertEqual(p,original)
        e=result['clans'][TAG]
        self.assertEqual((e['final_rank'],e['outcome'],e['next_league']),(1,'PROMOTED','Titan III'))
        self.assertFalse(e['season_outcome']['next_league_observed'])
        self.assertEqual({k:e[k] for k in c},c)
    def test_missing_january(self):
        c=dict(clan_tag=TAG,data_valid=False)
        a=extend_summary(c,'2027-01',TAG)
        self.assertEqual((a['final_rank'],a['outcome'],a['next_league']),(None,'UNKNOWN',None))
    def test_wrong_group(self):
        c=sample(); c['source_evidence']['group_id']='other'
        self.assertIsNone(extend_summary(c,'2026-12',TAG)['final_rank'])
    def test_wrong_database(self):
        c=sample(); c['source_evidence']['database']='other'
        self.assertIsNone(extend_summary(c,'2026-12',TAG)['final_rank'])
    def test_mismatched_season(self):
        self.assertIsNone(extend_summary(sample(),'2027-01',TAG)['final_rank'])
    def test_clan_scope(self):
        with self.assertRaises(ValueError): extend_summary(sample(),'2026-12','#OTHER')
    def test_partial(self):
        c=sample(); c['finalized_round_standings']['finalized_wars']-=1
        self.assertIsNone(extend_summary(c,'2026-12',TAG)['final_rank'])
    def test_final_rank_without_rules(self):
        c=sample(2); c['league_rules']={}
        a=extend_summary(c,'2026-12',TAG)
        self.assertEqual((a['final_rank'],a['outcome'],a['next_league']),(2,'UNKNOWN',None))
    def test_short_group_final(self):
        a=extend_summary(sample(6,6),'2026-12',TAG)
        self.assertEqual((a['final_rank'],a['outcome']),(6,'STAYED'))
