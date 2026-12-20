import unittest,hashlib
from unittest.mock import patch
from pathlib import Path
from fixture import Fixture,ai,models
import parity as p
import website_contract as w
from test_parity import request,article,response

def body(n):
    return ' '.join(['verified']*n)
class Editorial(unittest.TestCase):
    def setUp(self):
        self.fx=Fixture().__enter__();self.addCleanup(self.fx.__exit__,None,None,None)
        self.calls=[]
        def provider(payload):
            self.calls.append(payload)
            result=article();result['body']=body(300)
            return response(result)
        self.s=p.Service(ai,models,provider,self.fx.lock,self.fx.root/'receipts')
    def validate_length(self,n,kind='article'):
        a=article();a['body']=body(n)
        return p.checked_output(kind,request(kind)['input'],a)
    def test_new_bounds(self):
        for n in (45,80,220,221,300,400):
            self.assertEqual(len(self.validate_length(n)['body'].split()),n)
        for n in (44,401):
            with self.assertRaises(w.ArticleCorrectionNeeded):self.validate_length(n)
    def test_rewrite_bounds(self):
        self.assertEqual(len(self.validate_length(400,'rewrite')['body'].split()),400)
        with self.assertRaises(w.ArticleCorrectionNeeded):self.validate_length(401,'rewrite')
    def test_rich_article(self):
        r=request()
        r['input']['facts']['verified_story_facts']+=[{'id':f'f{i}','verified_statement':f'Synthetic observation {i}: a lineup comparison and recorded scoring evidence are available for editorial consideration.'} for i in range(2,32)]
        self.assertLess(len(p.dumps(r['input']['facts']).encode()),10000)
        result=self.s.dispatch(r);self.assertTrue(result['ok'],result)
        self.assertEqual(len(result['output']['body'].split()),300)
        self.assertEqual(len(self.calls),1);self.assertEqual(self.calls[0]['max_output_tokens'],1600)
        self.assertEqual(self.s.dispatch(r)['replayed'],True);self.assertEqual(len(self.calls),1)
    def test_automatic_prompt(self):
        r=request();r['input']['automatic']=True;r['input']['voice']='dash'
        result=self.s.dispatch(r);self.assertTrue(result['ok'],result)
        text=self.calls[0]['instructions']
        self.assertIn('A score snapshot alone does not establish a comeback',text)
        self.assertIn(w.AUTO_SUFFIX,text);self.assertIn('Editorial voice:',text)
        self.assertIn('45–400',text)
    def test_long_rewrite(self):
        result=self.s.dispatch(request('rewrite'));self.assertTrue(result['ok'],result)
        self.assertIn('45–400',self.calls[0]['instructions'])
        self.assertEqual(len(result['output']['body'].split()),300)
        self.assertEqual(self.calls[0]['max_output_tokens'],1600)
    def test_long_correction(self):
        a=article();a['body']=body(401);b=article();b['body']=body(400)
        with patch.object(self.s,'provider',side_effect=[response(a),response(b)]) as fake:
            result=self.s.dispatch(request());self.assertTrue(result['ok'],result)
            self.assertEqual(result['attempts'],2);self.assertEqual(fake.call_count,2)
            self.assertIn('45–400',fake.call_args.args[0]['instructions'])
    def test_unsupported_number_unchanged(self):
        a=article();a['body']=body(299)+' 9999'
        with self.assertRaises(w.UnsupportedArticleNumbers):p.checked_output('article',request()['input'],a)
    def test_unknown_evidence_unchanged(self):
        a=article();a['body']=body(300);a['fact_ids']=['not-present']
        with self.assertRaises(ValueError):p.checked_output('article',request()['input'],a)
    def test_question_unchanged(self):
        req=request('question')
        with patch.object(self.s,'provider',return_value=response({'answer':'The clan earned 30 stars.','sources':['War archive']})) as fake:
            v=self.s.dispatch(req);self.assertTrue(v['ok'],v)
            self.assertEqual(fake.call_args.args[0]['max_output_tokens'],1400)
            self.assertEqual(fake.call_args.args[0]['instructions'],w.DATA_QUESTION_INSTRUCTIONS+w.QUESTION_SUFFIX)
    def test_no_wire_change(self):
        r=request();r['input']['length']='extended'
        self.assertEqual(self.s.dispatch(r)['error'],'INVALID_INPUT');self.assertEqual(self.calls,[])
    def test_unchanged_parity_source(self):
        self.assertEqual(hashlib.sha256((Path(__file__).parent/'parity.py').read_bytes()).hexdigest(),'60ad7f74cac7c6e4a6b0488909055ec1bbf70fb42c6bdb8f390ae62eeb36f1da')
if __name__=='__main__':unittest.main()
