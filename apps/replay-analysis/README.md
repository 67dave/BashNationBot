# Replay analysis v1.3, scans by itself only what an admin ticked

Updates v1.1 or v1.2 and leaves it switched off. It has everything that was in v1.2: its own account for the scanner, no access to the upload database, disk limits and scanner 3.4. Finished drafts stay. Made for the "scan automatically" checkbox in Website v0.212 (#122).

- **Ticked:** scanned by itself, one at a time, at most 10 a day, not while Core is busy.
- **Not ticked, uploaded by someone else, or uploaded before the checkbox existed:** waits until an admin presses "Analyze now". Until then it is not in `index.json`.
- "Analyze now" and `bnsn-replay-analysis again <replay id>` work for every replay.
- `index.json` has a new line, `scan_choice`. It is true while analysis is on, and the upload page shows the checkbox only then.
- It works with the website before and after v0.212. Before it, nothing is scanned by itself.

Commands on the server: `bnsn-replay-analysis status`, `test`, `on`, `off`, `again <replay id>`.

`bash run.sh rollback` puts the earlier version back, switched off. **Don't switch v1.1 or v1.2 on:** they scan every new upload.

Tests: `test_worker.py` (19).
