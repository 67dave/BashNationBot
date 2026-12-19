import json, os, socket, threading, unittest
from unittest.mock import patch
from fixture import Fixture,ai,gs,models
import broker as b

def sample(purpose='article_draft',rid='a'*32):
    inp={'brief':'Synthetic brief','source_facts':{'fixture':True,'stars':30}}
    if purpose=='article_rewrite':inp['draft']='Synthetic text'
    elif purpose=='data_question':inp={'question':'What is the score?','source_facts':{'stars':30}}
    return dict(schema_version=1,operation='generate',purpose=purpose,request_id=rid,input=inp)

def reply(**changes):
    data={'id':'resp_fixture','status':'completed','usage':{'input_tokens':100,'output_tokens':20},'output':[{'content':[{'type':'output_text','text':'Fixture result.'}]}]}
    data.update(changes)
    return data

class TestBroker(unittest.TestCase):
    def setUp(self):
        self.fx=Fixture().__enter__()
        self.addCleanup(self.fx.__exit__,None,None,None)
        self.calls=[]
        def provider(payload):
            self.calls.append(payload)
            self.assertEqual(self.fx.query('SELECT status,estimated_cost FROM ai_generations'),[('pending',0.05)])
            return reply()
        self.s=b.Service(ai,models,provider,self.fx.lock)
    def rows(self):
        return self.fx.query('SELECT status,estimated_cost,input_tokens,output_tokens,source_service,configuration_revision,facts_json,narrative,failure_code FROM ai_generations')
    def assert_error(self,r,code):
        self.assertFalse(r['ok']);self.assertEqual(r['error'],code)
    def test_reserve_settle_replay(self):
        r=self.s.dispatch(sample());self.assertTrue(r['ok'])
        self.assertEqual(r['text'],'Fixture result.')
        row=self.rows()[0];self.assertEqual(row[0],'accepted')
        self.assertAlmostEqual(row[1],models.estimated_cost(models.DEFAULT_MODEL,100,20))
        self.assertEqual(row[2:6],(100,20,'website',1))
        self.assertNotIn('Synthetic brief',row[6]);self.assertNotIn('fixture-only-not',row[6])
        self.assertEqual(row[7],'Fixture result.')
        self.assertTrue(self.s.dispatch(sample())['replayed'])
        self.assertEqual(len(self.calls),1);self.assertEqual(len(self.rows()),1)
    def test_changed_request(self):
        self.s.dispatch(sample());r=sample();r['input']['brief']='different'
        self.assert_error(self.s.dispatch(r),'IDEMPOTENCY_CONFLICT');self.assertEqual(len(self.calls),1)
    def test_changed_purpose(self):
        self.s.dispatch(sample())
        self.assert_error(self.s.dispatch(sample('data_question')),'IDEMPOTENCY_CONFLICT')
    def test_rewrite(self):
        self.assertTrue(self.s.dispatch(sample('article_rewrite'))['ok'])
    def test_question(self):
        self.assertTrue(self.s.dispatch(sample('data_question'))['ok'])
    def test_provider_shape(self):
        self.s.dispatch(sample());p=self.calls[0]
        self.assertEqual(set(p),{'model','instructions','input','reasoning','max_output_tokens','store'})
        self.assertFalse(p['store']);self.assertEqual(p['max_output_tokens'],1600)
        self.assertNotIn('fixture-only-not',json.dumps(p))
    def policy_denial(self,reason,**kw):
        self.fx.policy(**kw)
        self.assert_error(self.s.dispatch(sample()),'CORE_POLICY_BLOCKED')
        self.assertEqual(self.calls,[]);self.assertEqual(self.rows(),[])
        self.assertEqual(self.fx.query('SELECT source_service,reason_code,configuration_revision FROM ai_blocked_requests'),[('website',reason,2)])
    def test_disabled(self):self.policy_denial('GLOBAL_AI_DISABLED',enabled=False)
    def test_daily(self):self.policy_denial('DAILY_LIMIT_REACHED',daily=0)
    def test_monthly(self):self.policy_denial('MONTHLY_ALLOWANCE_REACHED',budget='0.04')
    def test_existing_budget_shared(self):
        # Simulate an existing Discord preview before Website reservation.
        ai.reserve('existing-preview','fp','preview',{},ai.settings())
        self.fx.policy(daily=1)
        self.assert_error(self.s.dispatch(sample()),'CORE_POLICY_BLOCKED')
        self.assertEqual(self.calls,[])
    def test_timeout_no_retry(self):
        with patch.object(self.s,'provider',side_effect=TimeoutError('private fixture exception')) as p:
            self.assert_error(self.s.dispatch(sample()),'FAILED_RECONCILE')
            self.assert_error(self.s.dispatch(sample()),'FAILED_RECONCILE');self.assertEqual(p.call_count,1)
        row=self.rows()[0];self.assertEqual(row[:2],('failed',0.05))
        self.assertEqual(row[8],'PROVIDER_FAILURE')
        self.assertNotIn('private fixture exception',str(self.fx.query('SELECT failure_detail FROM ai_generations')))
    def test_missing_usage_conservative(self):
        with patch.object(self.s,'provider',return_value=reply(usage=None)):
            self.assert_error(self.s.dispatch(sample()),'FAILED_RECONCILE')
        self.assertEqual(self.rows()[0][:2],('failed',0.05))
    def test_incomplete_charged(self):
        with patch.object(self.s,'provider',return_value=reply(status='incomplete')):
            self.assert_error(self.s.dispatch(sample()),'FAILED_RECONCILE')
        self.assertAlmostEqual(self.rows()[0][1],0.0002)
    def test_output_bound(self):
        with patch.object(self.s,'provider',return_value=reply(output=[{'content':[{'type':'output_text','text':'x'*13000}]}])):
            self.assert_error(self.s.dispatch(sample()),'FAILED_RECONCILE')
        self.assertEqual(self.rows()[0][8],'OUTPUT_BOUNDS')
    def test_escaped_response_bound(self):
        with patch.object(self.s,'provider',return_value=reply(output=[{'content':[{'type':'output_text','text':'x'+chr(1)*10000}]}])):
            self.assert_error(self.s.dispatch(sample()),'FAILED_RECONCILE')
        self.assertEqual(self.rows()[0][8],'OUTPUT_BOUNDS')
    def test_worker_interruption(self):
        with patch.object(self.s,'provider',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):self.s.dispatch(sample())
        self.assert_error(self.s.dispatch(sample()),'PENDING_RECONCILE')
        self.assertEqual(self.rows()[0][:2],('pending',0.05));self.assertEqual(self.calls,[])
    def test_failed_settlement(self):
        with patch.object(ai,'finish',side_effect=RuntimeError):
            self.assert_error(self.s.dispatch(sample()),'PENDING_RECONCILE')
        self.assert_error(self.s.dispatch(sample()),'PENDING_RECONCILE');self.assertEqual(len(self.calls),1)
    def test_lock_contention(self):
        with b.lock(self.fx.lock):
            self.assert_error(self.s.dispatch(sample()),'BUSY')
        self.assertEqual(self.rows(),[])
    def test_unsafe_lock(self):
        self.fx.lock.chmod(0o644)
        self.assert_error(self.s.dispatch(sample()),'UNSAFE_LOCK')
    def test_no_key(self):
        with patch.dict(os.environ,{'OPENAI_API_KEY':''}):
            self.assert_error(self.s.dispatch(sample()),'PROVIDER_UNAVAILABLE')
        self.assertEqual(self.rows(),[])
    def test_disallowed_model(self):
        with patch.dict(os.environ,{'OPENAI_MODEL':'gpt-5-mini'}):
            self.assert_error(self.s.dispatch(sample()),'MODEL_UNAVAILABLE')
        self.assertEqual(self.rows(),[])
    def test_operations_and_fields(self):
        for op in ['reserve','finish','settings','sql','read']:
            r=sample();r['operation']=op;self.assert_error(self.s.dispatch(r),'UNSUPPORTED_OPERATION')
        for field in ['model','key','url','prompt','system','token_limit']:
            r=sample();r[field]='x';self.assert_error(self.s.dispatch(r),'INVALID_REQUEST')
        self.assertEqual(self.rows(),[])
    def test_shape_and_bounds(self):
        r=sample();r['input']['brief']='x'*16001
        self.assert_error(self.s.dispatch(r),'INVALID_INPUT_SHAPE')
        r=sample();r['input']['source_facts']={'x':['x'*8000]*3}
        self.assert_error(self.s.dispatch(r),'INPUT_BOUNDS')
    def exchange(self,data,uid=None):
        a,c=socket.socketpair()
        with a,c:
            t=threading.Thread(target=b.handle,args=(a,self.s,os.getuid() if uid is None else uid))
            c.settimeout(4);t.start()
            try:
                if data:c.sendall(data)
                buf=b''
                while not buf.endswith(b'\n'):buf+=c.recv(65536)
                return json.loads(buf)
            finally:t.join(4)
    def test_socket(self):
        self.assertTrue(self.exchange(json.dumps(sample()).encode()+b'\n')['ok'])
    def test_wrong_peer_before_read(self):
        self.assert_error(self.exchange(b'',os.getuid()+1),'UNAUTHORIZED')
        self.assertEqual(self.rows(),[])
    def test_duplicate_fields(self):
        self.assert_error(self.exchange(b'{"schema_version":1,"schema_version":1}\n'),'INVALID_REQUEST')
    def test_multiple_frames(self):
        self.assert_error(self.exchange(b'{}\n{}\n'),'INVALID_FRAME')
    def test_large_frame(self):
        self.assert_error(self.exchange(b'x'* (b.MAX_REQUEST+1)),'REQUEST_TOO_LARGE')
    def test_nonfinite(self):
        self.assert_error(self.exchange(b'{"x":NaN}\n'),'INVALID_REQUEST')
    def test_fixture_integrity(self):
        self.s.dispatch(sample())
        self.assertEqual(self.fx.query('PRAGMA integrity_check'),[('ok',)])

if __name__=='__main__':unittest.main()
