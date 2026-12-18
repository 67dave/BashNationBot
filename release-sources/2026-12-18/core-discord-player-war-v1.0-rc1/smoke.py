"""Actual socket acceptance; discard player results, print summaries only."""
import json, socket, sys, time, os
HOME="#YOURCLANTAG"
BASE={"schema_version":1,"operation":"player_history","clan_tag":HOME,"war_type":"CWL","season":"2026-12"}
OLD="/run/bnsn-player-war.sock"
NEW="/run/bnsn-player-war-discord.sock"
LIMIT=4*1024*1024
def call(path, req=None):
    for attempt in range(3):
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(55)
                s.connect(path)
                if req is not None:s.sendall(json.dumps(req).encode()+b"\n")
                with s.makefile("rb") as stream:raw=stream.readline(LIMIT+1)
                if not raw:raise ConnectionResetError("connection closed")
                assert len(raw)<=LIMIT and raw.endswith(b"\n"), "frame bound"
                out=json.loads(raw)
            time.sleep(.25)
            return out
        except (ConnectionResetError,ConnectionRefusedError,BrokenPipeError):
            if attempt==2:raise
            time.sleep(.3)

def reject(req,code):
    assert call(NEW,req)=={"schema_version":1,"ok":False,"error":code}

def discord():
    assert os.geteuid()!=0
    for p in ("/opt/bash-nation-bot/data/clan.db","/opt/bash-nation-bot/data/family/players.db"):
        try:
            with open(p,"rb"):pass
        except PermissionError:continue
        raise RuntimeError("Direct canonical database read unexpectedly allowed")
    try:call(OLD,BASE)
    except PermissionError:pass
    else:raise RuntimeError("Discord can connect to Website socket")
    r=call(NEW,BASE)
    assert r["ok"] and r["result"]["clan_tag"]==HOME and r["result"]["visibility"]=="PRIVATE_BACKEND"
    assert r["result"]["war_type"]=="CWL" and r["result"]["season"]=="2026-12"
    assert r["result"]["validated_finalized_wars"]==7 and r["result"]["coverage"]=="COMPLETE"
    players=r["result"]["players"];assert players
    tag=players[0]["player_tag"]
    one=call(NEW,dict(BASE,player_tag=tag))
    assert one["ok"] and one["result"]["match_status"]=="MATCHED" and one["result"]["players"][0]["player_tag"]==tag
    reject(dict(BASE,clan_tag="#FAMILYCLAN_2"),"UNAUTHORIZED")
    reject(dict(BASE,war_type="REGULAR"),"UNAUTHORIZED")
    reject(dict(BASE,operation="player_directory"),"UNAUTHORIZED")
    reject(dict(BASE,sql="SELECT 1"),"INVALID_REQUEST")
    print("PASS: Discord December CWL (7 validated wars), exact-player lookup, clan/type/operation/SQL denial, old socket and database DAC denial.")
def website():
    r=call(OLD,{"schema_version":1,"operation":"current_roster","clan_tag":HOME})
    assert r["ok"] and r["result"]["clan_tag"]==HOME
    print("PASS: Existing Website socket roster query unchanged.")
def root_denied():
    assert os.geteuid()==0
    r=call(NEW)
    assert r=={"schema_version":1,"ok":False,"error":"UNAUTHORIZED"}
    print("PASS: Wrong peer UID denied on dedicated socket before request.")
if __name__=="__main__":
    action=sys.argv[1]
    {"discord":discord,"website":website,"root-denied":root_denied}[action]()
