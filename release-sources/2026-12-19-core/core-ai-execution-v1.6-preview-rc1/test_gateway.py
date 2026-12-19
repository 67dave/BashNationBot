import configparser, json, os, subprocess, sys, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parent
class Gateway(unittest.TestCase):
    def config(self,file):
        p=configparser.ConfigParser(interpolation=None);p.optionxform=str
        p.read(ROOT/'templates'/file);return p
    def test_socket_policy(self):
        s=self.config('bnsn-ai-execution-website.socket')['Socket']
        self.assertEqual(s['ListenStream'],'/run/bnsn-ai-execution-website.sock')
        self.assertEqual(s['SocketMode'],'0600')
        self.assertEqual(s['SocketUser'],'bnsn-website-ai')
        self.assertEqual(s['MaxConnections'],'1');self.assertEqual(s['Accept'],'yes')
    def test_worker_policy(self):
        s=self.config('bnsn-ai-execution-website@.service')['Service']
        for key,v in {'User':'bashbot','Group':'bashbot','RuntimeMaxSec':'120','MemoryMax':'256M','TasksMax':'8','NoNewPrivileges':'yes','ProtectSystem':'strict','StateDirectoryMode':'0700','UMask':'0077','StandardInput':'socket'}.items():
            self.assertEqual(s[key],v)
        self.assertTrue(s['ExecStart'].endswith('--live'))
        self.assertNotIn('ReadWritePaths',self.config('bnsn-ai-execution-website.socket')['Socket'])
    def test_live_refused(self):
        result=subprocess.run([sys.executable,'-I','-B',str(ROOT/'entry.py'),'--live'],capture_output=True,env={'PATH':'/usr/bin:/bin'},timeout=5)
        self.assertEqual(result.returncode,78);self.assertIn(b'LIVE ACTIVATION EXCLUDED',result.stderr)
    def test_process_socketpair(self):
        p=subprocess.run([sys.executable,'-I','-B',str(ROOT/'gateway_stage.py'),'--local'],capture_output=True,env={'PATH':'/usr/bin:/bin'},timeout=20,check=True)
        r=json.loads(p.stdout);self.assertEqual(r['settled_rows'],1)
        self.assertEqual(r['wrong_peer'],'PASS');self.assertEqual(r['contention'],'PASS')
    def test_fixture_rejects_other_directory(self):
        p=subprocess.run([sys.executable,'-I','-B',str(ROOT/'entry.py'),'--fixture-init','--fixture-dir',str(ROOT)],capture_output=True,env={'PATH':'/usr/bin:/bin'},timeout=5)
        self.assertNotEqual(p.returncode,0);self.assertFalse((ROOT/'clan.db').exists())
