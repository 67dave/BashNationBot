import json, ssl, signal, unittest, os, socket
import broker as b
from unittest.mock import patch
import transport as t
import parity as p
import receipts
from fixture import Fixture,ai,models
from test_parity import request,article,response
class Reply:
    def __init__(self,status=200,body=b'{}',headers=None):
        self.status=status;self.body=body;self.headers=headers or {};self.i=0
    def getheader(self,k,default=None):return self.headers.get(k,default)
    def read(self,n):
        chunk=self.body[self.i:self.i+n];self.i+=len(chunk);return chunk
class Conn:
    def __init__(self,response):self.reply=response;self.posts=[];self.closed=False
    def request(self,*a,**kw):self.posts.append((a,kw))
    def getresponse(self):return self.reply
    def close(self):self.closed=True
class TransportTests(unittest.TestCase):
    def bind(self,reply):
        conn=Conn(reply);calls=[]
        def factory(*a,**kw):calls.append((a,kw));return conn
        return t.Transport(connection_factory=factory),conn,calls
    def test_disabled_by_default(self):
        with self.assertRaisesRegex(t.TransportError,'NETWORK_NOT_AUTHORIZED'):t.Transport()
    def test_fixed_endpoint_verified_tls(self):
        tx,c,cs=self.bind(Reply(body=b'{"status":"completed"}'))
        self.assertEqual(tx({'model':'fixture'},'fixture-key'),(200,{'status':'completed'}))
        self.assertEqual(cs[0][0],('api.openai.com',443))
        context=cs[0][1]['context'];self.assertTrue(context.check_hostname);self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED)
        args,kw=c.posts[0];self.assertEqual(args,('POST','/v1/responses'))
        self.assertEqual(kw['headers']['Authorization'],'Bearer fixture-key')
        self.assertEqual(json.loads(kw['body']),{'model':'fixture'})
        self.assertTrue(c.closed);self.assertEqual(len(cs),1)
    def test_redirect_not_followed(self):
        tx,c,cs=self.bind(Reply(302,b'',{'Location':'https://invalid.example/'}))
        self.assertEqual(tx({},'fixture-key'),(302,{}));self.assertEqual(len(cs),1);self.assertTrue(c.closed)
    def test_nonjson_401(self):
        tx,c,_=self.bind(Reply(401,b'not JSON'))
        self.assertEqual(tx({},'fixture-key'),(401,{}));self.assertTrue(c.closed)
    def test_invalid_json_200(self):
        tx,c,_=self.bind(Reply(body=b'{"a":1,"a":2}'))
        with self.assertRaisesRegex(t.TransportError,'INVALID_PROVIDER_RESPONSE'):tx({},'fixture-key')
        self.assertTrue(c.closed)
    def test_length_bound(self):
        tx,c,_=self.bind(Reply(headers={'Content-Length':str(t.MAX_BODY+1)}))
        with self.assertRaisesRegex(t.TransportError,'PROVIDER_RESPONSE_TOO_LARGE'):tx({},'fixture-key')
        self.assertTrue(c.closed)
    def test_stream_bound(self):
        tx,c,_=self.bind(Reply(body=b'x'*(t.MAX_BODY+1)))
        with self.assertRaisesRegex(t.TransportError,'PROVIDER_RESPONSE_TOO_LARGE'):tx({},'fixture-key')
        self.assertTrue(c.closed)
    def test_truncated_body(self):
        tx,c,_=self.bind(Reply(body=b'{}',headers={'Content-Length':'10'}))
        with self.assertRaisesRegex(t.TransportError,'INVALID_PROVIDER_RESPONSE'):tx({},'fixture-key')
    def test_encoding(self):
        tx,_,_=self.bind(Reply(headers={'Content-Encoding':'gzip'}))
        with self.assertRaisesRegex(t.TransportError,'PROVIDER_RESPONSE_ENCODING'):tx({},'fixture-key')
    def test_bad_key(self):
        tx,c,cs=self.bind(Reply())
        with self.assertRaisesRegex(t.TransportError,'PROVIDER_CREDENTIAL_INVALID'):tx({},'bad\nsecret')
        self.assertFalse(cs)
    def test_provider_exception_sanitized(self):
        tx,c,cs=self.bind(Reply())
        with patch.object(c,'getresponse',side_effect=OSError('private token')):
            with self.assertRaisesRegex(t.TransportError,'^PROVIDER_TRANSPORT_FAILURE$'):tx({},'fixture-key')
        self.assertEqual(len(c.posts),1);self.assertTrue(c.closed)
    def test_deadline(self):
        tx,c,cs=self.bind(Reply())
        # Fire the installed handler after construction and request dispatch.
        # Do not depend on how fast the host loads its CA certificate bundle.
        with patch.object(c,'getresponse',side_effect=lambda:signal.raise_signal(signal.SIGALRM)):
            with self.assertRaisesRegex(t.TransportError,'PROVIDER_TIMEOUT'):tx({},'fixture-key')
        self.assertEqual(len(c.posts),1)
        self.assertTrue(c.closed);self.assertEqual(signal.getitimer(signal.ITIMER_REAL),(0.0,0.0))
    def test_actual_timer_expires(self):
        import time
        previous=signal.getsignal(signal.SIGALRM)
        with self.assertRaisesRegex(t.TransportError,'PROVIDER_TIMEOUT'):
            with t.deadline(.02):
                time.sleep(.2)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL),(0.0,0.0))
        self.assertEqual(signal.getsignal(signal.SIGALRM),previous)
class Reconciliation(unittest.TestCase):
    def setUp(self):
        self.fx=Fixture().__enter__();self.addCleanup(self.fx.__exit__,None,None,None)
        self.s=p.Service(ai,models,lambda x:response(article()),self.fx.lock,self.fx.root/'receipts')
    def test_401_stable_after_restart(self):
        with patch.object(self.s,'provider',return_value=(401,{'error':{'message':'PRIVATE'}})):
            r=self.s.dispatch(request());self.assertEqual(r['http_status'],401)
        s=p.Service(ai,models,lambda x:self.fail('re-dispatch'),self.fx.lock,self.fx.root/'receipts')
        q=s.dispatch(request());self.assertEqual(q,{**r,'replayed':True})
        self.assertNotIn('PRIVATE',str(list((self.fx.root/'receipts').glob('*'))[0].read_text()))
    def test_429_stable(self):
        with patch.object(self.s,'provider',return_value=(429,{})):
            r=self.s.dispatch(request())
        self.assertEqual(self.s.dispatch(request()),{**r,'replayed':True})
    def test_correction_block_stable(self):
        self.fx.policy(daily=1);bad=article();bad['body']='short'
        with patch.object(self.s,'provider',return_value=response(bad)):
            r=self.s.dispatch(request())
        self.assertTrue(r['correction_blocked']);self.assertEqual(self.s.dispatch(request()),{**r,'replayed':True})
    def test_failure_receipt_unavailable(self):
        with patch.object(self.s,'provider',return_value=(401,{})),patch.object(self.s.journal,'put',side_effect=OSError):
            self.assertEqual(self.s.dispatch(request())['error'],'PENDING_RECONCILE')
        self.assertEqual(self.s.dispatch(request())['error'],'PENDING_RECONCILE')
    def test_result_receipt_unavailable(self):
        with patch.object(self.s.journal,'put',side_effect=OSError):
            self.assertEqual(self.s.dispatch(request())['error'],'PENDING_RECONCILE')
        self.assertEqual(self.fx.query('SELECT status,estimated_cost FROM ai_generations'),[('pending',.05)])
    def test_receipt_cap_pre_reserve(self):
        with patch.object(receipts,'MAX_BYTES',1):
            self.assertEqual(self.s.dispatch(request())['error'],'RECEIPT_CAPACITY')
        # Zero receipts, cap must still be enforced.
        self.assertEqual(self.fx.query('SELECT count(*) FROM ai_generations'),[(0,)])
    def test_real_adapter_wiring_with_fake_https(self):
        status,data=response(article());c=Conn(Reply(status,json.dumps(data).encode()))
        transport=t.Transport(connection_factory=lambda *a,**k:c)
        self.s.transport=transport
        q=self.s.dispatch(request());self.assertTrue(q['ok'],q)
        self.assertEqual(len(c.posts),1);self.assertTrue(c.closed)
    def test_key_echo_rejected(self):
        bad=article();bad['body']+=' fixture-only-not-a-provider-key'
        with patch.object(self.s,'provider',return_value=response(bad)):
            r=self.s.dispatch(request());self.assertEqual(r['failure_code'],'SENSITIVE_OUTPUT_REJECTED')
        self.assertNotIn('fixture-only-not-a-provider-key',str(self.fx.query('SELECT narrative,failure_detail FROM ai_generations')))
    def test_sensitive_input_rejected_before_reservation(self):
        r=request();r['input']['facts']['verified_story_facts'][0]['verified_statement']='fixture-only-not-a-provider-key'
        self.assertEqual(self.s.dispatch(r)['error'],'SENSITIVE_INPUT_REJECTED')
        self.assertEqual(self.fx.query('SELECT count(*) FROM ai_generations'),[(0,)])
    def test_socketpair_main_thread_transport(self):
        status,data=response(article());c=Conn(Reply(status,json.dumps(data).encode()))
        self.s.transport=t.Transport(connection_factory=lambda *a,**k:c)
        a,z=socket.socketpair()
        with a,z:
            z.sendall(json.dumps(request()).encode()+b'\n')
            b.handle(a,self.s,os.getuid())
            self.assertTrue(json.loads(z.makefile('rb').readline())['ok'])
        self.assertEqual(len(c.posts),1)
    def test_wrong_uid_never_calls_transport(self):
        c=Conn(Reply())
        self.s.transport=t.Transport(connection_factory=lambda *a,**k:c)
        a,z=socket.socketpair()
        with a,z:
            b.handle(a,self.s,os.getuid()+1)
            self.assertEqual(json.loads(z.makefile('rb').readline())['error'],'UNAUTHORIZED')
        self.assertEqual(c.posts,[])
