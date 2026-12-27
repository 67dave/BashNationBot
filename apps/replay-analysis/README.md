# Replay analysis v1.4, one hourly limit for all scanning

Updates v1.3. Automatic scanning stays on or off, as it was. Finished drafts stay.

- **One limit for everything:** no new scan starts after 6 scans or 35 minutes of scanning in the last hour. "Analyze now" counts too, and goes first. Croquet will share this limit once its scanner is added; it is not in this release.
- **The server comes first:** no scan starts with less than 1500 MB of memory free, or while the server is busy.
- **Counts:** `bnsn-replay-analysis status` shows the last hour, today, the last 7 days and the busiest hour. The website can read them from `usage` in `index.json`.
- **Up to 30 a day by themselves** (was 10), because the hourly limit now protects the server.
- **Scanner 3.5** from the Clash Replay Script chat: 10 new icons, and a level that differs between frames is flagged.

Commands on the server: `bnsn-replay-analysis status`, `test`, `on`, `off`, `again <replay id>`. A test on the server ignores the limits but is counted.

`bash run.sh rollback` puts v1.3 back.

Tests: `test_worker.py` (23).
