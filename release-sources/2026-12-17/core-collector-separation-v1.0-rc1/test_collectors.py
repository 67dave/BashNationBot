import asyncio
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch
import collector
import preview

HERE = Path(__file__).parent
SOURCE = (HERE / "fixture/bot.py").read_text()

class Contract(unittest.TestCase):
    def test_guard(self):
        result = preview.candidate(SOURCE)
        self.assertIn('os.path.lexists("/etc/bnsn-core-collectors.external")', result)
        self.assertEqual(result.count("Core owns home-clan collection"), 1)
        self.assertEqual(result.count("bot.run(DISCORD_TOKEN)"), 1)
    def test_changed_loop(self):
        with self.assertRaises(ValueError):
            preview.candidate(SOURCE.replace("@tasks.loop(hours=6)", "@tasks.loop(hours=8)"))
    def test_extra_start(self):
        with self.assertRaises(ValueError):
            preview.candidate(SOURCE + "\nwar_tracker.start()\n")
    def test_extra_call(self):
        with self.assertRaises(ValueError):
            preview.candidate(SOURCE + "\nasync def surprise():\n    await tracking.collect_wars(None, None)\n")
    def test_inactive(self):
        with patch.object(collector, "external_enabled", return_value=False), patch.object(collector, "config") as conf:
            with self.assertRaises(collector.CollectorError):
                collector.run("wars")
            conf.assert_not_called()
    def test_wars(self):
        fake = Mock(collect_wars=AsyncMock(), collect_players=AsyncMock())
        asyncio.run(collector.invoke("wars", fake, None, "#YOURCLANTAG"))
        fake.collect_wars.assert_awaited_once_with(None, "#YOURCLANTAG")
        fake.collect_players.assert_not_awaited()
    def test_players(self):
        fake = Mock(collect_wars=AsyncMock(), collect_players=AsyncMock(return_value=3))
        asyncio.run(collector.invoke("players", fake, None, "#YOURCLANTAG"))
        fake.collect_players.assert_awaited_once_with(None, "#YOURCLANTAG")
        fake.collect_wars.assert_not_awaited()
    def test_player_failure(self):
        fake = Mock(collect_players=AsyncMock(side_effect=RuntimeError("synthetic")))
        with self.assertRaises(RuntimeError):
            asyncio.run(collector.invoke("players", fake, None, "#YOURCLANTAG"))
        fake.record_check.assert_called_once_with("Players", False, "Standalone player collection failed")
    def test_marker_missing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(collector.external_enabled(Path(d)/"absent"))
    def test_marker_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"real"
            p.write_text("external-v1\n")
            q=Path(d)/"link"
            q.symlink_to(p)
            self.assertFalse(collector.external_enabled(q))
    def test_actual_archive(self):
        # Execute the unchanged archival code against a disposable copy and fake API.
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)
            (dest/"data").mkdir()
            for name in preview.BASELINE["collector_dependencies"]:
                shutil.copy2(HERE/"fixture"/name,dest/name)
            shutil.copy2(HERE/"collector.py",dest/"collector.py")
            code = """import asyncio, sqlite3
import collector, tracking
calls=[]
async def fake(endpoint):
    calls.append(endpoint)
    if endpoint.endswith('/currentwar'):
        return {'state':'warEnded','endTime':'20261214T054443.000Z',
                'startTime':'20261213T054443.000Z','teamSize':1,
                'attacksPerMember':2,
                'clan':{'tag':'#YOURCLANTAG','name':'Test','stars':0,'destructionPercentage':0,'members':[]},
                'opponent':{'tag':'#PRESERVE_TEST_TAG_06','name':'Other','stars':0,'destructionPercentage':0,'members':[]}}
    if endpoint.endswith('/leaguegroup'):
        raise RuntimeError('synthetic out of season')
    if endpoint.endswith('/members'):
        return {'items':[{'tag':'#P0Y','name':'Synthetic','townHallLevel':17}]}
    if endpoint.startswith('players/'):
        return {'tag':'#P0Y','name':'Synthetic','townHallLevel':17,'warStars':12,'achievements':[]}
    raise AssertionError(endpoint)
asyncio.run(collector.invoke('wars',tracking,fake,'#YOURCLANTAG'))
asyncio.run(collector.invoke('players',tracking,fake,'#YOURCLANTAG'))
with sqlite3.connect(tracking.DB_PATH) as db:
    assert db.execute('select count(*) from wars').fetchone()[0] == 1
    assert db.execute('select count(*) from war_observations').fetchone()[0] == 1
    assert db.execute('select count(*) from player_snapshots').fetchone()[0] == 1
    assert db.execute("select success from tracking_checks where category='Players'").fetchone()[0] == 1
    assert db.execute("select success from tracking_checks where category='Regular'").fetchone()[0] == 1
assert len(calls)==4
"""
            r=subprocess.run([sys.executable,"-B","-c",code],cwd=dest,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)

if __name__=="__main__":
    unittest.main()
