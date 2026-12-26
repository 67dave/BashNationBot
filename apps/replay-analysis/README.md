# Automatic replay analysis v1.1, installed switched off

Analyzes replays uploaded to the Replay Center and leaves a draft for a person to check.

- Every minute it looks for a new upload and analyzes one at a time with the scanner made by the Clash Replay Script chat (cocscan v3.3, unchanged, in `dist/`).
- **Core comes first:** lowest priority, at most one processor and 1200 MB of memory, and 15 minutes for a scan. If it goes over, only the analysis stops.
- **Walled off:** no internet, and no access to Core's data, the website's data or other programs. It writes only to `/var/lib/bnsn-replay-analysis`. It does not change the Replay Center or its videos.
- It waits when a war is about to end or just ended, and during the nightly backup and the two daily jobs. Never longer than 2 hours.
- At most 10 replays a day, up to 10 minutes long each. For now every upload counts; the Website chat is planning how to mark trusted ones.
- A result is always called a draft. Matching it to a war comes in a later release.

Commands on the server: `bnsn-replay-analysis status`, `test`, `on`, `off`, `again <replay id>`.

**What it leaves for each replay,** in `results/<replay id>/`: `result.json`, `draft-log.md`, `timeline.json` and numbered pictures. `index.json` lists every replay with its state: waiting, running, draft, failed or removed.

**New in v1.1,** for the "Analyze now" button the Website chat is adding:
- A file in `requests/` named after the replay moves it to the front. It skips the quiet-time wait and the daily limit, but keeps every memory, processor and time limit. While analysis is switched off, it is left alone.
- Analyzing a replay again keeps the old draft until the new one is finished, and keeps it if the new try fails.
- The results belong to group `bnsn-replay`, so the website's service can read them.
- If v1.0 is installed, this replaces it and keeps its drafts.

Tests: `test_worker.py` (13).
