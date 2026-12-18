"""Socketpair-only shared contract test. No live listener, grant, or delivery."""
import json, os, socket, threading
from gateway_stage import handle,MAX_RESPONSE
from ledger import encode
OPERATIONS=frozenset(('ledger_events','cwl_season_status','regular_coverage'))
def exchange(path,request,permissions):
    a,b=socket.socketpair()
    with a,b:
        t=threading.Thread(target=handle,args=(b,path,permissions,None,OPERATIONS),daemon=True);t.start()
        try:
            a.settimeout(10);a.sendall((encode(request)+'\n').encode())
            with a.makefile('rb') as f:
                wire=f.readline(MAX_RESPONSE+1)
            if len(wire)>MAX_RESPONSE or not wire.endswith(b'\n'):raise ValueError('incomplete or oversized response')
            return json.loads(wire)
        finally:
            t.join(12)
            if t.is_alive():raise RuntimeError('socketpair test timed out')
