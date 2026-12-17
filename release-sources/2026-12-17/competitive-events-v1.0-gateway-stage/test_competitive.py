import unittest,sqlite3,copy
from datetime import datetime,timezone
from test_unified import fixture
from index_stage import project,HOME,DDL
from live_stage import candidates,collect
from ledger import initialize,encode
from competitive import freshness
class Competitive(unittest.TestCase):
    def live(self):
        w=fixture();w['state']='inWar';return project(w,HOME,'2026-12-01T12:00:00Z')
    def test_perfect_not_victory(self):
        r=self.live();b=r['competitive_bounds'];self.assertFalse(b['victory_secured']);self.assertFalse(b['draw_secured']);self.assertFalse(b['own_remaining_attacks_can_change_outcome']);self.assertTrue(b['opponent_remaining_attacks_can_change_outcome']);self.assertEqual(r['completion_attack']['net_stars'],1)
    def test_final(self):
        r=project(fixture(),HOME,'2026-12-02T01:00:00Z');self.assertEqual(r['competitive_bounds']['final_result'],'victory');self.assertTrue(r['competitive_bounds']['victory_secured']);self.assertEqual(len(candidates(r)),5)
    def test_draw(self):
        w=fixture();w['state']='inWar';w['opponent']['members'][0]['attacks'][0].update(stars=3,destructionPercentage=100);w['opponent'].update(stars=3,destructionPercentage=100);r=project(w,HOME,'2026-12-01T12:00:00Z');self.assertTrue(r['competitive_bounds']['draw_secured'])
    def test_destruction_tiebreak(self):
        w=fixture();w['clan']['members'][0]['attacks'][1].update(stars=2,destructionPercentage=95);w['clan'].update(stars=2,destructionPercentage=95);r=project(w,HOME,'2026-12-02T01:00:00Z');self.assertEqual(r['competitive_bounds']['final_result'],'victory')
    def test_loss(self):
        w=fixture();w['state']='inWar';w['clan']['members'][0]['attacks'][1].update(stars=2,destructionPercentage=95);w['clan'].update(stars=2,destructionPercentage=95);w['opponent']['members'][0]['attacks'][0].update(stars=3,destructionPercentage=100);w['opponent'].update(stars=3,destructionPercentage=100);r=project(w,HOME,'2026-12-01T12:00:00Z');self.assertTrue(r['competitive_bounds']['loss_unavoidable'])
    def test_freshness(self):
        r=self.live();self.assertEqual(freshness(r,datetime(2026,12,1,12,5,tzinfo=timezone.utc)),'fresh_observation_only');self.assertEqual(freshness(r,datetime(2026,12,2,tzinfo=timezone.utc)),'stale');self.assertEqual(freshness(r,healthy_scan=False),'unknown')
    def test_events(self):
        r=self.live();es=candidates(r);self.assertEqual(len(es),2);self.assertTrue(all(not e['delivery_eligible'] for e in es));self.assertTrue(all(e['actual_event_time'] is None for e in es))
    def test_persistence(self):
        r=self.live();db=sqlite3.connect(':memory:');db.executescript(DDL);initialize(db);db.execute('INSERT INTO evidence VALUES(?,?,?,?)',(r['war_id'],r['observed_at'],'a',encode(r)));db.commit();self.assertEqual(collect(db,{'wars':[r]})['inserted'],2);self.assertEqual(collect(db,{'wars':[r]})['inserted'],0);db.close()
