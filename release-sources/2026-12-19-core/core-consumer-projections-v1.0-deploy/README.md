# Core consumer projections deployment wrapper v1.0 — exact accepted RC2
December 19, 2026. Standalone wrapper consumes original checksum-pinned RC2 archive already in /root and returned root-private isolated stage. Does not reinstall any existing Core functionality. **Infra design approval alone is not production activation authorization.**

- Original RC2 stage successfully built both projections under actual source parity and caps, 33/33 stage tests. Existing Website and Discord sockets responsive during workload. Appendix INFRA-APPROVAL.md is the approval request/receipt.
- Deployment wrapper tested locally (6 fixture checks), not yet run against production systemd. No mutation until explicitly authorized. It installs independently for each kind, using unchanged tested projection files/units, current canonical state, new non-login worker, root:dedicated reader 0750 state, 0640 projected DB, exact consumer 0600 socket. Records receipt and initial real cgroup sampling, actual reader/consumer DAC checks and authorized/unauthorized/live concurrent socket tests. No canonical direct database grant, second bot session, app cutover, automatic notifications or website leadership replacement.
- Read-only preflight, permitted now after outer ZIP and internal manifest verification:
  bash run.sh verify-stage leadership
  bash run.sh verify-stage events
- **Only after separate Infrastructure production preview approval**, install one at a time (not in parallel):
  bash run.sh install leadership --approved-production-preview-leadership
  bash run.sh install events --approved-production-preview-events
- Install script prints root-private ROLLBACK RECEIPT path (/root/core-preview-leadership-* or /root/core-preview-events-*). On failure automatically attempts rollback of created files/units; non-login worker account retained to avoid unsafe UID reuse, shared lock and tmpfiles config retained. If an external file changed, stops for manual review; never removes unrecognized files. Private state retained root-only under /var/lib/<name>.rollback-<receipt-name>. No existing service stopped/restarted. Source DB mode unchanged. Receipt remains for later rollback.
- After at least two actual timer cycles (about 10 minutes), run:
  bash verify-periodic.sh leadership /root/core-preview-leadership-REPLACE
  bash verify-periodic.sh events /root/core-preview-events-REPLACE
  The script verifies later successful publication journal receipts and current scope/freshness, timer state, source parity and actual consumer probes. Do not manually start projection services during the periodic observation interval. Check joint timer/lock scheduling evidence; if no fresh receipt, return logs instead of marking accepted.
- Manual rollback only affected new subsystem with its exact receipt:
  bash run.sh rollback leadership --rollback-new-preview --receipt /root/core-preview-leadership-REPLACE
  bash run.sh rollback events --rollback-new-preview --receipt /root/core-preview-events-REPLACE
- If rollback stopped on drift/manual review, do not repeat installation or delete shared lock/worker. Return receipt and evidence; use the existing rollback plan. Final preservation after acceptance must include exact wrapper/RC2 release, app source, new units and tmpfiles definition, account/config metadata, docs and receipts only; never include private projection DBs or live player records in Git.
