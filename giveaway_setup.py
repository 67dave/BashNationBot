"""Settings of one giveaway, and what the rules do to real players.  Run as bashbot.

  giveaway_setup.py show                       the giveaways and their settings
  giveaway_setup.py compare [MONTH] [options]  who qualifies under each version of the rules; changes nothing
  giveaway_setup.py set NUMBER [options]       change one open giveaway; its rules must then be confirmed again in Discord
Options: --ends-at "2027-01-01 05:00" (Eastern)  --starts-at ...  --lock-early  --exclude NAME  --cwl-limit 3  --full-wars-only  --clear"""
import argparse, copy, json, sys
from contextlib import closing
from datetime import datetime
import giveaway_eligibility as rules_code
ET = rules_code.EASTERN


def clock(moment): return moment.astimezone(ET).strftime('%b %d, %Y %I:%M %p ET').replace(' 0', ' ')


def eastern(text):
    local = datetime.strptime(text, '%Y-%m-%d %H:%M')
    return local.replace(tzinfo=ET).isoformat()


def find(name):
    """The one clan member with this name. Two or none is an error: nobody is left out by mistake."""
    _, roster = rules_code.current_roster(); hits = [(t, n) for t, n in roster.items() if n.casefold().strip() == name.casefold().strip()]
    if len(hits) != 1:
        near = [n for n in roster.values() if name.casefold().strip() in n.casefold()]
        raise SystemExit(f'STOP: {len(hits)} members are named exactly "{name}". ' + (f'Close: {", ".join(near)}. ' if near else '') + 'Nothing changed.')
    return hits[0]


def settings(args):
    out = {}
    if args.ends_at: out['ends_at'] = eastern(args.ends_at)
    if args.starts_at: out['starts_at'] = eastern(args.starts_at)
    if args.lock_early: out['lock_early'] = True
    if args.cwl_limit is not None: out['cwl_limit'] = args.cwl_limit
    if args.full_wars_only: out['full_wars_only'] = True
    if args.exclude: out['excluded'] = dict(find(n) for n in args.exclude)
    return out


def describe(month, rules):
    start, end = rules_code.window(month, rules); lines = [f'wars that end from {clock(start)} until {clock(end)}']
    if rules.get('lock_early'): lines.append(f'may lock from {clock(rules_code.lock_from(month, rules))}, when no new war can end in time and the last one is final')
    if rules.get('cwl_limit') is not None: lines.append(f'at most {rules["cwl_limit"]} CWL wars count')
    if rules.get('full_wars_only'): lines.append('a war counts only when every attack was used')
    if rules.get('excluded'): lines.append('left out this time: ' + ', '.join(rules['excluded'].values()))
    return lines


def show():
    import giveaway_events as events
    with closing(events.connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='giveaway_events'").fetchone(): print('No giveaway has been made yet.'); return
        rows = db.execute('SELECT * FROM giveaway_events ORDER BY id').fetchall()
    if not rows: print('No giveaway has been made yet.')
    for r in rows:
        print(f"Giveaway {r['id']}: {r['name']} | {r['month']} | {r['status']} | rules {'confirmed' if r['rules_confirmed'] else 'NOT confirmed'}")
        for line in describe(r['month'], json.loads(r['rules_json'])): print('  -', line)


def compare(month, extra):
    base = {**copy.deepcopy(rules_code.DEFAULT_RULES), **extra}
    versions = [('A  Rules as they are now', {}), ('B  One attack of two does not count', dict(full_wars_only=True)), ('C  At most 3 CWL wars count', dict(cwl_limit=3)), ('D  Both B and C', dict(full_wars_only=True, cwl_limit=3))]
    first = None
    for title, change in versions:
        data = rules_code.collect(month, {**base, **change}); people = {p['tag']: p for p in data['players'] if p['current_member']}; good = {t for t, p in people.items() if p['eligible']}
        if first is None:
            first = good; wars = data['wars']; print(f"{len(wars)} finished wars so far: {sum(w['kind'] == 'REGULAR' for w in wars)} regular, {sum(w['kind'] == 'CWL' for w in wars)} CWL"); [print('  -', l) for l in describe(month, base)]
            if data['issues']: print('NOTE:', len(data['issues']), 'war records need a look, so nobody counts as qualified until then:', *data['issues'][:5], sep='\n  ')
            print(f'{title}: {len(good)} of {len(people)} members qualify now'); print('     ' + ', '.join(sorted((people[t]['name'] for t in good), key=str.casefold)))
        else:
            lost = sorted(((people[t]['name'], people[t]['wars_needed']) for t in first - good), key=lambda x: x[0].casefold())
            print(f'{title}: {len(good)} qualify' + (', the same players' if good == first else ''))
            if lost: print('     no longer: ' + ', '.join(f'{n} ({w} more needed)' if w else n for n, w in lost))
    return first


def change(number, extra, clear):
    import giveaway_events as events
    with closing(events.connect()) as db: row = db.execute('SELECT guild_id FROM giveaway_events WHERE id=?', (number,)).fetchone()
    if not row: raise SystemExit(f'STOP: there is no giveaway {number}. Nothing changed.')
    event = events.get(row['guild_id'], number); rules = {k: v for k, v in event['rules'].items() if k not in rules_code.SETTINGS}
    if clear: extra = {k: {} if k == 'excluded' else False if k in ('lock_early', 'full_wars_only') else None for k in rules_code.SETTINGS} | extra
    rules |= extra; merged = {**event['rules'], **rules}; start, end = rules_code.window(event['month'], merged)
    if not start < end or abs((end - rules_code.month_bounds(event['month'])[1]).total_seconds()) > 3 * 86400: raise SystemExit('STOP: the end is more than 3 days from the end of the month. Nothing changed.')
    events.update_rules(row['guild_id'], number, rules, 'giveaway_setup'); print('Changed. Confirm the rules again in Discord before it can lock.'); show()


def main():
    p = argparse.ArgumentParser(); p.add_argument('what', choices=('show', 'compare', 'set')); p.add_argument('which', nargs='?')
    for name in ('--ends-at', '--starts-at'): p.add_argument(name)
    for name in ('--lock-early', '--full-wars-only', '--clear'): p.add_argument(name, action='store_true')
    p.add_argument('--exclude', action='append'); p.add_argument('--cwl-limit', type=int); args = p.parse_args(); extra = settings(args)
    if args.what == 'show': show()
    elif args.what == 'compare': compare(args.which or datetime.now(ET).strftime('%Y-%m'), extra)
    else:
        if not (args.which or '').isdigit() or not (extra or args.clear): p.error('set needs the number of the giveaway and at least one option')
        change(int(args.which), extra, args.clear)


if __name__ == '__main__': main()
