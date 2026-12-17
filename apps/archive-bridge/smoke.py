"""Production smoke test: unauthorized peers receive a denial before sending data."""
import json
import os
import pwd
import socket

MAX_RESPONSE = 1048576
REQUEST = b'{"schema_version":1,"operation":"summary"}\n'

def exchange(s, authorized):
    s.settimeout(18)
    if authorized:
        s.sendall(REQUEST)
    # Unauthorized peer is rejected before reading a request. Sending bytes in
    # that case can race with close and produce ECONNRESET on Linux.
    with s.makefile('rb') as f:
        raw = f.readline(MAX_RESPONSE + 1)
    if not raw.endswith(b'\n') or len(raw) > MAX_RESPONSE:
        raise ValueError('Missing or oversized response frame')
    r = json.loads(raw)
    if authorized:
        assert r['ok'] and r['visibility'] == 'PRIVATE_NEWSROOM' and r['result']['historical_unreconciled_rows'] >= 77, r
    else:
        assert r == {'schema_version': 1, 'ok': False, 'error': 'UNAUTHORIZED'}, r
    return r

def main():
    authorized = os.getuid() == pwd.getpwnam('bnsn-online-admin').pw_uid
    with socket.socket(socket.AF_UNIX) as s:
        s.connect('/run/bnsn-archive-bridge.sock')
        exchange(s, authorized)
    print('Authorized production summary PASS' if authorized else 'Unauthorized peer rejected PASS')

if __name__ == '__main__':
    main()
