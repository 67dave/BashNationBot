# Disaster recovery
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
