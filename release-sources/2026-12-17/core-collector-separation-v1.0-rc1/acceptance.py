"""Read-only freshness verification. No API calls or private payload output."""
import json
from pathlib import Path
import sqlite3
import sys

DB = "file:/opt/bash-nation-bot/data/clan.db?mode=ro"
CATEGORIES=("Regular","CWL","CWL League Archive","Players","Player Progression")
REQUIRED=("Regular","Players","Player Progression")

def snapshot():
    with sqlite3.connect(DB,uri=True,timeout=10) as db:
        db.execute("PRAGMA query_only=ON")
        result={}
        for category in CATEGORIES:
            r=db.execute("SELECT id,checked_at,success FROM tracking_checks WHERE category=? ORDER BY id DESC LIMIT 1",(category,)).fetchone()
            result[category]=dict(zip(("id","checked_at","success"),r)) if r else None
        return result

def check(before,after):
    missing=[]
    for cat in REQUIRED:
        prior=before.get(cat) or {"id":0}
        new=after.get(cat)
        if not new or new["id"]<=prior["id"] or new["success"]!=1:
            missing.append(cat)
    return missing

def main():
    after=snapshot()
    if len(sys.argv)==1:
        print(json.dumps(after))
        return
    before=json.loads(Path(sys.argv[1]).read_text())
    print(json.dumps(after,indent=2))
    missing=check(before,after)
    if missing:
        print("Fresh successful checks not established:",", ".join(missing))
        raise SystemExit(1)
    print("Fresh Regular, Players, and Player Progression checks: PASS")
    print("CWL check status separately reported; no assumption of active season.")

if __name__=="__main__":
    main()
