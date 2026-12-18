# Core Discord Player War authorization v1.0 RC1 — candidate

December 17, 2026. Additive authorization adapter for the accepted Family Player War v1.2 RC1 engine, not a Discord bot, collector, or second intelligence engine.

## Contract and proposal

- Proposed account `bnsn-discord` (dedicated non-login system UID, no supplementary groups, no database grants, no Website impersonation).
- Proposed socket `/run/bnsn-player-war-discord.sock`, owner and group bnsn-discord, mode 0600. One socket-activated bashbot worker, 256 MiB memory, 50-second runtime, 8 tasks, one simultaneous connection, backlog 1, no network or writable system paths. No background worker or extra game API polling. Resource and identity approval required before install.
- Exact UID via SO_PEERCRED before any request. Schema version 1, one newline-delimited UTF-8 JSON request, 4096 bytes including LF, 4-second total input deadline and 4-second send timeout, 4 MiB output. Client total deadline 55 seconds; serialize requests; bounded retry only transport failures. Error envelope remains existing UNAUTHORIZED / INVALID_REQUEST / QUERY_UNAVAILABLE.
- First grant: home-clan historical CWL `player_history` only; required explicit YYYY-MM season, optional one name or tag selector. No selector means matched historical participants subject to consumer authorization. Other clans, regular wars, directory/roster/season inventory, arbitrary SQL, writes and public publication are not granted. Consumer must independently enforce authenticated person-level command and clan roles and private presentation; Core peer UID is not a human grant.
- Same installed Core query and encoder; no metric recalculation. Correct result schema, scope, PRIVATE_BACKEND visibility checked before sending. Existing Website socket and all 7 engine files unchanged.

## Operator

1. Extract into a private directory on bashnation-production-02. Verify outer and inner checksums. Run `bash stage.sh` to verify exact deployed source plus existing service units, run 17 tests against actual installed gateway, and inspect account/target state. No account, socket or production changes. Local results: 17/17 using original verified Family RC1 source, real Linux socketpair, mock query. Production socket/systemd/SQLite acceptance pending.
2. Independently run `bash update-docs.sh` once to update living Core documents, preserve through existing GitHub workflow, and create a new timestamped immutable checkpoint. Does not install/authorize Discord. Original checkpoint and raw source ZIPs remain intact; the dated addendum supersedes old status. Backups in extraction directory. If this fails, stop and retain living-doc-backup and checkpoint-source for review; do not blindly rerun.
3. Only after explicit operator and Infrastructure approval of dedicated service account, new socket and one additional transient worker resource limits: `bash install.sh --approved-live-read-only`. Existing website peer check before and after; exact installed baselines; bounded real Discord-account query and identity selection, family/REGULAR/directory/SQL denial, existing socket and canonical DB DAC denial and root UID rejected. New socket only, no second Discord production session and no Discord command activation. No public presentation authorization.
4. If necessary, `bash rollback.sh` disables/removes only three exact additive files, leaving dedicated account for coordinated ownership. Existing Website, bot and collectors stay active. On install failure new files/socket removed and newly created account retained; investigate, do not force grants.
5. After successful production acceptance, Core records the exact socket/UID and result with Discord owner, extends preservation unit allowlist for the two newly installed units and preserves this approved release source, updates recovery docs, and requests combined workload tests. No independent application cutover until separately approved.

## Related milestones
GIT-001 v2.1 verified; offsite/ongoing coverage open. EVENT-001 durable ledger staging passed 65 tests; no production ledger or notifications. See MILESTONE.md for explicit evidence and P1/P2 requests.
