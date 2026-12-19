import json, tempfile, unittest, os
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import archive,intake

class Intake(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.old=os.umask(0o077);self.addCleanup(os.umask,self.old)
        self.db=self.root/'canonical.db'
        with closing(archive.connect(self.db,True)):pass
        self.orig=self.root/'originals';self.orig.mkdir(mode=0o700)
        self.work=self.root/'work';self.work.mkdir(mode=0o700)
        self.script=self.orig/'synthetic.md';self.script.write_bytes(b'SYNTHETIC TEST SCRIPT')
        self.pdf=self.orig/'synthetic.pdf';self.pdf.write_bytes(b'%PDF-1.4\n%%EOF\n')
        self.m=json.loads(Path('example.synthetic.json').read_text())
        # This is a unit-test fixture in a temporary database, never real intake.
        self.m.update(episode_id='unit_episode',publication_status='PUBLISHED',published_at='2020-01-01T00:00:00Z',
                      publication_evidence='unit fixture',review_status='REVIEWED',review_basis='unit fixture')
        for kind,p in [('script',self.script),('as_aired_pdf',self.pdf)]:self.m[kind]['sha256']=archive.sha(p.read_bytes())
        self.man=self.orig/'manifest.json';self.save_manifest()
        self.paths={'manifest':self.man,'script':self.script,'pdf':self.pdf}
    def save_manifest(self):self.man.write_text(json.dumps(self.m))
    def rehearse(self):return intake.rehearsal(self.db,self.work,self.paths,'test operator')
    def test_rehearse_private_copy(self):
        before=self.db.read_bytes();r=self.rehearse()
        self.assertEqual(before,self.db.read_bytes())
        self.assertEqual(r['metadata']['distribution_status'],'PRIVATE_ONLY')
        self.assertTrue(all(r['metadata']['artifact_presence'].values()))
        self.assertEqual((self.work/'rehearsal.db').stat().st_mode&0o777,0o600)
    def test_actual_append_and_exact_backup(self):
        before=self.db.read_bytes();r=self.rehearse()
        result=intake.actual_commit(self.db,self.work,'unit_episode')
        self.assertEqual(result['status'],'COMMIT_ACCEPTED')
        self.assertEqual(result['metadata']['episode_count'],1)
        with closing(intake.connect(Path(result['backup_path']))) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM archive_revisions').fetchone()[0],0)
        with closing(intake.connect(self.db)) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM archive_revisions').fetchone()[0],1)
        self.assertNotEqual(before,self.db.read_bytes())
        self.assertEqual(self.script.read_bytes(),b'SYNTHETIC TEST SCRIPT')
    def test_pending_denied(self):
        self.m['review_status']='PENDING';self.save_manifest()
        before=self.db.read_bytes()
        with self.assertRaises(ValueError):self.rehearse()
        self.assertEqual(before,self.db.read_bytes())
    def test_synthetic_denied(self):
        self.m['episode_id']='SYNTHETIC_TEST_ONLY';self.save_manifest()
        with self.assertRaises(ValueError):self.rehearse()
    def test_hash_mismatch_denied(self):
        self.script.write_text('changed')
        with self.assertRaises(ValueError):self.rehearse()
    def test_wrong_episode_denied(self):
        self.rehearse()
        with self.assertRaises(ValueError):intake.actual_commit(self.db,self.work,'other')
    def test_sealed_copy_changed_denied(self):
        self.rehearse();(self.work/'bundle/synthetic.md').write_text('other')
        with self.assertRaises(ValueError):intake.actual_commit(self.db,self.work,'unit_episode')
    def test_unsafe_mode_or_symlink_denied(self):
        self.script.chmod(0o644)
        with self.assertRaises(ValueError):intake.private_input(self.script,1000)
        self.script.chmod(0o600);link=self.orig/'link';link.symlink_to(self.script)
        with self.assertRaises(OSError):intake.private_input(link,1000)
    def test_commit_attempt_no_blind_retry(self):
        self.rehearse();intake.actual_commit(self.db,self.work,'unit_episode')
        with self.assertRaises(ValueError):intake.actual_commit(self.db,self.work,'unit_episode')
    def test_duplicate_rehearsal_idempotent(self):
        self.rehearse();intake.actual_commit(self.db,self.work,'unit_episode')
        w=self.root/'work2';w.mkdir(mode=0o700)
        r=intake.rehearsal(self.db,w,self.paths,'test operator')
        self.assertEqual(r['result'],'UNCHANGED')
        r=intake.actual_commit(self.db,w,'unit_episode')
        self.assertEqual(r['commit_result'],'UNCHANGED')
        with closing(intake.connect(self.db)) as conn:self.assertEqual(conn.execute('SELECT count(*) FROM archive_revisions').fetchone()[0],1)
    def test_failure_after_commit_keeps_immutable_record(self):
        self.rehearse()
        orig=intake.verify
        def failing(path,*args):
            if path==self.db: raise RuntimeError('simulated post-commit failure')
            return orig(path,*args)
        with patch.object(intake,'verify',side_effect=failing):
            with self.assertRaises(RuntimeError):intake.actual_commit(self.db,self.work,'unit_episode')
        self.assertTrue((self.work/'commit-intent.json').exists())
        self.assertFalse((self.work/'commit-receipt.json').exists())
        with closing(intake.connect(self.db)) as conn:self.assertEqual(conn.execute('SELECT count(*) FROM archive_revisions').fetchone()[0],1)
