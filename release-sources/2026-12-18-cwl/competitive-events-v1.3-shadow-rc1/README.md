# Competitive Events v1.3 private-shadow RC1 — validation only
December 18, 2026. This package is a small advancement from the already accepted v1.3 production-host stage: it wires the tested live/preparation CWL and expanded regular-war options into the existing scheduled writer, and saves round/regular coverage snapshots within the same atomic database publication. It has no installer. Existing service/timer definitions are included unchanged as approval/continuity references. The existing production writer remains v1.2.

115/115 local tests passed (110 prior tests + five atomic publication, rolling coverage, failure, restore-generation tests). See MILESTONE.md for the previous actual server stage result. Check actual live source/unit hashes, run the new RC stage on production data from a clean private extracted directory:
```
bash stage.sh 2026-12 2027-01
```
Uses a fresh seed of the current production v1.2 DB, not the earlier stage DB. Rotates stage generation, retains all revisions, performs two isolated atomic builds with no write to existing archives, verifies scoped coverage and socketpair tests and SQLite integrity. Coverage reports are current/previous UTC month in the real writer; explicit two-month acceptance above intentionally rehearses upcoming January alongside December. No full archive or future-rule claims. If source or seed parity fails, stop and return output rather than changing the baseline to bypass the guard.

Request Infrastructure approval using INFRA-APPROVAL.md. The eventual installation, rollback, preservation update and actual repeat timer/resource tests are separate, conditional milestones. No consumer authorization or notifications. No direct DB grants or second live bot.

Optional separately invoked `bash record-milestone.sh` checks the exact prior accepted stage receipt and DB hash, then backs up and updates live CURRENT_STATUS, BACKLOG and CHANGELOG with the prior stage evidence and this candidate status. No app, service, Git or checkpoint changes. Review the resulting docs before invoking the existing `bash-nation-save --auto` workflow. This only preserves milestone documentation; source preservation coverage and a new verified continuity checkpoint are separate upcoming work.
