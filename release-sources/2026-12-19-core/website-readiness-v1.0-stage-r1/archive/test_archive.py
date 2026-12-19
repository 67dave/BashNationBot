import unittest,tempfile,json,copy
from pathlib import Path
import archive as a

class Tests(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory(); self.p=Path(self.tmp.name); self.db=a.connect(self.p/'test.db',True)
    self.m=json.loads(Path('example.synthetic.json').read_text()); self.m.update(episode_id='TEST_ONLY',publication_status='PUBLISHED',published_at='2020-01-01T00:00:00Z',publication_evidence='synthetic fixture',review_status='REVIEWED',review_basis='synthetic fixture')
    self.script=self.p/'synthetic.md'; self.script.write_text('test script'); self.pdf=self.p/'synthetic.pdf'; self.pdf.write_bytes(b'%PDF-1.4\n%%EOF\n'); self.man=self.p/'manifest.json'
    for key,p in [('script',self.script),('as_aired_pdf',self.pdf)]: self.m[key]['sha256']=a.sha(p.read_bytes())
 def tearDown(self): self.db.close(); self.tmp.cleanup()
 def commit(self): self.man.write_text(json.dumps(self.m)); return a.bundle(self.db,self.man,self.script,self.pdf,'test operator')
 def test_commit_retry_revision(self):
    h=self.commit(); self.assertEqual(self.commit(),'UNCHANGED'); self.m.update(revision=2,supersedes_sha256=h); self.m['stories'][0]['recognitions'][0]['player_tag']='#ABC123'; self.commit(); r=a.report(self.db); self.assertEqual(len(r['reviewed_tagged_occurrences']),1); self.assertFalse(r['reviewed_unresolved_occurrences']); self.assertEqual(self.db.execute('select count(*) from archive_revisions').fetchone()[0],2)
 def test_revision_conflict(self):
    self.commit(); self.m['title']='changed'; self.assertRaises(ValueError,self.commit)
 def test_hash(self):
    self.pdf.write_bytes(b'%PDF-1.4\nchanged\n%%EOF\n'); self.assertRaises(ValueError,self.commit); self.assertFalse(a.report(self.db)['episodes'])
 def test_pending(self):
    a.register(self.db,'pending','Pending','PUBLISHED','2020-01-01T00:00:00Z','fixture','test'); self.assertEqual(a.report(self.db)['episodes'][0]['recognition_status'],'PENDING'); self.m['review_status']='PENDING'; self.assertRaises(ValueError,self.commit)
 def test_unknown(self):
    self.commit(); r=a.report(self.db); self.assertEqual(len(r['reviewed_unresolved_occurrences']),1); self.assertFalse(r['reviewed_tagged_occurrences'])
 def test_counts(self):
    self.m['stories'][0]['story_subject_count']=2; self.assertRaises(ValueError,self.commit)
 def test_shared_replay(self):
    s=self.m['stories'][0]; s['story_subject_count']=2; s['anonymous_subject_count']=1; self.assertRaises(ValueError,self.commit)
 def test_bad_evidence(self):
    self.m['stories'][0]['recognitions'][0]['evidence_ids']=['missing']; self.assertRaises(ValueError,self.commit)
 def test_gap(self):
    self.m['segments'][0]['start_ms']=1; self.assertRaises(ValueError,self.commit)
 def test_duplicate_json(self): self.assertRaises(ValueError,a.parse,b'{"a":1,"a":2}')
 def test_wrong_prior(self):
    self.commit(); self.m.update(revision=2,supersedes_sha256='a'*64); self.assertRaises(ValueError,self.commit)
 def test_no_public(self):
    self.commit(); self.assertEqual(a.report(self.db)['episodes'][0]['distribution_status'],'PRIVATE_ONLY')
 def test_dual(self):
    s=self.m['stories'][0]; r=s['recognitions'][0]; r['individual_replay']=False; r['attributes']['offensive_replay']=False; q=copy.deepcopy(r); q['subject_id']='subject2'; s['recognitions'].append(q); s['story_subject_count']=2; self.m['segments'][0]['segment_subject_count']=2; self.commit(); self.assertEqual(len(a.report(self.db)['reviewed_unresolved_occurrences']),2)
 def test_preserve_legacy(self):
    self.db.execute('insert into legacy_sources values(?,?,?,?)',('x','x',b'abc','now')); self.db.execute('insert into legacy_rows values(?,?,?)',('x','1','{"status":"aired"}')); self.db.commit(); self.commit(); self.assertEqual(a.report(self.db)['historical_unreconciled']['rows'],1)
if __name__=='__main__': unittest.main()
