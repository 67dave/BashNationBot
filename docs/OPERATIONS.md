# Operations

## January 2, 2027 — Private stats files for the lookup of the chats

- **Core Stats Lookup v1.0:** `core_stats.py` runs 47 minutes past every hour and writes private files in `/var/lib/bnsn-cwl-players/`: `core-stats-index.json`, `core-stats-YYYY-MM.json`, `core-attacks-YYYY-MM.json` and `core-donations.json`. They are for a read-only lookup by Dave and his chats, never for visitors.
- `core_stats.py --all` writes every month again from the stored wars.

## January 2, 2027 — Monthly leaders in the newsroom downloads

- **Monthly Leaders v1.0:** `monthly_leaders.py` writes the section MONTHLY LEADERS: new war Stars of last month and this month, and top donors of last season and this one, for the whole family and for each clan. It is in the full download, a part `monthly-leaders`, and in the saved choice players.
- It warns when the game war log shows more wars than Core has attacks for. `monthly_leaders.py --month 2026-12` shows one month.

## January 1, 2027 — Around the World in the newsroom downloads

- **Around the World v1.0:** `around_the_world.py` writes the section AROUND THE WORLD about the added clans. It is in the full download (`bnsn-export`), a part `around-the-world` in `bnsn-export-parts`, and in the saved choices daily, cwl-day and cwl-recap.
- It reads `covered-cwl.json`, `cwl-outlook.json`, `covered-cwl-players.json` and `clan-watch.json`, and nothing else.

## December 30, 2026 — CWL player numbers for the Bonus Medal Helper

- **CWL Bonus Numbers v1.0:** `covered_cwl_players.py` runs at 4, 14, 24, 34, 44 and 54 minutes past the hour and writes `/var/lib/bnsn-cwl-players/covered-cwl-players.json`: every player of every followed clan, from finished CWL wars only. `complete` is false when an attack or a war is missing.
- Wars in `covered-cwl.json` also have `preparation_start_time`.

## December 30, 2026 — Who goes up in CWL

- **CWL Outlook v1.0:** `cwl_outlook.py` runs at 2, 12, 22, 32, 42 and 52 minutes past the hour and writes `/var/lib/bnsn-cwl-players/cwl-outlook.json`: chances to go up, stay and go down after each full round, Star gaps, and one sentence for each clan. It covers added clans, family clans and Bash CWL.
- It reads databases only and asks the game nothing. Places come from `cwl_league_rules.py`; a season that is not in `REVIEWED` gets no chances.
- The league of the season is kept in table `season_leagues` of `covered_cwl.db`, because the league of a clan changes when CWL ends.

## December 30, 2026 — Room for 20 covered clans

- **Twenty Covered Clans v1.0:** `LIMIT` in `covered_cwl.py` is 20, the same number the website will use. The limit of 80 followed clans in all did not change.
- A run stops asking the game after 230 seconds (`BUDGET`) and still writes `covered-cwl.json`. The next run starts with new clans, then the ones checked longest ago. A group that was complete keeps its numbers.

## December 29, 2026 — One list for added clans

- **One Clan List v1.0:** `cwl_opponent_follow.py` also starts regular-war tracking for the clans in `covered-cwl.json`, once the game has confirmed them. They get the origin `independent` and the reason `around_the_world`, so they never make room for opponents. It runs every 10 minutes instead of hourly.
- Taking a clan off the website's page stops its CWL collection. Its regular-war tracking stays.
- On December 28, `atw_activation_v1` was empty: no approved clan request from the website had ever reached Core.

## December 28, 2026 — Settings for one giveaway

- **Giveaway Settings v1.0:** a giveaway's `rules_json` can also hold `starts_at`, `ends_at`, `lock_early`, `excluded`, `cwl_limit` and `full_wars_only`. Without them nothing changes. The settings are listed at the top of `giveaway_eligibility.py`.
- `giveaway_eligibility.window(month, rules)` gives the first and last moment for the end of a war, `lock_from(month, rules)` the first moment a giveaway may lock: with `lock_early`, 47 hours before the end. `readiness` then still wants a war record seen after that moment, and every war that ends in time to be final.
- `giveaway_setup.py show | compare | set`, run as `bashbot`, reads or changes one open giveaway. A change needs a new confirmation of the rules in Discord. The Discord rules command keeps these settings.
- Today's rules: a war counts when at least one attack was used, and one missed attack makes it a missed war as well. All CWL wars count.

## December 28, 2026 — Full CWL for covered clans

- **Covered Clans CWL v1.0:** `covered_cwl.py` reads the website's `/var/lib/bnsn-followed-clans/covered-clans.json` (at most 10 clans) and collects each clan's whole league group. A new clan needs no release. `/etc/cron.d/bash-nation-covered-cwl` runs it at 8, 18, 28... minutes past the hour; finished wars are asked for once.
- It has its own database, `data/covered/covered_cwl.db`, with the same tables as `bash_cwl.db`, in the nightly backup for 30 days. Its log is next to it.
- It writes `/var/lib/bnsn-cwl-players/covered-cwl.json` (group `bnsn-online-admin`, 640). Clan states: `waiting`, `no_group`, `collecting`, `ready`. Only `ready` clans have numbers. A broken list from the website leaves the old file alone.
- Player rankings (`cwl_player_export.py`) do not include these clans yet.

## December 28, 2026 — Newsroom report in parts, Top stories, with a file for the website and the apps

- **Top Stories v1.3** (holds Newsroom Parts v1.2): new part `top-stories` (preset `stories`, and first in `daily`): the best stories of finished regular wars, CWL wars, hero upgrades and donation totals, ranked by plain rules in `top_stories.py`. No AI. It takes clans, dates and wars; without dates, the last 7 days.
- Points and variety rules are at the top of `top_stories.py`. Every story has a fixed `id`, for remembering later what aired.
- It reads the same checked attack lists as the war report. A war that cannot be checked is left out, and the page says so. CWL, upgrades and donations run in a process of their own, because Core and the war app both have a `war_intelligence.py`.
- `/etc/cron.d/bash-nation-top-stories` writes `/var/lib/bnsn-cwl-players/top-stories.json` (group `bnsn-online-admin`, 640) at 9 and 39 minutes past the hour. When the data cannot be read, the old file stays.
- It reads `/var/lib/bnsn-followed-clans/story-choices.json`, written by the website: `use`, `skip` or `aired` for a story `id`. Without that file nothing changes. A file that cannot be read is ignored, and the page says so.
- Private and never in it: online times, activity days, joins and leaves.

## December 28, 2026 — Newsroom report in parts, Top stories

- **Newsroom Parts v1.2:** new part `top-stories` (preset `stories`, and first in `daily`): the best stories of finished regular wars, CWL wars, hero upgrades and donation totals, ranked by plain rules in `top_stories.py`. No AI. It takes clans, dates and wars; without dates, the last 7 days.
- Points and variety rules are at the top of `top_stories.py`. Every story has a fixed `id`, for remembering later what aired.
- It reads the same checked attack lists as the war report. A war that cannot be checked is left out, and the page says so. CWL, upgrades and donations run in a process of their own, because Core and the war app both have a `war_intelligence.py`.
- Private and never in it: online times, activity days, joins and leaves.

## December 27, 2026 — Newsroom report in parts, clans and dates

- **Newsroom Parts v1.1:** `bnsn-export-parts` can be limited to chosen clans (`--clans`, `clans`) and a time (`--wars`, `--days`, `--today`, `--month`, `--since`, `period`). `--list` says which parts can (`filters`), and lists the clans. Parts that can't say so in a `NOTE:` line.
- `newsroom_filter.py` runs the report programs with a shorter clan list or a later start. The programs and the full report did not change. Streaks are always counted over every war.
- The player-recognition part no longer shows on how many days a player was active. That is private, and is still in the full report.

## December 27, 2026 — Newsroom report in parts

- **Newsroom Parts v1.0:** `bnsn-export-parts` makes only the parts of the newsroom report somebody asks for, with the same programs as `bnsn-export`, which did not change. 30 parts and 6 saved choices; `--list` prints them as JSON, and `/var/lib/bnsn-cwl-players/newsroom-parts.json` holds the same list for the website and the apps. `--request` takes one JSON request on standard input and refuses what it does not know (exit code 2). Choosing clans and dates comes later.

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

## December 25, 2026 — Follow CWL opponents

- **Follow CWL Opponents v1.0:** `cwl_opponent_follow.py` adds each new season's opponents to the world collector every hour, from the saved league groups. The followed-clan limit is 80, with 10 places kept for clans members add. From February the oldest season's opponents make room, only when the website has written `/var/lib/bnsn-followed-clans/followed-clans.json` within 48 hours, and never a clan a member follows or asked for. The activation service accepts past opponents of any season.

## December 25, 2026 — Room for more clans

- **Room for More Clans v1.0:** the followed-clan limit is 60 (was 40). `world_archive.py` moves world-collector records older than 3 days into `data/world_collection/archive.db`, compressed and checked, once a day. `world.db` keeps each clan's first and newest record. `--restore` reverses it. The nightly backup includes the archive.

## December 25, 2026 — Final score capture

- **Final Score Capture v1.0:** `regular_final_capture.py` checks every minute for the final score of a family clan's regular war that just ended, until it is saved. It also copies a recent home-clan final that only the home collector saved into `data/regular_wars/observations`, which the website's `last_regular_wars` reads.

## December 24, 2026 — War Outcome everywhere, final CWL results, backups

**Before changing a file in `/opt/bnsn-player-war` or `/opt/bash-nation-bot`:** some services compare their source files with a saved list, `/opt/bnsn-*/LIVE-*-SHA256`, and stop if one differs. The AI gateway pins `ai_commentary.py`, `ai_global_settings.py` and `ai_model_config.py` the same way. If a listed file must change, prove the service's output is the same, then refresh its list in the same release.

**After every Core release** the operator runs `core-check.py` from the Mac. It is read-only and covers backups, website files, services, fingerprint lists and CWL.

The server clock is UTC: the 4:00 AM backup is 11:00 PM Eastern in winter.

Core root /opt/bash-nation-bot; .venv; runtime bashbot; bash-nation-bot.service. Website roots /opt/bnsn-online and /opt/bnsn-online-admin; Replay Center /opt/bnsn-replay-center. Inspect live units and cron before patching.

Health: systemctl --failed --no-pager; systemctl status bash-nation-bot --no-pager; systemctl list-timers --all --no-pager; df -h /; free -h. Active unit does not prove successful application processing.

Regular collector: regular_war_intelligence.py, data/regular_wars, five-minute cron, latest/health JSON and changed observations. World: world_collector.py, data/world_collection/world.db, half-hour currentwar and staggered profile/warlog collection; 403/404 expected for inaccessible endpoints; retention and coordination pending. Qualification timer, website data/intelligence/AI, analytics, leadership, progression, Hero Watch and replay export timers operate independently; verify actual results.

Full export /usr/local/bin/bnsn-export. Detailed progression .venv/bin/python detailed_progression.py --month [--json]. Source preservation /usr/local/bin/bash-nation-save, bash-nation-github.timer daily. Use --auto with description for routine checkpoint; preserve existing lock, security scans and remote verification. Successful timer may mean no change.

Backup before patch; avoid unnecessary restarts. Never launch duplicate live bot/collectors in restore. Application-specific changes belong to their owning project.
