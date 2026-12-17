import unittest,sqlite3,tempfile,json,hashlib
from pathlib import Path
from datetime import datetime,timezone,timedelta
from durable import init,collect,review,last,groups,chronology,schedule_events,ledger_page,sha,reconcile
from index_stage import project,HOME
from test_unified import fixture
from ledger import encode
from gateway_stage import Fault,query
class Durable(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:');init(self.db)
    def tearDown(self):self.db.close()
    def add(self,r):
        self.db.execute('INSERT OR IGNORE INTO evidence VALUES(?,?,?,?)',(r['war_id'],r['observed_at'],sha(r),encode(r)));self.db.commit()
    def row(self,state='inWar',obs='2026-12-01T12:00:00Z',end='20261202T000000.000Z'):
        w=fixture();w.update(state=state,endTime=end);return project(w,HOME,obs)
    def test_schedule_idempotency(self):
        a=self.row();b=self.row(obs='2026-12-01T13:00:00Z',end='20261202T003000.000Z')
        self.add(a);self.add(b);r=collect(self.db);self.assertEqual(r['schedule_events_inserted'],1)
        self.assertEqual(collect(self.db)['inserted'],0)
        e=next(e for e in ledger_page(self.db,HOME)['events'] if e['event_type']=='war_schedule_changed')
        self.assertEqual(e['schedule_revision'],1);self.assertNotEqual(e['previous_end_time'],e['new_end_time']);self.assertIsNone(e['actual_event_time'])
    def test_repeated_schedule(self):
        a=self.row();b=self.row(obs='2026-12-01T13:00:00Z',end='20261202T003000.000Z');c=self.row(obs='2026-12-01T14:00:00Z')
        es=schedule_events([a,b,c]);self.assertEqual(len({e['event_id'] for e in es}),2)
    def test_generation(self):
        self.add(self.row());collect(self.db);r=ledger_page(self.db,HOME,limit=1)
        with self.assertRaisesRegex(Fault,'CURSOR_GENERATION_MISMATCH'):ledger_page(self.db,HOME,r['next_cursor'])
        with self.assertRaisesRegex(Fault,'CURSOR_GENERATION_MISMATCH'):ledger_page(self.db,HOME,r['next_cursor'],token='0'*32)
        self.assertTrue(ledger_page(self.db,HOME,r['next_cursor'],token=r['generation'])['events'])
    def test_conflict_marks_existing(self):
        a=self.row();self.add(a);collect(self.db)
        b=dict(a,end_time='2026-12-02T00:30:00+00:00');self.add(b)
        r=collect(self.db);self.assertEqual(r['war_reviews'],1);self.assertEqual(r['inserted'],0)
        for e in ledger_page(self.db,HOME)['events']:self.assertTrue(e['review_pending']);self.assertEqual(e['ledger_status'],'active')
    def test_retract_and_no_resurrection(self):
        self.add(self.row());collect(self.db);e=ledger_page(self.db,HOME)['events'][0]
        self.assertEqual(review(self.db,e['event_id'],1,'retract','synthetic review'),2)
        collect(self.db);r=ledger_page(self.db,HOME)['events'][-1];self.assertEqual(r['ledger_status'],'retracted');self.assertFalse(r['delivery_eligible'])
        self.assertEqual(r['review_decision']['reason'],'synthetic review')
        with self.assertRaises(ValueError):review(self.db,e['event_id'],1,'retract','stale')
    def test_accept_review_digest(self):
        # Backfill earlier schedule transition changes the ordinal's meaning.
        a=self.row(obs='2026-12-01T12:00:00Z');c=self.row(obs='2026-12-01T14:00:00Z',end='20261202T010000.000Z')
        self.add(a);self.add(c);collect(self.db)
        b=self.row(obs='2026-12-01T13:00:00Z',end='20261202T003000.000Z');self.add(b);collect(self.db)
        k,p=self.db.execute('SELECT event_id,candidate FROM review_queue').fetchone()
        with self.assertRaises(ValueError):review(self.db,k,1,'accept','reviewed','invalid')
        self.assertEqual(review(self.db,k,1,'accept','verified corrected chronology',sha(json.loads(p))),2)
        self.assertEqual(json.loads(last(self.db,k)[2])['new_end_time'],b['end_time'])
        collect(self.db);self.assertEqual(self.db.execute('SELECT count(*) FROM review_queue').fetchone()[0],0)
    def test_final_regression(self):
        a=self.row('warEnded','2026-12-02T01:00:00Z');b=self.row(obs='2026-12-02T02:00:00Z')
        self.assertEqual(chronology([a,b])[1],'STATE_REGRESSION')
    def test_no_missing_retraction(self):
        self.add(self.row());collect(self.db);n=self.db.execute('SELECT count(*) FROM revisions').fetchone()[0]
        self.db.execute('DELETE FROM evidence');self.db.commit();collect(self.db);self.assertEqual(self.db.execute('SELECT count(*) FROM revisions').fetchone()[0],n)
    def test_reconciliation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);now=datetime.now(timezone.utc);obs=now-timedelta(seconds=5);w=fixture()
            def iso(x):return x.strftime('%Y%m%dT%H%M%S.000Z')
            w.update(state='inWar',startTime=iso(now-timedelta(hours=3)),endTime=iso(now+timedelta(hours=21)))
            (p/(HOME[1:]+'-latest.json')).write_text(json.dumps(dict(clan_tag=HOME,source='currentwar',observed_at=obs.isoformat(),raw=w,fingerprint=hashlib.sha256(json.dumps(w,sort_keys=True).encode()).hexdigest())))
            (p/(HOME[1:]+'-health.json')).write_text(json.dumps(dict(success=True,checked_at=obs.isoformat())))
            r=reconcile(self.db,p,HOME);self.assertEqual(r['index_reconciliation'],'CURRENT_OBSERVATION_NOT_INDEXED')
            self.add(project(w,HOME,obs.isoformat()));r=reconcile(self.db,p,HOME)
            self.assertEqual(r['index_reconciliation'],'MATCHED');self.assertTrue(r['current_war_confirmed']);self.assertFalse(r['notification_decision_eligible'])
    def test_gateway_generation_and_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'x.db'
            with sqlite3.connect(p) as db:init(db)
            q=dict(schema_version=1,operation='ledger_events',clan_tag=HOME)
            self.assertTrue(query(p,q,{HOME})['ok'])
            with self.assertRaises(Fault):query(p,q,set())
            with self.assertRaises(Fault):query(p,dict(q,generation='0'*32),{HOME})
