import unittest, tempfile, json, hashlib
from pathlib import Path
from datetime import datetime, timezone, timedelta
from test_unified import fixture, HOME
from current_stage import current
from gateway_stage import query, Fault

class Current(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name);self.now=datetime(2026,12,1,12,5,tzinfo=timezone.utc)
        self.obs=self.now-timedelta(minutes=5)
        self.latest=self.path/(HOME[1:]+'-latest.json');self.health=self.path/(HOME[1:]+'-health.json')
        self.w=fixture();self.w['state']='inWar'
    def save(self,success=True,checked=None):
        self.latest.write_text(json.dumps(dict(clan_tag=HOME,source='currentwar',observed_at=self.obs.isoformat(),raw=self.w,fingerprint=hashlib.sha256(json.dumps(self.w,sort_keys=True).encode()).hexdigest())))
        self.health.write_text(json.dumps(dict(success=success,checked_at=(checked or self.obs).isoformat())))
    def get(self):return current(self.path,HOME,self.now)
    def test_live(self):
        self.save();r=self.get();self.assertTrue(r['current_war_confirmed']);self.assertTrue(r['war']['perfect_score_achieved']);self.assertFalse(r['war']['competitive_bounds']['victory_secured']);self.assertFalse(r['notification_decision_eligible'])
    def test_no_war(self):
        self.w={'state':'notInWar'};self.save();r=self.get();self.assertTrue(r['current_state_confirmed']);self.assertFalse(r['current_war_confirmed']);self.assertIsNone(r['war'])
    def test_stale(self):
        self.obs-=timedelta(minutes=10);self.save();self.assertEqual(self.get()['freshness'],'stale');self.assertIsNone(self.get()['war'])
    def test_failure(self):
        self.save(False,self.now);self.assertEqual(self.get()['upstream_health'],'failed');self.assertFalse(self.get()['current_state_confirmed'])
    def test_mismatch(self):
        self.save(checked=self.now);self.assertEqual(self.get()['reason'],'HEALTH_OBSERVATION_MISMATCH')
    def test_future(self):
        self.obs=self.now+timedelta(seconds=1);self.save();self.assertEqual(self.get()['reason'],'FUTURE_TIMESTAMP')
    def test_expiry(self):
        self.now=datetime(2026,12,2,0,1,tzinfo=timezone.utc);self.obs=self.now-timedelta(minutes=2);self.save();self.assertEqual(self.get()['reason'],'SCHEDULE_TRANSITION_UNCONFIRMED')
    def test_final(self):
        self.now=datetime(2026,12,2,0,5,tzinfo=timezone.utc);self.obs=self.now-timedelta(minutes=1);self.w['state']='warEnded';self.save();r=self.get();self.assertTrue(r['current_state_confirmed']);self.assertEqual(r['war']['remaining_attacks']['opponent'],0);self.assertEqual(r['war']['unused_attack_slots']['opponent'],1)
    def test_invalid(self):
        self.w['clan']['stars']=4;self.save();self.assertEqual(self.get()['reason'],'UNVALIDATED_WAR')
    def test_preparation(self):
        self.w['state']='preparation';self.w['startTime']='20261201T130000.000Z';self.save();r=self.get();self.assertTrue(r['current_war_confirmed']);self.assertIsNone(r['war']['remaining_attacks'])
    def test_unsupported(self):
        self.w['attacksPerMember']=1;self.save();self.assertEqual(self.get()['reason'],'UNSUPPORTED_WAR_TYPE')
    def test_missing(self):
        self.assertFalse(self.get()['current_state_confirmed'])
    def test_fingerprint(self):
        self.save();r=json.loads(self.latest.read_text());r['fingerprint']='bad';self.latest.write_text(json.dumps(r));self.assertFalse(self.get()['current_state_confirmed'])
    def test_symlink(self):
        self.save();other=self.path/'other';self.latest.rename(other);self.latest.symlink_to(other);self.assertFalse(self.get()['current_state_confirmed'])
    def test_gateway_scope(self):
        self.save();req=dict(schema_version=1,operation='current_war',clan_tag=HOME)
        with self.assertRaises(Fault):query(None,req,set(),self.path)
        self.assertTrue(query(None,req,{HOME},self.path)['ok'])
        with self.assertRaises(Fault):query(None,req,{HOME})
