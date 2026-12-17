# Preservation coverage

Written by bash-nation-save v2 on every run. It carries no timestamps,
so it changes only when what is preserved changes.

## Core and Discord

- 99 Python modules from the production Core directory
- docs/, operations/, replay-center/, replay-export/

## Standalone applications

- apps/player-war: 10 files (from /opt/bnsn-player-war)
- apps/archive-bridge: 9 files (from /opt/bnsn-archive-bridge)
- apps/atw-gateway: 8 files (from /opt/bnsn-atw-gateway)
- apps/atw-activation: 10 files (from /opt/bnsn-atw-activation)

## Never preserved here

Credentials, .env files, databases, backups, logs, release ZIPs,
private source tarballs, media, anything over 512 KiB.

## Clan tags

Clan tags are replaced with placeholders before publishing (6 other-clan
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
5. bash-nation-save --dry-run, then start the service once and confirm the
   remote HEAD matches the local HEAD.
