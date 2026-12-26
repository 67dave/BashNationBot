# Disaster recovery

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

Outstanding: complete fresh encrypted offsite archive and isolated restore. Dec 9 staging and local daily SQLite backups are not sufficient. Dec 13 capacity ~11 GB free; avoid duplicate historical backups. Fresh snapshot command proposed but execution unconfirmed.

Scope: consistent SQLite snapshots of Core/family/special/qualification/world/records, website admin/analytics and replay; MariaDB dump with correct consistency for mixed engines; WordPress, public website and all application source/dependencies; raw observations and retained exports; replay video files matching metadata; systemd/cron/nginx/PHP-FPM/MariaDB/certbot, accounts/groups, operational scripts, private environment and credentials, TLS and renewal. Runtime sockets recreated through units, not copied. Include recent AI migration and new timers. Encrypted recovery only for secrets.

Use SQLite online backup, integrity_check and hashes. Sequential snapshots are not globally atomic. Quiesce relevant writers for final replay and mixed-engine MariaDB consistency. Inventory source/destination, manifest and checksums; encrypt archive; transfer to Mac/offsite; independently verify hash and decryption. Restore isolated, validate WordPress, admin login/roles, public data, report export, replay metadata/videos, AI accounting and service recreation; no external publication, duplicate bot or collectors. Record actual results. No paid snapshots or hosting without approval. GitHub is sanitized source, not recovery.

## December 13, 2026 recovery milestone

- 35 SQLite snapshots captured.
- MariaDB compressed backup verified.
- Application and infrastructure capture completed.
- Eight replay videos reconciled with database records.
- No missing or unreferenced replay files.
- AES-256 encrypted recovery archive created.
- Encrypted archive downloaded to operator Mac.
- Downloaded SHA-256 checksum passed.
- Full archive decryption and readability passed.
- Isolated application restoration remains pending.

Full restoration testing will be performed on the
replacement production server before migration cutover.

Collection continuity takes priority over public website
availability. Keep the original collectors operating
until the final synchronized migration handoff.

Target collection interruption: under five minutes,
subject to rehearsal and verification.

Retain the original server for approximately seven days
after migration, with production collectors disabled.

Do not destroy the original server until restoration,
production collection and a fresh backup are verified.
