import unittest, tempfile, sqlite3, socket, threading, os, json
from pathlib import Path
from gateway_stage import query,handle,Fault
from index_stage import DDL,project,HOME
from ledger import initialize,encode,append
from live_stage import candidates
from test_unified import fixture
class Gateway(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'stage-live.db'
        r=project(fixture(),HOME,'2026-12-02T01:00:00Z')
        with sqlite3.connect(self.path) as db:
            db.executescript(DDL);initialize(db);db.execute('INSERT INTO evidence VALUES(?,?,?,?)',(r['war_id'],r['observed_at'],'a',encode(r)))
            for e in candidates(r):append(db,e)
        self.req=dict(schema_version=1,operation='competitive_events',clan_tag=HOME)
    def test_page(self):
        a=query(self.path,dict(self.req,limit=1),{HOME});self.assertTrue(a['has_more']);self.assertFalse(a['events'][0]['delivery_eligible']);b=query(self.path,dict(self.req,after=a['next_cursor']),{HOME});self.assertGreater(b['events'][0]['sequence'],a['next_cursor'])
    def test_state(self):
        a=query(self.path,dict(self.req,operation='war_state'),{HOME});self.assertFalse(a['current_war_confirmed']);self.assertFalse(a['notification_decision_eligible']);self.assertEqual(a['upstream_health'],'unknown')
    def test_scope(self):
        with self.assertRaisesRegex(Fault,'UNAUTHORIZED'):query(self.path,self.req,set())
    def test_invalid(self):
        for extra in ({'sql':'select 1'},{'limit':True},{'after':-1},{'schema_version':True}):
            with self.assertRaises(Fault):query(self.path,dict(self.req,**extra),{HOME})
    def test_cursor(self):
        with self.assertRaisesRegex(Fault,'CURSOR_INVALID'):query(self.path,dict(self.req,after=100000),{HOME})
    def exchange(self,wire,permissions):
        a,b=socket.socketpair()
        with a,b:
            t=threading.Thread(target=handle,args=(b,self.path,permissions));t.start();a.sendall(wire);a.settimeout(5)
            with a.makefile('rb') as f:r=json.loads(f.readline())
            t.join();return r
    def test_wire(self):self.assertTrue(self.exchange((encode(self.req)+'\n').encode(),{os.getuid():{HOME}})['ok'])
    def test_peer(self):self.assertEqual(self.exchange(b'{}\n',{})['error'],'UNAUTHORIZED')
    def test_duplicate(self):self.assertEqual(self.exchange(b'{"x":1,"x":2}\n',{os.getuid():{HOME}})['error'],'INVALID_REQUEST')
    def test_nonfinite(self):self.assertEqual(self.exchange(b'{"x":NaN}\n',{os.getuid():{HOME}})['error'],'INVALID_REQUEST')
    def test_oversize(self):self.assertEqual(self.exchange(b'x'*4097+b'\n',{os.getuid():{HOME}})['error'],'INVALID_REQUEST')
