# Architecture

## December 27, 2026 — Replay analysis v1.4, one hourly limit for all scanning

- **Replay Analysis v1.4:** one limit for scanning, meant for every kind of replay together: no new scan starts after 6 scans or 35 minutes of scanning in the last hour, "Analyze now" included. None starts while the server has under 1500 MB of memory free or is busy. By themselves, at most 30 a day (was 10).
- `runs.json` keeps every scan of the last 7 days. `index.json` has `usage` with the counts, and `bnsn-replay-analysis status` prints them. Croquet has its own count, 0 until its scanner is added.
- Scanner 3.5 from the Clash Replay Script chat, unchanged: 10 new icons, and levels are compared across frames and flagged when they differ.
- An update leaves it on or off, as it was.

## December 26, 2026 — Replay analysis v1.3, scans by itself only what an admin ticked

- **Replay Analysis v1.3:** by itself it scans only replays an admin uploaded with "scan automatically" ticked (`mode` is `auto` in `replay_scan_choice`, in the Replay Center's database). Any other replay waits until an admin asks, and is not in `index.json` before that.
- "Analyze now" and `again` work for every replay.
- `index.json` has `scan_choice`: true while analysis is on. The upload page shows its checkbox only then.
- The scanner runs as its own account, `bnsn-replay-scan`, and sees only the Replay Center's videos, read-only. `bnsn-replay-list.service` runs `quiet.py` before every scan to copy the upload list to `/run/bnsn-replay-list.json`, so the scanner never reaches the database.
- A scan may use at most 1 GB of disk while it works and leave at most 60 MB. Videos can be up to 7 minutes long. It uses scanner 3.4 with a one-line fix by Core.
- An update leaves it switched off.

## December 26, 2026 — Automatic replay analysis v1.1, installed switched off

- **Replay Analysis v1.1:** `/opt/bnsn-replay-analysis` analyzes one Replay Center upload at a time and leaves a draft in `/var/lib/bnsn-replay-analysis/results/<replay id>/`. `index.json` lists them.
- It runs from `bnsn-replay-analysis.timer` as `bnsn-replay`, with no internet, no access to Core's databases, and limits on processor, memory and time. It installs switched off.
- Control it with `bnsn-replay-analysis status | test | on | off | again <replay id>`. Drafts are not in the nightly backup yet.
- The website asks for one replay with a file named after it in `requests/` (group `bnsn-replay`, mode 2770). It skips the quiet-time wait and the daily limit, never the memory, processor or time limits.

## December 26, 2026 — The Discord bot can no longer change Core data

- **Bot Read-Only v1.0:** the Discord bot opens `data/clan.db` read-only. `bot_store.protect_core()` applies this to every connection the bot opens, and a refused change is logged as `BLOCKED: the bot tried to change Core data`.
- One exception: `bot_store.allow_ai()` lets the bot record its AI use in the `ai_` tables and nowhere else, so AI spending stays in one total. This moves to a Core service before the bot gets its own account.
- Core now writes what the bot used to: `tracking.py` saves news stories right after it saves a war, and `achievement_collect.py` finds new achievements every 5 minutes (`/etc/cron.d/bash-nation-achievements`).
- Importing `tracking.py` or `cwl_archive.py` no longer changes the database. Core's collectors call `tracking.prepare()`.
- The bot's own war and player collection loops are gone. Core has collected both by itself since `/etc/bnsn-core-collectors.external` was added.

## December 26, 2026 — The Discord bot has its own database

- **Bot Database v1.2:** 29 bot-only tables moved from `data/clan.db` to `data/discord/bot.db`: channels, sent messages, giveaways, player links and replays. `bot_store.py` opens it and gives the bot read-only access to Core as `core.<table>` on that connection. `bot_move.py` moves the tables and puts them back.
- `achievement_registry` stays in `clan.db`, because the website reads it. The bot still writes it, along with AI usage and news stories. Release 2 of the separation removes those writes.
- The old tables are still in `clan.db`, unused and out of date. Never read them. They go away after the last separation release.
- If `bot.db` is missing the bot refuses to start. Restore it from `backups/discord`. An empty one would make the bot repeat old announcements.

Current deployment evolved from Discord-centric collection into shared intelligence. Some collection remains tied to bot lifecycle; other collectors run independently.

```mermaid
flowchart TD
 API[Clash API] --> Collect[Bot and scheduled collectors]
 Collect --> DB[Historical SQLite archives]
 DB --> Intel[Shared intelligence]
 Intel --> Export[BNSN reports]
 Intel --> Discord[Discord]
 Intel --> Web[Website backend]
 Replay[Replay Center] --> Export
 AI[Shared AI configuration and accounting] --> Discord
 AI --> Web
```

## Proposed target — brainstorming only
Core owns collection, durable archives, authoritative calculations, AI and backend authorization. Discord becomes an independent consumer owning commands, embeds, notifications and interactions. Website owns its presentation and application workflows; broadcasts own editorial production; future mobile/desktop consumers use versioned interfaces. Start with incremental extraction on same server, not wholesale rewrite or unnecessary microservices. Audit dependencies, establish independent scheduling, validate equivalent results, cut over one consumer at a time and retain rollback. No architectural implementation authorized.
