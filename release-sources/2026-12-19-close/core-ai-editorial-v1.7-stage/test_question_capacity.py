import json,socket,threading,unittest,os
from unittest.mock import patch
from fixture import Fixture,ai,models
from parity import Service,validate,dumps
from test_parity import request,response
import broker as b

def large_question(size):
    r=request('question')
    # Keep the real nested-value constraints; distribute synthetic text.
    r['input']['snapshot']['observations']=['x'*1000 for _ in range(size//1000)]
    a=r['input']['snapshot']['observations']
    while len(dumps(r['input']).encode())>size:
        excess=len(dumps(r['input']).encode())-size
        if len(a[-1])>excess:a[-1]=a[-1][:-excess]
        else:a.pop()
    return r
class Capacity(unittest.TestCase):
    def setUp(self):
        self.fx=Fixture().__enter__();self.addCleanup(self.fx.__exit__,None,None,None)
        self.calls=[]
        def fake(payload):
            self.calls.append(payload)
            return response({'answer':'The clan earned 30 stars.','sources':['War archive']})
        self.s=Service(ai,models,fake,self.fx.lock,self.fx.root/'receipts')
    def test_observed_upper_size_passes_wire_validation(self):
        r=large_question(42000)
        self.assertGreater(len(dumps(r['input']).encode()),41000)
        self.assertEqual(validate(r)[1],'question')
        self.assertLess(len(b.encode(r).encode())+1,b.MAX_REQUEST)
    def test_typical_size_end_to_end_socketpair(self):
        r=large_question(32038)
        a,z=socket.socketpair()
        with a,z:
            t=threading.Thread(target=b.handle,args=(a,self.s,os.getuid()))
            t.start();z.settimeout(5)
            try:
                z.sendall(b.encode(r).encode()+b'\n')
                with z.makefile('rb') as f:out=json.loads(f.readline(b.MAX_RESPONSE+1))
                self.assertTrue(out['ok'],out)
            finally:t.join(5)
        self.assertEqual(len(self.calls),1)
        self.assertGreater(len(self.calls[0]['input'].encode()),30000)
        self.assertEqual(self.calls[0]['max_output_tokens'],1400)
        self.assertTrue(self.s.dispatch(r)['replayed']);self.assertEqual(len(self.calls),1)
    def test_large_request_budget_still_enforced(self):
        r=large_question(42000)
        out=self.s.dispatch(r)
        self.assertEqual(out['error'],'REQUEST_BUDGET')
        self.assertEqual(self.calls,[])
        self.assertEqual(self.fx.query('SELECT count(*) FROM ai_generations'),[(0,)])
    def test_max_question_rejected(self):
        r=large_question(49000)
        self.assertEqual(self.s.dispatch(r)['error'],'INPUT_BOUNDS')
        self.assertEqual(self.calls,[])
    def test_article_limit_unchanged(self):
        r=request('article');r['input']['facts']['extra']='x'*11000
        self.assertEqual(self.s.dispatch(r)['error'],'INPUT_BOUNDS')
    def test_rewrite_limit_unchanged(self):
        r=request('rewrite');r['input']['facts']['requested_rewrite']='x'*15000
        self.assertEqual(self.s.dispatch(r)['error'],'INPUT_BOUNDS')
    def test_response_limit_unchanged(self):
        self.assertEqual(b.MAX_RESPONSE,32768);self.assertEqual(b.MAX_REQUEST,65536)
    def test_question_compaction_is_lossless(self):
        r=large_question(32038)
        self.assertTrue(self.s.dispatch(r)['ok'])
        self.assertEqual(json.loads(self.calls[0]['input']),{'question':r['input']['question'],'verified_snapshot':r['input']['snapshot']})
