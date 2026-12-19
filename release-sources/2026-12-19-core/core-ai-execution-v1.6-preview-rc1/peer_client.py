"""Synthetic stage client; does not use production paths."""
import json,socket,sys
path,mode=sys.argv[1:]
request={'schema_version':1,'operation':'generate','request_id':'a'*32,'kind':'article','input':{'facts':{'verified_story_facts':[{'id':'f1','verified_statement':'Example Clan earned 30 stars.'}]},'voice':'desk','automatic':False}}
try:
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(15);s.connect(path)
        if mode=='reconcile':request={'schema_version':1,'operation':'reconcile','request_id':'a'*32}
        if mode in ('request','reconcile'):s.sendall(json.dumps(request).encode()+b'\n')
        with s.makefile('rb') as f:
            out=json.loads(f.readline(32769))
        print(json.dumps({'ok':out['ok'],'error':out.get('error'),'replayed':out.get('replayed'),'generation_id':out.get('generation_id'),'state':out.get('state'),'attempt_count':out.get('attempt_count')}))
except PermissionError:
    print(json.dumps({'dac_denied':True}));sys.exit(3)
