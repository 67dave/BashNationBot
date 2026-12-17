import sys
sys.path.insert(0,'/opt/bnsn-atw-activation')
import os,pwd,socket
import atw_gateway as g
import atw_activation as a
# No arbitrary command, path or peer identity override. Socket activation only.
with socket.socket(fileno=os.dup(0)) as s:
    g.serve(s,pwd.getpwnam('bnsn-online-admin').pw_uid,a.ops.DB,activation=a.activate,operation_lookup=a.enriched)
