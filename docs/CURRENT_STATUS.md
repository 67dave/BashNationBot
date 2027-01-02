# Current status — 2026-12-13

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

## December 29, 2026 — Second As-Aired record in the archive

- Episode `BNSN_20261229_AZUL_THUNDER_HORSE` revision 1 (reviewed and published) was added to the private broadcast archive with the archive-first intake program. No code or service changed.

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

## December 26, 2026 — War alerts file lists its covered clans

- **Covered Clans v1.0:** `war-alerts.json` has a top-level `clans` list: `clan_tag`, `clan_name`, `regular` and `cwl` (true or false). It says which clans the file covers, even when they have no war. Use it instead of the clans in `wars`. No other field changed.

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

## December 25, 2026 — Clan names in the war history file

- **Clan Names v1.0:** `war_history_export.py` fills in clan names missing from `war-history.json` (clans with a private war log) from the clan profile Core already saves. An unknown name stays null. No field changed.

## December 25, 2026 — War history for the website

- **War History for the Website v1.0:** `war_history_export.py` writes `/var/lib/bnsn-cwl-players/war-history.json` every 10 minutes: regular-war records, streaks and results for followed clans with public war logs, from the same code as the newsroom's REGULAR WAR HISTORY. Scores only. Records are never all-time.

## December 25, 2026 — Two weeks of play-by-play

- **Two Weeks of Play-by-Play v1.0:** the full newsroom report has play-by-play for every family regular war from the last 14 days, at least three and at most ten per clan. Period reports are unchanged.

## December 25, 2026 — Follow CWL opponents

- **Follow CWL Opponents v1.0:** `cwl_opponent_follow.py` adds each new season's opponents to the world collector every hour, from the saved league groups. The followed-clan limit is 80, with 10 places kept for clans members add. From February the oldest season's opponents make room, only when the website has written `/var/lib/bnsn-followed-clans/followed-clans.json` within 48 hours, and never a clan a member follows or asked for. The activation service accepts past opponents of any season.

## December 25, 2026 — Room for more clans

- **Room for More Clans v1.0:** the followed-clan limit is 60 (was 40). `world_archive.py` moves world-collector records older than 3 days into `data/world_collection/archive.db`, compressed and checked, once a day. `world.db` keeps each clan's first and newest record. `--restore` reverses it. The nightly backup includes the archive.

## December 25, 2026 — Final score capture

- **Final Score Capture v1.0:** `regular_final_capture.py` checks every minute for the final score of a family clan's regular war that just ended, until it is saved. It also copies a recent home-clan final that only the home collector saved into `data/regular_wars/observations`, which the website's `last_regular_wars` reads.

## December 25, 2026 — War history in the newsroom download

- **War History v1.0:** `war_history_report.py` adds REGULAR WAR HISTORY to `bnsn-export`: each family clan's record, streaks, losses and past meetings, from `data/war_results/results.db` and newer verified finals. Records run from the start of the unbroken history, never all-time. Read-only.

## December 25, 2026 — Past war results

- **Past War Results v1.0:** `war_results.py` saves win, loss or draw and the score of past wars for every followed clan with a public war log, in `data/war_results/results.db`, once a day. Score only: no player detail, and never used for player stats. BashNation wars the game no longer returns come from 48 screenshot rows read on December 25, marked `GAME_SCREENSHOT`. CWL appears as one total per season and is not counted in a record. The nightly backup includes the database.

## December 25, 2026 — Clan watch and war alerts

- **Clan Watch and War Alerts v1.0:** in `/opt/bnsn-player-war`. `clan_watch_export.py` writes `clan-watch.json` every 10 minutes: regular wars and current rosters for followed clans outside the family, from data `world_collector.py` already saves. `war_alerts_export.py` writes `war-alerts.json` every 2 minutes: war states, message times and permanent war numbers for a future notification sender. Nothing is sent.
- War numbers are kept in `data/war_alerts/alerts.db`, which cannot be rebuilt. The nightly backup includes it.
- Neither file has join or leave history, donations or activity times.

Next: `core-check.py` on January 1 to 3; ledger War Outcome after January CWL; Discord separation after January CWL; raising the 40-clan limit; off-site backup (Infrastructure); February CWL rules review.

## December 24, 2026 — War Outcome everywhere, final CWL results, backups

Installed December 23 and 24, 2026 by the operator after passing production previews.

- **Nightly Backup Coverage v1.0:** `bash-nation-backup` also saves regular-war history, the world database, CWL alerts and the competitive ledger. The scheduled run passed December 24.
- **CWL Final Results v1.0:** `cwl_season_results.py` states promoted, stayed or relegated for every tracked clan, first in the full report. It works out a league Core missed, only when exactly one fits. Bash CWL's December is recorded as Crystal I, promoted to Master III.
- **War Outcome Export v1.1:** `/opt/bnsn-player-war/war_outcome_export.py` writes `/var/lib/bnsn-cwl-players/war-outcomes.json` every 10 minutes. The engine now accepts CWL data, which has no `attacksPerMember` field.
- **Archive Cleanup v1.1:** `bnsn_archive_prune.py` keeps the newest five full database copies and one a month.
- **War Outcome Stories v1.0:** `newsroom_outcome.py` corrects repeat-triple wording and adds proven results to the stories behind Discord AI commentary.
- **Leadership Summary Fix v1.0:** refreshed the fingerprint list described under Operations.
- **War Messages v1.0:** `war_messages.py` puts the same proven facts in the Discord bot's war updates, briefings and `/war` commands.

**War Outcome is live** in the reports, website files, Discord messages and AI commentary facts. This replaces the December 23 note: no AI gateway release was needed, because the gateway pins three AI files that did not change. The root `war_intelligence.py` is deliberately still the older engine; new code loads the engine in `/opt/bnsn-player-war`. The Competitive Event Ledger still uses its own copy.

Next: `tools/core-check.py` on January 1 to 3; ledger War Outcome after January CWL; off-site backup (Infrastructure); As-Aired upload; Discord separation; February CWL rules review.

## December 23, 2026 — Core releases and activity privacy rule

All installed December 23, 2026 by the operator after a passing production preview.

- **Newsroom War Streaks v1.2:** `/opt/bnsn-player-war/regular_report.py`, `newsroom_wars.py`. Town Hall matchups, perfect-war and win streaks, player triple breakdown, play-by-play. Raw JSON only with `--json`.
- **January CWL readiness v1.0:** `cwl_league_rules.py` accepts 2027-01 with December's slots; `cwl_assignments.py` records each clan's league every 5 minutes once its group is drawn; `cwl_qualification_events.py` starts each season clean and no longer needs all five clans.
- **CWL Player Stats v1.0:** `cwl_player_export.py` writes `/var/lib/bnsn-cwl-players/` (player rows, season totals, admin-only rosters).
- **War Streak Export v1.0:** `/opt/bnsn-player-war/war_streak_export.py` writes `war-streaks.json` in the same folder.
- **War Status and Report Privacy v1.0:** War Outcome engine in `/opt/bnsn-player-war` only; `war_status.py` adds live WIN, LOSS or DRAW CERTAIN to the newsroom report; `roster_totals.py` removes activity times.

**War Outcome is only partly installed.** Not changed: `ai_commentary.py`, `newsroom_editor.py`, `achievement_intelligence.py`, the root `war_intelligence.py` and the Competitive Event Ledger. The live AI gateway (`live_entry.py`) pins the SHA-256 of `ai_commentary.py`, `ai_global_settings.py` and `ai_model_config.py`; changing any of them without a matching gateway release stops AI articles.

Next: readiness check January 1 to 3; War Outcome for AI facts with a gateway release; ledger part after January CWL; off-site backup; As-Aired upload; Discord separation; February CWL rules review.

## December 20, 2026 — First real As-Aired broadcast episode imported to canonical archive

- First genuine reviewed schema-2 As-Aired bundle imported into the canonical broadcast archive: episode `BNSN_20261218_PERFECT_AGAIN` revision 1, title "TH15 Triples TH16 with RC Charge Dragons | BNSN Battlefield Report", YouTube publication `2026-12-18T01:34:43-08:00`, manifest SHA-256 `18d8dfcea66f643b7fe0254d36b3678c30aecb9597202a82974b8cc79cc71439`; `PUBLISHED`, `REVIEWED`, `PRIVATE_ONLY`, artifacts script `BNSN_20261218_Perfect_Again_Script_Draft1.9.md` and As-Aired PDF `BNSN_20261218_PERFECT_AGAIN_As-Aired_r1.pdf` present; `OPERATOR_ATTESTED_REFERENCE_ONLY` final master reference `BNSN_20261218_Perfect_Again_v4.mp4` SHA-256 `df8356c50c3cd980b889c9559565f0721765a39c9d3c7c8ec4e3dd00ba2a1bba`. Rehearsal against a temporary copy passed (`REAL_BUNDLE_REHEARSAL_PASS`) before live operator commit using the accepted stage archive CLI (SHA-256 matching installed `archive.py`); canonical DB integrity `ok`. Pre-import backup retained root-private at `/root/private-episode/backups/ledger.db.pre-episode-20261220T162349Z.bak`. PDF r1’s stale title/publication/master-hash text and unresolved player/clan tags remain recorded in manifest `unknowns`; no public PDF derivative release was approved.
- Recognition/projection verified: 17 occurrence rows across 7 segments / 6 stories, 16 distinct recognized players (jalen in two stories), tags null pending canonical resolution; private metadata summary now `episode_count=1`, `schema2_revisions=1`, `schema1_revisions=0`, historical unreconciled rows still 77 (73 reported aired, 3 reported unaired, 1 candidate) separate and untouched. Metadata projection refreshed via `bnsn-archive-projection.service`; existing read-only metadata bridge contract, accounts, permissions and distribution remain unchanged; no new upload endpoint, grant, service or public distribution exists yet.
- Handoffs prepared: Website read-only first-episode verification notice; Website↔Core design handoff for a separate bounded broadcast As-Aired upload/review intake service (quarantine, manifest/artifact validation, reviewer decision, immutable revision commit/status; Website owns UI/roles, Core owns canonical validation/storage, Infrastructure owns new service/storage approval). Next: Website confirms private episode/recognition rendering; Core reviews and builds the upload intake candidate with isolated tests and production-host stage after Infrastructure approval; offsite backup/restore coverage remains open.
- This block is written to living docs only after `record_docs.py` independently verified canonical archive inventory/revision/artifact rows, projection metadata and the pre-import backup on production; Git preservation and new continuity checkpoint verification follow this update.

## December 19, 2026 — Unified War Outcome & Triple Intelligence stage

- Candidate stage `BashNation-Core-Unified-War-Outcome-v1.0-stage.zip` (schema version 1, additive) integrates one shared outcome/triple contract into the existing Unified War Intelligence engine (`war_intelligence.py`: `analyze(..., war_type=None)`, `war_outcome`), Player Achievement Intelligence (`unified_war_facts`, per-round `outcome_intelligence`, attack triple fields, player first-clear/repeat counts), Competitive Event Ledger (`index_stage.project` observations, `competitive.bounds`, `live_stage` locked/final event facts, additive CWL evidence projection `CWL_PROJECTION_1_4`, additive durable chronology), Player War Intelligence projections (`war_outcomes`, per-attack triple fields, per-player triple metrics, directory passthrough) and AI editorial facts (`newsroom_editor.prepare`, `ai_commentary.prepare_facts`); broadcast/Website/Discord handoffs and synthetic samples are included. Regular and CWL are separated; individual war results are not CWL qualification.
- Per clan/opponent and per war the shared object exposes war size, total three-star attacks, first-clear triples, repeat triples, unique bases cleared, evidence completeness, current leader/lead basis (`stars`/`destruction`/`neither`), `OPEN`/`WIN_LOCKED`/`LOSS_LOCKED`/`DRAW_LOCKED`/`FINAL_WIN`/`FINAL_LOSS`/`FINAL_DRAW`/`UNKNOWN`, exact star/destruction-sum bounds and proof evidence. Missing, malformed, duplicate, overlapping or unreconciled attack/roster/order/score/destruction/count evidence yields `UNKNOWN` and never certainty. Existing report keys, event identities/types/counts and `delivery_eligible=false` are preserved.
- Local candidate validation: 34 tests passed (core/achievement/editorial 24, competitive event ledger 6, player-war projections 4) plus synthetic sample checks and SHA-256 `SHA256SUMS` verification. Reference copies remain stage-only. No server source, collector, database, account, permission, listener, service or event-delivery change is included.
- Operator stage receipt: 2026-12-20T02:16:20.447779+00:00 UTC on bashnation-production-02: 34/34 tests PASS across core/achievement/editorial (24), competitive event ledger (6), player-war projections (4); synthetic sample checks PASS; outer ZIP SHA-256 `27068f22903941e002012704ed4f7cc6b658319e78d8489acb0c1b6221bff747` verified. No installation, production change, consumer grant or delivery was performed by the stage.
- Next: operator verifies outer ZIP SHA-256 and runs checksum-pinned `bash stage.sh <outer-zip-sha256>`; after acceptance `record-docs.sh <outer-zip-sha256> [zip-path]` updates living docs and runs existing Git preservation/checkpoint workflow. Website, Discord, broadcast and AI editorial consumers may preview additive fields against `samples/`; no endpoint, grant, cutover or automatic publication is authorized by this stage.

## December 19 closing milestone — authoritative production and next priorities

This dated summary supersedes older status labels below; those remain historical evidence.

- AI-EXEC-001 live gateway: other Core chat reported Infrastructure-approved RC7 no-spend acceptance, rollback exercised, RC8 runtime active and RC9 installer-only fix. Dedicated Website socket remains restricted to its authorized account. Synthetic preview inactive; live Website question and article requests accepted, including one correction retry. Estimated spend at that receipt was $0.018324, not a provider invoice. Website v0.154 cutover reported. Original live RC9 source/config snapshot (15 files) preserved in Git by v2.7; prior verified commit bd5a7720caf2aa4f9df951db58c4a0dca916bcda. Final live rollback receipt /root/core-ai-live-rollback-wyt828r2. Keep keys, private receipts, databases and actual jobs out of Git. Infrastructure encrypted backup/restore remains pending.
- AI Editorial v1.7: production-host stage passed 114/114; operator-approved one-file install PASS, no restart, provider call or budget change. Installed website_contract.py SHA ab98a8614766f9f11dae941e1c12c539c06a2b15b5d5965c82a9486af052d3ae. Adaptive article/rewrite range 45–400 words, same wire contract and token ceilings. Existing receipts unchanged. Rollback /root/core-ai-editorial.SdX7RV/core-ai-editorial-v1.7-stage/original-website_contract.py using packaged deploy.py rollback. Actual editorial quality and Website handling of longer replies remain pending; do not initiate paid tests solely for preservation.
- Player Achievement Audit v1.0: isolated production-host read-only stage 14/14; 124 players, 26 finalized CWL perspectives and 12 regular-war perspectives. CWL complete in approved family scope; regular evidence archived-only partial with selection truncation. Player Achievement Ledger v1.0: isolated stage 15/15, 954 candidates (172 monthly, 782 war), replay inserted zero, no review flags. Candidate DB SHA 1ac6a912a0a2741715c107caf139cd3e1b4d1d83eb09403056b389c64c264174, private stage; no awards, public exposure, notifications, production ledger or giveaway changes. Reconcile existing achievement modules, evidence and coverage before permanent records. Keep CWL and regular breakdowns while combining comparable measures.
- Family Leadership and Competitive Event Discord projections: both periodic acceptance reported by other Core chat, restricted preview only, delivery disabled. Existing live bot remains the sole Discord session. Historical home CWL consumer accepted v0.1-dev5. Discord owns command migration and parity; no cutover approval implied. Competitive Event Ledger v1.3 remains canonical root-private shadow; no automated announcements.
- January CWL: December outcomes verified; January rules and assignments not yet observed. Verify when available. Regular-war and family intelligence remain partial. Archive first intake passed 53 isolated tests but real reviewed schema-2 ingestion not confirmed.
- Preservation v2.8 RC2 candidate: additive extension of exact installed v2.7; preserve editorial and both achievement source packages without replacing earlier RC9 source snapshot; include the two installed live AI units in the operational allowlist. Git scan and remote verification, then successor checkpoint, are required before claiming acceptance. Exact original ZIPs held privately, Git contains sanitized development copies. No production app changes or paid calls during preservation.

### Next priorities
1. Player Achievement Intelligence: review threshold definitions, coverage and overlap with legacy modules; prepare independently approved private shadow candidate with revisioned facts, rankings, immutable evidence and replay tests; no delivery until authorized.
2. Discord separation: migrate commands with statistical parity, maintain one session, coordinate independently authorized cutover.
3. Event ledger and January CWL: monitor shadow and projections, define approved consumer contract and notification eligibility; verify new season group/rules, comprehensive coverage, standings, qualification, exceptional events.
4. Shared Core exports: eliminate residual Website in-process AI imports and direct reads; revoke obsolete write access only after parity and approved rollback. Review live stability (mock-only failure scenarios remain).
5. Regular-war and family intelligence, archive intake, encrypted backup/recovery. Keep each subsystem's admission/authorization separate.

Build the intelligence once. Consume it everywhere.

## December 19, 2026 — GitHub source preservation v2.7 and RC9 installer fix

- **GitHub preservation updated.** `bash-nation-save` v2.7 installed with root-private v2.6 backup at `/root/ai-live-v19-bash-nation-save-v2.6.bak` (original SHA-256 `e767c25c7cc5a3a8dc55d16d63d465432c3d38d1fc25b6e839c6f6629a6c60b1`); v2.7 installed SHA-256 `01fc6f20c7edd5ccc79a76d83622548999b4164a2174df0a96bc886fdfdcc7f2`. It adds a hash-pinned root-private approved source snapshot (`MANIFEST.json` SHA-256 `d770b0b26fa44de92c88c61080d23a959b16c6551d053a8c782a683098c33555`) and explicitly includes the reviewed source helper `backup_live.py`. Both Gitleaks scans and source scan pass with zero findings.
- **Git commit `4441a46393fb0659c0fce9a12e4604008136909f`** (`auto-20261219-192524 - December 19: preserve RC9 live AI gateway source/config; install preservation v2.7`) is pushed and remote-verified. It preserves 15 new sanitized files under `release-sources/2026-12-19-live-ai/core-ai-execution-v1.9-live-deployment-rc9/`: live gate, entry, preflight, backup helper, installer/rollback, accepted runtime copies/editorial helper, live socket/worker unit definitions and generated egress policy, plus updated preservation utility/coverage. No credentials, raw receipts, databases, `.env` or runtime state are in Git.
- **RC8** renamed the non-secret approval-marker constant from scanner-triggering `GATE_TOKEN` to `APPROVAL_MARKER`; Gitleaks then clean without suppression. RC8 runtime was staged and installed live (receipt `/root/core-ai-live-rollback-wyt828r2`); gate reopened with RC8 marker; authorized read-only reconcile passes `NO_RETAINED_ATTEMPTS`.
- **RC9** fixes installer directory creation under a hardened operator umask: explicit `chmod 0755` for `/opt/bnsn-ai-execution` and `reference/`. RC8 had failed WorkingDirectory Permission denied after `umask 077` created app `0700`; directories were corrected to `0755` and reconcile passed. RC9 release ZIP SHA-256 `4c9791c697ebba0fab997809e186d8f3acf893e0b53382e8120777c5cd990210`; runtime files/marker unchanged, installer-only fix not requiring another service swap. Live socket active, preview inactive, Website switch ON, gate open under operator cutover authorization.
- Continuity checkpoint is refreshed after this documentation commit and records the final Git HEAD. No new paid provider test or Website source change was part of the preservation update.

## December 19, 2026 — Ask the Data live gateway cutover

- **AI-EXEC-001 v1.9 RC7 installed and live.** Candidate `BashNation-Core-AI-Execution-v1.9-live-deployment-rc7.zip`, SHA-256 `d4456e3ee4d14b943ef0a7aa5139e99c0f3229bfcfb27466b45670d241c49848`, passed production read-only staging 35/35. Live app `/opt/bnsn-ai-execution`; private state `/var/lib/bnsn-ai-execution`; worker uses `/opt/bash-nation-bot/.venv/bin/python -I -B .../live_entry.py --live` and explicitly adds its app directory to `sys.path` (fixes RC5/RC6 interpreter/import failures). Socket `/run/bnsn-ai-execution-website.sock` active, mode `0600`, owner/group `bnsn-website-ai`; preview socket inactive and preserved.
- Credential delivered only through systemd `LoadCredential` from root-owned `/etc/bnsn-ai-execution/provider-key` mode `0600`; key overlaid in memory, never in environment/logs/receipts/Git. Root-controlled paid-execution gate `/etc/bnsn-ai-execution/paid-execution-approval` is **open** by explicit operator cutover authorization; when absent/closed, `generate` is denied `PAID_EXECUTION_NOT_AUTHORIZED` before reservation/provider and read-only reconcile remains available.
- No-spend RC7 acceptance passed: authorized reconcile `NO_RETAINED_ATTEMPTS`/0 attempts/credit UNKNOWN; wrong peer `UNAUTHORIZED`; second concurrent connection rejected; unapproved egress destination blocked by systemd `IPAddressDeny=any` plus generated provider/resolver allow-list; 12 existing services healthy. Systemd worker cgroup MemoryPeak/CPUUsageNSec unavailable (`[not set]`) on this host; not claimed.
- **Website v0.154 production cutover reported by Website owner and Core-verified read-only:** switch `/etc/bnsn-website-ai-gateway.enabled` ON ~19:07 UTC; Website helper reaches live socket as `bnsn-website-ai`. Canonical Core rows: 109 Core synthetic smoke article accepted (466 in/240 out, estimate $0.001666); 110 Website Ask Data question accepted (10,728 in/215 out, $0.011803); 111 first article draft failed `VALIDATION_FAILED` (698/191, $0.001653), 112 correction retry accepted (739/184, $0.001659) — one Website draft/credit; 113 article draft accepted (683/172, $0.001543). Website reports one credit per job (question 12 credit 27; drafts 67/68 credits 28/29) and confirmed answer/drafts appeared in admin site. Total estimated live AI spend $0.018324 — ledger estimate, not provider invoice.
- Accepted response literals `contract_status:"stage"` and `paid_provider_calls_authorized:false` remain while live; Website accepts them and `"live"`/`true`; Core must notify Website before changing literals. Live 401/429/REQUEST_BUDGET failure behavior remains Website mock-tested only. No silent trimming or budget/model change; credits held on REQUEST_BUDGET.
- Rollback: live RC7 receipt `/root/core-ai-live-rollback-k9enisze` after exercised rollback+reinstall; earlier failed RC5/RC6 receipts `/root/core-ai-live-rollback-looi8_do`, `/root/core-ai-live-rollback-krtxmjdh`; retained live state root-private, usage/receipts preserved. Website switch-file off restores old path; code rollback v0.154→v0.153→v0.152. Rollback requires coordinated gate close, Website switch off and operator action.
- Continuity checkpoint installed at `/root/bashnation-handoff/checkpoints/20261219T191707Z-xU5bTj` (175 entries verified; previous `20261219T170015Z-BJgCp6` retained). Local successor `BashNation-Core-Successor-20261219T203000Z-v19rc7-live.zip` SHA-256 `77e65d41faff0f5a353dcb5751cdc561b8c7d38221421960c2b2454ce41edfaa`.
- Open follow-ups: sanitized living/Git preservation of RC7 source/unit history (this documentation update does not extend the v2.6 source allowlist); Infrastructure encrypted backup/recovery coverage for live app/config/credential recovery/private state; observe live stability; after stability Website removes legacy in-process Core AI imports/.env loading, Infrastructure drops AI worker write access to `/opt/bash-nation-bot/data` only after Core confirms, and direct Core reads migrate to Core exports under separate review. Discord command migration/statistical parity, event-ledger consumer/notification authorization and actual January CWL rules/assignments remain pending/unverified. Periodic restricted projections remain `PERIODIC_ACCEPTED` with delivery disabled.

## December 19, 2026 — AI synthetic preview and restricted Core projections

AI-EXEC-001 v1.6 production synthetic-only preview accepted (103 stage tests, three operation/replay/reconcile probes, wrong peer and DAC denial, independent sandbox network and canonical DB denial). Dedicated socket 0600, non-login bnsn-website-ai, bashbot worker, one connection, 256 MiB/120 s/8 tasks. No production jobs, credential access, paid calls, spending or Website cutover authorized. Actual worker memory not measured in returned production smoke. Rollback receipt: /root/core-ai-preview-rollback-mtt07j06.

LEADERSHIP-001 and EVENT-002B/DISCORD-005 restricted preview initial installation accepted; staggered schedules and lock retained. Two successful scheduled receipts per subsystem remain to be confirmed in this record. Canonical ledger stays root-private and notifications disabled. Discord dev5 home-CWL read-only acceptance complete; no second live session. January CWL rules and assignments remain unverified. Archive real-bundle rehearsal pending. See packaged continuity for full priorities.

Next: Website synthetic adapter acceptance, separate approval for paid/live gateway, Discord statistical parity, projection refresh receipts, January CWL and family/war intelligence. Preserve private recovery artifacts separately; Git is sanitized source, not a database backup. All future release packages include a continuity checkpoint and manifest.
- Preservation utility v2.6 installed and checksum-matched at checkpoint preparation; Git preservation verification follows.

## December 19, 2026 — Discord consumer accepted; Core projection stage correction

- DISCORD-004: operator-reported production consumer acceptance for independently installed BashNation Discord v0.1-dev5, 86/86 tests. Existing dedicated home-clan historical CWL socket returned COMPLETE coverage, seven validated finalized December wars and 27 participants in 207.9 ms; exact player identity/evidence parity 181.8 ms; three unauthorized scope tests passed. Original bot remains sole active Discord session. No new collectors, automated notifications, or production cutover. Discord-owned command migration and statistical parity are next.
- CWL scope audit: five configured CWL clans (BashNation, Mad RaM, I Hawks, The Shadow Gate, Bash CWL). MisClicks has independent world/profile/regular-war collection; no verified dedicated CWL group archive. December Bash CWL finalized rank 1 and seven-round group observed, provisional season assignment Crystal I; only December 19 Master III profile observation found outside the archived war window. Do not infer starting league or verified outcome; retain UNKNOWN with reason until independently reviewed season-specific evidence. January assignments and rules remain unverified.
- LEADERSHIP-001 and EVENT-002B/DISCORD-005: design separately approved, 384 MiB/120s/8 tasks and 64 MiB storage each; 128 MiB/15s/8 tasks dedicated one-connection preview worker, socket mode 0600, exact peer UID, canonical database remains private. Five-minute calendars staggered by two minutes and shared nonblocking execution lock. No production consumer activation authorized.
- RC1 combined stage: operator returned exact parity on all existing shared source files, 31/31 tests, staggered calendar and shared-lock acceptance. Existing services active with 3.1 GiB available. Leadership stopped on SQLite disk I/O error in read-only home player profile history ORDER BY; event projection was not reached. No deployment. RC2 candidate local regression reproduced equivalent SQLITE_IOERR_WRITE under file cap and fixed query temp storage under unchanged caps. 33 local tests passed; production-host RC2 staging and actual systemd/peer/combined workload/periodic acceptance pending.
- Core owns both projections and canonical event facts; Website and Discord own human grants, commands and presentation. Existing website leadership remains operational until replacement parity. No automatic notifications, public exposure or new direct database grants. Next: return isolated RC2 stage, resolve any remaining source/resource issues, request independent production activation, then preserve accepted sources, policies, service files, docs and receipts via GitHub/checkpoint workflow. Do not write private player projections into Git.

## December 18, 2026 — CWL final season outcome and Website readiness

- Stage R1 actual production acceptance: 76/76 tests and 9/9 pinned source hashes passed; exact previous shared summary reconciled and three installed aggregate health flags retained. The checksum-pinned RC1 wrapper installs only the exact accepted shared summary and adapter (interface version 0.19K-E2, schema 1). This milestone is written to living documents only after actual installed CLI smoke and exact source/rollback receipt verification. December results BashNation 3rd STAYED Master III; Mad RaM 2nd STAYED Champion I; I Hawks 7th RELEGATED Champion II; Shadow Gate 7th RELEGATED Master III. Existing top-level aggregate health flags preserved; outcomes derived from complete archived standings and verified same-season rules. Actual January CWL assignments, group size, objectives and rules UNVERIFIED, no carry-forward.
- Existing private summary adds per-clan final_rank, outcome, next_league, next_league_display_name and season_outcome (basis, unknown reason if applicable, next assignment not observed). No change to existing keys, schema, accounts, permissions, listeners, event delivery or other applications. Website/Discord actual consumer feed refresh/display acceptance still required.
- Production archive source parity/read-only smoke, 44/44 tests, zero real episodes/revisions; legacy rows 77 (73 reported aired, 3 reported unaired, 1 candidate), not imported as verified. First genuine reviewed schema2 original manifest, script, PDF, final-video reference/hash and actual publication date/evidence still needed. Explicit public-derivative approval and website upload/artifact retrieval not authorized or implemented.
- Family coverage observed December 18: BashNation 76 home roster history rows Dec 3–18; away family database retains Mad RaM 1,470 player-history rows, I Hawks 1,116, Shadow Gate 606 (Dec 5–18); no home rows in family player DB, no away rows in home roster history. Counts are retained observations, not unique players/activity. Next build permission-scoped leadership projection with missing fields null; retire Website direct-read only after parity and authorized delivery.
- Git preservation v2.5 previously verified remote/local commit and 96-entry checkpoint. Preserve exact stage and current wrapper ZIPs in new private checkpoint, active two runtime Python files in Git. Fuller wrapper source allowlist and offsite recovery pending. No automatic event notifications or Discord cutover.
- Installed CWL outcome source and exact rollback checksum verified at documentation preparation; Git preservation verification follows.

## Core milestone — December 18, 2026 — EVENT-002A v1.3 production private shadow accepted

- Infrastructure approved controlled private-shadow upgrade at existing resource/security boundaries. Exact v1.3 RC1 (SHA256 4f27c20cd34ffe1adac44ec13a18471220d84a32c188b801549426e5fffa7b49) installed using checked reversible wrapper (SHA256 6869c0d2af752e17b6eb437e031b2744bd8dd816d278d5a1983ee0385c8d99d7). 115/115 tests on production. Original live v1.2 generation rotated to ca268f0774584a5592d033328c6253ee using latest live DB, not stale stage. Immutable parity verified 122 revisions, 1,269 evidence, 1,286 evidence sources, 0 review decisions.
- Initial actual refresh 18:09:11–12 UTC, 1.288s elapsed, sampled peak 28,246,016 bytes, CPU 1.151 seconds, 182 revisions, 1,375 evidence, 1,392 sources, 12 reports, DB 8,593,408 bytes. Scheduled 18:14:12–13 UTC completed successfully, generation stable, 182 revisions (zero new), 1,380 evidence/1,397 sources (+5 each), 12 reports, DB 8,609,792 bytes, CPU 0.662 seconds, 0 conflicts/reviews, delivery false. No periodic memory peak available. Five dependent services active before/after; timer active. Scope partial 26 December finalized family CWL perspectives, 15 recent regular perspectives. Current and previous UTC months only. January assignments/rules/objectives remain unverified.
- Existing application /opt/bnsn-competitive-ledger now has 16 exact RC1 runtime modules; private state /var/lib/bnsn-competitive-ledger/shadow.db. Existing service/timer unchanged: 384 MiB/120 seconds/eight tasks/128 MiB DB cap, five-minute cadence. No new collector, consumer socket/grant, bot cutover, public publication or notifications. Rollback retained at /root/ledger-v13-upgrade.QmJ0Ha/competitive-events-v1.3-shadow-upgrade/rollback, pre-upgrade consistent state and exact old code; fixture rollback passed, actual production rollback unnecessary/not exercised. Offsite recovery, combined workload/stress and long-term acceptance remain open. Acceptance report in handoffs/2026-12-18-v13-installed/INFRASTRUCTURE-ACCEPTANCE.md.
- GIT-002 v2.4 accepted at commit 3c46c4635918996cc2a937211f8722225ead302a; checkpoint /root/bashnation-handoff/checkpoints/20261218T171744Z-RNgACQ 89 entries verified. v2.5 proposed source-only update verifies reconstructed exact prior v2.4 installed script, preserves 16 live ledger modules and seven new sanitized upgrade wrapper files; original ZIP retained in private checkpoint, no runtime databases/receipts/credentials published.
- P1 next: separately authorized shared event read-only consumer interface; secure broadcast intake first real bundle; Discord approved consumer migration; actual January league assignment and rule confirmation, no inferred public season targets; regular-war and family intelligence and website direct-read retirement only after approved parity. No need to reinstall v1.3.
- Preservation utility v2.5 installed and checksum-matched at checkpoint preparation; Git preservation verification follows.

## Core milestone — December 18, 2026 — January CWL readiness and v1.3 shadow RC accepted

- CWL Season Readiness v1.1 production-host isolated stage: SHA256 eaf820aa66724919b2ad947feed8793605f990dc02d830877751e30c7d821d76, 18/18 tests; exact parity of cwl_league_rules.py, cwl_rule_provider.py, cwl_finalized_standings.py. December finalized ranks/outcomes and rules-derived expected league: BashNation 3rd, STAYED, Master III; Mad RaM 2nd (six-clan group), STAYED, Champion I; I Hawks 7th, RELEGATED, Champion II; The Shadow Gate 7th, RELEGATED, Master III. January assignment/rule/race registry unverified; no group observed. January 6/8-clan table and promotion objective are proposed only; no season-specific activation, registry mutation, API request, or consumer change.
- EVENT-003/EVENT-002B: v1.3 CWL/shared consumer stage accepted (110/110, 182 revisions, 26 archived December final family perspectives, 15 regular perspectives, zero conflicts/reviews, incremental zero new evidence/revisions, peak 31,080 KiB). Scoped temporary socketpair tests only. Solo CWL remains coverage only (seven observed December rounds); historical source coverage partial.
- EVENT-002A: v1.3 private-shadow RC1 production-host stage passed (SHA256 4f27c20cd34ffe1adac44ec13a18471220d84a32c188b801549426e5fffa7b49); 115/115 tests. At 17:03:38 UTC isolated generation c320bab4be854b2c8366a04c1beff33a had 182 revisions from 122 seed, 1,310 evidence rows, 1,326 source references, 762 cache observations, 12 atomic reports, DB 8,441,856 bytes root:root 0600. First/incremental 1.219/0.487s, full stage 2.22s and max RSS 30,512 KiB; no conflicts/review, second refresh zero inserted revisions or evidence. Existing six checked services active. Source selection 123/326/225/80 files, no truncation, 15 recent regular perspectives, 12 validated finals. Stage location root-private /root/competitive-v13.Qg6pFO/competitive-events-v1.3-shadow-rc1. No new consumer grant, notification, app installation or existing database mutation. v1.2 remains live pending approved reversible upgrade; actual service resource/periodic/restore acceptance outstanding.
- GIT-002: v2.4 proposed extension of repaired v2.3 source-preservation utility (live SHA256 acc2ae7f8e22ed4c70c0cf8e5c9a08b2be29a65140a185b83e7b04ee59ed6ca1). 84 additional checksum-pinned release source files, three original accepted stage ZIPs retained in new checkpoint. Existing source scan, scrub, Gitleaks and remote verification unchanged. Validate, install only after reviewed clean dry run, then preserve and capture fresh checkpoint. No live ledger state or runtime artifacts published; offsite recovery remains Infrastructure work.
- P1 next: Infrastructure approval for v1.3 private shadow, upgrade from latest live DB not stage copy, generation rotation/rollback, no delivery; verify actual January assignments and rules when observed; secure broadcast intake and initial real bundle; Discord scoped consumer migration, no second session/cutover; regular-war/family coverage, member intelligence and approved projection parity before retiring direct root website reads. Core remains sole intelligence authority.
- GIT-002 RC1 dry run stopped on one protected numeric identifier pattern in Season Readiness README (public X source-post ID, matched locally against captured scanner regex). RC2 replaces only that link with a descriptive citation in a separate hash-pinned sanitized snapshot; exact original release ZIP, source citation and failed RC1 snapshot retained. No scanner changes or exceptions. RC2 production validation/preservation pending.
- Preservation utility v2.4 installed and checksum-matched at checkpoint preparation; Git preservation verification follows.

## Core milestone — December 18, 2026 — EVENT-003 / EVENT-002B production-host staging accepted

- Competitive Events v1.3 CWL and shared consumer stage passed on production-02 (operator evidence, 16:43:57 UTC; 110/110 tests, original package SHA256 d3ee9f63620a5b3cd418f3671399b280a1d21b6f7f1b8237938daf5cbac5a4f1). Seed copied 122 live revisions to isolated generation 07100b9837874d8693aea393744d12e3; 60 new revisions, total 182, no pending review/conflicts. Incremental pass zero inserted revisions and zero new evidence. Initial/incremental 1.16/0.28s; integrated stage 2.20s; max RSS 31,080 KiB; DB 8,351,744 bytes, root:root 0600. All six checked services active before/after. No new consumer grants, services, notifications or production DB changes.
- December: BashNation 7/7, Mad RaM 5/5, I Hawks 7/7, The Shadow Gate 7/7 validated archived final perspectives; 26 total. Solo CWL group 7 observed rounds, coverage only. Jan 2027 group not yet observed across all scopes (not a zero-performance result). No verified January assignment or qualification claim. Own higher-TH triples: BashNation 15, Shadow Gate 5; event scope/observations partial; not total historical achievements.
- Expanded regular-war window: 123/326/223/80 observation files for the four scopes, below 350 cap. 15 indexed perspectives, 12 validated final perspectives, zero pending review. Three clans with own perfect completion events (BashNation 2, Mad RaM 3, I Hawks 2) in the staged coverage. Partial recent history, not comprehensive backfill.
- v1.3 private-shadow RC candidate prepared to atomically refresh coverage reports together with the ledger and prune only previous coverage snapshots (not event history). 115 local tests passed; production RC stage, Infrastructure authorization, reversible installation, live resource/combined-workload and periodic acceptance pending. Previous v1.2 installed shadow remains authoritative; no second bot or new ledger listener.
- High-priority coordinated backlog: January league rules and verified assignments/objectives; broadcast archive intake using first real bundle and separate approved bounded upload/review path; expand authorized Discord consumers after scope approval; shared regular-war/family member intelligence and retire website direct root reads only after parity. Preservation of v1.3 original source/units and encrypted consistent state/recovery remains pending. Preserve original release ZIPs and existing verified checkpoint.

## Core milestone — December 18, 2026 — EVENT-002A / GIT-002

- EVENT-002A private shadow: Infrastructure approved v1.2 only, no consumer grants or automated delivery. Server staging accepted 89/89 tests, 122 revisions, 689 evidence rows, 0.53-second refresh, 28.5 MiB sampled process RSS; backup integrity and cursor-generation rotation passed. Installed /opt/bnsn-competitive-ledger and /var/lib/bnsn-competitive-ledger (root 0700), shadow.db root 0600, bnsn-competitive-ledger.service and enabled timer. Native service initial manual refresh and initial timer activation succeeded, generation rotated, SQLite integrity ok, 122 revisions retained, no reviews/conflicts or capacity warning. Timer scheduled next execution at 08:23:30 UTC. Existing bot, collectors and player-war interfaces remained active. Maximum memory 384 MiB, timeout 120 seconds, tasks 8, 128 MiB DB cap. Completed production-run peak resource data unavailable; initial partial cgroup measurement is not representative. Subsequent full five-minute interval, natural collector-overlap, offsite restore, raw archive retention and long-term rollover remain separate acceptance work. Rollback in private installed-release extraction: /root/competitive-shadow.aGqY29/competitive-events-v1.2-shadow-rc1/rollback.sh. No existing bot cutover.
- GIT-002 v2.3 extends v2.2 with accepted ledger source/modules and exact service definitions; original release ZIPs preserved in root-private checkpoint, sanitized Git copy only. No live DB, account, runtime log or private manifest exposed. Existing security scans, visibility gate and tag scrubbing remain mandatory. The update-docs workflow verifies installed candidate identity before applying this addendum, and Git push/remote verification must pass to complete this milestone.
- P1 next: authorized read-only Competitive Event Ledger consumer contracts (no shadow consumer access yet); January CWL live and finalized coverage; Discord controlled consumer migration; regular-war completeness, family intelligence; archive intake and recognition authorization. Archive selections are partial, including truncated family observation selection; no historical or full-month completeness claim.

## Core milestone — December 18, 2026 — EVENT-001 / GIT-002

- GIT-002 v2.2 preservation: production accepted after staging-copy whitespace normalization, local and remote Git HEAD matched at f89fcf768f0dcff299bfc727c0d9f7f6cbdb8054, clean tracked tree, 23 new approved release-source files and 15 Core service definitions. Both Gitleaks scans clean. Repair backup and original v2.1 rollback retained in the private v2.2 extraction; original ZIP unchanged. Preserve offsite encrypted checkpoint and verify recovery; no claim of full infrastructure backup acceptance.
- EVENT-001 v1.1 perfect-war ledger: isolated production-host staging accepted, 79 tests passed, 122 revisions from 13 regular-war and 26 finalized December CWL perspectives, no conflicts/review or orphan evidence, first build 3.645 s, incremental refresh 0.608 s and zero new revisions, SQLite 6,066,176 bytes mode 0600. Six own perfect-score completion events (two home), seven opponent perfect-score events, four scoped double-perfect events. No archived December CWL perfection detected in selected perspectives. Completion attack records net scoreboard stars, not raw attack stars; final attack is a separate event. Exact attack times not inferred from war end time. Coverage is partial, one family selection truncated. Recovery integrity and stale-generation cursor rejection passed. Private staging only; no automated notifications or consumer access.
- EVENT-002A next: v1.2 private persistent shadow candidate, 89 local tests passed. Requires server staging evidence review, Infrastructure approval and operator authorization before installing bounded scheduled writer. Never enable consumer delivery from this shadow. Long-term archive cap/rollover, raw evidence retention, combined-load and complete recovery tests remain.
- P1 remain: Discord controlled read-only consumer smoke (no cutover), archive intake authorization/design, January CWL live and finalized coverage, regular-war and family intelligence. Existing independent collectors and legacy bot are not replaced by this candidate.

## December 18, 2026 — Discord pilot acceptance and P1 backlog additions

This dated update supersedes earlier status statements. Evidence is operator-returned production output, not a new remote inspection.

- DISCORD-004: conditionally approved Dec 17 by Infrastructure; installed Dec 18, basic authorization, security, concurrent read and connection-limit acceptance passed. Dedicated bnsn-discord UID 987/GID 980 sole group, socket 0600, exact peer UID, bashbot transient worker one connection, 256 MiB/50s/8 tasks. Units bnsn-player-war-discord.socket and bnsn-player-war-discord@.service. Original 9 baseline checks and 17 tests passed; home December historical CWL 7 validated finalized wars, exact-player match, family/REGULAR/directory/SQL denied, existing socket and canonical DB DAC denied, wrong root UID denied and website roster before/after passed. Three paired queries pass; Discord 488.6/207.0/200.0 ms, website 374.4/150.6/131.5 ms; sampled worker RSS high-water 21.62 MiB (not cgroup peak). Second simultaneous connection rejected and original succeeded. 2.9 GiB available RAM before and after, swap unchanged 268 KiB. Both collectors, original bot and existing website socket active. No new live Discord session, cutover or delivery. Controlled Discord owner consumer smoke only; natural active-collector overlap, offsite backup/recovery and wider acceptance open. Rollback location /root/core-discord-player-war.CnHejg/core-discord-player-war-v1.0-rc1/rollback.sh.
- GIT-002: latest prior doc commit 3d078e5d69ceeb37bc413d5f81ac61b8d2855d8b, checkpoint 20261217T180147Z-iidoi2, 54 entries verified Dec 17. Preserve the new accepted Discord adapter release ZIP exactly in checkpoint, update living docs through existing scrubbed Git workflow; extend ongoing preservation coverage to the new exact unit definitions and full approved release text source; do not assume current unit allowlist (13) covers new units. Infrastructure backup: account, units, authorization config, files/dependencies, private original ZIP, root-only checkpoint, rollback. Do not start second collector or bot during recovery.
- EVENT-002/003 P1: production durable Competitive Event Ledger, indexed war intelligence, regular-war plus CWL event recording. Permanently identify perfect_score_reached for each tracked clan (especially followed home clan), with stable war/side/event identity, observed vs actual time, evidence and bounded current freshness. Recognize the exact player and attack adding the last net scoreboard stars only when provable, distinguish perfect_war_completion_attack from final_attack_in_perfect_war, double perfect, finalization, victory/draw/loss. Opponent tracked separately. Never equate perfect with victory or duplicate alerts; explicit partial/unknown, correction/retraction review. Central Core event facts, consumers own delivery. 65-test regular-archive stage already passed; production lifecycle/recovery and CWL expansion still pending. No re-run of completed stage.
- BNSN-004 P1: website broadcast intake and recognition request Dec 18 accepted. Existing archive bridge v1.0 RC1-r1 read-only metadata exact captured contract delivered, schema 2 recognition manifest already exists. Read-only website page may proceed; confirm actual live source/metadata. Core owns canonical intake, stable episode registration, immutable revisions, validated artifact quarantine, review/commit, private retrieval, cross-episode mention queries with reviewed tag/unresolved/historical separate. Separate proposed bounded streaming Unix interface; authorization, operator sample and infra approval first. No upload/commit/retrieve/public distribution operations on existing metadata socket. Keep today's original report and manifest in private storage, import later with original publication evidence and date. Never merge unreconciled legacy rows or auto-publish.
- CWL-001/002 P1: actual January league rules/current constraints and finalized rank/outcome/observed vs expected next league; preserve December historic rules. MEMBER-001/002 P2: family leadership intelligence expansion and legacy Website direct SQLite access replacement. Independent collector lifecycle remains operational; authenticated app interaction and active-season CWL still require future verification.

## December 17, 2026 — preservation and ledger acceptance update

This dated update supersedes earlier status statements below; earlier evidence remains intact.

- GIT-001: preservation v2.1 deployed; exact local/remote commit dcc6bb93dc1dc8aacc5378bd5f4e59045f5a52b3 verified. Clean tracked working tree, 135 approved release-source text files and 13 deployed service definitions verified. Security findings zero; Gitleaks staging and repository gates passed, Git whitespace check passed after normalization of whitespace-only lines in preserved Markdown copies. Original archives unchanged. Private tag-map permissions tightened; seven additional test identifier rules were added, with no remaining warnings in acceptance.
- GIT-002 (open): ongoing coverage of newly accepted releases (including independent Discord owner artifacts and the future Discord gateway), preservation repair source and encrypted offsite recovery. Existing backup/restore work remains open. Do not assume Git is a complete disaster recovery archive.
- EVENT-001: DONE-VERIFIED for isolated Ubuntu staging only. Durable ledger candidate 65/65 tests, 652 observations, 39 event revisions across 13 wars, 0 conflicts, 0 invalid observations, 0 pending reviews. First build 3.475 s, incremental 0.674 s, all 652 observations reused and zero duplicate inserts. Mad RaM selection truncated; regular archive coverage remains partial. All four cursor-generation mismatch tests passed and staged DB hash unchanged by reads. Three current indexes matched; home index ahead, decision withheld. Ledger remains regular-war staging only, with no production listener, notifications or consumer grants. EVENT-002/003 remain open for durability/recovery, resource approval, CWL expansion and authorized consumers.
- DISCORD-003/004: dev3 isolated production-server installation reported 59/59 tests, real temporary socket test and shadow preview passed; 115 static handlers, 114 unchanged and one changed leaderboard handler. Existing bot and independent Core collector timers active. No second session or production socket consumer. Family Player War gateway, entry, player engine and directory hashes match the accepted v1.2 RC1 release. Dedicated Discord account absent at latest baseline. DISCORD-004 open: home-clan historical CWL-only read authorization through proposed separate Unix socket sharing existing Core engine. Account and 1 transient worker (256 MiB, 50 s, one connection) require infrastructure and operator approval. Website authorization unchanged. No production cutover authorized.
- CWL-001/002: Website request accepted. Captured rule source includes Titan III through Legend but supports verified December 2026 rules only. Verify actual January hierarchy, group sizes, promotion/relegation slots, qualification and exact feed strings; final season rank/outcome/next league fields must be authoritative, with rule-derived expected transitions distinguished from observed actual assignments. Preserve historical rules and explicit unknown statuses.
- MEMBER-001/002: Website request accepted for clan-scoped Family Leadership Intelligence, home plus Mad RaM first, then I Hawks and The Shadow Gate. Existing member activity pilot is home-only. Core to supply roster observations, war participation, progression/activity, missed attacks and verified giveaway eligibility, with per-clan grants and unavailable data explicit. Replace Website legacy direct database-reading path with an authorized Core projection/interface; no independent website calculations or additional game polling.
- DR-001/BACKUP-002/ACCEPT-001: comprehensive offsite encrypted coverage, restore and combined resource acceptance remain open. Existing independent collector acceptance remains unchanged; active-season CWL acceptance and authenticated Discord ping/tracking not newly verified.

Verified means observed in returned operational tests; installed does not imply complete validation. Planned work is not deployed.

- Ubuntu 24.04, Python 3.12, SQLite, Nginx, MariaDB, systemd and cron. On Dec 13: 24 GB filesystem, 11 GB available, 961 MiB RAM, 394 MiB available, 1 GiB swap, zero failed units. These are historical readings.
- CWL archive validation: 127 finalized wars, 4,060 attacks, 4,260 opportunities, five groups, zero archive validation issues in that test. Qualification comparisons and event ledger installed; new league hierarchy requires verification.
- Regular War Intelligence initial collector installed; latest-only coverage does not guarantee final capture. Around the World initial collector installed, 34 independent tags initially; world database approximately 30 MiB Dec 13.
- Detailed progression v1.0 validated Dec 12: 134 players, 592 raw records, three sources, no invalid records or warnings, item/category reconciliation passed. Full export 24,337 lines, 1,562,181 bytes, exactly one new section, complete terminator. Existing attack-total warning persists.
- AI: expired credential replaced; old model HTTP 404 reproduced through Core. Terra activated; genuine accepted generation record 39, 1,977 input and 48 output tokens, estimated $0.002217, accounting reconciled. Bot reconnected, 14 commands registered. $20 monthly internal allowance, 100 daily requests, revision 4; $0.05 provisional reservation. Website AI timer active Dec 13; end-to-end website generation not confirmed here.
- Git remote/local verified at f60b317 before this package. New modules missing or different in checkout; fresh checkpoint needed.
- Dec 9 recovery staging exists; fresh comprehensive backup not confirmed. Encryption, offsite copy and isolated restoration outstanding.
