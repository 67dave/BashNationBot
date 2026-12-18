"""Tests of the new scheduled writer path (all input fixtures isolated)."""
import sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
from test_perfect_stage import create_source
from persistent import seed,refresh,status,digest
from shadow_stage import refresh as old_refresh,ro
from regular_history import CLANS
from consumer_stage import exchange

class ShadowUpgrade(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.p=Path(self.tmp.name)
        self.src=self.p/'source.db'
        self.source=create_source(self.src)
        self.archive=self.p/'regular'
        (self.archive/'observations').mkdir(parents=True)
        self.old=self.p/'old.db'
        self.path=self.p/'shadow.db'
        old_refresh(self.old,self.src,self.archive,'2026-12')
        seed(self.old,self.path)
    def tearDown(self):
        self.source.close()
        self.tmp.cleanup()
    def refresh(self,window):
        return refresh(self.path,self.src,self.archive,window,include_live_cwl=True,per_clan_limit=350,include_reports=True)
    def test_reports_and_ledger_published_together(self):
        a=self.refresh(['2026-12','2027-01'])
        self.assertEqual(a['report_count'],12)
        with closing(ro(self.path)) as db:
            self.assertEqual(db.execute('select count(*) from stage_reports').fetchone()[0],12)
        self.assertEqual(self.refresh(['2026-12','2027-01'])['ledger']['inserted'],0)
    def test_reports_prune_only_old_coverage_not_events(self):
        self.refresh(['2026-12','2027-01'])
        n=status(self.path)['revisions']
        self.refresh(['2027-01','2027-02'])
        with closing(ro(self.path)) as db:
            self.assertEqual(db.execute("select count(*) from stage_reports where season='2026-12'").fetchone()[0],0)
        self.assertEqual(status(self.path)['revisions'],n)
    def test_report_error_preserves_database(self):
        self.refresh(['2026-12'])
        old=digest(self.path)
        with patch('coverage_stage.write_reports',side_effect=RuntimeError('test report failure')):
            with self.assertRaises(RuntimeError):self.refresh(['2026-12','2027-01'])
        self.assertEqual(digest(self.path),old)
    def test_bad_window_preserves_database(self):
        old=digest(self.path)
        with self.assertRaises(ValueError):self.refresh(['2026-12','2026-12'])
        self.assertEqual(digest(self.path),old)
    def test_restored_cursor_rotation(self):
        self.refresh(['2026-12'])
        original=status(self.path)['generation']
        restored=self.p/'restored.db'
        before=digest(self.path)
        result=seed(self.path,restored)
        self.assertNotEqual(result['generation'],original)
        self.assertEqual(digest(self.path),before)
        self.assertEqual(status(self.path)['revisions'],status(restored)['revisions'])
        import os
        request={'schema_version':1,'operation':'ledger_events','clan_tag':CLANS[0],'generation':original}
        self.assertEqual(exchange(restored,request,{os.getuid():{CLANS[0]}})['error'],'CURSOR_GENERATION_MISMATCH')
if __name__=='__main__':unittest.main()
