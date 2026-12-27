"""BNSN replay analysis: scans one uploaded replay at a time and leaves a draft for a person to check.

Runs from bnsn-replay-analysis.service as its own account, with no internet, no databases and hard limits.
It reads a copy of the upload list (made by quiet.py) and the videos, and writes only to its own folder:
By itself it scans only replays uploaded with "scan automatically" ticked. Any other waits until an admin asks.
  results/<replay id>/result.json, draft-log.md, timeline.json and pictures;  index.json lists them all.
"""
import fcntl, hashlib, json, os, re, shutil, signal, subprocess, sys, time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
CENTER = Path(os.environ.get('REPLAY_CENTER', '/var/lib/bnsn-replay-center'))
HOME = Path(os.environ.get('REPLAY_ANALYSIS', '/var/lib/bnsn-replay-analysis'))
BUSY = Path(os.environ.get('REPLAY_BUSY', '/run/bnsn-replay-busy.json'))
LIST = Path(os.environ.get('REPLAY_LIST', '/run/bnsn-replay-list.json'))
SCANNER = Path(os.environ.get('REPLAY_SCANNER', HERE / 'dist/cocscan/cocscan.py'))
VERSION = '3.5.0'
PER_DAY, LONGEST_WAIT = 30, timedelta(hours=2)
# One limit for every kind of replay together, so scanning never slows Core or the website. "Analyze now" counts too.
KINDS = ('clash', 'croquet')        # croquet is counted here as soon as its scanner is added
PER_HOUR, MINUTES_PER_HOUR = 6, 35
FREE_MEMORY_MB, BUSY_LOAD = int(os.environ.get('REPLAY_FREE_MEMORY_MB', 1500)), float(os.environ.get('REPLAY_BUSY_LOAD', 1.25))      # load for each processor
SCAN_SECONDS = int(os.environ.get('REPLAY_SCAN_SECONDS', 900))
LONGEST_VIDEO, FREE_DISK = 420, 5e9        # the server needs about 1.9 seconds for each second of video
WORK_BYTES = int(os.environ.get('REPLAY_WORK_BYTES', 10**9))
RESULT_BYTES = 60 * 10**6
LEARN = re.compile(r'Look at `icons/\d+\.png`, then run `learn`\.')
KEEP = re.compile(r'draft-log\.md|timeline\.json|\d-[\w-]+\.jpg')
ID = re.compile(r'[0-9a-f]{16}')


def now(): return datetime.now(timezone.utc)
def iso(t): return t.isoformat(timespec='seconds')
def day(t): return (datetime.fromisoformat(t) if isinstance(t, str) else t).astimezone(ZoneInfo('America/New_York')).date()


def save(path, data):
    part = path.with_name(path.name + '.part')
    part.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(part, path)


def load(path, default):
    try: return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError): return default


def size_of(folder):
    total = 0
    for top, _, names in os.walk(folder):
        for n in names:
            try: total += os.lstat(os.path.join(top, n)).st_size
            except OSError: pass
    return total


def fingerprint(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while block := f.read(1 << 20): h.update(block)
    return h.hexdigest()


def seconds_long(video):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(video)],
                       capture_output=True, text=True, timeout=60)
    try: return float(r.stdout)
    except ValueError: return None


def runs(clock):
    """Every scan of the last 7 days: kind, replay_id, started, seconds, state. Older ones are dropped."""
    keep = clock - timedelta(days=7)
    return [r for r in load(HOME / 'runs.json', []) if datetime.fromisoformat(r['started']) > keep]


def used_last_hour(history, clock):
    """(how many scans, how many minutes of scanning) in the last 60 minutes. A scan that was cut off counts until its time limit."""
    since, count, seconds = clock - timedelta(hours=1), 0, 0
    for r in history:
        start = datetime.fromisoformat(r['started'])
        end = start + timedelta(seconds=r['seconds'] if r['seconds'] is not None else SCAN_SECONDS)
        count += start > since
        seconds += max(0, (min(end, clock) - max(start, since)).total_seconds())
    return count, seconds / 60


def usage(history, clock):
    count, minutes = used_last_hour(history, clock); today = day(clock)
    starts = sorted(datetime.fromisoformat(r['started']) for r in history)
    busiest = max((sum(s <= t < s + timedelta(hours=1) for t in starts) for s in starts), default=0)
    return dict(last_hour=count, last_hour_minutes=round(minutes), hour_limit=PER_HOUR, hour_limit_minutes=MINUTES_PER_HOUR, busiest_hour_this_week=busiest,
                today={k: sum(r['kind'] == k and day(r['started']) == today for r in history) for k in KINDS}, this_week={k: sum(r['kind'] == k for r in history) for k in KINDS})


def server_busy():
    """Why no scan should start right now, from what the whole server is doing. Returns (reason, whether waiting long enough overrules it)."""
    try: free = next(int(l.split()[1]) for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable')) // 1024
    except (OSError, StopIteration, ValueError): free = None
    if free is not None and free < FREE_MEMORY_MB: return 'the server is low on memory', False
    if os.getloadavg()[0] > BUSY_LOAD * (os.cpu_count() or 1): return 'the server is busy', True
    return None, True


def peak_mb():
    try:
        group = Path('/proc/self/cgroup').read_text().strip().split('::')[-1]
        return round(int(Path('/sys/fs/cgroup' + group + '/memory.peak').read_text()) / 1048576)
    except (OSError, ValueError): return None


def scan(video, folder):
    """Run the scanner. Returns (ok, reason, the lines it printed)."""
    env = {'TMPDIR': str(folder), 'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'HOME': str(folder), 'LC_ALL': 'C.UTF-8', 'OPENCV_FFMPEG_LOGLEVEL': '-8'}
    with open(folder / 'scanner.log', 'wb') as log:
        p = subprocess.Popen([sys.executable, '-B', str(SCANNER), 'auto', str(video), str(folder / 'out'), '--no-hwaccel', '--threads', '1'],
                             stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env, cwd=folder, start_new_session=True)
        code, end = None, time.monotonic() + SCAN_SECONDS
        try:
            while code is None:
                try: code = p.wait(2)
                except subprocess.TimeoutExpired:
                    if time.monotonic() > end: code = 'late'
                    elif size_of(folder) > WORK_BYTES: code = 'big'
        finally:
            try: os.killpg(p.pid, signal.SIGKILL)       # ffmpeg must not outlive the scanner
            except ProcessLookupError: pass
            p.wait()
    lines = (folder / 'scanner.log').read_text(errors='replace').splitlines()
    if code == 'late': return False, f'took longer than {SCAN_SECONDS // 60} minutes', lines
    if code == 'big' or code == -signal.SIGXFSZ: return False, 'used too much disk space', lines
    if code == -signal.SIGKILL: return False, 'used too much memory', lines
    if code: return False, (lines[-1] if lines else f'the scanner stopped with code {code}')[:300], lines
    if not all((folder / 'out' / n).is_file() for n in ('draft-log.md', 'timeline.json')): return False, 'the scanner wrote no draft', lines
    return True, None, lines


def analyze(row):
    replay, started = row['public_id'], time.monotonic()
    video = CENTER / 'replays' / Path(row['stored_filename']).name
    result = dict(schema_version=1, replay_id=replay, state='failed', reason=None, needs_person=[], unknown_icons=0, uploaded_at=row['created_at'],
                  player_name=row['player_name'], clan_name=row['clan_name'], title=row['replay_title'],
                  scanner_version=VERSION, video_sha256=None, video_seconds=None, analyzed_at=None, took_seconds=None, peak_memory_mb=None, files=[])
    work = HOME / 'work'
    shutil.rmtree(work, ignore_errors=True); work.mkdir()
    done = work / 'done'; done.mkdir()
    try:
        length = seconds_long(video)
        if length is None: result['reason'] = 'this is not a video the scanner can read'
        elif length > LONGEST_VIDEO: result['reason'] = f'longer than {LONGEST_VIDEO // 60} minutes'
        else:
            result.update(video_seconds=round(length, 1), video_sha256=fingerprint(video))
            ok, result['reason'], lines = scan(video, work)
            if ok:
                status = load(work / 'out/status.json', {})
                result['needs_person'] = [LEARN.sub('Find its number in the army bar picture (1-army-bar.jpg) and tell the Clash Replay Script chat what it is.', str(t)) for t in status.get('needs_person', [])] + \
                    [l.strip() for l in lines if l.startswith('WARNING')]
                for f in sorted((work / 'out').iterdir()):
                    if f.is_file() and not f.is_symlink() and KEEP.fullmatch(f.name): shutil.move(str(f), done / f.name); result['files'].append(f.name)
                result['unknown_icons'] = len(status.get('unknown_icons', []))
                if size_of(done) > RESULT_BYTES: raise OSError('the pictures are too big to keep')
                result['state'] = 'draft'       # never "ready": a person still has to check it
    except (OSError, subprocess.SubprocessError) as error:
        result.update(state='failed', reason=f'{type(error).__name__}: {error}'[:300], files=[]); shutil.rmtree(done); done.mkdir()
    result.update(analyzed_at=iso(now()), took_seconds=round(time.monotonic() - started), peak_memory_mb=peak_mb())
    save(done / 'result.json', result)
    final = HOME / 'results' / replay
    result['kept_draft'] = result['state'] == 'failed' and load(final / 'result.json', {}).get('state') == 'draft'
    if result['kept_draft']:                        # a failed second try must not throw away a good draft
        shutil.rmtree(work, ignore_errors=True); return result
    old = HOME / 'work-old'; shutil.rmtree(old, ignore_errors=True)
    if final.exists(): final.rename(old)
    done.rename(final)
    shutil.rmtree(old, ignore_errors=True); shutil.rmtree(work, ignore_errors=True)
    return result


def tick():
    (HOME / 'results').mkdir(exist_ok=True)
    state, settings = load(HOME / 'state.json', {}), load(HOME / 'settings.json', {})
    if (CENTER / 'replays.sqlite3').exists(): sys.exit('STOP: the upload database is within reach, so the walls are not in place')
    try: listed = {r['public_id']: r for r in json.loads(LIST.read_text(encoding='utf-8'))}
    except (OSError, ValueError, KeyError, TypeError) as error: sys.exit(f'the copy of the upload list could not be read: {error}')
    clock = now()

    for job in state.values():                      # a run that was cut off by a limit or a restart
        if job['state'] == 'running':
            job.update(state='waiting' if job['tries'] < 2 else 'failed', reason='it was cut off; trying once more' if job['tries'] < 2 else 'it was cut off twice')
    hand = load(HOME / 'by-hand.json', {}).get('replay_id')     # asked for on the server; works while switched off too
    (HOME / 'by-hand.json').unlink(missing_ok=True)
    asked = {hand: clock} if hand in listed else {}
    if settings.get('on'): asked = {**asked_on_the_website(listed), **asked}
    for replay, when in asked.items():
        job = state.get(replay, {})
        if replay == hand or not (job.get('state') == 'waiting' and job['asked']):       # it can wait here for a while; keep its place in line
            state[replay] = dict(state='waiting', reason=None, since=iso(min(when, clock)), tries=0, asked=True)
    if settings.get('on'):
        for replay, row in listed.items():
            if replay not in state and row.get('scan') == 'auto':     # ticked by an admin; everything else waits to be asked for
                state[replay] = dict(state='waiting', reason=None, since=iso(clock), tries=0, asked=False)
    for replay, job in state.items():
        if job['state'] == 'waiting' and replay not in listed: job.update(state='removed', reason='the upload was deleted')

    waiting = sorted((r for r, j in state.items() if j['state'] == 'waiting' and (settings.get('on') or r == hand)), key=lambda r: (r != hand, not state[r]['asked'], state[r]['since'], listed[r]['created_at']))
    chosen, today, history = None, day(clock), runs(clock)
    used = sum(day(r['started']) == today and not r['asked'] for r in history)
    scans, minutes = used_last_hour(history, clock)
    busy, (load_reason, may_pass) = load(BUSY, {}).get('busy'), server_busy() if waiting else (None, True)
    for replay in waiting:
        job, late = state[replay], clock - datetime.fromisoformat(state[replay]['since']) > LONGEST_WAIT
        if shutil.disk_usage(HOME).free < FREE_DISK: job['reason'] = 'waiting: the server is low on disk space'
        elif replay == hand: chosen = replay; break                 # Dave, on the server itself
        elif load_reason and not (may_pass and late): job['reason'] = f'waiting: {load_reason}'
        elif scans >= PER_HOUR or minutes >= MINUTES_PER_HOUR: job['reason'] = f'waiting: {scans} scans and {minutes:.0f} minutes of scanning in the last hour'
        elif job['asked']: chosen = replay; break
        elif used >= PER_DAY: job['reason'] = f'waiting for tomorrow: {PER_DAY} replays were scanned by themselves today'
        elif busy and not late: job['reason'] = f'waiting for a quiet moment: {busy}'
        else: chosen = replay; break
    if chosen:
        state[chosen].update(state='running', reason=None, tries=state[chosen]['tries'] + 1, ran=iso(clock)); publish(state, listed)
        this = dict(kind='clash', replay_id=chosen, started=iso(clock), seconds=None, state='running', asked=state[chosen]['asked'])
        history.append(this); save(HOME / 'runs.json', history)
        (HOME / 'requests' / chosen).unlink(missing_ok=True)        # the page now shows "running" instead of "Asked for"
        result = analyze(listed[chosen])
        this.update(seconds=result['took_seconds'], state=result['state']); save(HOME / 'runs.json', history)
        if result['kept_draft']: state[chosen].update(state='draft', reason=f"the earlier draft was kept; the new try failed: {result['reason']}")
        else: state[chosen].update(state=result['state'], reason=result['reason'])
        print(chosen, result['state'], result['reason'] or '', f"{result['took_seconds']} seconds, {result['peak_memory_mb']} MB")
    publish(state, listed)


def asked_on_the_website(listed):
    """Replays with the website's "Analyze now" file, and when it was pressed. Only the file's name counts, never what is in it."""
    found = {}
    try: entries = list(os.scandir(HOME / 'requests'))
    except FileNotFoundError: return found
    for e in entries:
        if e.is_dir(follow_symlinks=False): continue
        if ID.fullmatch(e.name) and e.name in listed: found[e.name] = datetime.fromtimestamp(e.stat(follow_symlinks=False).st_mtime, timezone.utc)
        elif not e.name.endswith('.part'): os.unlink(e.path)
    return found


def publish(state, listed):
    with one_at_a_time():
        on, index, count = switched_on(), load(HOME / 'index.json', {}), usage(runs(now()), now())
        if load(HOME / 'state.json', None) == state and index.get('scan_choice') is on and index.get('usage') == count: return
        save(HOME / 'state.json', state)
        save(HOME / 'index.json', dict(schema_version=1, scan_choice=on, usage=count, generated_at=iso(now()), replays=[
            dict(replay_id=r, state=j['state'], reason=j['reason'], waiting_since=j['since'], title=(listed.get(r) or {}).get('replay_title')) for r, j in state.items()]))


def switched_on(): return load(HOME / 'settings.json', {}).get('on') is True


@contextmanager
def one_at_a_time():
    with open(HOME / '.lock', 'a') as f:
        fcntl.flock(f, fcntl.LOCK_EX); yield


def switch(on):
    """bnsn-replay-analysis on | off. The upload page shows its checkbox only while scan_choice is true."""
    with one_at_a_time():
        save(HOME / 'settings.json', dict(on=on))
        index = load(HOME / 'index.json', dict(schema_version=1, replays=[]))
        save(HOME / 'index.json', {**index, 'scan_choice': on, 'generated_at': iso(now())})


if __name__ == '__main__':
    os.umask(0o027)
    if sys.argv[1:] in (['on'], ['off']): switch(sys.argv[1] == 'on')
    else: tick()
