import unittest,json,sqlite3
from copy import deepcopy
from ledger import *
from reference_audit import run
A=list(CLANS)[0]
def hit(stars=3,net=3,ath=15,dth=17,duration=40):
    return dict(stars=stars,new_stars=net,attacker_th=ath,defender_th=dth,duration=duration)
def fixture(perfect=True,rename=False):
    sources=[]
    for c in CLANS:
        for kind in KINDS:
            present=[]
            if c==A:
                for i in range(3):
                    off=[hit()] if kind=='CWL' else [hit(),hit(net=3) if perfect else hit(2,2)]
                    if kind=='CWL':
                        r=dict(war_id='#WAR'+str(i),round=i+1,lineup_state='present',attacks=off,defenses=[hit(2,2)])
                    else:
                        r=dict(start_time=f'2026-12-{12+i:02}T00:00:00+00:00',end_time=f'2026-12-{13+i:02}T00:00:00+00:00',offense=off,defense=[hit(2,2),hit(1,0)])
                    r.update(opportunities=1 if kind=='CWL' else 2,attacks_used=len(off),missed_attacks=0,opponent_tag='#OPP',opponent_name='Synthetic',observed_at='2026-12-19T00:00:00+00:00')
                    present.append(r)
            # Family scope includes unavailable scopes, not made-up players.
            src=dict(clan_tag=c,war_type=kind,coverage='PARTIAL' if c==A else 'UNAVAILABLE',validated_finalized_wars=len(present),warnings=[],players=[])
            if present:src['players']=[dict(player_tag='#PLAYER',observed_names=['Renamed' if rename else 'Test'],lineup_appearances=len(present),**{'rounds' if kind=='CWL' else 'wars':present})]
            sources.append(src)
    return json.loads(canonical(run(sources,'2026-12')))
class Ledger(unittest.TestCase):
    def setUp(self):self.a=fixture();self.db=sqlite3.connect(':memory:')
    def tearDown(self):self.db.close()
    def test_audit(self):self.assertTrue(validate(self.a))
    def test_rules(self):
        c=discover(self.a);counts=Counter(x['material']['kind'] for x in c)
        for k in ('ironclad_attendance','perfect_offense','maximum_efficiency','giant_slayer','fortress','unbreached_fortress','double_triple_specialist','dual_format_perfection','all_rounder'):
            self.assertEqual(counts[k],1)
        self.assertEqual(counts['regular_double_triple'],3)
        self.assertEqual(counts['cwl_perfect_attack'],3)
        self.assertEqual(counts['multi_attack_hold'],3)
        self.assertEqual(counts['six_net_star_regular_war'],3)
        self.assertEqual(counts['subminute_triple'],6)
    def test_distinct_ids(self):
        c=discover(self.a);self.assertEqual(len(c),len({x['candidate_id'] for x in c}))
    def test_replay(self):
        first=ingest(self.db,self.a,'a');second=ingest(self.db,self.a,'a')
        self.assertGreater(first['inserted'],0);self.assertEqual(second['inserted'],0);self.assertTrue(second['replayed'])
        self.assertEqual(self.db.execute('SELECT count(*) FROM candidate_revisions').fetchone()[0],first['inserted'])
    def test_renaming_not_duplicate(self):
        first=ingest(self.db,self.a,'a');second=ingest(self.db,fixture(rename=True),'b')
        self.assertEqual(second['inserted'],0);self.assertEqual(second['revised'],0);self.assertEqual(second['review_flags'],0)
    def test_changed_no_loss(self):
        first=ingest(self.db,self.a,'a')
        second=ingest(self.db,fixture(perfect=False),'b')
        self.assertGreater(second['revised'],0);self.assertGreater(second['review_flags'],0)
        self.assertGreaterEqual(self.db.execute('SELECT count(*) FROM candidate_revisions').fetchone()[0],first['inserted'])
        self.assertTrue(self.db.execute("SELECT 1 FROM review_flags WHERE reason='NOT_OBSERVED_IN_NEW_AUDIT_NO_RETRACTION'").fetchone())
    def test_bad_aggregate(self):
        a=deepcopy(self.a);a['players'][0]['combined']['triples']+=1
        with self.assertRaises(ValueError):validate(a)
    def test_duplicate_war(self):
        a=deepcopy(self.a);a['players'][0]['lineups'].append(a['players'][0]['lineups'][0])
        with self.assertRaises(ValueError):validate(a)
    def test_wrong_scope(self):
        a=deepcopy(self.a);a['coverage'].pop()
        with self.assertRaises(ValueError):validate(a)
    def test_bad_coverage(self):
        a=deepcopy(self.a);a['coverage'][0]['validated_finalized_wars']+=1
        with self.assertRaises(ValueError):validate(a)
    def test_no_delivery(self):
        self.assertTrue(all(x['state']=='UNREVIEWED_CANDIDATE' and x['delivery_eligible'] is False for x in discover(self.a)))
    def test_period_validation(self):
        a=deepcopy(self.a);a['season']='2027-01'
        with self.assertRaises(ValueError):validate(a)
    def test_no_automatic_grants(self):
        ingest(self.db,self.a,'a');tables={n for n, in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(tables,{'runs','candidate_revisions','observations','review_flags'})
    def test_perfect_threshold(self):
        a=fixture(False);k={x['material']['kind'] for x in discover(a)}
        self.assertNotIn('perfect_offense',k);self.assertNotIn('maximum_efficiency',k)
    def test_immutable_provenance(self):
        ingest(self.db,self.a,'a');self.assertFalse(self.db.execute('PRAGMA foreign_key_check').fetchall())
        self.assertEqual(self.db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
if __name__=='__main__':unittest.main()
