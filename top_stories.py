"""The best stories of the family's finished wars, CWL and upgrades, ranked by plain rules. No AI, and nothing is guessed.

  top_stories.py '{"clans": ["#TAG"] or null, "since": "UTC time" or null, "wars": 1 to 10 or null, "war": "end time" or null}'
  top_stories.py --export      writes top-stories.json for the website and the apps (every 30 minutes, from cron)
Without dates: the last 7 days. What Dave marked on the website comes back in story-choices.json: aired and skipped stories
leave the page, and kinds he often uses get a few points more, kinds he often skips a few less. Every story shows its points, why it got them, and the attacks that prove it.
Variety counts: a second story of the same kind, war, clan or player moves down, so that one page holds many different videos.
Never in here: when somebody is online, activity days, and who joined or left."""
import json, os, re, subprocess, sys, tempfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

BASE = Path(os.environ.get('NEWSROOM_CORE', Path(__file__).resolve().parent))
WARS = Path(os.environ.get('NEWSROOM_WARS', '/opt/bnsn-player-war'))
OUT = Path(os.environ.get('STORIES_OUT', '/var/lib/bnsn-cwl-players/top-stories.json'))
CHOICES = Path(os.environ.get('STORIES_CHOICES', '/var/lib/bnsn-followed-clans/story-choices.json'))
DAYS, BEST, MORE, LIMIT = 7, 12, 25, 180                                  # days without a choice, full stories, short lines, seconds in one attack
AGAIN = dict(kind=22, war=12, clan=6, who=30)                             # points off for the second, third... story with the same one
LEARN = 10                                                                # most points his choices can add to or take from a kind
FAIR = 'Fair to say on air: '
KINDS = ('COMEBACK', 'FINAL STAR', 'CLOSE WAR', 'BIG RUN', 'PAYBACK', 'GIANT SLAYER', 'BUZZER BEATER', 'SO CLOSE', 'THE WALL', 'TWO FOR TWO', 'REVENGE', 'REMATCH', 'STREAK', 'HOT HAND', 'CLINCHER', 'CLUTCH', 'UPGRADES', 'DONATIONS')


def one(n, word): return f'{n} {word}' + ('' if n == 1 else 's')
def clean(v): return ' '.join(str(v if v is not None else 'unknown').split())
def utc(v):
    try: t = datetime.fromisoformat(v.replace('Z', '+00:00'))
    except ValueError: t = datetime.strptime(v, '%Y%m%dT%H%M%S.%fZ')
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def story(kind, points, headline, facts, clan, war=None, end=None, who=None, replay=None, why='', part=''):
    """The id stays the same while the story does. part: what makes it a new story when there is no war, such as a streak that grew a lot."""
    key = sha256('|'.join(map(str, (kind, clan, war, who, part))).encode()).hexdigest()[:8]
    return dict(id=key, kind=kind, points=round(points), headline=headline, facts=[f for f in facts if f], clan=clan, war=war, end=end, who=who, replay=list(replay or ()), why=why)


def hit(r):
    """One attack in words, from the parts the apps get as well."""
    return f"attack {r['order']}, {r['attacker']} (TH{r['attacker_th'] or '?'}) on {r['defender']} (TH{r['defender_th'] or '?'})"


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
    attack = lambda r: dict(order=r['order'], attacker=name(r), attacker_tag=r['attacker_tag'], attacker_th=r['attacker_th'], defender=name(r, 'defender'), defender_tag=r['defender_tag'], defender_th=r['defender_th'],
                            stars=r['stars'], destruction=r['destruction'], seconds=r['duration'])
    said = lambda r: hit(attack(r))
    left = lambda r: LIMIT - r['duration'] if type(r['duration']) is int and 0 < r['duration'] <= LIMIT else None
    def add(kind, points, headline, facts, who=None, replay=(), why=''):
        out.append(story(kind, points, headline, [*facts, line], us, war, row['end_time'], who, map(attack, replay), why))

    # Comeback: the largest deficit, and how much of it was only the other clan attacking first
    gap = [r['score_after'][1] - r['score_after'][0] for r in T]; low = max(gap)
    if low >= max(3, size * .3) and how != 'LOSS':
        i = len(gap) - 1 - gap[::-1].index(low); s = T[i]['score_after']; used = [sum(mine(r) == k for r in T[:i + 1]) for k in (True, False)]
        real = max(0, low - 3 * max(0, used[1] - used[0])); share = low / full
        add('COMEBACK', 48 + 25 * min(1, share / .6) + 25 * min(1, real / (size * .5)), f'{us} came back from {s[0]}-{s[1]} down' + (' to win' if how == 'WIN' else ' to finish level'),
            [f"Behind by {one(low, 'star')} after attack {T[i]['order']}. From there: {us} {final[0] - s[0]}, {them} {final[1] - s[1]}.",
             FAIR + f'at that point {us} had used {one(used[0], "attack")} and {them} {used[1]}' + ('.' if real else f', so part of the gap was {them} attacking first.')],
            why='big deficit' + ('' if real else ', but they had attacked first'))
    # The attack that finished a perfect war
    if perfect(row):
        r = next(r for r in T if mine(r) and r['score_after'][0] == full); before = r['score_before']
        level = before[0] < before[1] and full == r['score_after'][1]; ahead = before[0] <= before[1] < full
        rest = 2 * size - sum(mine(x) for x in T if x['order'] <= r['order'])
        add('FINAL STAR', 58 + 22 * (level or ahead) + 8 * up(r) + 6 * (rest <= 2), f'{name(r)} finished the perfect war' + (', and tied it' if level else ', and took the lead' if ahead else ''),
            [f"{said(r)[0].upper() + said(r)[1:]}: {before[0]}-{before[1]} became {r['score_after'][0]}-{r['score_after'][1]}.", f'{us} had {one(rest, "attack")} left.' if rest <= 2 else ''], r['attacker_tag'], [r],
            'every star' + (', and it changed the war' if level or ahead else ''))
    # A close war
    margin = abs(final[0] - final[1])
    if margin <= 2 and not (final[0] == final[1] == full and how == 'DRAW'):
        last = [r for r in T if mine(r) and r['new_stars']][-1:]
        add('CLOSE WAR', 76 - 8 * margin, f'{us} {dict(WIN="won", LOSS="lost", DRAW="drew")[how]} ' + (f"by {one(margin, 'star')}" if margin else 'on destruction' if how != 'DRAW' else 'to the last percent'),
            [f"{us}'s last new star came on {said(last[0])}." if last else ''], replay=last, why='decided by almost nothing')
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
            [f"Attacks {T[i]['order']} to {T[j - 1]['order']}.", FAIR + f'{them} already had every star, so they could not answer.' if done else f"{them} attacked {one(tries, 'time')} in between without a new star." if tries else f'{them} did not attack in between.'],
            why='a long run' + (', but they were already finished' if done else ' while they could still score'))
    # Payback: they tripled your base, you tripled theirs
    for r in T:
        if mine(r) and r['stars'] == 3 and r['new_stars']:
            b = next((b for b in T if not mine(b) and b['order'] < r['order'] and b['stars'] == 3 and (b['attacker_tag'], b['defender_tag']) == (r['defender_tag'], r['attacker_tag'])), None)
            if b: add('PAYBACK', 68 + 8 * up(r), f'{name(r)} got payback on {name(b)}', [f"{name(b)} three-starred {name(r)} on attack {b['order']}. {name(r)} three-starred them back on attack {r['order']}."], r['attacker_tag'], [b, r], 'two attacks side by side')
    for r in T:
        if mine(r) and r['stars'] == 3 and r['new_stars'] and up(r) > 0:
            add('GIANT SLAYER', 56 + 14 * up(r), f"TH{r['attacker_th']} {name(r)} three-starred a TH{r['defender_th']}", [f"{said(r)[0].upper() + said(r)[1:]}."], r['attacker_tag'], [r], f"{one(up(r), 'Town Hall')} up")
    late = sorted((r for r in T if mine(r) and r['stars'] == 3 and r['new_stars'] and left(r) is not None and left(r) <= 10), key=lambda r: left(r))
    for r in late[:2]: add('BUZZER BEATER', 64 - 2 * left(r) + 8 * up(r), f'{name(r)} got the triple ' + (f"with {one(left(r), 'second')} left" if left(r) else 'as time ran out'), [f"{said(r)[0].upper() + said(r)[1:]}, {r['duration'] // 60}:{r['duration'] % 60:02d} long."], r['attacker_tag'], [r], 'time almost ran out')
    near = sorted((r for r in T if mine(r) and r['stars'] < 3 and r['destruction'] >= 98), key=lambda r: (-r['destruction'], -(left(r) == 0)))
    for r in near[:2]: add('SO CLOSE', 40 + 8 * (r['destruction'] - 98) + 8 * (left(r) == 0) + 15 * (how == 'LOSS' and margin <= 1), f"{name(r)} stopped at {r['destruction']}%", [f"{said(r)[0].upper() + said(r)[1:]}." + (' Time ran out.' if left(r) == 0 else '')], r['attacker_tag'], [r], 'a near miss')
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


def hot_hands(label, finals, mine):
    """Players whose latest attacks were all triples, counted over every checked regular war."""
    runs, first = {}, {}
    for w in sorted(finals, key=lambda w: w['end_time']):
        for r in w['analysis']['timeline']:
            if r['attacker_clan'] != w['clan_tag']: continue
            t = r['attacker_tag']; first.setdefault(t, w['start_time'])
            if r['stars'] == 3: x = runs.setdefault(t, dict(n=0, new=0, wars=set(), start=w['start_time'])); x['n'] += 1; x['new'] += r['new_stars'] > 0; x['wars'].add(w['start_time']); x.update(name=clean(r['attacker_name']), end=w['end_time'])
            else: runs.pop(t, None); first[t] = ''            # a run that starts after this one is counted exactly
    latest = {r['attacker_tag'] for w in mine for r in w['analysis']['timeline'] if r['attacker_clan'] == w['clan_tag']}
    best = sorted(((x['n'], x['new'], t) for t, x in runs.items() if t in latest and x['n'] >= 8), reverse=True)[:3]
    return [story('HOT HAND', 46 + 2 * min(20, n), f"{runs[t]['name']}: {'' if first[t] == '' else 'at least '}{n} triples in a row", [f"Over {one(len(runs[t]['wars']), 'checked regular war')} for {label}. {new} of them brought new stars.", 'CWL attacks are not counted here.'], label, end=runs[t]['end'], who=t, why='every attack a triple', part=f"{runs[t]['start']} {n // 6}") for n, new, t in best]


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
            out.append(story('STREAK', 62 + 4 * min(6, p['count']) + 10 * (wins == 0), f"{few(p).capitalize()}{p['count']} perfect wars in a row for {label}" + (', and zero wins' if not wins else ''), [f"All won." if wins == p['count'] else f"{one(wins, 'win')} in those {p['count']} wars: the other clans were perfect too, or better on destruction." if wins else 'Every star each time, and still no win.', 'Perfect means every star, whatever the result.'], label, end=p['wars'][0]['end_time'], why='still going', part=f"perfect {p['wars'][-1]['start_time']} {p['count'] // 3}"))
        if v['count'] >= 3 and [w['start_time'] for w in v['wars']] != [w['start_time'] for w in p['wars']]:
            out.append(story('STREAK', 58 + 4 * min(6, v['count']), f"{few(v).capitalize()}{v['count']} wins in a row for {label}", ['Regular wars only.'], label, end=v['wars'][0]['end_time'], why='still going', part=f"win {v['wars'][-1]['start_time']} {v['count'] // 3}"))
        out += hot_hands(label, finals, mine)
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
                         [dict(order=a['order'], attacker=clean(a['name']), attacker_tag=a['tag'], attacker_th=a['th'], defender=clean(a['target']), defender_tag=a['target_tag'], defender_th=a['target_th'], stars=a['stars'], destruction=a['destruction'], seconds=a['duration'])] if a else None, 'CWL: ' + ', '.join(c).lower()))
    return out


def upgrades(ask, now):
    if ask.get('wars') or ask.get('war'): return []
    import hero_progression as hp, story_radar as radar
    names = {t: n for t, n, _ in radar.CLANS}; start = utc(ask['since']) if ask.get('since') else now - timedelta(days=DAYS); out = []
    for p in hp.collect(start, now)['players']:
        clans = [c for c in p['clans'] if c in names and (not ask.get('clans') or c in ask['clans'])]
        if not clans or 'build' in str(p['village']).lower() or p['levels_gained'] < 3: continue
        heroes = sorted(((max(v), len(v), clean(h)) for h, v in p['heroes'].items()), reverse=True); n, k = p['levels_gained'], len(heroes)
        out.append(story('UPGRADES', 36 + 3 * min(8, n) + 3 * (k >= 3), f"{clean(p['name'])} raised {one(k, 'hero') if k == 1 else f'{k} heroes'} by {n} levels in all" if k > 1 else f"{clean(p['name'])} raised {heroes[0][2]} by {n} levels", ['Now: ' + ', '.join(f'{h} level {top}' for top, _, h in heroes) + '.'], names[clans[0]], who=p['tag'], why='a Family Shoutout', part=f'{heroes[0][2]} {heroes[0][0]}'))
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
        if top and (top.get('donations') or 0) >= 2000: out.append(story('DONATIONS', 44 + min(16, top['donations'] / 500), f"{clean(top['name'])} leads {clean(name)} with {top['donations']:,} donated", ['The total the game shows now. It starts again every season.'], clean(name), who=top['tag'], why='a Family Shoutout', part=f"{now:%Y-%m} {top['donations'] // 3000}"))
    return out


def others(ask, now):
    out, notes = [], []
    for name, make in (('CWL', cwl), ('Upgrades', upgrades), ('Donations', donations)):
        try: out += make(ask, now)
        except Exception as error: notes.append(f'{name} could not be read this time ({type(error).__name__}).')
    return out, notes


# ---------------------------------------------------------------- the page

def choices(path=None):
    """What Dave marked: ({id: use, skip or aired}, {kind: points more or less}, a note or None)."""
    path = path or CHOICES
    try:
        if not path.exists(): return {}, {}, None
        data = json.loads(path.read_bytes()[:2_000_000]); rows = data['choices']
        if data['schema_version'] != 1 or not isinstance(rows, list): raise ValueError('layout')
        marks = {r['id']: (r['choice'], r['kind']) for r in rows if re.fullmatch('[0-9a-f]{8}', r['id']) and r['choice'] in ('use', 'skip', 'aired')}
    except (OSError, ValueError, KeyError, TypeError, AttributeError): return {}, {}, 'The list of stories you used or skipped could not be read, so nothing is left out.'
    learned = {}
    for kind in KINDS:
        good, bad = (sum(k == kind and (c != 'skip') == yes for c, k in marks.values()) for yes in (True, False))
        if good + bad: learned[kind] = round(LEARN * (good - bad) / (good + bad + 4))
    return {i: c for i, (c, _) in marks.items()}, {k: v for k, v in learned.items() if v}, None


def rank(stories, now, marks={}, learned={}):
    """Best first, but every story already on the page pushes back the ones that are too much like it."""
    stories = [dict(s, choice=marks.get(s['id'])) for s in stories if marks.get(s['id']) not in ('skip', 'aired')]
    for s in stories:
        s['age'] = (now - utc(s['end'])).total_seconds() / 86400 if s['end'] else 0; s['score'] = min(99, s['points']) - 2.5 * max(0, s['age'] - 1) + learned.get(s['kind'], 0)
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
        print(f"\n{n}. {s['headline']}\n   {s['kind']} | {max(1, round(s['score']))} points{': ' + s['why'] if s['why'] else ''} | {s['clan']}{' | NEW' if s['end'] and s['age'] <= 1 else ''}{' | YOU PICKED THIS' if s['choice'] == 'use' else ''} | id {s['id']}")
        for f in s['facts']: print('  ', f)
        if s['replay']: print('   Replay to ask for:', '; '.join(map(hit, s['replay'])))
    if page[BEST:]:
        print('\nMORE IDEAS')
        for s in page[BEST:BEST + MORE]: print(f"- {max(1, round(s['score']))} | {s['kind']} | {s['headline']} ({s['clan']}) | id {s['id']}")


def gather(ask, now):
    """Every story for this request, ranked, with the notes for the top of the page."""
    rest = subprocess.Popen([sys.executable, '-B', __file__, '--others', json.dumps(ask)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    try: stories, notes = regular(ask, now)
    except Exception as error: stories, notes = [], [f'Regular wars could not be read this time ({type(error).__name__}).']
    try: more = json.loads(rest.communicate(timeout=90)[0])
    except (ValueError, subprocess.TimeoutExpired): rest.kill(); more = [], ['CWL, upgrades and donations could not be read this time.']
    marks, learned, problem = choices(); found = stories + more[0]; gone = Counter(marks.get(i) for i in {s['id'] for s in found}); notes = notes + more[1]
    if problem: notes.append(problem)
    if gone['aired'] or gone['skip']: notes.append(f"Left out, because you marked them: {gone['aired']} aired, {gone['skip']} skipped.")
    if learned: notes.append('Points from your choices: ' + ', '.join(f'{k.lower()} {v:+}' for k, v in sorted(learned.items(), key=lambda x: -x[1])) + '.')
    return rank(found, now, marks, learned), notes, learned


def main(raw):
    ask = json.loads(raw) if raw else {}; now = datetime.now(timezone.utc); page, notes, _ = gather(ask, now)
    count = ask.get('wars'); words = 'one war' if ask.get('war') else (f"the latest {'war' if count == 1 else f'{count} wars'} of each clan") if count else 'since the chosen time' if ask.get('since') else f'the last {DAYS} days'
    show(page, notes, words, now)


def segment(s):
    """Dave's segment names, December 27, 2026: a suggestion only."""
    if s['kind'] in ('UPGRADES', 'DONATIONS'): return 'Clan Pulse', 'Sienna'
    return ('Bash Report' if s['clan'] == 'Bash CWL' else 'Around the Family'), 'Dash or Reed'


def card(n, s):
    fair = next((f[len(FAIR):] for f in s['facts'] if f.startswith(FAIR)), None); where = segment(s); end = utc(s['end']).isoformat() if s['end'] else None
    return dict(id=s['id'], rank=n, kind=s['kind'], points=max(1, min(99, round(s['score']))), why=s['why'], headline=s['headline'], facts=[f for f in s['facts'] if not f.startswith(FAIR)], fair_to_say=fair and fair[0].upper() + fair[1:], clan=s['clan'],
                war=dict(clan_tag=s['war'].split('|')[0], ref=s['war'].split('|')[1], end_time=end) if s['war'] else None, player_tag=s['who'], new=bool(end and s['age'] <= 1), choice=s['choice'], segment=where[0], host=where[1], replays=s['replay'])


def export(path=None):
    """The same page as data. The old file stays when something goes wrong."""
    path = path or OUT; now = datetime.now(timezone.utc); page, notes, learned = gather({}, now)
    if not page and any('could not be read' in n for n in notes): sys.exit('nothing written: ' + ' '.join(notes))
    data = dict(schema_version=1, generated_at=now.isoformat(timespec='seconds'), days=DAYS, notes=notes, learned=learned, kinds=list(KINDS), total=len(page), stories=[card(n, s) for n, s in enumerate(page[:BEST + MORE], 1)])
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix='.top-stories.')
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as f: json.dump(data, f, ensure_ascii=False)
        os.chmod(temp, 0o640); os.replace(temp, path)
    except BaseException: os.unlink(temp); raise
    print(data['generated_at'], '|', one(len(page), 'story') if len(page) == 1 else f'{len(page)} stories', '|', ' '.join(notes))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[1:2] == ['--others']:
        sys.path.insert(0, str(BASE)); import contextlib
        with contextlib.redirect_stdout(sys.stderr): found = others(json.loads(sys.argv[2]), datetime.now(timezone.utc))
        print(json.dumps(found, ensure_ascii=False))
    elif sys.argv[1:] == ['--export']: export()
    else: main(sys.argv[1] if sys.argv[1:] else '')
