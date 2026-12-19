import json, unittest
from unittest.mock import patch
from fixture import Fixture,ai,models
import parity as p
import broker as b

def request(kind='article'):
    facts={'verified_story_facts':[{'id':'f1','verified_statement':'Example Clan earned 30 stars.'}]}
    inp={'facts':facts,'voice':'desk','automatic':False}
    if kind=='rewrite':inp={'facts':{**facts,'current_article':{'headline':'Existing','summary':'Existing summary','body':'Existing story'},'requested_rewrite':'Make it clear'},'source':facts}
    if kind=='question':inp={'question':'Did the clan earn 40 stars?','snapshot':{'stars':30},'source_labels':['War archive']}
    return {'schema_version':1,'operation':'generate','request_id':'a'*32,'kind':kind,'input':inp}
def article():
    return {'headline':'Example Clan earns 30 stars','summary':'The clan earned 30 stars.','body':('The verified record describes a clan earning stars in battle. The archived result provides a factual basis for reporting the achievement, without assuming anything about individual attacks or strategy. The report recognizes the score and avoids claims not supported by the record. This is the available archived evidence for this report.'),'fact_ids':['f1']}
def response(out,status='completed',usage=True):
    return 200,{'status':status,'id':'resp_fixture','usage':{'input_tokens':500,'output_tokens':100} if usage else None,'output':[{'content':[{'type':'output_text','text':json.dumps(out)}]}]}
class Parity(unittest.TestCase):
    def setUp(self):
        self.fx=Fixture().__enter__();self.addCleanup(self.fx.__exit__,None,None,None)
        self.calls=[]
        def provider(payload):self.calls.append(payload);return response(article())
        self.s=p.Service(ai,models,provider,self.fx.lock,self.fx.root/'receipts')
    def rows(self):
        return self.fx.query('SELECT purpose,status,estimated_cost,headline,narrative,facts_json FROM ai_generations ORDER BY id')
    def test_article_and_replay(self):
        a=self.s.dispatch(request());self.assertTrue(a['ok'],a)
        self.assertEqual(a['output'],article());self.assertEqual(len(self.rows()),1)
        self.assertEqual(self.rows()[0][:2],('website_article','accepted'))
        self.assertEqual(self.rows()[0][3:5],(article()['headline'],article()['body']))
        self.assertNotIn('Example Clan',self.rows()[0][5])
        self.assertEqual(self.s.dispatch(request())['output'],article())
        self.assertEqual(len(self.calls),1)
        q=self.calls[0];self.assertEqual(q['text']['format']['name'],'bnsn_article')
        self.assertEqual(q['max_output_tokens'],1600);self.assertFalse(q['store'])
        self.assertEqual(json.loads(q['input']),{'facts':request()['input']['facts']})
    def test_restart(self):
        self.s.dispatch(request())
        s=p.Service(ai,models,lambda x:self.fail('duplicate dispatch'),self.fx.lock,self.fx.root/'receipts')
        self.assertTrue(s.dispatch(request())['replayed'])
    def test_conflict(self):
        self.s.dispatch(request());r=request();r['input']['voice']='dash'
        self.assertEqual(self.s.dispatch(r)['error'],'IDEMPOTENCY_CONFLICT')
    def test_correction(self):
        bad=article();bad['headline']='Example Clan earns 31 stars'
        with patch.object(self.s,'provider',side_effect=[response(bad),response(article())]) as mock:
            result=self.s.dispatch(request());self.assertTrue(result['ok'],result)
            self.assertEqual(result['attempts'],2);self.assertEqual(mock.call_count,2)
            self.assertIn('31',mock.call_args.args[0]['instructions'])
        self.assertEqual([r[:2] for r in self.rows()],[('website_article','failed'),('website_article_validation_retry','accepted')])
        self.assertTrue(self.s.dispatch(request())['replayed'])
    def test_no_third_attempt(self):
        bad=article();bad['body']='short'
        with patch.object(self.s,'provider',return_value=response(bad)) as mock:
            self.assertFalse(self.s.dispatch(request())['ok']);self.assertEqual(mock.call_count,2)
            self.assertFalse(self.s.dispatch(request())['ok']);self.assertEqual(mock.call_count,2)
    def test_correction_budget(self):
        self.fx.policy(daily=1);bad=article();bad['body']='short'
        with patch.object(self.s,'provider',return_value=response(bad)) as mock:
            self.assertEqual(self.s.dispatch(request())['error'],'CORE_POLICY_BLOCKED');self.assertEqual(mock.call_count,1)
    def test_rewrite(self):
        self.assertTrue(self.s.dispatch(request('rewrite'))['ok']);self.assertEqual(self.rows()[0][0],'website_article_rewrite')
        self.assertEqual(self.calls[0]['instructions'],p.w.REWRITE_INSTRUCTIONS)
    def test_rewrite_not_retried(self):
        bad=article();bad['body']='short'
        with patch.object(self.s,'provider',return_value=response(bad)) as m:
            self.assertFalse(self.s.dispatch(request('rewrite'))['ok']);self.assertEqual(m.call_count,1)
    def test_question(self):
        answer={'answer':'The clan earned 30 stars.','sources':['War archive']}
        with patch.object(self.s,'provider',return_value=response(answer)) as m:
            r=self.s.dispatch(request('question'));self.assertTrue(r['ok'],r);self.assertEqual(r['output'],answer)
            self.assertEqual(m.call_args.args[0]['max_output_tokens'],1400)
            self.assertEqual(m.call_args.args[0]['text']['format']['name'],'bnsn_data_answer')
    def test_question_numbers(self):
        with patch.object(self.s,'provider',return_value=response({'answer':'The clan earned 40 stars.','sources':['War archive']})):
            self.assertEqual(self.s.dispatch(request('question'))['failure_code'],'UNSUPPORTED_NUMBERS')
    def test_unknown_fact(self):
        bad=article();bad['fact_ids']=['unknown']
        with patch.object(self.s,'provider',return_value=response(bad)) as m:
            self.assertFalse(self.s.dispatch(request())['ok']);self.assertEqual(m.call_count,1)
    def test_missing_usage(self):
        with patch.object(self.s,'provider',return_value=response(article(),usage=False)):
            self.assertFalse(self.s.dispatch(request())['ok'])
        self.assertEqual(self.rows()[0][2],.05)
    def test_http_failure(self):
        with patch.object(self.s,'provider',return_value=(429,{'error':{'code':'rate_limit_exceeded','message':'PRIVATE'}})) as m:
            r=self.s.dispatch(request());self.assertEqual(r['http_status'],429);self.assertEqual(m.call_count,1)
        self.assertNotIn('PRIVATE',str(self.fx.query('SELECT failure_detail FROM ai_generations')))
    def test_missing_receipt(self):
        self.s.dispatch(request());(self.fx.root/'receipts'/('a'*32+'.json')).unlink()
        self.assertEqual(self.s.dispatch(request())['error'],'RESULT_RECONCILE');self.assertEqual(len(self.calls),1)
    def test_finish_failure(self):
        with patch.object(ai,'finish',side_effect=RuntimeError):
            self.assertEqual(self.s.dispatch(request())['error'],'PENDING_RECONCILE')
        self.assertEqual(self.s.dispatch(request())['error'],'PENDING_RECONCILE');self.assertEqual(len(self.calls),1)
    def test_request_fields(self):
        for field in ['instructions','model','key','correction_of','data_key','max_output_tokens']:
            r=request();r[field]='x'
            self.assertEqual(self.s.dispatch(r)['error'],'INVALID_REQUEST')
        self.assertEqual(self.rows(),[])
    def test_budget_preflight(self):
        with patch.object(models,'reservation',return_value=.00001):
            self.assertEqual(self.s.dispatch(request())['error'],'REQUEST_BUDGET')
        self.assertEqual(self.rows(),[])
    def test_unknown_usage_not_retry(self):
        with patch.object(self.s,'provider',side_effect=TimeoutError) as m:
            self.assertFalse(self.s.dispatch(request())['ok']);self.assertFalse(self.s.dispatch(request())['ok']);self.assertEqual(m.call_count,1)
if __name__=='__main__':unittest.main()
