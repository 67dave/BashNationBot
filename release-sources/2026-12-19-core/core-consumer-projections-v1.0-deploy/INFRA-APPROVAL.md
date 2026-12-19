# Core → Infrastructure | December 19, 2026 | Production preview authorization request

**LEADERSHIP-001 and EVENT-002B / DISCORD-005 — independent approvals requested.**
Both approved design candidates passed production-host isolated staging on bashnation-production-02. No accounts, socket units, timer units, consumer grants, publication, Discord session or canonical database changes were made.

Release accepted: BashNation-Core-Consumer-Projections-v1.0-rc2.zip
SHA256: 6855ed195b40faab92e5ad8952a4a02769cce85940f374b1f509afe36d1f7f4a
Stage: /root/core-projections-v1.0-rc2.e4Eupa/core-consumer-projections-v1.0-rc2/private-stage.iJE0t0
33/33 automated stage tests; 1/1 documentation backup test. All 22 existing shared source checks passed. Both 5-minute calendars and shared-lock collision denial passed. RC1 read-only sort I/O error corrected in RC2 using memory temporary storage for projector-owned SQLite connections; 384 MiB memory, 20 MiB per-file and 64 MiB persistent storage caps remain unchanged. No modification of accepted shared engine.

| Measurement | Leadership | Event projection |
|---|---:|---:|
| Projection time | 5.33 s | 0.33 s |
| Projection peak RSS | 77,208 KiB (75.4 MiB) | 22,912 KiB (22.4 MiB) |
| Private gateway rehearsal | 0.29 s | 0.18 s |
| Private gateway rehearsal peak RSS | 24,776 KiB (24.2 MiB) | 21,888 KiB (21.4 MiB) |
| Projection size | 950,272 B | 98,304 B |
| Scope | 34/48/39/47 latest observed roster entries; PARTIAL | 57 home revisions; no review flagged |
| Wrong peer/cross-clan/SQL/stale/read-only | PASS all | PASS all |

Leadership roster is latest observed, not live; away active_days and giveaway eligibility remain null. Event facts include home/opponent perfect-score/completion/final-attack and higher-TH triple evidence, finalized war results, archive coverage and CWL season status. Event canonical generation ca268f0774584a5592d033328c6253ee, source success 06:57:42 UTC; projection generated 07:00:14 UTC. All delivery and notification decisions disabled.

Existing Website and Discord live read-only sockets queried concurrently with stage projection processing: 284.0 ms and 384.4 ms respectively; 6 s combined. Seven existing services active before/after. Available memory 3.0 GiB, swap 0 used. These are stage process measurements, not new deployed worker cgroup peaks or actual scheduled operation; no new account/socket DAC test attempted yet. No capacity increase requested.

## Requested independent production authorizations
- LEADERSHIP-001: install/activate dedicated preview only for existing bnsn-online-admin account, mode 0600, exact UID, new restricted bnsn-leadership-reader account, four family clans, current ET month. Do not replace existing Website leadership job or public/human access before separately accepted consumer parity.
- EVENT-002B/DISCORD-005: install/activate dedicated home-clan read-only historical preview only for current bnsn-discord account, mode 0600, exact UID, new bnsn-event-reader account. Existing canonical ledger remains root-private; no direct grants, new Discord session, command cutover, notifications, backfill or current-war decision claims.
- Both: root projectors 384 MiB/120 s/8 tasks/100% CPU, 64 MiB persistent capacity each, worker 128 MiB/15 s/8 tasks/one connection; UTC slots 00/5 leadership and 02/5 events, common stable lock. Each installation separately reversible. Existing production services unchanged.

Core will return actual permissions and peer/DAC tests, bounded live query/second-connection denial, fresh projection status/integrity, resource sampling, existing consumer health, rollback location and at least two scheduled refresh receipts per activated subsystem. Failure rolls back only affected new components. Existing canonical services remain running. Future recovery covers applications, accounts, permissions, unit files, shared lock config and reconstructible projections. Canonical ledger remains essential for consistent backup; never Git private player DBs.

Independent Discord dev5 acceptance DISCORD-004 also reported: 86/86, home CWL historical query COMPLETE seven wars, 27 participants, 207.9 ms; exact player parity 181.8 ms, unauthorized scopes denied; original bot sole active session. Discord command migration and statistical parity are next, separate from new preview authorization.

**Decision requested:** authorize production installation and restricted preview activation separately for LEADERSHIP-001 and EVENT-002B/DISCORD-005. No consumer-app cutover or notifications requested.
