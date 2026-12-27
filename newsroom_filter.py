"""Runs one newsroom report program for chosen clans and dates only. Used by newsroom_parts.py; the programs themselves do not change.

  newsroom_filter.py '{"program": "story_radar.py", "args": [], "clans": ["#TAG"] or null, "since": "UTC time" or null, "wars": 1 to 10 or null, "war": "end time" or null}'
since: from then until now. wars: the latest wars of each clan. war: the one war that ended then. The last two only mean something to the war report."""
import ast, contextlib, io, json, os, sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


def script(path, args, clans, before=None):
    """Run a program as if it were started by hand, but with its own CLANS list cut down to the chosen clans."""
    tree = ast.parse(Path(path).read_text(encoding='utf-8'), str(path))
    spots = [i for i, n in enumerate(tree.body) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'CLANS' for t in n.targets)]
    if len(spots) != 1: raise RuntimeError('this program has no single CLANS list')
    if clans is not None: tree.body[spots[0] + 1:spots[0] + 1] = ast.parse('CLANS = {_t: _n for _t, _n in CLANS.items() if _t in _chosen}').body
    sys.argv = [str(path), *args]; sys.path.insert(0, str(Path(path).parent))
    if before: before()
    exec(compile(tree, str(path), 'exec'), {'__name__': '__main__', '__file__': str(path), '_chosen': set(clans or ())})


def war_report(path, ask):
    """regular_report.py: whole wars are chosen, and streaks are still counted over every war."""
    args = ['--since', ask['since']] if ask['since'] else []
    def before():
        import newsroom_wars as nw
        extend, streaks, everything = nw.extend, nw.streaks, []
        def chosen(wars):
            keep = []
            for clan in {w['clan_tag'] for w in wars}:
                mine = sorted((w for w in wars if w['clan_tag'] == clan), key=lambda w: nw.stamp(w['end_time']), reverse=True); finals = [w for w in mine if w['status'] == 'validated_final']
                if ask['war']: keep += [w for w in finals if nw.stamp(w['end_time']) == nw.stamp(ask['war'])]
                else:
                    finals = finals[:ask['wars']]; oldest = nw.stamp(finals[-1]['end_time']) if finals else None
                    keep += [w for w in mine if w in finals or (w['status'] != 'validated_final' and (oldest is None or nw.stamp(w['end_time']) >= oldest))]
            return keep
        def new_extend(*a, **k):
            archive = extend(*a, **k); everything[:] = archive['wars']
            return archive if ask['since'] else dict(archive, wars=chosen(archive['wars']))
        def new_streaks(wars, *a, **k):
            info = streaks(everything, *a, **k); mine = {id(w) for w in wars}
            info['notes'] = [n for n in info['notes'] if not n.startswith('Play-by-play is limited')]
            return dict(info, detail=[] if ask['since'] else [w for w in info['finals'] if id(w) in mine])       # with a date, the report adds the wars of that time itself
        if ask['since'] or ask['wars'] or ask['war']: nw.extend, nw.streaks = new_extend, new_streaks
    script(path, args, ask['clans'], before)


def heroes(ask):
    import hero_progression as hp
    if ask['clans'] is not None:
        clans, aggregate, collect, seen = set(ask['clans']), hp.aggregate, hp.collect, []
        fixed = {s[4] for s in hp.SOURCES if s[4]}; family = {t for t in hp.CLANS if t not in fixed}
        hp.SOURCES = [s for s in hp.SOURCES if (s[4] in clans if s[4] else clans & family)]
        hp.CLANS = {t: n for t, n in hp.CLANS.items() if t in clans}
        def new_aggregate(rows, start): seen[:] = [r for r in rows if r['clan'] in clans]; return aggregate(seen, start)
        def new_collect(start, *a, **k):
            r = collect(start, *a, **k); inside = [x for x in seen if x['detected'] >= start]
            for c, s in zip(r['coverage'], (s for s in hp.SOURCES if s[0] in {c['source'] for c in r['coverage']})): c['selected'] = sum((x['clan'] == s[4]) if s[4] else (x['clan'] not in fixed) for x in inside)
            return dict(r, observations=len(inside))
        hp.aggregate, hp.collect = new_aggregate, new_collect
    return hp


def radar_clans(ask):
    import story_radar as radar
    if ask['clans'] is not None: radar.CLANS = [c for c in radar.CLANS if c[0] in ask['clans']]
    return radar


def hero_progression(ask):
    hp = heroes(ask); start = when(ask)
    print(hp.render(start, None, 'Chosen dates') if start else hp.render())


def progression_recognition(ask):
    heroes(ask); radar_clans(ask); import progression_recognition as pr; start = when(ask)
    print(pr.render(None, start, datetime.now(timezone.utc), 'Chosen dates') if start else pr.render())


def detailed_progression(ask):
    import detailed_progression as dp
    now = datetime.now(timezone.utc); eastern = ZoneInfo('America/New_York')
    report = dp.collect(when(ask) or now.astimezone(eastern).replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc), now)
    if ask['clans'] is not None:
        import story_radar as radar
        owner = {'home': radar.CLANS[0][0], 'special': next(t for t, _, p in radar.CLANS if p == radar.SPECIAL)}
        seen_in = lambda p: {e['clan_tag'] or owner.get(e['source']) for i in p['items'] for e in i['events']}
        report['players'] = [p for p in report['players'] if seen_in(p) & set(ask['clans'])]
    print(dp.render(report))


def story_radar(ask):
    radar = radar_clans(ask); start = when(ask); clans = {c[0] for c in radar.CLANS}
    if ask['clans'] is not None or start:
        radar.progression = lambda: upgrades(radar, clans, start)
    radar.main()


def upgrades(radar, clans, start):
    """story_radar's POWER WATCH, for the chosen clans and dates."""
    print('\n===== POWER WATCH ====='); print('Detected level increases, not exact upgrade times.')
    for path, table, old in ((radar.MAIN, 'player_upgrade_history', 'previous_level'), (radar.FAMILY, 'upgrades', 'old_level'), (radar.SPECIAL, 'special_upgrades', 'previous_level')):
        owner = None if path == radar.FAMILY else next((c[0] for c in ALL if c[2] == path), None)
        if owner and owner not in clans: continue
        print('\nSOURCE:', path.relative_to(radar.BASE))
        if not path.exists(): print('WARNING: Database unavailable.'); continue
        with radar.connect(path) as db: rows = db.execute(f'SELECT * FROM {table} ORDER BY detected_at').fetchall()
        kept = []
        for r in rows:
            clan = r['clan_tag'] if 'clan_tag' in r.keys() else owner
            if clan in clans and (moment(r['detected_at']) >= start if start else r['detected_at'][:7] == radar.SEASON): kept.append((clan, r))
        print('Detected upgrade events:', len(kept))
        for clan, r in kept: print(clan, '|', r['player_name'], r['player_tag'], '|', r['category'], '|', r['village'], '|', r['item'], '|', r[old], '->', r['new_level'], '| Interval:', r['previous_observation'], 'to', r['detected_at'])


def recognition_intelligence(ask):
    """Without HOME CONSISTENCY WATCH: on how many days somebody was active is private."""
    import recognition_intelligence as ri
    start = when(ask)
    if start: ri.START = start
    if ask['clans'] is not None: ri.MODELS = [m for m in ri.MODELS if m[1] in ask['clans']]
    ri.activity = lambda: None
    out = io.StringIO()
    with contextlib.redirect_stdout(out): ri.main()
    text = out.getvalue()
    if start: text = text.replace('crosses month boundary', 'crosses the start of the period').replace('Month boundary intervals', 'Intervals across the start of the period')
    sys.stdout.write(text)


def by_radar(name, *args):
    def go(ask):
        radar_clans(ask); sys.argv = [name + '.py', *args]; __import__(name).main()
    return go


def moment(value):
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
def when(ask): return moment(ask['since']) if ask['since'] else None


PROGRAMS = dict(hero_progression=hero_progression, progression_recognition=progression_recognition, detailed_progression=detailed_progression, story_radar=story_radar, recognition_intelligence=recognition_intelligence,
                rising_star=by_radar('rising_star'), achievement_intelligence=by_radar('achievement_intelligence'), cwl_greatest_moments=by_radar('cwl_greatest_moments', '--limit', '20'), cwl_editorial_shortlist=by_radar('cwl_editorial_shortlist'))
ALL = []


def main():
    ask = {**dict(args=[], clans=None, since=None, wars=None, war=None), **json.loads(sys.argv[1])}
    path = Path(ask['program']); core = Path(os.environ.get('NEWSROOM_CORE', Path(__file__).resolve().parent)); sys.path.insert(0, str(core))
    if path.name == 'regular_report.py': war_report(path, ask)
    elif path.name == 'regular_war_intelligence.py': script(core / path, ask['args'], ask['clans'])
    else:
        import story_radar as radar
        ALL[:] = radar.CLANS; PROGRAMS[path.stem](ask)


if __name__ == '__main__': main()
