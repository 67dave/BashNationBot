# Core Archive First Intake v1.0 RC1 — December 19, 2026 ET

**Operator-only, no new service or website transport.** Existing archive v1.1 schema-2 engine and metadata bridge, exact installed hashes verified before use. Reuses immutable archive.bundle transaction; no new database schema, no code installation, no change to existing service permissions. 53 local tests (42 existing archive/bridge tests, 11 intake tests). The genuine production bundle has not yet been received. No episode was fabricated/registered by this package.

## Requirements
See BROADCAST-BUNDLE-REQUEST.md and existing recognition-manifest.schema.json. Originals (script, As-Aired PDF, reviewed JSON) must be mode 0600 root-owned regular files; network BNSN, PUBLISHED + actual timestamp/evidence, REVIEWED + honest review basis, final non-captioned master reference filename/SHA256, stable episode ID and immutable revision. File names/bytes must match the manifest. Retain final video externally; this path receives a reviewed operator-attested video reference, not independent video inspection. No pending, synthetic/test, unaired or draft data; no script exception in this pilot. No public publication from this package. All three originals are copied to a new private directory and their digests sealed.

## Rehearsal — only after a genuine reviewed bundle is supplied
Run from fresh root-private extraction, checksum verified:

    bash rehearse.sh --manifest /root/private-episode/recognition.json --script /root/private-episode/original.md --pdf /root/private-episode/as-aired.pdf --actor 'Actual reviewing operator identity'

Use actual original filenames; the example filenames are placeholders. Root-only files 0600. The package verifies all five existing archive code hashes, runs tests, performs a consistent bounded read-only SQLite backup (256 MiB, 25 seconds), commits only on that private clone, checks integrity, exact original bytes, and the existing read-only projection/recognition result. Returns PRIVATE WORK path and REHEARSAL PASS; no canonical DB or live projection change. Copy is retained privately for audit. Send only aggregate output, no originals or raw mentions in terminal returns.

## Commit — only after Core reviews rehearsal output and operator explicitly authorizes actual intake

    bash commit.sh --work /root/<extracted-release>/private-intake-<id> --episode <exact-rehearsed-episode-id> --approved-reviewed-original

Revalidates sealed bytes, exact episode/revision, operator review and existing source hashes, takes fresh consistent root-private backup, rehearses again, then invokes existing immutable commit transaction on canonical archive with existing schema (mode=rw, no initialization/migration). Checks integrity/exact bytes and private projection readiness; leaves existing scheduled projector to update Website metadata. Requires exclusive operator intake lock; no automatic retry. No new consumer grant; no Website upload/download, no public PDF exposure.

**Recovery:** pre-intake.db retained under private work/recovery. If any error before real commit, original transaction either has not started or rolls back. If interrupted after durable commit-intent or post-commit acceptance fails, do NOT assume rollback and do not retry blindly or restore backup over newer archive history; Core must inspect exact canonical episode/revision/hash and reconcile. Actual correction to a reviewed revision uses existing append-only chain, not deletion. Backup restore requires separate disaster-recovery authorization.

After successful commit, verify existing periodic projection and private Website socket query with exact human authorization; then record production receipt, technical documentation, Git source coverage and private checkpoint. No raw archive data in Git. Full Website upload/quarantine/review/artifact retrieval/public-derivative workflow requires separate scoped design and Infrastructure approval.
