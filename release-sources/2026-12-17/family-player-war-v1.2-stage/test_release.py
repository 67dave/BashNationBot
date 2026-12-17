import unittest,tempfile,json,sqlite3,io,contextlib
from pathlib import Path
from datetime import datetime,timezone
from test_unified import fixture
from regular_history import history,player_history,HOME
from regular_report import render
from player_war_gateway import decode
class Release(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.p=Path(self.tmp.name); self.db=self.p/'db'; c=sqlite3.connect(self.db);c.execute('CREATE TABLE wars(war_id,raw_json,updated_at,end_time)');c.commit();c.close();(self.p/'observations').mkdir()
 def save(self,war,when,n):
    (self.p/'observations'/f'{HOME[1:]}-{n}.json').write_text(json.dumps(dict(clan_tag=HOME,raw=war,observed_at=when)))
 def load(self,**kw):return history(self.db,self.p,(HOME,),**kw)
 def test_period_old_final_not_new(self):
    w=fixture();self.save(w,'2026-12-02T00:01:00+00:00',1);self.save(w,'2026-12-04T00:00:00+00:00',2)
    self.assertEqual(self.load(cutoff=datetime(2026,12,3,tzinfo=timezone.utc))['wars'],[])
 def test_period_carryover(self):
    w=fixture();w['state']='inWar';self.save(w,'2026-12-01T01:00:00+00:00',1)
    r=self.load(cutoff=datetime(2026,12,1,2,tzinfo=timezone.utc))['wars'][0];self.assertEqual(r['status'],'observed_not_validated');self.assertNotIn('analysis',r)
 def test_asof(self):
    w=fixture();self.save(w,'2026-12-02T00:01:00+00:00',1);self.assertEqual(self.load(now=datetime(2026,12,1,tzinfo=timezone.utc))['wars'],[])
 def test_period_new_final(self):
    self.save(fixture(),'2026-12-02T00:01:00+00:00',1);r=self.load(cutoff=datetime(2026,12,1,tzinfo=timezone.utc))['wars'][0];self.assertEqual(r['period_classification'],'newly_completed');self.assertEqual(r['status'],'validated_final')
 def test_report(self):
    self.save(fixture(),'2026-12-02T00:01:00+00:00',1);out=io.StringIO()
    with contextlib.redirect_stdout(out):render(self.load())
    self.assertIn('score_before',out.getvalue());self.assertIn('Archived-only partial',out.getvalue())
 def test_player_metrics(self):
    self.save(fixture(),'2026-12-02T00:01:00+00:00',1);p=player_history(self.db,'2026-12','#AAA',directory=self.p)['players'][0];self.assertEqual(p['higher_th_triples'],1);self.assertEqual(p['average_destruction'],90);self.assertEqual(p['defenses_received'],1)

 def test_large_repeated_snapshot_scan(self):
    w=fixture();w['state']='inWar';w['padding']='x'*200000
    for n in range(75):self.save(w,'2026-12-01T01:00:00+00:00',n)
    self.save(fixture(),'2026-12-02T00:01:00+00:00',100)
    self.assertEqual(self.load()['wars'][0]['status'],'validated_final')
 def test_duplicate_final_first_observation(self):
    self.save(fixture(),'2026-12-02T00:01:00+00:00',1)
    self.save(fixture(),'2026-12-04T00:00:00+00:00',2)
    r=self.load()['wars'][0];self.assertEqual(r['first_final_observed'],'2026-12-02T00:01:00+00:00');self.assertEqual(r['observed_at'],'2026-12-04T00:00:00+00:00')
 def test_scan_limit(self):
    from unittest.mock import patch
    self.save(fixture(),'2026-12-02T00:01:00+00:00',1)
    with patch('regular_history.SCAN_BYTES',1),self.assertRaisesRegex(RuntimeError,'scan byte budget'):self.load()
 def test_retained_limit(self):
    from unittest.mock import patch
    self.save(fixture(),'2026-12-02T00:01:00+00:00',1)
    with patch('regular_history.RETAIN_BYTES',1),self.assertRaisesRegex(RuntimeError,'retained payload budget'):self.load()
 def test_deadline_limit(self):
    from unittest.mock import patch
    with patch('regular_history.DEADLINE_SECONDS',0),self.assertRaisesRegex(RuntimeError,'execution deadline'):history(self.db,self.p,('#FAMILYCLAN_2',))
