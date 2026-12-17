"""One bounded LF-terminated JSON request per authenticated local socket."""
import json, socket, struct, pwd, sqlite3, re, time, os
from contextlib import closing
from pathlib import Path
from player_war_intelligence import project, HOME, FAMILY, TAG, MAX_OUTPUT
DB=Path('/opt/bash-nation-bot/data/clan.db')
MAX_REQUEST=4096

def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d: raise ValueError('duplicate key')
        d[k]=v
    return d

def reject_constant(_): raise ValueError('nonfinite')

def decode(raw):
    d=json.loads(raw.decode('utf-8'),object_pairs_hook=unique,parse_constant=reject_constant)
    if not isinstance(d,dict) or not {'schema_version','operation','clan_tag'}<=d.keys(): raise ValueError('fields')
    if type(d['schema_version']) is not int or d['schema_version']!=1 or d['clan_tag'] not in FAMILY: raise ValueError('scope')
    op=d['operation']; base={'schema_version','operation','clan_tag'}
    if op=='season_list':
        if set(d)!=base|{'war_type'}: raise ValueError('fields')
    elif op=='current_roster':
        if set(d)!=base: raise ValueError('fields')
        return d
    elif op in ('player_history','player_directory'):
        required=base|{'war_type','season'}
        if not required<=set(d) or set(d)-required-({'player_tag','player_name'} if op=='player_history' else set()): raise ValueError('fields')
        if not isinstance(d['season'],str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',d['season']): raise ValueError('season')
    else: raise ValueError('operation')
    if d['war_type'] not in ('CWL','REGULAR'):raise ValueError('war type')
    if 'player_tag' in d and 'player_name' in d: raise ValueError('selector')
    if 'player_tag' in d and (not isinstance(d['player_tag'],str) or not TAG.fullmatch(d['player_tag'])): raise ValueError('tag')
    if 'player_name' in d and (not isinstance(d['player_name'],str) or not 1<=len(d['player_name'])<=100 or not d['player_name'].strip() or any(ord(c)<32 for c in d['player_name'])): raise ValueError('name')
    return d

def query(d,db_path):
    from family_directory import historical,directory,seasons,roster
    op=d['operation'];clan=d['clan_tag']
    if op=='current_roster':return dict(schema_version=1,clan_tag=clan,**roster(db_path,clan))
    if op=='season_list':return seasons(db_path,clan,d['war_type'])
    if op=='player_directory':return directory(db_path,clan,d['war_type'],d['season'])
    r=historical(db_path,clan,d['war_type'],d['season'],d.get('player_tag'),d.get('player_name'))
    if r['match_status']=='AMBIGUOUS':
        r['players']=[{k:p[k] for k in ('player_tag','observed_names')} for p in r['players']]
    return r

def encode(obj):
    b=json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()+b'\n'
    if len(b)>MAX_OUTPUT: raise ValueError('response size')
    return b

def read_request(s):
    deadline=time.monotonic()+4; b=b''
    while b'\n' not in b:
        s.settimeout(max(0.001,deadline-time.monotonic()))
        part=s.recv(min(4097-len(b),1024))
        if not part: raise ValueError('missing newline')
        b+=part
        if len(b)>MAX_REQUEST: raise ValueError('size')
    line,rest=b.split(b'\n',1)
    if rest: raise ValueError('multiple requests')
    return decode(line)

def serve(s,allowed_uid,db_path=DB):
    try:
        _,uid,_=struct.unpack('3i',s.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,struct.calcsize('3i')))
        if uid!=allowed_uid:
            response=encode({'schema_version':1,'ok':False,'error':'UNAUTHORIZED'})
        else:
            try: d=read_request(s)
            except (ValueError,TypeError,UnicodeError,RecursionError,OSError):
                response=encode({'schema_version':1,'ok':False,'error':'INVALID_REQUEST'})
            else:
                try: response=encode({'schema_version':1,'ok':True,'result':query(d,db_path)})
                except (ValueError,KeyError,TypeError,AttributeError,sqlite3.Error,OSError,RecursionError,OverflowError,RuntimeError):
                    response=encode({'schema_version':1,'ok':False,'error':'QUERY_UNAVAILABLE'})
        s.settimeout(4); s.sendall(response)
    except OSError: pass

def main():
    with socket.socket(fileno=os.dup(0)) as s:
        serve(s,pwd.getpwnam('bnsn-online-admin').pw_uid)
if __name__=='__main__': main()
