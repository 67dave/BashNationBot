# Disaster recovery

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
