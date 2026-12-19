import io,json,tempfile,unittest
from contextlib import closing,redirect_stdout
from pathlib import Path
from unittest.mock import patch
import archive,check_live
class Rehearsal(unittest.TestCase):
    def test_copy_and_private_only(self):
        with tempfile.TemporaryDirectory() as s:
            p=Path(s)
            db=p/'canonical.db'
            with closing(archive.connect(db,True)): pass
            before=db.read_bytes()
            m=json.loads(Path('example.synthetic.json').read_text())
            m.update(episode_id='fixture_only',publication_status='PUBLISHED',published_at='2020-01-01T00:00:00Z',
                     publication_evidence='fixture',review_status='REVIEWED',review_basis='fixture')
            script=p/'synthetic.md'; script.write_text('fixture')
            pdf=p/'synthetic.pdf'; pdf.write_bytes(b'%PDF-1.4\n%%EOF\n')
            for key,f in [('script',script),('as_aired_pdf',pdf)]:
                m[key]['sha256']=archive.sha(f.read_bytes())
            manifest=p/'manifest.json';manifest.write_text(json.dumps(m))
            out=io.StringIO()
            with patch.object(check_live,'DB',db),patch.object(check_live,'private_file',side_effect=Path),redirect_stdout(out):
                check_live.stage_bundle(manifest,script,pdf,'test')
            result=json.loads(out.getvalue())
            self.assertEqual(result['distribution_status'],'PRIVATE_ONLY')
            self.assertEqual(result['recognition_first_page_count'],1)
            self.assertEqual(db.read_bytes(),before)
            # Exact artifact mismatch must not affect canonical archive.
            script.write_text('changed')
            with patch.object(check_live,'DB',db),patch.object(check_live,'private_file',side_effect=Path):
                with self.assertRaises(ValueError): check_live.stage_bundle(manifest,script,pdf,'test')
            self.assertEqual(db.read_bytes(),before)
    def test_private_file_mode(self):
        with tempfile.TemporaryDirectory() as s:
            p=Path(s)/'file'; p.write_text('x');p.chmod(0o644)
            with self.assertRaises(ValueError): check_live.private_file(p)
            link=Path(s)/'link';link.symlink_to(p)
            with self.assertRaises(ValueError): check_live.private_file(link)
