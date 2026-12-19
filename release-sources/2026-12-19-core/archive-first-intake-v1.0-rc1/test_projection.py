import unittest,tempfile,json,time,socket,os,threading
from pathlib import Path
import archive,projection,gateway
class Projection(unittest.TestCase):
 def setUp(self):
    self.t=tempfile.TemporaryDirectory(); self.p=Path(self.t.name); self.db=self.p/'db'; self.c=archive.connect(self.db,True); self.out=self.p/'metadata.json'
 def tearDown(self): self.c.close(); self.t.cleanup()
 def refresh(self): self.out.write_bytes(projection.build(self.db)); return gateway.load(self.out)
 def call(self,q,uid=None):
    a,b=socket.socketpair(); t=threading.Thread(target=gateway.serve,args=(a,os.getuid() if uid is None else uid,self.out)); t.start()
    with b:
        b.settimeout(5)
        if q is not None: b.sendall(q)
        f=b.makefile('rb'); r=json.loads(f.readline()); f.close()
    t.join(5); a.close(); return r
 def test_empty(self): self.assertEqual(self.refresh()['summary']['episode_count'],0)
 def test_private(self):
    archive.register(self.c,'a','Title','UNKNOWN',None,None,'secret actor'); before=self.db.read_bytes(); p=self.refresh(); self.assertEqual(before,self.db.read_bytes()); self.assertNotIn('secret actor',self.out.read_text()); self.assertEqual(gateway.query(p,{'operation':'episode','episode_id':'a'})['episode']['distribution_status'],'PRIVATE_ONLY')
 def test_pagination(self):
    for i in ('a','b','c'): archive.register(self.c,i,i,'UNKNOWN',None,None,'x')
    p=self.refresh(); self.assertEqual(gateway.query(p,{'operation':'list_episodes','limit':2})['next_after'],'b'); self.assertEqual(gateway.query(p,{'operation':'list_episodes','after':'b'})['episodes'][0]['episode_id'],'c')
 def test_stale(self):
    p=self.refresh(); p['generated_epoch']=time.time()-901; self.out.write_text(json.dumps(p)); self.assertEqual(self.call(b'{"schema_version":1,"operation":"summary"}\n')['error'],'QUERY_UNAVAILABLE')
 def test_peer(self): self.refresh(); self.assertEqual(self.call(None,os.getuid()+1)['error'],'UNAUTHORIZED')
 def test_request(self):
    self.refresh(); self.assertTrue(self.call(b'{"schema_version":1,"operation":"summary"}\n')['ok']); self.assertEqual(self.call(b'{"schema_version":1,"operation":"commit"}\n')['error'],'INVALID_REQUEST'); self.assertEqual(self.call(b'{"schema_version":1,"operation":"summary","sql":"x"}\n')['error'],'INVALID_REQUEST')
 def test_reviewed(self):
    m=json.loads(Path('example.synthetic.json').read_text()); m.update(episode_id='TEST_ONLY',publication_status='PUBLISHED',published_at='2020-01-01T00:00:00Z',publication_evidence='private proof',review_status='REVIEWED',review_basis='private review'); script=self.p/'synthetic.md'; script.write_text('private script'); pdf=self.p/'synthetic.pdf'; pdf.write_bytes(b'%PDF-1.4\n%%EOF\n'); man=self.p/'m.json'
    for k,p in [('script',script),('as_aired_pdf',pdf)]: m[k]['sha256']=archive.sha(p.read_bytes())
    man.write_text(json.dumps(m)); archive.bundle(self.c,man,script,pdf,'private actor'); p=self.refresh(); self.assertEqual(len(gateway.query(p,{'operation':'recognition','episode_id':'TEST_ONLY'})['occurrences']),1)
    for s in ('private proof','private review','private actor','private script'): self.assertNotIn(s,self.out.read_text())
 def test_bad_json(self):
    self.refresh(); self.assertEqual(self.call(b'{"schema_version":1,"schema_version":1,"operation":"summary"}\n')['error'],'INVALID_REQUEST')
 def test_missing(self): self.assertEqual(self.call(b'{"schema_version":1,"operation":"summary"}\n')['error'],'QUERY_UNAVAILABLE')
 def test_bounds(self):
    with self.assertRaises(ValueError): gateway.encode({'x':'x'*gateway.MAX_RESPONSE})
    with self.assertRaises(ValueError): gateway.request(b'x'*4097)
if __name__=='__main__': unittest.main()
