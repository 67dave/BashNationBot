"""Runs just before the worker, from bnsn-replay-list.service, outside the worker's walls.
1. Is this a busy moment for Core? Writes /run/bnsn-replay-busy.json from one public Core file and the clock.
2. Copies the upload list to /run/bnsn-replay-list.json, so the worker never needs the Replay Center's database.
   The database is read as bnsn-replay, its own account, not as root."""
import grp, json, os, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ALERTS = Path(os.environ.get('WAR_ALERTS', '/var/lib/bnsn-cwl-players/war-alerts.json'))
OUT = Path(os.environ.get('REPLAY_BUSY', '/run/bnsn-replay-busy.json'))
LIST = Path(os.environ.get('REPLAY_LIST', '/run/bnsn-replay-list.json'))
DB = os.environ.get('REPLAY_DB', '/var/lib/bnsn-replay-center/replays.sqlite3')
READ = '''import json,sqlite3,sys
d=sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True,timeout=20);d.row_factory=sqlite3.Row
d.execute('BEGIN');rows=[dict(r) for r in d.execute('SELECT public_id,player_name,clan_name,replay_title,stored_filename,created_at FROM replays ORDER BY created_at,id')]
known=d.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='replay_scan_choice'").fetchone()
auto={r[0] for r in d.execute("SELECT public_id FROM replay_scan_choice WHERE mode='auto'")} if known else set()
print(json.dumps([dict(r,scan='auto' if r['public_id'] in auto else 'manual') for r in rows]))'''
JOBS = (((4, 0), 30, 'the nightly backup'), ((9, 37), 20, 'the daily war-log pull'), ((10, 20), 20, 'the world archive'))      # server time, minutes


def reason(now):
    for (hour, minute), length, name in JOBS:
        start = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if start <= now < start + timedelta(minutes=length): return name
    try:
        data = json.loads(ALERTS.read_text(encoding='utf-8'))
        if now - datetime.fromisoformat(data['generated_at']) > timedelta(minutes=15): return None
        for war in data['wars']:
            if war['state'] in ('live', 'awaiting_final') and abs(datetime.fromisoformat(war['end_time']) - now) <= timedelta(minutes=15):
                return 'a war is ending'
    except (OSError, ValueError, KeyError, TypeError): pass
    return None


if __name__ == '__main__':
    part = OUT.with_name(OUT.name + '.part')
    part.write_text(json.dumps(dict(busy=reason(datetime.now(timezone.utc))))); part.chmod(0o644); os.replace(part, OUT)
    r = subprocess.run([sys.executable, '-I', '-B', '-c', READ, DB], user='bnsn-replay', group='bnsn-replay', extra_groups=[], cwd='/', capture_output=True, text=True, timeout=60)
    if r.returncode: sys.exit('the upload list could not be read: ' + (r.stderr.strip().splitlines() or ['?'])[-1])
    json.loads(r.stdout); part = LIST.with_name(LIST.name + '.part'); part.unlink(missing_ok=True)
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as f: f.write(r.stdout)     # names people typed: not for every account
    os.chown(part, 0, grp.getgrnam('bnsn-replay').gr_gid); part.chmod(0o640); os.replace(part, LIST)
