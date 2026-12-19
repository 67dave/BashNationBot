import tempfile, unittest, os
from pathlib import Path
from unittest.mock import patch
import deploy as d

# Synthetic exact hashes let tests simulate the two-file transaction without touching live paths.
OLD=b'original\n';NEW=b'candidate\n';MOD=b'adapter\n'
class Deploy(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.app=Path(self.tmp.name)/'app';self.app.mkdir()
        self.back=Path(self.tmp.name)/'rollback';self.back.mkdir(mode=0o700)
        self.main=self.app/d.MAIN;self.main.write_bytes(OLD);self.main.chmod(0o640)
        self.module=self.app/d.ADAPTER
        self.files={d.MAIN:NEW,d.ADAPTER:MOD}
        self.p=patch.multiple(d,BASE=d.sha(OLD),CAND=d.sha(NEW),ADAPT=d.sha(MOD))
        self.p.start();self.addCleanup(self.p.stop)
    def assert_old(self):
        self.assertEqual(self.main.read_bytes(),OLD)
        self.assertFalse(self.module.exists())
        self.assertEqual(self.main.stat().st_mode&0o777,0o640)
    def test_install_restore(self):
        self.assertEqual(d.transaction(self.app,self.back,self.files,lambda:'pass'),'pass')
        self.assertEqual(self.main.read_bytes(),NEW)
        self.assertEqual(self.module.read_bytes(),MOD)
        self.assertEqual(self.module.stat().st_mode&0o777,0o640)
        d.restore(self.app,self.back);self.assert_old()
    def test_query_failure_restores(self):
        def fail(): raise RuntimeError('smoke')
        with self.assertRaises(RuntimeError):d.transaction(self.app,self.back,self.files,fail)
        self.assert_old()
    def test_existing_adapter_denied(self):
        self.module.write_bytes(b'existing')
        with self.assertRaises(RuntimeError):d.transaction(self.app,self.back,self.files,lambda:None)
        self.assertEqual(self.module.read_bytes(),b'existing')
    def test_changed_baseline_denied(self):
        self.main.write_bytes(b'other')
        with self.assertRaises(RuntimeError):d.transaction(self.app,self.back,self.files,lambda:None)
        self.assertEqual(self.main.read_bytes(),b'other')
    def test_wrong_payload_denied(self):
        self.files[d.ADAPTER]=b'other'
        with self.assertRaises(RuntimeError):d.transaction(self.app,self.back,self.files,lambda:None)
        self.assert_old()
    def test_changed_live_denied_on_rollback(self):
        d.transaction(self.app,self.back,self.files,lambda:None)
        self.main.write_bytes(b'other')
        with self.assertRaises(RuntimeError):d.restore(self.app,self.back)
        self.assertEqual(self.main.read_bytes(),b'other')
    def test_atomic_symlink_guard(self):
        self.module.symlink_to(self.main)
        with self.assertRaises(RuntimeError):d.transaction(self.app,self.back,self.files,lambda:None)
        self.assertEqual(self.main.read_bytes(),OLD)
    def test_second_write_failure(self):
        real=d.atomic
        def fail(path,data,*args):
            if path==self.main and data==NEW:raise OSError('simulated write failure')
            return real(path,data,*args)
        with patch.object(d,'atomic',side_effect=fail):
            with self.assertRaises(OSError):d.transaction(self.app,self.back,self.files,lambda:None)
        self.assert_old()
