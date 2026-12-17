"""No API or tracking imports; compare approved home-clan configuration without disclosure."""
import os
from pathlib import Path
import sys
from dotenv import dotenv_values

app=Path("/opt/bash-nation-bot")
v=dotenv_values(app/".env", interpolate=False)
token=v.get("COC_API_TOKEN")
tag=v.get("CLAN_TAG")
if not token or "${" in token or tag != "#YOURCLANTAG":
    raise SystemExit("STOP: .env must supply literal home-clan tag and API credential")
if len(sys.argv)>1:
    pid=int(sys.argv[1])
    if pid<=1:
        raise SystemExit("STOP: missing active Discord PID")
    env=dict(x.split(b"=",1) for x in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0") if b"=" in x)
    for key,expected in ((b"COC_API_TOKEN",token),(b"CLAN_TAG",tag)):
        if key in env and env[key]!=expected.encode():
            raise SystemExit("STOP: Discord process configuration differs from .env")
print("Home clan and API configuration: PASS (values withheld)")
