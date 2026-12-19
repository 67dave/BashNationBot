"""Temporary socket/process integration harness. No persistent system changes."""
import argparse, contextlib, fcntl, json, os, pwd, resource, shutil, socket, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
files=('entry.py','peer_client.py','broker.py','parity.py','reconciliation.py','receipts.py','transport.py','website_contract.py','fixture.py','fixture-schema.sql','test_parity.py')
def usercmd(user,cmd):
    return ['/usr/sbin/runuser','-u',user,'--',*cmd] if user else cmd
def run(cmd,**kw):return subprocess.run(cmd,check=True,timeout=20,**kw)
def main():
    a=argparse.ArgumentParser();a.add_argument('--local',action='store_true');args=a.parse_args()
    if not args.local and os.geteuid()!=0:raise RuntimeError('ROOT_REQUIRED_FOR_PEER_TEST')
    worker=None if args.local else 'bashbot'
    consumer=None if args.local else 'bnsn-online-admin'
    worker_uid=os.geteuid() if not worker else pwd.getpwnam(worker).pw_uid
    consumer_uid=os.geteuid() if not consumer else pwd.getpwnam(consumer).pw_uid
    if not args.local:assert worker_uid!=0 and consumer_uid!=0 and worker_uid!=consumer_uid
    with tempfile.TemporaryDirectory(prefix='bnsn-ai-gateway-stage-',dir='/tmp') as td:
        root=Path(td);root.chmod(0o711)
        code=root/'code';code.mkdir(mode=0o755);code.chmod(0o755);private=root/'private';private.mkdir(mode=0o700)
        for f in files:
            shutil.copyfile(ROOT/f,code/f);(code/f).chmod(0o644)
        (code/'reference').mkdir(mode=0o755);(code/'reference').chmod(0o755)
        for f in (ROOT/'reference').glob('*.py'):
            shutil.copyfile(f,code/'reference'/f.name);(code/'reference'/f.name).chmod(0o644)
        if worker:os.chown(private,worker_uid,pwd.getpwnam(worker).pw_gid)
        base=['/usr/bin/python3','-I','-B',str(code/'entry.py')]
        env={'PATH':'/usr/bin:/bin'}
        run(usercmd(worker,base+['--fixture-init','--fixture-dir',str(private)]),env=env)
        disabled=subprocess.run(base+['--live'],capture_output=True,env=env,timeout=10)
        assert disabled.returncode==78
        if args.local:
            # Local execution sandbox may forbid socket() while allowing socketpair().
            request={'schema_version':1,'operation':'generate','request_id':'a'*32,'kind':'article','input':{'facts':{'verified_story_facts':[{'id':'f1','verified_statement':'Example Clan earned 30 stars.'}]},'voice':'desk','automatic':False}}
            def local_transaction(uid,send,req=request):
                server,client=socket.socketpair()
                with server,client:
                    client.settimeout(5)
                    if send:client.sendall(json.dumps(req).encode()+b'\n')
                    run(base+['--fixture-connection','--fixture-dir',str(private),'--peer-uid',str(uid)],stdin=server,capture_output=True,env=env)
                    with client.makefile('rb') as f:return json.loads(f.readline(32769))
            first=local_transaction(consumer_uid,True)
            assert first['ok'] and not first['replayed'],first
            second=local_transaction(consumer_uid,True)
            assert second['ok'] and second['replayed'],second
            assert local_transaction(consumer_uid+1,False)['error']=='UNAUTHORIZED'
            reconciled=local_transaction(consumer_uid,True,{'schema_version':1,'operation':'reconcile','request_id':'a'*32})
            assert reconciled['state']=='ACCEPTED' and reconciled['attempt_count']==1
            with open(private/'gateway.lock','rb') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                assert local_transaction(consumer_uid,True)['error']=='BUSY'
            with contextlib.closing(sqlite3.connect('file:'+str(private/'clan.db')+'?mode=ro',uri=True)) as db:
                assert db.execute('SELECT count(*),min(status) FROM ai_generations').fetchone()==(1,'accepted')
            print(json.dumps({'mode':'local-socketpair','settled_rows':1,'wrong_peer':'PASS','contention':'PASS','live_disabled':'PASS','reconciliation':'PASS','actual_UID_DAC_test':'pending production stage'}))
            return
        path=str(root/'gateway.sock')
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(path);os.chmod(path,0o600)
            if consumer:os.chown(path,consumer_uid,pwd.getpwnam(consumer).pw_gid)
            listener.listen(1);listener.settimeout(10)
            def transaction(client_user,mode,expected_uid=consumer_uid):
                t=time.monotonic()
                cmd=usercmd(client_user,['/usr/bin/python3','-I','-B',str(code/'peer_client.py'),path,mode])
                with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env) as client:
                    try:
                        conn,_=listener.accept()
                        with conn:
                            proc=run(usercmd(worker,base+['--fixture-connection','--fixture-dir',str(private),'--peer-uid',str(expected_uid)]),stdin=conn,capture_output=True,env=env)
                        data,err=client.communicate(timeout=15)
                        assert client.returncode==0,('client_failed',client.returncode)
                        return json.loads(data),round((time.monotonic()-t)*1000,1)
                    finally:
                        if client.poll() is None:client.kill()
            first,latency=transaction(consumer,'request')
            assert first['ok'] and first['replayed'] is False,first
            second,replay_latency=transaction(consumer,'request')
            assert second['ok'] and second['replayed'] is True and second['generation_id']==first['generation_id'],second
            reconciled,reconcile_latency=transaction(consumer,'reconcile')
            assert reconciled['ok'] and reconciled['state']=='ACCEPTED' and reconciled['attempt_count']==1,reconciled
            # Wrong peer sends no bytes. Local run uses expected UID mismatch;
            # production actual root UID differs from the existing authorized account.
            denied,_=transaction(None,'no-request',consumer_uid+1 if args.local else consumer_uid)
            assert denied['error']=='UNAUTHORIZED',denied
            with open(private/'gateway.lock','rb') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                busy,_=transaction(consumer,'request')
                assert busy['error']=='BUSY',busy
            if not args.local:
                result=subprocess.run(usercmd('nobody',['/usr/bin/python3','-I','-B',str(code/'peer_client.py'),path,'request']),env=env,capture_output=True,timeout=10)
                assert result.returncode==3 and json.loads(result.stdout)['dac_denied']
                # Website fixture client must not inspect private accounting or receipts.
                probe=subprocess.run(usercmd(consumer,['/usr/bin/python3','-I','-B','-c','import sys; open(sys.argv[1],"rb").close()',str(private/'clan.db')]),env=env,capture_output=True,timeout=10)
                assert probe.returncode!=0 and b'PermissionError' in probe.stderr
            with contextlib.closing(sqlite3.connect('file:'+str(private/'clan.db')+'?mode=ro',uri=True)) as db:
                assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
                assert db.execute('SELECT count(*),min(status) FROM ai_generations').fetchone()==(1,'accepted')
            print(json.dumps({'mode':'local-same-uid' if args.local else 'production-isolated-existing-identities','worker_uid':worker_uid,'peer_uid':consumer_uid,'first_ms':latency,'replay_ms':replay_latency,'reconcile_ms':reconcile_latency,'reconciliation':'PASS','max_child_rss_KiB':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,'settled_rows':1,'wrong_peer':'PASS','contention':'PASS','dac_denial':'not tested locally' if args.local else 'PASS','private_db_denial':'not tested locally' if args.local else 'PASS','live_disabled':'PASS'}))
if __name__=='__main__':main()
