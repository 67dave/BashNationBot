import unittest,json,tempfile
from pathlib import Path
import archive,bridge
class Bridge(unittest.TestCase):
 def setUp(self):
    self.t=tempfile.TemporaryDirectory(); self.p=Path(self.t.name); self.path=self.p/'test.db'; self.db=archive.connect(self.path,True)
 def tearDown(self): self.db.close(); self.t.cleanup()
 def q(self,op,**kw): return json.loads(bridge.run(self.path,json.dumps(dict(schema_version=1,operation=op,**kw)).encode()))['result']
 def register(self,eid): archive.register(self.db,eid,'Test title','UNKNOWN',None,None,'private actor')
 def test_empty(self): self.assertEqual(self.q('summary')['episode_count'],0)
 def test_pagination(self):
    for eid in ('a','b','c'): self.register(eid)
    r=self.q('list_episodes',limit=2); self.assertEqual(r['next_after'],'b'); self.assertEqual([e['episode_id'] for e in self.q('list_episodes',after='b')['episodes']],['c'])
 def test_pending_private(self):
    self.register('a'); e=self.q('episode',episode_id='a')['episode']; self.assertEqual(e['recognition_status'],'PENDING'); self.assertEqual(e['distribution_status'],'PRIVATE_ONLY'); self.assertNotIn('actor',e)
 def test_legacy(self):
    self.db.execute("INSERT INTO episodes VALUES('a','old')"); self.db.execute("INSERT INTO legacy_sources VALUES('x','x',X'00','now')"); self.db.execute("INSERT INTO legacy_rows VALUES('x','1','{\"status\":\"aired\"}')"); self.db.commit(); self.assertEqual(self.q('summary')['historical_reported_status_counts'],{'reported_aired':1}); self.assertEqual(self.q('recognition',episode_id='a')['occurrences'],[])
 def test_missing(self): self.assertEqual(self.q('episode',episode_id='missing')['match_status'],'NOT_FOUND')
 def test_no_write(self):
    self.register('a'); before=self.path.read_bytes(); self.q('summary'); self.q('list_episodes'); self.assertEqual(before,self.path.read_bytes())
 def test_reject(self):
    for q in [b'{"schema_version":1,"operation":"commit"}',b'{"schema_version":1,"operation":"summary","sql":"SELECT 1"}',b'{"schema_version":1,"schema_version":1,"operation":"summary"}',b'{"schema_version":1,"operation":"episode","episode_id":"../x"}',b'{"schema_version":1,"operation":"list_episodes","limit":51}',b'{"schema_version":true,"operation":"summary"}']:
        with self.assertRaises(ValueError): bridge.run(self.path,q)
 def test_reviewed(self):
    m=json.loads(Path('example.synthetic.json').read_text()); m.update(episode_id='TEST_ONLY',publication_status='PUBLISHED',published_at='2020-01-01T00:00:00Z',publication_evidence='private proof',review_status='REVIEWED',review_basis='private review'); script=self.p/'synthetic.md'; script.write_text('private text'); pdf=self.p/'synthetic.pdf'; pdf.write_bytes(b'%PDF-1.4\n%%EOF\n'); man=self.p/'manifest.json'
    for k,p in [('script',script),('as_aired_pdf',pdf)]: m[k]['sha256']=archive.sha(p.read_bytes())
    man.write_text(json.dumps(m)); archive.bundle(self.db,man,script,pdf,'private actor'); e=self.q('episode',episode_id='TEST_ONLY')['episode']; self.assertTrue(all(e['artifact_presence'].values())); r=self.q('recognition',episode_id='TEST_ONLY'); self.assertEqual(len(r['occurrences']),1); self.assertIsNone(r['occurrences'][0]['player_tag']); self.assertNotIn('private proof',json.dumps(r)); self.assertNotIn('private text',json.dumps(e))
if __name__=='__main__': unittest.main()
