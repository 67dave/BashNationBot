# BashNation Core → BNSN Broadcast / newsroom — first verified archive episode

December 19, 2026 ET. Core's canonical schema-2 private Broadcast Archive and Website metadata bridge are installed/validated. Latest observed inventory: 0 episodes/revisions, 77 historical unreconciled records (73 reported aired, 3 unaired, 1 candidate). Please send **one genuinely published, reviewed episode bundle**. Prefer the most recent completed BNSN Battlefield Report or CWL broadcast for which the original script, final approved non-captioned video and actual publishing evidence are available.

## Required inputs (all for the same exact final master)
1. Original unmodified script (.md/.txt/.docx/.pdf). Include exact original filename.
2. Final As-Aired Broadcast Report PDF reviewed against the final video (not a rehearsal script or caption transcript). Exact filename and bytes.
3. Recognition manifest JSON conforming to attached Core schema version 2. Use recognition-manifest.schema.json and example.synthetic.json from the intake ZIP as format references, never as production data.
4. Actual published timestamp with timezone, actual publication evidence (e.g. verified publication URL and timestamp), explicit reviewing identity/basis; use PUBLISHED/REVIEWED only when true. If not confirmed mark pending and return for review rather than importing.
5. Final approved non-captioned master filename, verified SHA256, runtime in milliseconds, and stable episode ID. The video stays in your approved private storage; Core's first intake stores its operator-attested filename/hash reference, not the MP4.

For a first revision set revision=1 and supersedes_sha256=null. Include network=BNSN, season YYYY-MM or null, exact episode title and complete segment timeline (no gaps/overlap). Stories/evidence within their segment, actual video timestamps, explicit recognition attributes (displayed/spoken/featured/offensive/defensive), canonical player/clan tags when verified, unresolved identities/unknown counts represented honestly; distinguish individual replay from a group mention. Do not infer recognition from an unaired script or fabricate a timestamp. Include unaired notes separately. Verify script and PDF hashes/filenames exactly match JSON. Review per-episode recognition counts and unknowns.

Core found two existing unresolved candidates in Library titled BNSN_20261216_FINAL_STAR_As-Aired_PENDING.pdf and BNSN_PROVISIONAL_20261212_As-Aired_PENDING.pdf with corresponding pending manifests. Do not simply relabel them: reconcile against actual final published video, complete approval/QC and supply real publication evidence, or select a different genuine completed episode. Retain those pending originals intact.

## Ownership
Broadcast owns final video, on-air QA and truthful review; Core owns canonical record, validation, consistent backup and immutable commit. BNSN.online owns private newsroom UI and existing human authorization. The first reviewed bundle is staged and then manually committed by Core operator; existing private read-only Website metadata bridge will reflect the new episode on its normal refresh, with no public publication. Website-side upload, private artifact retrieval and publication approval still separate authorization. Do not expose or publish private originals automatically.
