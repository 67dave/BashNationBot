import os, tempfile, unittest, subprocess, sys, configparser
from pathlib import Path
from unittest.mock import patch
from fixture import ai,gs
from test_parity import request
from test_question_capacity import large_question
import preview_entry as e
ROOT=Path(__file__).resolve().parent
class Preview(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.state=Path(self.temp.name);self.state.chmod(0o700)
        self.old=(ai.DB_PATH,gs.DB_PATH);self.addCleanup(self.restore)
        self.env=patch.dict(os.environ);self.env.start();self.addCleanup(self.env.stop)
        old=os.umask(0o077)
        try:self.ai,self.models=e.bind(self.state,True)
        finally:os.umask(old)
        self.s=e.build_service(self.state,self.ai,self.models)
    def restore(self):ai.DB_PATH,gs.DB_PATH=self.old
    def test_synthetic_article_rewrite_question(self):
        for i,r in enumerate((request(),request('rewrite'),large_question(32038))):
            r['request_id']=str(i+1)*32
            # Simulate worker's private umask.
            old=os.umask(0o077)
            try:
                v=self.s.dispatch(r);self.assertTrue(v['ok'],v)
                self.assertTrue(self.s.dispatch(r)['replayed'])
                rec=self.s.dispatch({'schema_version':1,'operation':'reconcile','request_id':r['request_id']})
                self.assertEqual(rec['state'],'ACCEPTED')
            finally:os.umask(old)
    def test_nonfixture_denied(self):
        r=request();r['input']['facts']['verified_story_facts'][0]['verified_statement']='Real data must not be used'
        self.assertEqual(self.s.dispatch(r)['error'],'PREVIEW_SYNTHETIC_ONLY')
        with self.ai.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM ai_generations').fetchone()[0],0)
    def test_live_refused(self):
        p=subprocess.run([sys.executable,'-I','-B',str(ROOT/'preview_entry.py'),'--live'],capture_output=True,timeout=5)
        self.assertEqual(p.returncode,78)
    def test_preview_sandbox(self):
        c=configparser.ConfigParser(interpolation=None);c.optionxform=str;c.read(ROOT/'preview-units'/'bnsn-ai-execution-website@.service');s=c['Service']
        self.assertEqual(s['PrivateNetwork'],'yes');self.assertEqual(s['RestrictAddressFamilies'],'AF_UNIX')
        self.assertEqual(s['InaccessiblePaths'],'/opt/bash-nation-bot')
        self.assertEqual(s['ReadWritePaths'],'/var/lib/bnsn-ai-execution-preview')
        self.assertNotIn('LoadCredential',s)
        self.assertTrue(s['ExecStart'].endswith('--preview'))
