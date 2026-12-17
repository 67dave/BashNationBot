import json,socket,uuid

def call(op,**fields):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(20);s.connect('/run/bnsn-atw-rc2.sock')
        s.sendall(json.dumps(dict(schema_version=1,operation=op,**fields)).encode()+b'\n');s.shutdown(socket.SHUT_WR)
        b=b''
        while not b.endswith(b'\n'):
            chunk=s.recv(8192)
            if not chunk: raise RuntimeError('incomplete response')
            b+=chunk
            if len(b)>131072: raise RuntimeError('oversize')
        return json.loads(b)
r=call('list_registry');assert r['ok'] and len(r['data'])>=34
r=call('registry_status',clan_tag='#EXTERNALCLAN_2');assert r['ok'] and r['data']['enabled'] and r['data']['verified_name']=='MisClicks'
print('Actual gateway registry and MisClicks: PASS')
r=call('operation_status',operation_id=str(uuid.uuid4()));assert r['ok'] and r['data']['outcome']=='not_found'
r=call('ensure_independent_tracking',operation_id=str(uuid.uuid4()),clan_tag='#EXTERNALCLAN_2',reason='around_the_world');assert not r['ok'] and r['error_code']=='activation_disabled'
print('Actual gateway operation lookup and disabled activation: PASS')
