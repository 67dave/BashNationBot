import json
import os
import socket
import sys
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.environ.get("BNSN_TEST_CORE_PATH", "/opt/bnsn-player-war"))
import discord_entry as entry

BASE={"schema_version":1,"operation":"player_history","clan_tag":entry.HOME,"war_type":"CWL","season":"2026-12"}
def result(req):
    return {"schema_version":1,"visibility":"PRIVATE_BACKEND","clan_tag":req["clan_tag"],"war_type":req["war_type"],"season":req["season"],"coverage":"COMPLETE","players":[]}
def frame(req):return json.dumps(req).encode()+b"\n"

class Pilot(unittest.TestCase):
    def exchange(self, raw=None, *, uid=None, query=None):
        a,b=socket.socketpair()
        with a,b:
            q=query or Mock(side_effect=lambda r,p:result(r))
            t=threading.Thread(target=entry.serve,args=(b,os.getuid() if uid is None else uid,q))
            t.start()
            if raw is not None:a.sendall(raw)
            a.settimeout(6)
            with a.makefile("rb") as f:
                reply=json.loads(f.readline(entry.MAX_RESPONSE+1))
            t.join(2);self.assertFalse(t.is_alive())
        return reply,q
    def test_valid_history(self):
        r,q=self.exchange(frame(BASE));self.assertTrue(r["ok"]);q.assert_called_once()
    def test_named_player(self):
        req=dict(BASE,player_name="Test")
        r,q=self.exchange(frame(req));self.assertTrue(r["ok"]);self.assertEqual(q.call_args.args[0],req)
    def test_tag_player(self):
        r,q=self.exchange(frame(dict(BASE,player_tag="#AAA")));self.assertTrue(r["ok"])
    def test_uid_rejected_before_read(self):
        r,q=self.exchange(uid=os.getuid()+1);self.assertEqual(r,entry.error("UNAUTHORIZED"));q.assert_not_called()
    def test_family_rejected(self):
        r,q=self.exchange(frame(dict(BASE,clan_tag="#FAMILYCLAN_2")));self.assertEqual(r,entry.error("UNAUTHORIZED"));q.assert_not_called()
    def test_regular_rejected(self):
        r,q=self.exchange(frame(dict(BASE,war_type="REGULAR")));self.assertEqual(r,entry.error("UNAUTHORIZED"));q.assert_not_called()
    def test_directory_rejected(self):
        r,q=self.exchange(frame(dict(BASE,operation="player_directory")));self.assertEqual(r,entry.error("UNAUTHORIZED"));q.assert_not_called()
    def test_roster_rejected(self):
        r,q=self.exchange(frame({"schema_version":1,"operation":"current_roster","clan_tag":entry.HOME}));self.assertEqual(r,entry.error("UNAUTHORIZED"));q.assert_not_called()
    def test_sql_rejected(self):
        r,q=self.exchange(frame(dict(BASE,sql="SELECT 1")));self.assertEqual(r,entry.error("INVALID_REQUEST"));q.assert_not_called()
    def test_duplicate_fields(self):
        r,q=self.exchange(b'{"schema_version":1,"schema_version":1}\n');self.assertEqual(r,entry.error("INVALID_REQUEST"));q.assert_not_called()
    def test_multiple_frames(self):
        r,q=self.exchange(frame(BASE)+frame(BASE));self.assertEqual(r,entry.error("INVALID_REQUEST"));q.assert_not_called()
    def test_oversize(self):
        r,q=self.exchange(b"x"*4096+b"\n");self.assertEqual(r,entry.error("INVALID_REQUEST"));q.assert_not_called()
    def test_timeout(self):
        with patch.object(entry,"READ_SECONDS",0.03):
            r,q=self.exchange()
        self.assertEqual(r,entry.error("INVALID_REQUEST"));q.assert_not_called()
    def test_wrong_result_scope(self):
        r,q=self.exchange(frame(BASE),query=Mock(return_value=dict(result(BASE),clan_tag="#FAMILYCLAN_2")));self.assertEqual(r,entry.error("QUERY_UNAVAILABLE"))
    def test_wrong_visibility(self):
        r,q=self.exchange(frame(BASE),query=Mock(return_value=dict(result(BASE),visibility="PUBLIC")));self.assertEqual(r,entry.error("QUERY_UNAVAILABLE"))
    def test_query_failure(self):
        r,q=self.exchange(frame(BASE),query=Mock(side_effect=RuntimeError()));self.assertEqual(r,entry.error("QUERY_UNAVAILABLE"))
    def test_response_bound(self):
        r,q=self.exchange(frame(BASE),query=Mock(return_value=dict(result(BASE),data="x"*entry.MAX_RESPONSE)));self.assertEqual(r,entry.error("QUERY_UNAVAILABLE"))

if __name__=="__main__":unittest.main()
