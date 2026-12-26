"""BNSN replay analysis: scans one uploaded replay at a time and leaves a draft for a person to check.

Runs from bnsn-replay-analysis.service with no internet, no access to Core's databases and hard limits.
It reads the Replay Center's list and videos and writes only to its own folder:
  results/<replay id>/result.json, draft-log.md, timeline.json and pictures;  index.json lists them all.
"""
import hashlib, json, os, re, shutil, signal, sqlite3, subprocess, sys, time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CENTER = Path(os.environ.get('REPLAY_CENTER', '/var/lib/bnsn-replay-center'))
HOME = Path(os.environ.get('REPLAY_ANALYSIS', '/var/lib/bnsn-replay-analysis'))
BUSY = Path(os.environ.get('REPLAY_BUSY', '/run/bnsn-replay-busy.json'))
SCANNER = Path(os.environ.get('REPLAY_SCANNER', HERE / 'dist/cocscan/cocscan.py'))
VERSION = '3.3'
PER_DAY, LONGEST_WAIT = 10, timedelta(hours=2)
SCAN_SECONDS = int(os.environ.get('REPLAY_SCAN_SECONDS', 900))
LONGEST_VIDEO, FREE_DISK = 600, 5e9
KEEP = re.compile(r'draft-log\.md|timeline\.json|\d-[\w-]+\.jpg')
ID = re.compile(r'[0-9a-f]{16}')


def now(): return datetime.now(timezone.utc)
def iso(t): return t.isoformat(timespec='seconds')


def save(path, data):
    part = path.with_name(path.name + '.part')
    part.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(part, path)


def load(path, default):
    try: return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError): return default


def uploads():
    with closing(sqlite3.connect((CENTER / 'replays.sqlite3').as_uri() + '?mode=ro', uri=True, timeout=20)) as db:
        db.row_factory = sqlite3.Row
        return {r['public_id']: dict(r) for r in db.execute(
            'SELECT public_id,player_name,clan_name,replay_title,stored_filename,file_size,created_at FROM replays ORDER BY created_at,id')}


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


def peak_mb():
    try:
        group = Path('/proc/self/cgroup').read_text().strip().split('::')[-1]
        return round(int(Path('/sys/fs/cgroup' + group + '/memory.peak').read_text()) / 1048576)
    except (OSError, ValueError): return None


def scan(video, folder):
    """Run the scanner. Returns (ok, reason, the lines it printed)."""
    env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'HOME': str(folder), 'LC_ALL': 'C.UTF-8', 'OPENCV_FFMPEG_LOGLEVEL': '-8'}
    with open(folder / 'scanner.log', 'wb') as log:
        p = subprocess.Popen([sys.executable, '-B', str(SCANNER), 'auto', str(video), str(folder / 'out')],
                             stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env, cwd=folder, start_new_session=True)
        try: code = p.wait(SCAN_SECONDS)
        except subprocess.TimeoutExpired: code = 'late'
        finally:
            try: os.killpg(p.pid, signal.SIGKILL)       # ffmpeg must not outlive the scanner
            except ProcessLookupError: pass
            p.wait()
    lines = (folder / 'scanner.log').read_text(errors='replace').splitlines()
    if code == 'late': return False, f'took longer than {SCAN_SECONDS // 60} minutes', lines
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
                result['needs_person'] = [l[4:].strip() for l in lines if l.startswith('  - ')] + \
                    [l.strip() for l in lines if l.startswith('WARNING')]
                for f in sorted((work / 'out').iterdir()):
                    if f.is_file() and not f.is_symlink() and KEEP.fullmatch(f.name): shutil.move(str(f), done / f.name); result['files'].append(f.name)
                result['unknown_icons'] = (done / 'timeline.json').read_text(errors='replace').count('UNKNOWN')
                result['state'] = 'draft'       # never "ready": a person still has to check it
    except (OSError, subprocess.SubprocessError) as error:
        result['reason'] = f'{type(error).__name__}: {error}'[:300]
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
    try: listed = uploads()
    except sqlite3.Error as error: sys.exit(f'the Replay Center list could not be read: {error}')
    since, clock = settings.get('since'), now()

    for job in state.values():                      # a run that was cut off by a limit or a restart
        if job['state'] == 'running':
            job.update(state='waiting' if job['tries'] < 2 else 'failed', reason='it was cut off; trying once more' if job['tries'] < 2 else 'it was cut off twice')
    hand = load(HOME / 'by-hand.json', {}).get('replay_id')     # asked for on the server; works while switched off too
    (HOME / 'by-hand.json').unlink(missing_ok=True)
    pressed = asked_on_the_website(listed) if settings.get('on') else []
    for replay in ([hand] if hand in listed else []) or pressed[:1]:
        state[replay] = dict(state='waiting', reason=None, since=iso(clock), tries=0, asked=True)
    if since and settings.get('on'):
        for replay, row in listed.items():
            if replay not in state and row['created_at'] >= since:
                state[replay] = dict(state='waiting', reason=None, since=iso(clock), tries=0, asked=False)
    for replay, job in state.items():
        if job['state'] == 'waiting' and replay not in listed: job.update(state='removed', reason='the upload was deleted')

    waiting = sorted((r for r, j in state.items() if j['state'] == 'waiting'), key=lambda r: (not state[r]['asked'], state[r]['since'], listed[r]['created_at']))
    chosen, today = None, clock.date().isoformat()
    used = sum(j.get('ran', '')[:10] == today and not j['asked'] for j in state.values())
    busy = load(BUSY, {}).get('busy')
    for replay in waiting:
        job, late = state[replay], clock - datetime.fromisoformat(state[replay]['since']) > LONGEST_WAIT
        if shutil.disk_usage(HOME).free < FREE_DISK: job['reason'] = 'waiting: the server is low on disk space'
        elif job['asked']: chosen = replay; break
        elif used >= PER_DAY: job['reason'] = f'waiting for tomorrow: {PER_DAY} replays were analyzed today'
        elif busy and not late: job['reason'] = f'waiting for a quiet moment: {busy}'
        else: chosen = replay; break
    if chosen:
        state[chosen].update(state='running', reason=None, tries=state[chosen]['tries'] + 1, ran=iso(clock)); publish(state, listed)
        (HOME / 'requests' / chosen).unlink(missing_ok=True)        # the page now shows "running" instead of "Asked for"
        result = analyze(listed[chosen])
        if result['kept_draft']: state[chosen].update(state='draft', reason=f"the earlier draft was kept; the new try failed: {result['reason']}")
        else: state[chosen].update(state=result['state'], reason=result['reason'])
        print(chosen, result['state'], result['reason'] or '', f"{result['took_seconds']} seconds, {result['peak_memory_mb']} MB")
    publish(state, listed)


def asked_on_the_website(listed):
    """Replays with the website's "Analyze now" file, oldest first. Only the file's name counts, never what is in it."""
    found = []
    try: entries = list(os.scandir(HOME / 'requests'))
    except FileNotFoundError: return found
    for e in entries:
        if e.is_dir(follow_symlinks=False): continue
        if ID.fullmatch(e.name) and e.name in listed: found.append((e.stat(follow_symlinks=False).st_mtime, e.name))
        elif not e.name.endswith('.part'): os.unlink(e.path)
    return [name for _, name in sorted(found)]


def publish(state, listed):
    if load(HOME / 'state.json', None) == state and (HOME / 'index.json').exists(): return
    save(HOME / 'state.json', state)
    save(HOME / 'index.json', dict(schema_version=1, generated_at=iso(now()), replays=[
        dict(replay_id=r, state=j['state'], reason=j['reason'], waiting_since=j['since'], title=(listed.get(r) or {}).get('replay_title')) for r, j in state.items()]))


if __name__ == '__main__': tick()
