import copy, tempfile, unittest
from pathlib import Path
from recognition_ledger import *
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db=connect(Path(self.tmp.name)/'test.db',True); self.addCleanup(self.db.close)
        p=Path(self.tmp.name)/'script.md'; p.write_text('Synthetic script')
        h=attach_script(self.db,'test','Test episode',p)['script_sha256']
        a={k:None for k in ATTRS}; a.update(featured=True,offensive_replay=True)
        self.m={'schema_version':1,'season':'2020-01','episode_id':'test','revision':1,'status':'PUBLISHED_REVIEWED','published_at':'2020-01-01T00:00:00+00:00','reviewer':'test','review_basis':'synthetic','script_sha256':h,'stories':[{'story_id':'one','segment':'Featured Replays','story_subject_count':1,'recognitions':[{'player_tag':'#ABC123','player_name':'Example','status':'AIRED','attributes':a,'individual_replay':True}]}]}
    def test_legacy(self):
        p=Path(self.tmp.name)/'synthetic_legacy.csv'; p.write_text('season,clan,player,player_tag,round,coverage_type,status,details\n2020-01,Example,Example,,1,example,aired,test\n2020-01,Example,Example,,1,example,not aired,test\n2020-01,Example,Example,,1,example,candidate,test\n'); legacy(self.db,p); legacy(self.db,p)
        r=report(self.db); self.assertEqual(r['historical_unreconciled']['rows'],3); self.assertEqual(r['historical_unreconciled']['reported_aired'],1); self.assertEqual(r['reviewed_aired_occurrences'],[])
    def test_retry(self):
        commit(self.db,self.m); self.assertEqual(commit(self.db,self.m),'UNCHANGED'); self.assertEqual(len(report(self.db)['reviewed_aired_occurrences']),1)
    def test_pending(self): self.assertEqual(report(self.db)['episodes'][0]['recognition_status'],'PENDING_REVIEW')
    def test_correction(self):
        h=commit(self.db,self.m); m=copy.deepcopy(self.m); m.update(revision=2,supersedes_sha256=h); m['stories'][0]['recognitions'][0]['status']='NOT_AIRED'; commit(self.db,m); self.assertEqual(report(self.db)['reviewed_aired_occurrences'],[]); self.assertEqual(self.db.execute('SELECT COUNT(*) FROM manifests').fetchone()[0],2)
    def test_conflict(self):
        commit(self.db,self.m); self.m['reviewer']='other'; self.assertRaises(ValueError,commit,self.db,self.m)
    def test_shared_replay_rejected(self):
        self.m['stories'][0]['story_subject_count']=2; self.assertRaises(ValueError,commit,self.db,self.m)
    def test_dual_feature(self):
        s=self.m['stories'][0]; s['story_subject_count']=2; s['segment']='Clan Pulse'; s['segment_subject_count']=12; r=s['recognitions'][0]; r['individual_replay']=False; r['attributes']['offensive_replay']=False; other=copy.deepcopy(r); other['player_tag']='#DEF456'; s['recognitions'].append(other); commit(self.db,self.m); out=report(self.db)['reviewed_aired_occurrences']; self.assertEqual([r['story_subject_count'] for r in out],[2,2]); self.assertEqual([r['segment_subject_count'] for r in out],[12,12])
    def test_script_bytes(self):
        self.assertEqual(self.db.execute('SELECT content FROM scripts').fetchone()[0],b'Synthetic script')
    def test_unknown_script(self):
        self.m['script_sha256']='unknown'; self.assertRaises(ValueError,commit,self.db,self.m)
    def test_unreviewed(self):
        self.m['status']='DRAFT'; self.assertRaises(ValueError,commit,self.db,self.m)
if __name__=='__main__': unittest.main()
