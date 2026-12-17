import unittest, socket, threading, os, json, tempfile, sqlite3
from unittest.mock import patch
from player_war_gateway import serve, decode, encode, query
import test_player_war as fixture
from test_player_war import SEASON, A
from player_war_intelligence import HOME
REQ=dict(schema_version=1,operation='player_history',war_type='CWL',season=SEASON,clan_tag=HOME,player_tag=A)
class Gateway(unittest.TestCase):
    def exchange(self,raw,uid=None,db='/nonexistent'):
        a,b=socket.socketpair(); t=threading.Thread(target=serve,args=(a,os.getuid() if uid is None else uid,db)); t.start()
        with b:
            b.settimeout(6); b.sendall(raw); b.shutdown(socket.SHUT_WR); result=b.makefile('rb').readline()
        t.join(6); a.close(); self.assertFalse(t.is_alive()); return json.loads(result)
    def test_peer(self): self.assertEqual(self.exchange(encode(REQ),os.getuid()+1)['error'],'UNAUTHORIZED')
    def test_malformed(self): self.assertEqual(self.exchange(b'{\n')['error'],'INVALID_REQUEST')
    def test_duplicate(self): self.assertEqual(self.exchange(b'{"schema_version":1,"schema_version":1}\n')['error'],'INVALID_REQUEST')
    def test_extra(self): self.assertEqual(self.exchange(encode(dict(REQ,sql='SELECT 1')))['error'],'INVALID_REQUEST')
    def test_wrong_clan(self): self.assertEqual(self.exchange(encode(dict(REQ,clan_tag='#OTHER')))['error'],'INVALID_REQUEST')
    def test_wrong_mode(self): self.assertEqual(self.exchange(encode(dict(REQ,war_type='regular')))['error'],'INVALID_REQUEST')
    def test_selector(self): self.assertEqual(self.exchange(encode(dict(REQ,player_name='Blaze')))['error'],'INVALID_REQUEST')
    def test_null(self): self.assertEqual(self.exchange(encode(dict(REQ,player_tag=None)))['error'],'INVALID_REQUEST')
    def test_size(self): self.assertEqual(self.exchange(b'x'*4097+b'\n')['error'],'INVALID_REQUEST')
    def test_missing_db(self): self.assertEqual(self.exchange(encode(REQ))['error'],'QUERY_UNAVAILABLE')
    def test_success_and_readonly(self):
        f=fixture.Tests(); f.setUp(); f.query();
        with tempfile.TemporaryDirectory() as d:
            p=d+'/db'; out=sqlite3.connect(p); f.db.backup(out); out.close(); f.tearDown()
            with open(p,'rb') as h: before=h.read()
            r=self.exchange(encode(REQ),db=p); self.assertTrue(r['ok']); self.assertEqual(r['result']['players'][0]['attack_stars'],3)
            with open(p,'rb') as h: self.assertEqual(before,h.read())
            req=dict(REQ); del req['player_tag']; req['player_name']='Blaze'; r=self.exchange(encode(req),db=p); self.assertEqual(r['result']['match_status'],'AMBIGUOUS'); self.assertEqual(set(r['result']['players'][0]),{'player_tag','observed_names'})
    def test_response_bound(self):
        with patch('player_war_gateway.query',return_value={'oversize':'x'*(4*1024*1024)}): self.assertEqual(self.exchange(encode(REQ))['error'],'QUERY_UNAVAILABLE')
