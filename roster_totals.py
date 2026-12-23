"""Donation totals and roster changes without times.

Privacy rule (December 23, 2026): when or on which days a player was active is
private and never goes in a newsroom report. Core's snapshots show that, so this
module prints totals only. The private admin activity page is unaffected.
"""
from collections import defaultdict

FIELDS = ('donations', 'donationsReceived')


def members(raw):
    if isinstance(raw, dict):
        raw = raw.get('items', raw.get('memberList', raw.get('members', [])))
    return {m['tag']: m for m in raw}


def collect(snapshots, counts=lambda observed: True):
    """snapshots: (observed_at, raw roster), oldest first. counts() picks the snapshots to include."""
    gained, names = defaultdict(lambda: dict.fromkeys(FIELDS, 0)), {}
    joined, left, previous, used = set(), set(), None, 0
    for observed, raw in snapshots:
        current = members(raw)
        names.update((tag, m.get('name', tag)) for tag, m in current.items())
        if previous is not None and counts(observed):
            used += 1
            joined |= current.keys() - previous.keys()
            left |= previous.keys() - current.keys()
            for tag in current.keys() & previous.keys():
                for field in FIELDS:
                    old, new = previous[tag].get(field), current[tag].get(field)
                    # A falling counter is a monthly reset or a rejoin, not a gain.
                    if type(old) is int and type(new) is int and new > old:
                        gained[tag][field] += new - old
        previous = current
    return dict(gained=gained, names=names, joined=joined, left=left, used=used, latest=previous or {})


def show(result):
    names = result['names']
    print('Totals only; activity times are private and are not listed.')
    rows = sorted(result['gained'].items(), key=lambda i: (-i[1]['donations'], -i[1]['donationsReceived'], names[i[0]].casefold(), i[0]))
    for tag, gain in rows:
        if any(gain.values()):
            print(names[tag], tag, '| Donated: +' + str(gain['donations']), '| Received: +' + str(gain['donationsReceived']))
    for label, tags in (('JOINED', result['joined']), ('LEFT', result['left'])):
        for tag in sorted(tags, key=lambda t: (names[t].casefold(), t)):
            now = tag in result['latest']
            note = '' if now == (label == 'JOINED') else ' (since returned)' if now else ' (since left)'
            print(label + ':', names[tag], tag + note)
    if not result['used']:
        print('No comparison available for this period.')
