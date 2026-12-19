"""Existing authorized consumer only; no new socket, no player data printed."""
import json, socket, sys, time
kind=sys.argv[1]
r=dict(schema_version=1,clan_tag='#YOURCLANTAG')
if kind=='website':
    r.update(operation='current_roster');path='/run/bnsn-player-war.sock'
else:
    r.update(operation='player_history',war_type='CWL',season='2026-12');path='/run/bnsn-player-war-discord.sock'
started=time.monotonic()
for attempt in range(3):
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(55);s.connect(path);s.sendall(json.dumps(r).encode()+b'\n')
            with s.makefile('rb') as f:res=f.readline(4194305)
        assert res.endswith(b'\n') and len(res)<=4194304
        obj=json.loads(res);assert obj['ok'] and obj['result']['clan_tag']=='#YOURCLANTAG'
        print(json.dumps(dict(existing_consumer=kind,elapsed_ms=round((time.monotonic()-started)*1000,1),bytes=len(res),ok=True)))
        break
    except (ConnectionResetError,ConnectionRefusedError,BrokenPipeError,AssertionError):
        if attempt==2:raise
        time.sleep(.4)
