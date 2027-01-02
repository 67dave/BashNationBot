# Integration interfaces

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

## December 26, 2026 — War alerts file lists its covered clans

- **Covered Clans v1.0:** `war-alerts.json` has a top-level `clans` list: `clan_tag`, `clan_name`, `regular` and `cwl` (true or false). It says which clans the file covers, even when they have no war. Use it instead of the clans in `wars`. No other field changed.

## December 25, 2026 — Clan names in the war history file

- **Clan Names v1.0:** `war_history_export.py` fills in clan names missing from `war-history.json` (clans with a private war log) from the clan profile Core already saves. An unknown name stays null. No field changed.

## December 25, 2026 — War history for the website

- **War History for the Website v1.0:** `war_history_export.py` writes `/var/lib/bnsn-cwl-players/war-history.json` every 10 minutes: regular-war records, streaks and results for followed clans with public war logs, from the same code as the newsroom's REGULAR WAR HISTORY. Scores only. Records are never all-time.

## December 25, 2026 — Two weeks of play-by-play

- **Two Weeks of Play-by-Play v1.0:** the full newsroom report has play-by-play for every family regular war from the last 14 days, at least three and at most ten per clan. Period reports are unchanged.

**Report section titles are a contract with the website,** which cuts story packages from the full report. Tell the Website chat before renaming: `CWL FINAL RESULTS`, `REGULAR WAR HISTORY`, `PERFECT-WAR STREAK BREAKDOWN`, `AROUND THE FAMILY — WAR RESULTS & LATEST DEVELOPMENTS`, `RECENT WAR PLAY-BY-PLAY`, and the per-clan CWL blocks in `BNSN STORY RADAR`.

## December 25, 2026 — Follow CWL opponents

- **Follow CWL Opponents v1.0:** `cwl_opponent_follow.py` adds each new season's opponents to the world collector every hour, from the saved league groups. The followed-clan limit is 80, with 10 places kept for clans members add. From February the oldest season's opponents make room, only when the website has written `/var/lib/bnsn-followed-clans/followed-clans.json` within 48 hours, and never a clan a member follows or asked for. The activation service accepts past opponents of any season.

## December 25, 2026 — War history in the newsroom download

- **War History v1.0:** `war_history_report.py` adds REGULAR WAR HISTORY to `bnsn-export`: each family clan's record, streaks, losses and past meetings, from `data/war_results/results.db` and newer verified finals. Records run from the start of the unbroken history, never all-time. Read-only.

## December 25, 2026 — Clan watch and war alerts

- **Clan Watch and War Alerts v1.0:** in `/opt/bnsn-player-war`. `clan_watch_export.py` writes `clan-watch.json` every 10 minutes: regular wars and current rosters for followed clans outside the family, from data `world_collector.py` already saves. `war_alerts_export.py` writes `war-alerts.json` every 2 minutes: war states, message times and permanent war numbers for a future notification sender. Nothing is sent.
- War numbers are kept in `data/war_alerts/alerts.db`, which cannot be rebuilt. The nightly backup includes it.
- Neither file has join or leave history, donations or activity times.

## December 24, 2026 — War Outcome everywhere, final CWL results, backups

Installed December 23 and 24, 2026 by the operator after passing production previews.

- **Nightly Backup Coverage v1.0:** `bash-nation-backup` also saves regular-war history, the world database, CWL alerts and the competitive ledger. The scheduled run passed December 24.
- **CWL Final Results v1.0:** `cwl_season_results.py` states promoted, stayed or relegated for every tracked clan, first in the full report. It works out a league Core missed, only when exactly one fits. Bash CWL's December is recorded as Crystal I, promoted to Master III.
- **War Outcome Export v1.1:** `/opt/bnsn-player-war/war_outcome_export.py` writes `/var/lib/bnsn-cwl-players/war-outcomes.json` every 10 minutes. The engine now accepts CWL data, which has no `attacksPerMember` field.
- **Archive Cleanup v1.1:** `bnsn_archive_prune.py` keeps the newest five full database copies and one a month.
- **War Outcome Stories v1.0:** `newsroom_outcome.py` corrects repeat-triple wording and adds proven results to the stories behind Discord AI commentary.
- **Leadership Summary Fix v1.0:** refreshed the fingerprint list described under Operations.
- **War Messages v1.0:** `war_messages.py` puts the same proven facts in the Discord bot's war updates, briefings and `/war` commands.

## December 23, 2026 — Core releases and activity privacy rule

All installed December 23, 2026 by the operator after a passing production preview.

- **Newsroom War Streaks v1.2:** `/opt/bnsn-player-war/regular_report.py`, `newsroom_wars.py`. Town Hall matchups, perfect-war and win streaks, player triple breakdown, play-by-play. Raw JSON only with `--json`.
- **January CWL readiness v1.0:** `cwl_league_rules.py` accepts 2027-01 with December's slots; `cwl_assignments.py` records each clan's league every 5 minutes once its group is drawn; `cwl_qualification_events.py` starts each season clean and no longer needs all five clans.
- **CWL Player Stats v1.0:** `cwl_player_export.py` writes `/var/lib/bnsn-cwl-players/` (player rows, season totals, admin-only rosters).
- **War Streak Export v1.0:** `/opt/bnsn-player-war/war_streak_export.py` writes `war-streaks.json` in the same folder.
- **War Status and Report Privacy v1.0:** War Outcome engine in `/opt/bnsn-player-war` only; `war_status.py` adds live WIN, LOSS or DRAW CERTAIN to the newsroom report; `roster_totals.py` removes activity times.

**Owner rule.** If anyone can look it up in the game, it can be public. If Core only knows it because it keeps polling, it stays private.

- Public: war and CWL results, attacks, stars, player stats, streaks, records, current roster, role and Town Hall.
- Private, admin only: when or on which days a player was active, activity streaks, donation changes with times, and join, leave or return history with times.
- Newsroom reports must not list activity times, because their text is given to AI tools that write public scripts and articles.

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

Existing local interfaces, not externally accessible REST API.
- /usr/local/bin/bnsn-export: human-readable full newsroom package; Reader Guide needs progression update.
- detailed_progression.py --month / --hours N / --days N / --player PLAYER_TAG / --json: schema version, time range, source coverage, warnings, player/category/item credited levels, events and boundary uncertainty. PRIVATE_BACKEND. No reliable current-clan filter yet; max milestones unverified.
- bnsn_intelligence.py --season / --clan: structured CWL qualification and finalized standings, private ledger and validation indicators. Do not publish raw payload.
- ai_model_config.py: DEFAULT_MODEL, supported, profile, reasoning, estimated_cost, reservation. Terra low reasoning, input $1/M and output $5/M as installed configuration; historical mini pricing retained. Current provider pricing should be independently rechecked when changing models.
- ai_commentary.py: settings, usage, reserve, finish, generate; shared persistent caps and model-specific accounting. Website must use shared configuration and accounting, not duplicate model allowlists. $0.05 reservation provisional, not hard provider cap.
Future: versioned authenticated read interfaces, scoped events/health/reporting/AI service. No implementation authorized by this document.
