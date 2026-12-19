import contextlib,hashlib,json,sqlite3,unittest
from unittest.mock import patch
from fixture import Fixture,ai,models
from test_parity import request,article,response
import parity as p
import broker as b
class Reconciliation(unittest.TestCase):
    def setUp(self):
        self.fx=Fixture().__enter__();self.addCleanup(self.fx.__exit__,None,None,None)
        self.s=p.Service(ai,models,lambda x:response(article()),self.fx.lock,self.fx.root/'receipts')
        self.r={'schema_version':1,'operation':'reconcile','request_id':'a'*32}
    def query(self):return self.s.dispatch(self.r)
    def snapshot(self):
        return {f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in [self.fx.db,*self.s.receipts.iterdir()]}
    def test_not_found_no_provider(self):
        with patch.object(self.s,'provider',side_effect=AssertionError('provider called')) as m:
            r=self.query();self.assertEqual(m.call_count,0)
        self.assertTrue(r['ok']);self.assertEqual(r['state'],'NO_RETAINED_ATTEMPTS');self.assertEqual(r['credit_disposition'],'UNKNOWN')
    def test_accepted_read_only(self):
        self.s.dispatch(request());before=self.snapshot()
        with patch.object(self.s,'provider',side_effect=AssertionError) as m:
            r=self.query();self.assertEqual(m.call_count,0)
        self.assertEqual(before,self.snapshot());self.assertEqual(r['state'],'ACCEPTED')
        self.assertEqual(r['attempt_count'],1);self.assertEqual(r['known_usage'],{'input_tokens':500,'output_tokens':100})
        self.assertTrue(r['all_usage_known']);self.assertEqual(r['credit_disposition'],'RETAIN')
        self.assertNotIn('Example Clan',json.dumps(r));self.assertNotIn('narrative',json.dumps(r));self.assertNotIn('provider_response_id',json.dumps(r))
    def test_two_attempts(self):
        bad=article();bad['headline']='Example Clan earns 31 stars'
        with patch.object(self.s,'provider',side_effect=[response(bad),response(article())]):
            self.assertTrue(self.s.dispatch(request())['ok'])
        r=self.query();self.assertEqual(r['attempt_count'],2)
        self.assertEqual([a['status'] for a in r['attempts']],['failed','accepted'])
        self.assertEqual([a['purpose'] for a in r['attempts']],['website_article','website_article_validation_retry'])
        self.assertEqual(r['known_usage'],{'input_tokens':1000,'output_tokens':200})
        self.assertTrue(r['all_usage_known'])
        self.assertAlmostEqual(r['ledger_estimated_cost_usd'],2*models.estimated_cost(models.DEFAULT_MODEL,500,100))
    def test_provider_unknown_usage(self):
        with patch.object(self.s,'provider',return_value=(429,{})):self.s.dispatch(request())
        r=self.query();self.assertEqual(r['state'],'FAILED');self.assertEqual(r['attempts'][0]['http_status'],429)
        self.assertIsNone(r['known_usage']);self.assertFalse(r['all_usage_known'])
        self.assertEqual(r['ledger_estimated_cost_usd'],.05)
    def test_pending(self):
        with patch.object(ai,'finish',side_effect=RuntimeError):self.s.dispatch(request())
        r=self.query();self.assertEqual(r['state'],'PENDING');self.assertIsNone(r['attempts'][0]['usage']);self.assertEqual(r['credit_disposition'],'RETAIN')
    def test_scope(self):
        # Legacy Core/Discord row is not exposed, even with same logical string.
        ai.reserve('a'*32,'fp','preview',{},ai.settings())
        self.assertEqual(self.query()['state'],'NO_RETAINED_ATTEMPTS')
    def test_no_enumeration_or_extra_fields(self):
        for key in ['clan_tag','limit','sql','kind','request_ids']:
            r={**self.r,key:'anything'};self.assertEqual(self.s.dispatch(r)['error'],'INVALID_REQUEST')
        self.assertEqual(self.s.dispatch({**self.r,'request_id':'*'})['error'],'INVALID_REQUEST')
    def test_busy(self):
        with b.lock(self.fx.lock):self.assertEqual(self.query()['error'],'BUSY')
    def test_missing_receipt(self):
        self.s.dispatch(request());(self.s.receipts/('a'*32+'.json')).unlink()
        r=self.query();self.assertEqual(r['state'],'NEEDS_RECONCILIATION');self.assertEqual(r['credit_disposition'],'RETAIN')
    def test_correction_blocked(self):
        self.fx.policy(daily=1);bad=article();bad['body']='short'
        with patch.object(self.s,'provider',return_value=response(bad)):self.s.dispatch(request())
        r=self.query();self.assertTrue(r['correction_blocked']);self.assertFalse(r['correction_interrupted']);self.assertEqual(r['attempt_count'],1)
    def test_known_zero_usage(self):
        status,data=response(article());data['usage']={'input_tokens':0,'output_tokens':0}
        data['status']='incomplete'
        with patch.object(self.s,'provider',return_value=(status,data)):self.s.dispatch(request())
        r=self.query();self.assertTrue(r['all_usage_known']);self.assertEqual(r['known_usage'],{'input_tokens':0,'output_tokens':0})
    def test_legacy_zero_usage_ambiguous(self):
        with patch.object(self.s,'provider',return_value=(429,{})):self.s.dispatch(request())
        f=next(self.s.receipts.glob('*.failure.json'));v=json.loads(f.read_text());v.pop('usage');f.write_text(json.dumps(v))
        r=self.query();self.assertEqual(r['attempts'][0]['usage_status'],'UNKNOWN')
    def test_conflicting_rows(self):
        self.s.dispatch(request());ai.reserve('WebsiteGatewayV11:'+'a'*32,'different','website_article',{},ai.settings())
        self.assertEqual(self.query()['error'],'RESULT_RECONCILE')
    def test_missing_database_not_created(self):
        self.fx.db.unlink()
        self.assertFalse(self.query()['ok']);self.assertFalse(self.fx.db.exists())
