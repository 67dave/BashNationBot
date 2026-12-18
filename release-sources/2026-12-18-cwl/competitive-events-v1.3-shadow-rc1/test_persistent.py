import unittest,tempfile,sqlite3,json
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone
from test_perfect_stage import create_source,fixture,HOME
from shadow_stage import refresh as old_refresh
from persistent import seed,refresh,status,digest,seasons,cleanup_abandoned
from index_stage import project
from durable import init
from ledger import encode
class Persistent(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name);self.src=self.p/'source.db'
        self.source=create_source(self.src)
        self.archive=self.p/'regular';(self.archive/'observations').mkdir(parents=True)
        self.old=self.p/'old.db';self.path=self.p/'shadow.db'
    def tearDown(self):self.source.close();self.tmp.cleanup()
    def seed_one(self):
        old_refresh(self.old,self.src,self.archive,'2026-12')
        before=digest(self.old);r=seed(self.old,self.path)
        self.assertEqual(digest(self.old),before);self.assertTrue(r['seed_generation_rotated'])
        return r
    def test_seed_and_incremental(self):
        r=self.seed_one();n=r['seed_revisions'];g=r['generation']
        a=refresh(self.path,self.src,self.archive,['2026-12'])
        self.assertEqual(a['dirty_wars'],0);self.assertEqual(a['ledger']['inserted'],0)
        self.assertEqual(status(self.path)['revisions'],n);self.assertEqual(status(self.path)['generation'],g)
    def test_new_regular_and_cache_eviction(self):
        self.seed_one()
        w=fixture();f=self.archive/'observations'/(HOME[1:]+'-test.json')
        f.write_text(json.dumps(dict(clan_tag=HOME,observed_at='2026-12-02T01:00:00Z',raw=w)))
        a=refresh(self.path,self.src,self.archive,['2026-12']);self.assertEqual(a['dirty_wars'],1)
        self.assertEqual(a['ledger']['inserted'],5)
        self.assertEqual(a['regular']['war_count'],1)
        n=status(self.path)['evidence'];refs=status(self.path)['evidence_sources'];events=status(self.path)['revisions']
        f.unlink();b=refresh(self.path,self.src,self.archive,['2026-12'])
        self.assertEqual(b['regular']['cache_evicted'],1);self.assertEqual(b['dirty_wars'],0)
        self.assertEqual(status(self.path)['evidence'],n)
        self.assertEqual(status(self.path)['evidence_sources'],refs)
        self.assertEqual(status(self.path)['revisions'],events)
    def test_global_history_above_old_cap(self):
        with sqlite3.connect(self.old) as db:
            init(db)
            r=project(fixture(),HOME,'2026-12-02T01:00:00Z')
            for i in range(2001):
                x=dict(r,war_id='historical-'+str(i))
                db.execute('INSERT INTO evidence VALUES(?,?,?,?)',(x['war_id'],x['observed_at'],str(i),encode(x)))
            db.commit()
        self.old.chmod(0o600)
        seed(self.old,self.path)
        a=refresh(self.path,self.src,self.archive,['2026-12'])
        self.assertEqual(a['dirty_wars'],1)
        self.assertEqual(status(self.path)['evidence'],2002)
    def test_failed_build_preserves_published_file(self):
        self.seed_one();before=digest(self.path)
        with patch('persistent.ingest',side_effect=RuntimeError('fixture failure')):
            with self.assertRaises(RuntimeError):refresh(self.path,self.src,self.archive,['2026-12'])
        self.assertEqual(digest(self.path),before)
    def test_wrong_seed_identity(self):
        old_refresh(self.old,self.src,self.archive,'2026-12')
        with self.assertRaises(ValueError):seed(self.old,self.path,expected_gen='0'*32)
        self.assertFalse(self.path.exists())
    def test_existing_seed_target_refused(self):
        self.seed_one()
        with self.assertRaises(ValueError):seed(self.old,self.path)
    def test_season_boundary(self):
        self.assertEqual(seasons(datetime(2027,1,1,tzinfo=timezone.utc)),['2026-12','2027-01'])
    def test_disk_limit(self):
        self.seed_one();before=digest(self.path)
        with patch('persistent.MIN_FREE',10**30):
            with self.assertRaises(ValueError):refresh(self.path,self.src,self.archive,['2026-12'])
        self.assertEqual(digest(self.path),before)
    def test_abandoned_work_cleanup(self):
        work=self.p/'.ledger-work-abcdefgh';work.write_text('unpublished')
        journal=self.p/'.ledger-work-abcdefgh-journal';journal.write_text('unpublished')
        keep=self.p/'keep.db';keep.write_text('published')
        self.assertEqual(cleanup_abandoned(self.p),2)
        self.assertFalse(work.exists());self.assertFalse(journal.exists())
        self.assertEqual(keep.read_text(),'published')
    def test_abandoned_symlink_refused(self):
        target=self.p/'keep.db';target.write_text('published')
        (self.p/'.ledger-work-abcdefgh').symlink_to(target)
        with self.assertRaises(ValueError):cleanup_abandoned(self.p)
        self.assertEqual(target.read_text(),'published')
if __name__=='__main__':unittest.main()
