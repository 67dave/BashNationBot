"""Report family regular-war collection freshness without reading war payloads."""
import datetime
import json
from pathlib import Path
import sys

CLANS=("#YOURCLANTAG","#FAMILYCLAN_2","#FAMILYCLAN_3","#FAMILYCLAN_4")
ROOT=Path("/opt/bash-nation-bot/data/regular_wars")

def snapshot():
    result={}
    for clan in CLANS:
        try:
            p=ROOT/(clan[1:]+"-health.json")
            with p.open("rb") as f:
                raw=f.read(8193)
            if len(raw)>8192:
                raise ValueError("oversize")
            r=json.loads(raw)
            stamp=datetime.datetime.fromisoformat(r["checked_at"])
            age=(datetime.datetime.now(datetime.timezone.utc)-stamp).total_seconds()
            result[clan]={"checked_at":stamp.isoformat(),"success":r["success"] is True,
                          "age_seconds":round(age,2),"fresh_success":r["success"] is True and 0<=age<=600}
        except (OSError,ValueError,KeyError,TypeError):
            result[clan]={"fresh_success":False,"reason":"unavailable or invalid health"}
    return result

if __name__=="__main__":
    now=snapshot()
    print(json.dumps(now,indent=2))
    if len(sys.argv)>1:
        prior=json.loads(Path(sys.argv[1]).read_text())
        regressed=[k for k in CLANS if prior.get(k,{}).get("fresh_success") and not now[k]["fresh_success"]]
        if regressed:
            raise SystemExit("Previously fresh family collector health regressed: "+", ".join(regressed))
        print("No previously fresh family collector health regressed.")
