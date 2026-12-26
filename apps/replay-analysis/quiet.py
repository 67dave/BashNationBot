"""Is this a busy moment for Core? Writes /run/bnsn-replay-busy.json. Reads one public Core file and the clock."""
import json, os, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ALERTS = Path(os.environ.get('WAR_ALERTS', '/var/lib/bnsn-cwl-players/war-alerts.json'))
OUT = Path(os.environ.get('REPLAY_BUSY', '/run/bnsn-replay-busy.json'))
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
