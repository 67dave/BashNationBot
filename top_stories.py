"""The best stories of the family's finished wars, CWL and upgrades, ranked by plain rules. No AI, and nothing is guessed.

  top_stories.py '{"clans": ["#TAG"] or null, "since": "UTC time" or null, "wars": 1 to 10 or null, "war": "end time" or null}'
Without dates: the last 7 days. Every story shows its points, why it got them, and the attacks that prove it.
Variety counts: a second story of the same kind, war, clan or player moves down, so that one page holds many different videos.
Never in here: when somebody is online, activity days, and who joined or left."""
import json, os, subprocess, sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

BASE = Path(os.environ.get('NEWSROOM_CORE', Path(__file__).resolve().parent))
WARS = Path(os.environ.get('NEWSROOM_WARS', '/opt/bnsn-player-war'))
DAYS, BEST, MORE, LIMIT = 7, 12, 25, 180                                  # days without a choice, full stories, short lines, seconds in one attack
AGAIN = dict(kind=22, war=12, clan=6, who=30)                             # points off for the second, third... story with the same one


def one(n, word): return f'{n} {word}' + ('' if n == 1 else 's')
def clean(v): return ' '.join(str(v if v is not None else 'unknown').split())
def utc(v):
    try: t = datetime.fromisoformat(v.replace('Z', '+00:00'))
    except ValueError: t = datetime.strptime(v, '%Y%m%dT%H%M%S.%fZ')
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def story(kind, points, headline, facts, clan, war=None, end=None, who=None, replay=None, why=''):
    key = sha256('|'.join(map(str, (kind, clan, war, who, headline if not war else ''))).encode()).hexdigest()[:6]
    return dict(id=key, kind=kind, points=round(points), headline=headline, facts=[f for f in facts if f], clan=clan, war=war, end=end, who=who, replay=replay, why=why)


def war_stories(row, result, perfect):
    """Everything worth telling in one finished regular war, from its checked attack list."""
    a, clan, T = row['analysis'], row['clan_tag'], row['analysis']['timeline']
    us, them = clean(a['own']['name']), clean(a['opponent']['name']); size = a['own']['attack_allowance'] // 2; full = 3 * size
    if not T: return []
    final = T[-1]['score_after']; how = result(row); war = f"{clan}|{row['opponent_tag']}|{row['start_time']}"; out = []
    line = f"{us} {dict(WIN='beat', LOSS='lost to', DRAW='drew with')[how]} {them}, {final[0]}-{final[1]}" + (f" ({a['own']['destruction_percentage']}% to {a['opponent']['destruction_percentage']}% destruction)" if final[0] == final[1] else '')
    mine = lambda r: r['attacker_clan'] == clan
    name = lambda r, end='attacker': clean(r[end + '_name']) if end == 'attacker' else names.get(r['defender_tag'], clean(r.get('defender')))
    names = {r['attacker_tag']: clean(r['attacker_name']) for r in T}
    up = lambda r: (r['defender_th'] or 0) - (r['attacker_th'] or 0) if r['defender_th'] and r['attacker_th'] else 0
    hit = lambda r: f"attack {r['order']}, {name(r)} (TH{r['attacker_th'] or '?'}) on {name(r, 'defender')} (TH{r['defender_th'] or '?'})"
    left = lambda r: LIMIT - r['duration'] if type(r['duration']) is int and 0 < r['duration'] <= LIMIT else None
    def add(kind, points, headline, facts, who=None, replay=(), why=''):
        out.append(story(kind, points, headline, [*facts, line], us, war, row['end_time'], who, '; '.join(map(hit, replay)) or None, why))

    # Comeback: the largest deficit, and how much of it was only the other clan attacking first
    gap = [r['score_after'][1] - r['score_after'][0] for r in T]; low = max(gap)
    if low >= max(3, size * .3) and how != 'LOSS':
        i = len(gap) - 1 - gap[::-1].index(low); s = T[i]['score_after']; used = [sum(mine(r) == k for r in T[:i + 1]) for k in (True, False)]
        real = max(0, low - 3 * max(0, used[1] - used[0])); share = low / full
        add('COMEBACK', 48 + 25 * min(1, share / .6) + 25 * min(1, real / (size * .5)), f'{us} came back from {s[0]}-{s[1]} down' + (' to win' if how == 'WIN' else ' to finish level'),
            [f"Behind by {one(low, 'star')} after attack {T[i]['order']}. From there: {us} {final[0] - s[0]}, {them} {final[1] - s[1]}.",
             f'Fair to say on air: at that point {us} had used {one(used[0], "attack")} and {them} {used[1]}' + ('.' if real else f', so part of the gap was {them} attacking first.')],
            why='big deficit' + ('' if real else ', but they had attacked first'))
    # The attack that finished a perfect war
    if perfect(row):
        r = next(r for r in T if mine(r) and r['score_after'][0] == full); before = r['score_before']
        level = before[0] < before[1] and full == r['score_after'][1]; ahead = before[0] <= before[1] < full
        rest = 2 * size - sum(mine(x) for x in T if x['order'] <= r['order'])
        add('FINAL STAR', 58 + 22 * (level or ahead) + 8 * up(r) + 6 * (rest <= 2), f'{name(r)} finished the perfect war' + (', and tied it' if level else ', and took the lead' if ahead else ''),
            [f"{hit(r)[0].upper() + hit(r)[1:]}: {before[0]}-{before[1]} became {r['score_after'][0]}-{r['score_after'][1]}.", f'{us} had {one(rest, "attack")} left.' if rest <= 2 else ''], r['attacker_tag'], [r],
            'every star' + (', and it changed the war' if level or ahead else ''))
    # A close war
    margin = abs(final[0] - final[1])
    if margin <= 2 and not (final[0] == final[1] == full and how == 'DRAW'):
        last = [r for r in T if mine(r) and r['new_stars']][-1:]
        add('CLOSE WAR', 76 - 8 * margin, f'{us} {dict(WIN="won", LOSS="lost", DRAW="drew")[how]} ' + (f"by {one(margin, 'star')}" if margin else 'on destruction' if how != 'DRAW' else 'to the last percent'),
            [f"{us}'s last new star came on {hit(last[0])}." if last else ''], replay=last, why='decided by almost nothing')
    # Stars in a row
    i = 0; best = (0, 0, 0)
    while i < len(T):
        j, got = i, 0
        while j < len(T) and (mine(T[j]) or not T[j]['new_stars']): got += T[j]['new_stars'] * mine(T[j]); j += 1
        best = max(best, (got, -i, j)); i = max(j, i + 1)
    got, i, j = best[0], -best[1], best[2]
    if got >= max(9, size * .8):
        done = T[i]['score_before'][1] == full; tries = sum(not mine(r) for r in T[i:j])
        add('BIG RUN', (38 if done else 50) + 25 * min(1, got / (size * 1.5)), f'{us} scored {got} stars in a row',
            [f"Attacks {T[i]['order']} to {T[j - 1]['order']}.", f'Fair to say on air: {them} already had every star, so they could not answer.' if done else f"{them} attacked {one(tries, 'time')} in between without a new star." if tries else f'{them} did not attack in between.'],
            why='a long run' + (', but they were already finished' if done else ' while they could still score'))
    # Payback: they tripled your base, you tripled theirs
    for r in T:
        if mine(r) and r['stars'] == 3 and r['new_stars']:
            b = next((b for b in T if not mine(b) and b['order'] < r['order'] and b['stars'] == 3 and (b['attacker_tag'], b['defender_tag']) == (r['defender_tag'], r['attacker_tag'])), None)
            if b: add('PAYBACK', 68 + 8 * up(r), f'{name(r)} got payback on {name(b)}', [f"{name(b)} three-starred {name(r)} on attack {b['order']}. {name(r)} three-starred them back on attack {r['order']}."], r['attacker_tag'], [b, r], 'two attacks side by side')
    for r in T:
        if mine(r) and r['stars'] == 3 and r['new_stars'] and up(r) > 0:
            add('GIANT SLAYER', 56 + 14 * up(r), f"TH{r['attacker_th']} {name(r)} three-starred a TH{r['defender_th']}", [f"{hit(r)[0].upper() + hit(r)[1:]}."], r['attacker_tag'], [r], f"{one(up(r), 'Town Hall')} up")
    late = sorted((r for r in T if mine(r) and r['stars'] == 3 and r['new_stars'] and left(r) is not None and left(r) <= 10), key=lambda r: left(r))
    for r in late[:2]: add('BUZZER BEATER', 64 - 2 * left(r) + 8 * up(r), f'{name(r)} got the triple ' + (f"with {one(left(r), 'second')} left" if left(r) else 'as time ran out'), [f"{hit(r)[0].upper() + hit(r)[1:]}, {r['duration'] // 60}:{r['duration'] % 60:02d} long."], r['attacker_tag'], [r], 'time almost ran out')
    near = sorted((r for r in T if mine(r) and r['stars'] < 3 and r['destruction'] >= 98), key=lambda r: (-r['destruction'], -(left(r) == 0)))
    for r in near[:2]: add('SO CLOSE', 40 + 8 * (r['destruction'] - 98) + 8 * (left(r) == 0) + 15 * (how == 'LOSS' and margin <= 1), f"{name(r)} stopped at {r['destruction']}%", [f"{hit(r)[0].upper() + hit(r)[1:]}." + (' Time ran out.' if left(r) == 0 else '')], r['attacker_tag'], [r], 'a near miss')
    # A base they could not triple
    held = defaultdict(list)
    for r in T:
        if not mine(r): held[r['defender_tag']].append(r)
    for t, hits in sorted(held.items(), key=lambda x: -len(x[1]))[:2]:
        if len(hits) >= 3 and max(r['stars'] for r in hits) < 3: add('THE WALL', 48 + 7 * len(hits), f'{names.get(t, clean(hits[0].get("defender")))} held off {len(hits)} attacks', [f"Nobody got three stars. Best: {max(r['stars'] for r in hits)} stars, {max(r['destruction'] for r in hits)}%, attacks {', '.join(str(r['order']) for r in hits)}."], t, hits[-1:], 'never tripled')
    twice = defaultdict(list)
    for r in T:
        if mine(r): twice[r['attacker_tag']].append(r)
    twice = sorted((x for x in twice.values() if len(x) == 2 and all(r['stars'] == 3 for r in x) and sum(r['new_stars'] for r in x) >= 5), key=lambda x: (-sum(map(up, x)), -sum(r['new_stars'] for r in x), x[0]['order']))
    if twice:
        x = twice[0]; n = sum(r['new_stars'] for r in x); others = len(twice) - 1
        add('TWO FOR TWO', 44 + 10 * max(0, sum(map(up, x))) + 2 * (n - 5), f'{name(x[0])} went two for two, {n} new stars', [f"Attacks {x[0]['order']} and {x[1]['order']}.", f"{'One other did' if others == 1 else f'{others} others did'} it too: " + ', '.join(name(y[0]) for y in twice[1:6]) + (' and more' if others > 5 else '') + '.' if others else ''], x[0]['attacker_tag'], x, 'both attacks counted')
    return out


def chosen(items, ask, now):
    """The wars asked for: one war, the latest ones, or everything since a time."""
    items = sorted(items, key=lambda w: w['end_time'], reverse=True)
    if ask.get('war'): return [w for w in items if utc(w['end_time']) == utc(ask['war'])]
    if ask.get('wars'): return items[:ask['wars']]
    start = utc(ask['since']) if ask.get('since') else now - timedelta(days=DAYS)
    return [w for w in items if utc(w['end_time']) >= start]


def regular(ask, now):
    sys.path.insert(0, str(WARS)); import newsroom_wars as nw, regular_report as rr
    from regular_history import history
    data = history(BASE / 'data/clan.db', BASE / 'data/regular_wars', now=now); tags = [t for t in rr.CLANS if not ask.get('clans') or t in ask['clans']]
    archive = nw.extend(data, BASE / 'data/clan.db', BASE / 'data/regular_wars', list(rr.CLANS), now); out, notes = [], []
    for tag in tags:
        label = rr.CLANS[tag]; everything = [w for w in archive['wars'] if w['clan_tag'] == tag]; finals = [w for w in everything if w['status'] == 'validated_final' and utc(w['end_time']) <= now]; mine = chosen(finals, ask, now)
        skipped = [w for w in chosen(everything, ask, now) if w['status'] == 'unverified']
        if skipped: notes.append(f"{label}: {one(len(skipped), 'finished war')} left out, because the attack list could not be checked.")
        if not mine: notes.append(f'{label}: no finished regular war in this period.'); continue
        notes.append(f"{label}: {one(len(mine), 'finished regular war')}.")
        for w in mine:
            try: out += war_stories(w, nw.result, nw.perfect)
            except (ValueError, KeyError, TypeError, AttributeError, IndexError): notes.append(f'{label}: one war left out, because something in it was not as expected.'); continue
            old = sorted((x for x in finals if x['opponent_tag'] == w['opponent_tag'] and x['start_time'] < w['start_time']), key=lambda x: x['end_time'])
            if old:
                was, now_ = nw.result(old[-1]), nw.result(w); s = [x['analysis'] for x in (old[-1], w)]; them = clean(s[1]['opponent']['name']); score = lambda x: f"{x['own']['score']}-{x['opponent']['score']}"
                revenge = was == 'LOSS' and now_ == 'WIN'
                out.append(story('REVENGE' if revenge else 'REMATCH', 86 if revenge else 52, f'{label} got revenge on {them}' if revenge else f'{label} met {them} again', [f"Last time: {dict(WIN='won', LOSS='lost', DRAW='drew')[was]} {score(s[0])}. This time: {dict(WIN='won', LOSS='lost', DRAW='drew')[now_]} {score(s[1])}."], label, f"{tag}|{w['opponent_tag']}|{w['start_time']}", w['end_time'], why='they have met before'))
        if ask.get('war'): continue
        info = nw.streaks(archive['wars'], tag, now, archive['complete'][tag]); p, v = info['perfect'], info['win']
        few = lambda s: '' if s['exact'] else 'at least '
        if p['count'] >= 3:
            wins = sum(nw.result(w) == 'WIN' for w in p['wars'])
            out.append(story('STREAK', 62 + 4 * min(6, p['count']) + 10 * (wins == 0), f"{few(p).capitalize()}{p['count']} perfect wars in a row for {label}" + (', and zero wins' if not wins else ''), [f"All won." if wins == p['count'] else f"{one(wins, 'win')} in those {p['count']} wars: the other clans were perfect too, or better on destruction." if wins else 'Every star each time, and still no win.', 'Perfect means every star, whatever the result.'], label, end=p['wars'][0]['end_time'], why='still going'))
        if v['count'] >= 3 and [w['start_time'] for w in v['wars']] != [w['start_time'] for w in p['wars']]:
            out.append(story('STREAK', 58 + 4 * min(6, v['count']), f"{few(v).capitalize()}{v['count']} wins in a row for {label}", ['Regular wars only.'], label, end=v['wars'][0]['end_time'], why='still going'))
    return out, notes


# ---------------------------------------------------------------- CWL, upgrades and donations: Core's own programs, in a process of their own

def cwl(ask, now):
    import cwl_greatest_moments as gm, cwl_editorial_shortlist as short, story_radar as radar
    if ask.get('clans'): radar.CLANS = [c for c in radar.CLANS if c[0] in ask['clans']]
    ends, analyze = {}, gm.analyze
    def remember(row, war, tag, name): ends[tag, row['war_tag']] = utc(war['endTime']).isoformat(); return analyze(row, war, tag, name)
    gm.analyze = remember; start = utc(ask.get('since') or ask.get('war') or (now - timedelta(days=DAYS if not ask.get('wars') else 45)).isoformat()); months = []
    while (start.year, start.month) <= (now.year, now.month): months.append(start.strftime('%Y-%m')); start = (start.replace(day=1) + timedelta(days=32)).replace(day=1)
    moments = [m for month in months[-4:] for m in gm.collect(month)[0]]; keep = set(); out = []
    for tag in {t for t, _ in ends}: keep |= {(tag, w['war']) for w in chosen([dict(war=k[1], end_time=e) for k, e in ends.items() if k[0] == tag], ask, now)}
    for s in short.consolidate([m for m in moments if (m['clan_tag'], m['war']) in keep]):
        m, a, c = s['moment'], s['moment']['attack'], s['categories']; clan, them = clean(m['clan']), clean(m['opponent']); has = lambda x: x in c; who = tagged = None
        if a:
            defends = has('DEFENSIVE HERO') or any('enemy attack' in e['detail'] for e in s['evidence']); who, tagged = (clean(a['target']), a['target_tag']) if defends else (clean(a['name']), a['tag'])
        result = f"{clan} {dict(WIN='won', LOSS='lost', DRAW='drew')[m['result']]} {m['final'][0]}-{m['final'][1]} against {them}, CWL round {m['round']}"
        if has('DEFENSIVE HERO'): head, kind = f"{who}'s base saved a star in a win by {abs(m['final'][0] - m['final'][1])}", 'THE WALL'
        elif has('MATHEMATICAL VICTORY CLINCHER'): head, kind = (f"{clan} clinched when {who}'s base held" if defends else f'{who} clinched the win for {clan}'), 'CLINCHER'
        elif has('COMPETITIVE COMEBACK') or has('COMEBACK VICTORY'): head, kind = f'{who} completed the comeback for {clan}', 'COMEBACK'
        elif has('GIANT SLAYER'): head, kind = f"TH{a['th']} {who} three-starred a TH{a['target_th']}", 'GIANT SLAYER'
        elif has('PERMANENT LEAD CHANGE') or has('CLUTCH ATTACK'): head, kind = f'{who} put {clan} ' + ('ahead for good' if has('PERMANENT LEAD CHANGE') else 'level or ahead late in the war'), 'CLUTCH'
        elif has('OFFENSIVE TRIPLE STREAK'): head, kind, tagged = f'{clan} put together a run of triples', 'BIG RUN', None
        else: head, kind = f"{clan} {dict(WIN='won', LOSS='lost', DRAW='drew')[m['result']]} a CWL war " + (f"by {one(abs(m['final'][0] - m['final'][1]), 'star')}" if m['final'][0] != m['final'][1] else 'level on stars'), 'CLOSE WAR'
        out.append(story(kind, min(99, 34 + .7 * s['score']), head, [*(clean(e['detail']) for e in s['evidence'][:2]), result + '.'], clan, f"{m['clan_tag']}|{m['war']}", ends[m['clan_tag'], m['war']], tagged,
                         f"attack {a['order']}, {clean(a['name'])} (TH{a['th']}) on {clean(a['target'])} (TH{a['target_th']})" if a else None, 'CWL: ' + ', '.join(c).lower()))
    return out


def upgrades(ask, now):
    if ask.get('wars') or ask.get('war'): return []
    import hero_progression as hp, story_radar as radar
    names = {t: n for t, n, _ in radar.CLANS}; start = utc(ask['since']) if ask.get('since') else now - timedelta(days=DAYS); out = []
    for p in hp.collect(start, now)['players']:
        clans = [c for c in p['clans'] if c in names and (not ask.get('clans') or c in ask['clans'])]
        if not clans or 'build' in str(p['village']).lower() or p['levels_gained'] < 3: continue
        heroes = sorted(((max(v), len(v), clean(h)) for h, v in p['heroes'].items()), reverse=True); n, k = p['levels_gained'], len(heroes)
        out.append(story('UPGRADES', 36 + 3 * min(8, n) + 3 * (k >= 3), f"{clean(p['name'])} raised {one(k, 'hero') if k == 1 else f'{k} heroes'} by {n} levels in all" if k > 1 else f"{clean(p['name'])} raised {heroes[0][2]} by {n} levels", ['Now: ' + ', '.join(f'{h} level {top}' for top, _, h in heroes) + '.'], names[clans[0]], who=p['tag'], why='a Family Shoutout'))
    best = Counter(); keep = []
    for s in sorted(out, key=lambda s: -s['points']):
        if best[s['clan']] < 2: best[s['clan']] += 1; keep.append(s)
    return keep


def donations(ask, now):
    if ask.get('wars') or ask.get('war') or ask.get('since'): return []            # the game only shows a running total, so it fits no chosen dates
    import sqlite3, story_radar as radar
    from contextlib import closing
    out = []
    for tag, name, _ in radar.CLANS:
        if ask.get('clans') and tag not in ask['clans']: continue
        with closing(sqlite3.connect((BASE / 'data/clan.db').as_uri() + '?mode=ro', uri=True, timeout=15)) as db: row = db.execute('SELECT raw_json FROM clan_roster_history WHERE clan_tag=? ORDER BY observed_at DESC LIMIT 1', (tag,)).fetchone()
        raw = json.loads(row[0]) if row else []; members = raw if isinstance(raw, list) else raw.get('items', raw.get('memberList', raw.get('members', [])))
        top = max(members, key=lambda m: m.get('donations') or 0, default=None)
        if top and (top.get('donations') or 0) >= 2000: out.append(story('DONATIONS', 44 + min(16, top['donations'] / 500), f"{clean(top['name'])} leads {clean(name)} with {top['donations']:,} donated", ['The total the game shows now. It starts again every season.'], clean(name), who=top['tag'], why='a Family Shoutout'))
    return out


def others(ask, now):
    out, notes = [], []
    for name, make in (('CWL', cwl), ('Upgrades', upgrades), ('Donations', donations)):
        try: out += make(ask, now)
        except Exception as error: notes.append(f'{name} could not be read this time ({type(error).__name__}).')
    return out, notes


# ---------------------------------------------------------------- the page

def rank(stories, now):
    """Best first, but every story already on the page pushes back the ones that are too much like it."""
    for s in stories:
        s['age'] = (now - utc(s['end'])).total_seconds() / 86400 if s['end'] else 0; s['score'] = min(99, s['points']) - 2.5 * max(0, s['age'] - 1)
    seen = {k: Counter() for k in AGAIN}; left = list({s['id']: s for s in stories}.values()); page = []
    worth = lambda s: s['score'] - sum(cost * seen[k][s[k]] for k, cost in AGAIN.items() if s[k])
    while left:
        s = max(left, key=lambda s: (worth(s), s['score'], s['id'])); left.remove(s); page.append(s)
        for k in AGAIN: seen[k][s[k]] += 1
    return page


def show(page, notes, words, now):
    print('Ranked by plain rules, not by AI. Points: how strong the story is by itself, 99 at most; older wars lose a little.')
    print('The order also counts variety, so a different kind of story can come before one with more points. Finished wars only.')
    print('Period:', words); print('\nCHECKED'); [print('-', n) for n in notes]
    print(f'\nTOP {min(BEST, len(page))} OF {len(page)}' if page else '\nNo story found in this period. Choose more days.')
    for n, s in enumerate(page[:BEST], 1):
        print(f"\n{n}. {s['headline']}\n   {s['kind']} | {max(1, round(s['score']))} points{': ' + s['why'] if s['why'] else ''} | {s['clan']}{' | NEW' if s['end'] and s['age'] <= 1 else ''} | id {s['id']}")
        for f in s['facts']: print('  ', f)
        if s['replay']: print('   Replay to ask for:', s['replay'])
    if page[BEST:]:
        print('\nMORE IDEAS')
        for s in page[BEST:BEST + MORE]: print(f"- {max(1, round(s['score']))} | {s['kind']} | {s['headline']} ({s['clan']}) | id {s['id']}")


def main(raw):
    ask = json.loads(raw) if raw else {}; now = datetime.now(timezone.utc); rest = subprocess.Popen([sys.executable, '-B', __file__, '--others', json.dumps(ask)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    try: stories, notes = regular(ask, now)
    except Exception as error: stories, notes = [], [f'Regular wars could not be read this time ({type(error).__name__}).']
    try: more = json.loads(rest.communicate(timeout=90)[0])
    except (ValueError, subprocess.TimeoutExpired): rest.kill(); more = [], ['CWL, upgrades and donations could not be read this time.']
    count = ask.get('wars'); words = 'one war' if ask.get('war') else (f"the latest {'war' if count == 1 else f'{count} wars'} of each clan") if count else 'since the chosen time' if ask.get('since') else f'the last {DAYS} days'
    show(rank(stories + more[0], now), notes + more[1], words, now)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[1:2] == ['--others']:
        sys.path.insert(0, str(BASE)); import contextlib
        with contextlib.redirect_stdout(sys.stderr): found = others(json.loads(sys.argv[2]), datetime.now(timezone.utc))
        print(json.dumps(found, ensure_ascii=False))
    else: main(sys.argv[1] if sys.argv[1:] else '')
