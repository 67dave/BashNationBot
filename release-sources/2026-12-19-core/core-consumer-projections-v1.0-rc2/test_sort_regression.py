"""Rehearse reported disk-I/O failure under the approved file and memory ceilings."""
import contextlib, hashlib, os, sqlite3, subprocess, sys, tempfile, time, unittest
from pathlib import Path
import family_leadership as f

class SortRegression(unittest.TestCase):
    def test_source_temp_policy_and_readonly(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"source.db"
            with contextlib.closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE sample(x)")
                db.commit()
            with contextlib.closing(f.read_only(path,time.monotonic()+10)) as db:
                self.assertEqual(db.execute("PRAGMA temp_store").fetchone(),(2,))
                self.assertEqual(db.execute("PRAGMA query_only").fetchone(),(1,))
                with self.assertRaises(sqlite3.OperationalError):
                    db.execute("INSERT INTO sample VALUES (1)")
    def test_large_profile_sort_under_approved_file_ceiling(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"source.db"
            n=3000
            with contextlib.closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE player_profile_history(player_tag,observed_at,raw_json)")
                # 36 MB of sorted payload, deliberately larger than the 20 MiB
                # per-file limit. Fixture only; no actual player records.
                db.executemany("INSERT INTO player_profile_history VALUES(?,?,?)",
                               (('#PPP',f'{i:06d}','x'*12000) for i in range(n,0,-1)))
                db.commit()
            before=hashlib.sha256(path.read_bytes()).hexdigest()
            script="""
import contextlib,resource,sys,time
from pathlib import Path
import family_leadership as f
filecap=20*1024**2
memcap=384*1024**2
resource.setrlimit(resource.RLIMIT_FSIZE,(filecap,filecap))
resource.setrlimit(resource.RLIMIT_AS,(memcap,memcap))
with contextlib.closing(f.read_only(Path(sys.argv[1]),time.monotonic()+20)) as db:
    assert db.execute('PRAGMA temp_store').fetchone()==(2,)
    result=0
    for tag,observed,raw in db.execute('SELECT player_tag,observed_at,raw_json FROM player_profile_history ORDER BY observed_at'):
        result+=1
        assert observed==f'{result:06d}' and len(raw)==12000
    assert result==3000
"""
            run=subprocess.run([sys.executable,'-B','-c',script,str(path)],capture_output=True,text=True,timeout=25)
            self.assertEqual(run.returncode,0,run.stderr)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),before)
if __name__=='__main__':unittest.main()
