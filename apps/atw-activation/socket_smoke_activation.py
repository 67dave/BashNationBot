"""Read-only production smoke test for the new socket, no registration or API call."""
import json,socket,uuid

def call(op,**fields):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(20);s.connect('/run/bnsn-atw-activation.sock')
        s.sendall(json.dumps(dict(schema_version=1,operation=op,**fields)).encode()+b'\n');s.shutdown(socket.SHUT_WR)
        data=b''
        while not data.endswith(b'\n'):
            chunk=s.recv(8192)
            if not chunk: raise RuntimeError('incomplete response')
            data+=chunk
            if len(data)>131072:raise RuntimeError('oversize')
        return json.loads(data)
result=call('registry_status',clan_tag='#EXTERNALCLAN_2');assert result['ok'] and result['data']['enabled']
assert call('operation_status',operation_id=str(uuid.uuid4()))['data']['outcome']=='not_found'
assert not call('ensure_independent_tracking',operation_id='invalid',clan_tag='#EXTERNALCLAN_2',reason='around_the_world')['ok']
print('Activation socket read-only smoke and malformed mutation rejection: PASS')
