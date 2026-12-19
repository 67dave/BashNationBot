import contextlib, datetime as dt, os, sqlite3, tempfile, threading, socket, unittest
from pathlib import Path
from unittest.mock import patch
import projection as p
import gateway as g
NOW=dt.datetime(2026,12,19,12,tzinfo=dt.timezone.utc)
G='a'*32
def lead(c,m):
    return dict(schema_version=1,visibility='PRIVATE_BACKEND',clan_tag=c,month=m,players=[
        dict(player_tag='#PPP',activity={'active_days':None},giveaway_eligibility=None)])
def ev(seq,clan=p.HOME,revision=1,status='active'):
    return dict(sequence=seq,event_id=('a' if seq in (1,4) else 'b')*64,
        clan_tag=clan,revision=revision,ledger_status=status,review_pending=True,war_review_pending=False,
        delivery_eligible=True,event_type='perfect_score_reached',sources=['/private/source'],review_decision={'action':'retract','reason':'operator secret','decided_at':NOW.isoformat()})
def fake_build(db,now):
    for x in [ev(1),ev(4,revision=2,status='retracted')]:
        clean=p.clean_event(x)
        db.execute('INSERT INTO events VALUES(?,?)',(x['sequence'],p.encode(clean)))
    for op,s in [('regular_coverage',''),('cwl_season_status','2026-12'),('cwl_season_status','2026-11')]:
        p.report(db,op,p.HOME,s,dict(schema_version=1,ok=True,clan_tag=p.HOME,season=s,notification_decision_eligible=False),5000)
    return {'generation':G,'canonical_last_success_at':NOW.isoformat(),'current_season':'2026-12'}
class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.dir=Path(self.temp.name);self.dir.chmod(0o700)
        self.path=self.dir/'active.db'
    def tearDown(self):self.temp.cleanup()
    def pub(self,kind,build):return p.publish(self.dir,kind,build,NOW,finish=lambda:NOW)
    def leadpub(self):return self.pub('leadership',lambda db,now:p.leadership_build(db,now,lead))
    def eventpub(self):return self.pub('events',fake_build)
    def req(self,kind,**kw):
        default=dict(schema_version=1,operation='leadership_summary' if kind=='leadership' else 'ledger_events',clan_tag=p.HOME)
        if kind=='leadership':default['month']='2026-12'
        default.update(kw);return default
    def q(self,kind,**kw):return g.query(kind,self.path,self.req(kind,**kw),NOW)
    def test_four_scopes_and_period(self):
        self.leadpub()
        for c in p.FAMILY:self.assertEqual(self.q('leadership',clan_tag=c)['clan_tag'],c)
        with self.assertRaisesRegex(p.Fault,'UNAUTHORIZED'):self.q('leadership',clan_tag='#OTHER')
        with self.assertRaisesRegex(p.Fault,'PERIOD_UNAVAILABLE'):self.q('leadership',month='2026-11')
    def test_partial_failure_previous(self):
        self.leadpub();old=self.path.read_bytes()
        def fail(db,now):
            p.leadership_build(db,now,lead);raise ValueError('interruption')
        with self.assertRaises(ValueError):self.pub('leadership',fail)
        self.assertEqual(old,self.path.read_bytes());self.assertFalse((self.dir/'.work.db').exists())
        self.leadpub();self.assertEqual((self.dir/'previous.db').read_bytes(),old)
    def test_reader_old_inode_atomic(self):
        self.leadpub()
        with p.read_db(self.path,immutable=True) as db:
            old=p.metadata(db)['generation']
            self.leadpub();self.assertEqual(p.metadata(db)['generation'],old)
        self.assertNotEqual(self.q('leadership')['generation'],old)
    def test_event_cursor_and_redaction(self):
        self.eventpub();r=self.q('events',limit=1)
        self.assertEqual(r['next_cursor'],1);self.assertTrue(r['has_more'])
        self.assertFalse(r['events'][0]['delivery_eligible']);self.assertNotIn('sources',r['events'][0]);self.assertNotIn('reason',r['events'][0]['review_decision'])
        r=self.q('events',after=1,generation=G)
        self.assertEqual(r['events'][0]['ledger_status'],'retracted');self.assertTrue(r['events'][0]['review_pending']);self.assertFalse(r['has_more'])
        with self.assertRaisesRegex(p.Fault,'CURSOR_INVALID'):self.q('events',after=3,generation=G)
        with self.assertRaisesRegex(p.Fault,'CURSOR_GENERATION_MISMATCH'):self.q('events',after=1,generation='b'*32)
        with self.assertRaisesRegex(p.Fault,'CURSOR_GENERATION_MISMATCH'):self.q('events',after=1)
    def test_denials(self):
        self.eventpub()
        for extra in [dict(clan_tag=p.FAMILY[1]),dict(operation='current_war'),dict(operation='SQL')]:
            with self.assertRaisesRegex(p.Fault,'UNAUTHORIZED'):self.q('events',**extra)
        for extra in [dict(sql='SELECT 1'),dict(limit=True),dict(limit=101),dict(after=-1)]:
            with self.assertRaisesRegex(p.Fault,'INVALID_REQUEST'):self.q('events',**extra)
        with self.assertRaisesRegex(p.Fault,'UNSUPPORTED_VERSION'):self.q('events',schema_version=True)
    def test_coverage(self):
        self.eventpub()
        self.assertFalse(self.q('events',operation='regular_coverage')['notification_decision_eligible'])
        self.assertEqual(self.q('events',operation='cwl_season_status',season='2026-11')['season'],'2026-11')
    def test_stale(self):
        self.eventpub()
        with self.assertRaisesRegex(p.Fault,'STALE_PROJECTION'):
            g.query('events',self.path,self.req('events'),NOW+dt.timedelta(seconds=901))
        def stale(db,now):m=fake_build(db,now);m['canonical_last_success_at']=(NOW-dt.timedelta(seconds=901)).isoformat();return m
        old=self.path.read_bytes()
        with self.assertRaisesRegex(p.Fault,'CANONICAL_STALE'):self.pub('events',stale)
        self.assertEqual(old,self.path.read_bytes())
    def test_set_lock(self):
        l=self.dir/'shared.lock';l.touch(mode=0o600)
        with p.locked(l):
            with self.assertRaisesRegex(p.Fault,'PROJECTION_BUSY'):
                with p.locked(l):pass
        with p.locked(l):pass
    def test_symlink_and_storage(self):
        (self.dir/'previous.db').symlink_to('/etc/passwd')
        with self.assertRaises(p.Fault):self.leadpub()
        (self.dir/'previous.db').unlink()
        with (self.dir/'previous.db').open('wb') as f:f.truncate(p.DB_CAP+1)
        with self.assertRaisesRegex(p.Fault,'EXISTING_STORAGE_CAP'):self.leadpub()
    def test_scope_guard(self):
        def wrong(c,m):return lead(p.HOME,m)
        with self.assertRaisesRegex(p.Fault,'LEADERSHIP_SCOPE'):self.pub('leadership',lambda db,n:p.leadership_build(db,n,wrong))
        self.assertFalse(self.path.exists())
        with self.assertRaisesRegex(p.Fault,'EVENT_SCOPE'):p.clean_event(ev(1,p.FAMILY[1]))
    def test_peer_and_framing(self):
        self.eventpub()
        def exchange(raw,uid):
            a,b=socket.socketpair()
            with a,b,patch('gateway.clock',return_value=NOW):
                # query gets clock from gateway
                t=threading.Thread(target=g.handle,args=(b,'events',self.path,uid));t.start()
                if raw:a.sendall(raw)
                a.settimeout(5)
                with a.makefile('rb') as f:r=p.decode(f.readline(1024*1024+1))
                t.join(5);self.assertFalse(t.is_alive());return r
        self.assertEqual(exchange(b'',os.getuid()+1)['error'],'UNAUTHORIZED')
        self.assertTrue(exchange(p.encode(self.req('events')).encode()+b'\n',os.getuid())['ok'])
        self.assertEqual(exchange(b'{"schema_version":1,"schema_version":1}\n',os.getuid())['error'],'INVALID_REQUEST')
        self.assertEqual(exchange(b'{}\n{}\n',os.getuid())['error'],'INVALID_REQUEST')
        self.assertEqual(exchange(b'x'*4097+b'\n',os.getuid())['error'],'INVALID_REQUEST')
    def test_response_bound(self):
        self.assertEqual(p.decode(g.wire('events',{'x':'x'*(1024*1024)}))['error'],'RESOURCE_LIMIT')
    def test_source_transaction_and_coverage(self):
        # Run the actual accepted durable ledger_page in a fixture canonical DB.
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parent/'reference-event'))
        try:
            import durable
            canonical=self.dir/'canonical.db'
            with contextlib.closing(sqlite3.connect(canonical)) as db:
                durable.init(db)
                db.execute("UPDATE ledger_meta SET value=? WHERE key='generation'",(G,))
                db.execute('INSERT INTO ledger_meta VALUES (?,?)',('last_success_at',NOW.isoformat()))
                db.execute('CREATE TABLE stage_reports(operation,clan_tag,season,payload)')
                for op,s in [('regular_coverage',''),('cwl_season_status','2026-12'),('cwl_season_status','2026-11')]:
                    for c in (p.HOME,p.FAMILY[1]):
                        db.execute('INSERT INTO stage_reports VALUES(?,?,?,?)',(op,c,s,p.encode(dict(schema_version=1,ok=True,clan_tag=c,season=s,notification_decision_eligible=False))))
                for x in (ev(1),ev(2,p.FAMILY[1]),ev(4,revision=2,status='retracted')):
                    db.execute('INSERT INTO revisions(sequence,event_id,revision,clan_tag,recorded_at,status,payload) VALUES(?,?,?,?,?,?,?)',
                        (x['sequence'],x['event_id'],x['revision'],x['clan_tag'],NOW.isoformat(),x['ledger_status'],p.encode(x)))
                db.execute('INSERT INTO review_queue VALUES(?,?,?,?,?,?)',('a'*64,p.HOME,2,'private',None,NOW.isoformat()))
                db.commit()
            canonical.chmod(0o600)
            before=canonical.read_bytes()
            outdir=self.dir/'output';outdir.mkdir(mode=0o700)
            p.publish(outdir,'events',lambda db,n:p.event_build(db,n,canonical,durable.ledger_page,durable.generation),NOW,finish=lambda:NOW)
            r=g.query('events',outdir/'active.db',self.req('events'),NOW)
            self.assertEqual([e['sequence'] for e in r['events']],[1,4]);self.assertTrue(all(e['review_pending'] for e in r['events']))
            self.assertEqual(canonical.read_bytes(),before)
        finally:sys.path.pop(0)
if __name__=='__main__':unittest.main()
