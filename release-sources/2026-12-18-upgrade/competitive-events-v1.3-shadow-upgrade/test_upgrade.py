import os,sqlite3,tempfile,unittest,sys
from pathlib import Path
from contextlib import closing,ExitStack
from unittest.mock import patch
import upgrade as u
# Tests use exact accepted RC1 in a separate verified extraction.
import persistent
from shadow_stage import refresh as old_refresh
from test_perfect_stage import create_source

RC=Path(os.environ['BNSN_TEST_RC']).resolve()

class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.app=self.root/'app';self.app.mkdir(mode=0o700)
        # Exact v1.2 files are supplied from an original hash-checked fixture.
        old=Path(os.environ['BNSN_TEST_V12'])
        for n,h in u.MANIFEST['old'].items():u.copy_verified(old/n,self.app/n,h)
        self.state=self.root/'state';self.state.mkdir(mode=0o700)
        self.db=self.state/'shadow.db'
        self.src=self.root/'source.db';self.source=create_source(self.src)
        self.arc=self.root/'archive';(self.arc/'observations').mkdir(parents=True)
        self.old=self.root/'old.db';old_refresh(self.old,self.src,self.arc,'2026-12')
        initial=persistent.seed(self.old,self.db)
        self.backup=self.root/'backup'
        # The synthetic fixture exercises the actual seed/refresh and rollback logic.
        # Temporarily lower the production-specific historical floor only in this test.
        self.patches=[
            patch.object(u,'APP',self.app),patch.object(u,'STATE',self.state),
            patch.object(u,'DB',self.db),patch.object(u,'BACKUP',self.backup),
            patch.object(u,'HERE',self.root),patch.object(u,'BASE_GEN',initial['generation']),
            patch.object(u,'MIN_SEED_REVISIONS',0),
        ]
        for p in self.patches:p.start()
    def tearDown(self):
        self.source.close()
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()
    def test_exact_app_verification(self):
        u.verify_app(self.app,u.MANIFEST['old'])
        f=self.app/'persistent.py';f.write_text('wrong')
        with self.assertRaises(RuntimeError):u.verify_app(self.app,u.MANIFEST['old'])
    def test_swap_and_retention(self):
        p=u.build_app(RC,self.root,u.MANIFEST['new'])
        retained=u.swap_app(p,self.app)
        u.verify_app(retained,u.MANIFEST['old']);u.verify_app(self.app,u.MANIFEST['new'])
    def test_swap_failed_rename_restores_previous(self):
        p=u.build_app(RC,self.root,u.MANIFEST['new'])
        actual=os.rename
        def rename(a,b):
            if a==p:raise OSError('fixture fault')
            return actual(a,b)
        with patch.object(os,'rename',side_effect=rename):
            with self.assertRaises(OSError):u.swap_app(p,self.app)
        u.verify_app(self.app,u.MANIFEST['old'])
    def test_sqlite_immutable_history_and_seed_rotation(self):
        dst=self.state/'candidate.db'
        before=persistent.status(self.db)
        after=persistent.seed(self.db,dst,before['generation'],before['revisions'])
        self.assertNotEqual(before['generation'],after['generation'])
        u.continuity(self.db,dst)
        with sqlite3.connect(dst) as c:c.execute('DELETE FROM revisions')
        if before['revisions']:
            with self.assertRaises(RuntimeError):u.continuity(self.db,dst)
    def test_backup_and_rollback(self):
        self.backup.mkdir(mode=0o700)
        p=u.build_app(self.app,self.backup,u.MANIFEST['old']);p.rename(self.backup/'app')
        u.copy_verified(self.db,self.backup/'shadow.db')
        s=persistent.status(self.db)
        u.durable_json(self.backup/'backup.json',{'database_sha256':u.digest(self.db),'generation':s['generation'],'revisions':s['revisions']})
        p=u.build_app(RC,self.root,u.MANIFEST['new']);u.swap_app(p,self.app)
        newgen=u.restore_locked()
        self.assertNotEqual(newgen,s['generation'])
        u.verify_app(self.app,u.MANIFEST['old']);u.continuity(self.backup/'shadow.db',self.db)
        self.assertEqual(len(list(self.backup.glob('retained-state-*'))),1)
    def test_rollback_rejects_tampered_backup(self):
        self.backup.mkdir(mode=0o700)
        p=u.build_app(self.app,self.backup,u.MANIFEST['old']);p.rename(self.backup/'app')
        u.copy_verified(self.db,self.backup/'shadow.db')
        u.durable_json(self.backup/'backup.json',{'database_sha256':'bad'})
        with self.assertRaises(RuntimeError):u.backup_valid()
    def test_db_sidecar_refused(self):
        p=Path(str(self.db)+'-journal');p.touch()
        with self.assertRaises(RuntimeError):u.check_db_file(self.db)
    def test_lock_conflict(self):
        p=self.state/'.writer.lock'
        with u.lock_file(p):
            with self.assertRaises(BlockingIOError):
                with u.lock_file(p):pass
    def run_controlled(self,fail=False):
        calls=[]
        def fake_start():
            calls.append('refresh')
            if fail and len(calls)==1:raise RuntimeError('fixture systemd failure')
            is_new=(self.app/'coverage_stage.py').exists()
            persistent.refresh(self.db,self.src,self.arc,include_live_cwl=is_new,
                               per_clan_limit=350 if is_new else 250,include_reports=is_new)
            return {'fixture':True}
        with ExitStack() as stack:
            for name in ('verify_units','timer_active','healthy_other','wait_idle'):
                stack.enter_context(patch.object(u,name))
            stack.enter_context(patch.object(u,'run',return_value=''))
            stack.enter_context(patch.object(u,'properties',return_value={'ActiveState':'inactive'}))
            stack.enter_context(patch.object(u,'measured_start',side_effect=fake_start))
            if fail:
                with self.assertRaisesRegex(RuntimeError,'fixture systemd failure'):u.upgrade(RC)
                u.verify_app(self.app,u.MANIFEST['old'])
                self.assertTrue((self.backup/'rollback-result.json').is_file())
            else:
                u.upgrade(RC)
                u.verify_app(self.app,u.MANIFEST['new'])
                self.assertTrue((self.backup/'install-result.json').is_file())
                u.rollback_live()
                u.verify_app(self.app,u.MANIFEST['old'])
            u.continuity(self.backup/'shadow.db',self.db)
            self.assertEqual(calls,['refresh','refresh'])
    def test_full_upgrade_and_manual_rollback_simulated_systemd(self):
        self.run_controlled()
    def test_failed_refresh_auto_rollback_simulated_systemd(self):
        self.run_controlled(fail=True)
if __name__=='__main__':unittest.main()
