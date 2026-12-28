# Preservation coverage

Written by bash-nation-save v2.8 on every run. It carries no timestamps,
so it changes only when what is preserved changes.

## Core and Discord

- 119 Python modules from the production Core directory
- docs/, operations/, replay-center/, replay-export/

## Standalone applications

- release-sources/2026-12-19-close: 54 files (from /root/bash-nation-github/approved-release-sources-20261219-close-v1)
- apps/player-war: 17 files (from /opt/bnsn-player-war)
- apps/replay-analysis: 3 files (from /opt/bnsn-replay-analysis)
- apps/archive-bridge: 9 files (from /opt/bnsn-archive-bridge)
- apps/atw-gateway: 8 files (from /opt/bnsn-atw-gateway)
- apps/atw-activation: 10 files (from /opt/bnsn-atw-activation)
- apps/core-collectors: 1 files (from /opt/bnsn-core-collectors)
- release-sources/2026-12-17: 135 files (from /root/bash-nation-github/approved-release-sources-20261217-v1)
- release-sources/2026-12-18: 23 files (from /root/bash-nation-github/approved-release-sources-20261218-v1)
- apps/competitive-ledger: 16 files (from /opt/bnsn-competitive-ledger)
- release-sources/2026-12-18-ledger: 67 files (from /root/bash-nation-github/approved-release-sources-20261218-ledger-v1)
- release-sources/2026-12-18-cwl: 84 files (from /root/bash-nation-github/approved-release-sources-20261218-cwl-v2)
- release-sources/2026-12-18-upgrade: 7 files (from /root/bash-nation-github/approved-release-sources-20261218-upgrade-v1)
- release-sources/2026-12-19-core: 163 files (from /root/bash-nation-github/approved-release-sources-20261219-core-v1)
- release-sources/2026-12-19-live-ai: 15 files (from /root/bash-nation-github/approved-release-sources-20261219-live-ai-v1)
- operations/core-services: 32 files (from /etc/systemd/system)

## Release source and deployment definitions

Release source is a sanitized review/development copy, not the exact original ZIP.
Original checksums, baseline metadata and immutable archives remain in private continuity storage.
Restore the approved source directory from private recovery before running this workflow.
Core collector ownership marker and runtime state are restored only under the controlled recovery procedure.
Live service definitions are preserved for review; never start duplicate collectors or Discord sessions.

## Never preserved here

Credentials, .env files, databases, backups, logs, release ZIPs,
private source tarballs, media, anything over 512 KiB.

## Clan tags

Clan tags are replaced with placeholders before publishing (13 other-clan
rules loaded on the last run). The replacement list is kept off GitHub in
the server's preservation folder; restore it with the server.

## Restore checklist for a rebuilt server

1. apt-get install gitleaks (Ubuntu 24.04 package works; the script needs
   `gitleaks detect --source --no-git --redact`).
2. Restore operations/bash-nation-save to /usr/local/bin (mode 700) and the
   .service and .timer files to /etc/systemd/system. The preserved script is
   sanitized: re-enter the identifiers it replaces before relying on it.
3. Install the GitHub deploy key (never stored in the repository) and check
   it with `git ls-remote origin`.
4. systemctl daemon-reload; systemctl enable --now bash-nation-github.timer
5. Restore the approved release-source directory and reviewed collector/gateway service definitions.
6. bash-nation-save --dry-run, then start the service once and confirm the
   remote HEAD matches the local HEAD.
