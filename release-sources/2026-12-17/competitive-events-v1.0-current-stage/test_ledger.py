import sqlite3,unittest
from ledger import initialize,ingest,page,append
from events import detect
from test_events import fixture
from regular_history import CLANS
class Ledger(unittest.TestCase):
 def setUp(self):
    self.db=sqlite3.connect(':memory:');initialize(self.db);w=fixture();w['clan_tag']=CLANS[0]
    for r in w['analysis']['timeline']:r['attacker_clan']=CLANS[0]
    self.events=detect(w);self.batch=dict(events=self.events,coverage='ARCHIVED_ONLY_PARTIAL',warnings=[],conflicting_event_ids=[])
 def tearDown(self):self.db.close()
 def test_idempotency(self):
    self.assertEqual(ingest(self.db,self.batch),2);self.assertEqual(ingest(self.db,self.batch),0)
 def test_independent_cursors(self):
    ingest(self.db,self.batch);a=page(self.db,CLANS[0],limit=1);self.assertTrue(a['has_more']);self.assertEqual(len(page(self.db,CLANS[0],a['next_cursor'])['events']),1);self.assertEqual(len(page(self.db,CLANS[0])['events']),2)
 def test_scope(self):
    ingest(self.db,self.batch);self.assertEqual(page(self.db,CLANS[1])['events'],[])
 def test_missing_not_retraction(self):
    ingest(self.db,self.batch);ingest(self.db,dict(self.batch,events=[]));self.assertEqual(len(page(self.db,CLANS[0])['events']),2)
 def test_conflict_atomic(self):
    ingest(self.db,self.batch);e=dict(self.events[0],player_name='Changed');self.assertRaises(ValueError,ingest,self.db,dict(self.batch,events=[e]));self.assertEqual(len(page(self.db,CLANS[0])['events']),2)
 def test_revision_primitive(self):
    ingest(self.db,self.batch);append(self.db,self.events[0],'retracted');r=page(self.db,CLANS[0])['events'][-1];self.assertEqual(r['revision'],2);self.assertEqual(r['ledger_status'],'retracted');self.assertFalse(r['delivery_eligible'])
 def test_limits(self):
    for after,limit in [(-1,1),(0,101),(True,1)]:self.assertRaises(ValueError,page,self.db,CLANS[0],after,limit)
if __name__=='__main__':unittest.main()
