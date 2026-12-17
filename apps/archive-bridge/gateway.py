import os,json,re,time,socket,struct,pwd
from pathlib import Path
CAP=16*1024*1024
MAX_RESPONSE=1024*1024
PATH=Path('/var/lib/bnsn-archive-bridge/metadata.json')
ID=re.compile(r'[A-Za-z0-9_-]{1,100}\Z')
def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d: raise ValueError('duplicate key')
        d[k]=v
    return d
def reject_constant(x): raise ValueError('nonfinite')
def request(raw):
    if len(raw)>4096: raise ValueError('request too large')
    q=json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=reject_constant)
    if not isinstance(q,dict) or type(q.get('schema_version')) is not int or q['schema_version']!=1: raise ValueError('schema')
    op=q.get('operation')
    fields={'summary':set(),'list_episodes':{'after','limit'},'episode':{'episode_id'},'recognition':{'episode_id','offset','limit'}}
    if not isinstance(op,str) or op not in fields or set(q)-fields[op]-{'schema_version','operation'}: raise ValueError('operation/fields')
    for k in ('episode_id','after'):
        if k in q and (not isinstance(q[k],str) or not ID.fullmatch(q[k])): raise ValueError(k)
    if op in ('episode','recognition') and 'episode_id' not in q: raise ValueError('episode required')
    if type(q.get('limit',20)) is not int or not 1<=q.get('limit',20)<=50: raise ValueError('limit')
    if type(q.get('offset',0)) is not int or not 0<=q.get('offset',0)<=250000: raise ValueError('offset')
    return q

def load(path):
    with open(path,'rb') as f: raw=f.read(CAP+1)
    if len(raw)>CAP: raise ValueError('projection size')
    p=json.loads(raw,object_pairs_hook=unique,parse_constant=reject_constant)
    if p['schema_version']!=1 or not -5<=time.time()-p['generated_epoch']<=900: raise ValueError('projection stale')
    return p

def query(p,q):
    op=q['operation']; eps=p['episodes']; limit=q.get('limit',20)
    if op=='summary': return p['summary']
    if op=='list_episodes':
        ids=sorted(k for k in eps if k>q.get('after',''))[:limit+1]; page=ids[:limit]
        return {'episodes':[eps[k]['detail']['episode'] for k in page],'next_after':page[-1] if len(ids)>limit else None}
    e=eps.get(q['episode_id'])
    if e is None: return {'match_status':'NOT_FOUND'}
    if op=='episode': return e['detail']
    offset=q.get('offset',0); r=dict(e['recognition']); r['occurrences']=e['occurrences'][offset:offset+limit]; r['next_offset']=offset+limit if len(e['occurrences'])>offset+limit else None
    return r

def encode(obj):
    b=json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()+b'\n'
    if len(b)>MAX_RESPONSE: raise ValueError('response size')
    return b

def read_request(s):
    deadline=time.monotonic()+4; b=b''
    while b'\n' not in b:
        s.settimeout(max(.001,deadline-time.monotonic())); chunk=s.recv(min(1024,4097-len(b)))
        if not chunk: raise ValueError('missing LF')
        b+=chunk
        if len(b)>4096: raise ValueError('size')
    line,rest=b.split(b'\n',1)
    if rest: raise ValueError('trailing bytes')
    return request(line)

def serve(s,uid,path=PATH):
    def error(code): return encode({'schema_version':1,'ok':False,'error':code})
    try:
        _,peer,_=struct.unpack('3i',s.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,struct.calcsize('3i')))
        if peer!=uid: response=error('UNAUTHORIZED')
        else:
            try: q=read_request(s)
            except (ValueError,TypeError,UnicodeError,RecursionError,OSError): response=error('INVALID_REQUEST')
            else:
                try:
                    p=load(path); response=encode({'schema_version':1,'ok':True,'visibility':'PRIVATE_NEWSROOM','projection_generated_epoch':p['generated_epoch'],'result':query(p,q)})
                except (ValueError,KeyError,TypeError,AttributeError,OSError,RecursionError,OverflowError): response=error('QUERY_UNAVAILABLE')
        s.settimeout(4); s.sendall(response)
    except OSError: pass

def main():
    with socket.socket(fileno=os.dup(0)) as s: serve(s,pwd.getpwnam('bnsn-online-admin').pw_uid)
if __name__=='__main__': main()
