"""Detect additional direct invocations of the legacy bot without displaying cmdlines."""
from pathlib import Path
import os
import sys
app=Path("/opt/bash-nation-bot")
expected=int(sys.argv[1])
found=[]
for proc in Path("/proc").iterdir():
    if not proc.name.isdecimal():
        continue
    try:
        args=(proc/"cmdline").read_bytes().split(b"\0")
        cwd=Path(os.readlink(proc/"cwd"))
        for arg in args[1:]:
            if not arg or arg.startswith(b"-"):
                continue
            p=Path(os.fsdecode(arg))
            if p.name=="bot.py" and (p if p.is_absolute() else cwd/p).resolve()==app/"bot.py":
                found.append(int(proc.name))
                break
    except (OSError,ValueError):
        continue
if sorted(found)!=([expected] if expected else []):
    raise SystemExit("STOP: expected direct Discord process count/identity does not match")
print("Direct Discord process ownership: PASS")
