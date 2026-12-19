import hashlib,os,tempfile,unittest,zipfile,sqlite3
from pathlib import Path
from unittest.mock import patch
import deploy as d
class Tests(unittest.TestCase):
    def test_exact_payload_both(self):
        candidate=Path(__file__).resolve().parent.parent.parent/'outputs'/'BashNation-Core-Consumer-Projections-v1.0-rc2.zip'
        if not candidate.is_file():candidate=d.ORIGINAL
        with patch.object(d,'ORIGINAL',candidate):
            for kind in d.NAMES:
                f=d.payload(kind,candidate,uid=os.geteuid())
                self.assertIn('projection.py',f)
                self.assertEqual('family_leadership.py' in f,kind=='leadership')
                self.assertEqual(len([x for x in f if x.startswith('units/')]),5)
                self.assertTrue(all('reference' not in x for x in f))
    def test_bad_zip_stops(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'fake.zip';p.write_bytes(b'x')
            with self.assertRaisesRegex(RuntimeError,'checksum mismatch'):d.payload('events',p,uid=os.geteuid())
    def test_no_overwrite_and_symlink(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'x';d.file_add(p,b'original',os.geteuid(),os.getegid())
            self.assertEqual(p.read_bytes(),b'original')
            self.assertTrue(d.owned_match(p,d.sha(b'original'),os.geteuid()))
            with self.assertRaises(RuntimeError):d.file_add(p,b'new',os.geteuid(),os.getegid())
            q=Path(td)/'link';q.symlink_to(p)
            with self.assertRaises(RuntimeError):d.file_add(q,b'new',os.geteuid(),os.getegid())
            self.assertEqual(p.read_bytes(),b'original')
    def test_atomic_receipt(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);d.put_receipt(root,{'status':'one'});d.put_receipt(root,{'status':'two'})
            self.assertEqual(d.json.loads((root/'receipt.json').read_text())['status'],'two')
    def test_stage_receipt_reject(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);(root/'events').mkdir();p=root/'events/active.db';p.touch(mode=0o600)
            with self.assertRaisesRegex(RuntimeError,'returned stage database changed'):d.assert_stage('events',root,os.geteuid())
    def test_independent_units(self):
        a=d.names('leadership')[-1];b=d.names('events')[-1];self.assertFalse(set(a)&set(b))
if __name__=='__main__':unittest.main()
