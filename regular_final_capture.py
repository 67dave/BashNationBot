"""Catch each family clan's final regular-war score before the game replaces it.

The regular collector looks every 5 minutes. When a clan starts its next war search at once,
the final score can be gone by then. This runs every minute but asks the game only about a
clan whose war has just ended without a saved final. It also copies a home-clan final that
only Core's other collector saved, because the website feed reads this folder alone.
"""
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone

import regular_war_intelligence as collector

WINDOW = timedelta(minutes=20)      # keep asking this long after a war ends
REPAIR = timedelta(days=5)


def game_time(text):
    return datetime.strptime(text[:15], '%Y%m%dT%H%M%S').replace(tzinfo=timezone.utc)


def just_ended(now):
    due = {}
    for tag, name in collector.CLANS.items():
        try:
            raw = collector.read_json(collector.DATA / f'{tag[1:]}-latest.json')['raw']
            if raw.get('state') == 'inWar' and timedelta(0) <= now - game_time(raw['endTime']) <= WINDOW:
                due[tag] = name
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return due


def finals(tag):
    """(opponent, start) of every final already in the folder, newest 60 files."""
    found = set()
    for path in sorted((collector.DATA / 'observations').glob(tag[1:] + '-*.json'), reverse=True)[:60]:
        try:
            raw = collector.read_json(path)['raw']
            if raw.get('state') == 'warEnded':
                found.add(identity(raw, tag))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return found


def identity(raw, tag):
    sides = [raw['clan']['tag'], raw['opponent']['tag']]
    sides.remove(tag)
    return sides[0], raw['startTime']


def repair_home(now, home):
    """Add finals that only clan.db has. The record is the game's own reply, unchanged."""
    import hashlib
    with closing(sqlite3.connect((collector.BASE / 'data/clan.db').resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
        rows = db.execute("SELECT raw_json,updated_at FROM wars WHERE state='warEnded' AND war_id LIKE ? ORDER BY end_time DESC LIMIT 4",
                          (f'Regular:{home}:%',)).fetchall()
    added, have = [], None
    for text, updated in rows:
        raw, seen = json.loads(text), datetime.fromisoformat(updated.replace('Z', '+00:00'))
        seen = seen if seen.tzinfo else seen.replace(tzinfo=timezone.utc)
        end = game_time(raw['endTime'])
        if raw.get('state') != 'warEnded' or not end <= seen <= now or now - end > REPAIR:
            continue
        have = finals(home) if have is None else have
        if identity(raw, home) in have:
            continue
        name = f"{home[1:]}-{seen.astimezone(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')}.json"
        path = collector.DATA / 'observations' / name
        if not path.exists():
            collector.write_json(path, dict(observed_at=seen.astimezone(timezone.utc).isoformat(), clan_tag=home, source='currentwar',
                                            fingerprint=hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest(), raw=raw))
            added.append(f"{raw['clan']['name']} {raw['clan']['stars']}-{raw['opponent']['stars']} {raw['opponent']['name']}")
    return added


def main():
    now, home = datetime.now(timezone.utc), next(iter(collector.CLANS))
    due = just_ended(now)
    if due:
        print(now.isoformat(timespec='seconds'), '| war just ended, asking for the final:', ', '.join(due.values()))
        everyone, collector.CLANS = collector.CLANS, due
        try:
            collector.collect()
        finally:
            collector.CLANS = everyone
    for line in repair_home(now, home):
        print(now.isoformat(timespec='seconds'), '| final copied from the home collector:', line)
    return 0


if __name__ == '__main__':
    sys.exit(main())
