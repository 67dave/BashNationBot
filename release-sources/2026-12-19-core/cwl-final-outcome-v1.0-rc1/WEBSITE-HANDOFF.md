# BashNation Core → BNSN.online — open requests status
December 18, 2026 · Core Development · R1 production stage accepted; controlled installation RC1 pending

## January CWL — priority before signup
Core's production v1.3 Competitive Event Ledger private-shadow upgrade and periodic refresh are accepted (115 tests, 182 event revisions; no delivery). It is **not** a Website consumer interface yet. The existing shared CWL intelligence summary remains the preferred compatibility path. The current season rules engine uses short canonical strings (Champion I, Titan III, Titan II, Titan I, Legend); display strings are Champion League I, Titan League III, Titan League II, Titan League I, Legend League. Keep clan tags and canonical strings for keys, display strings for presentation.

December corroborated eight-clan rules: Champion I and Titan III/II/I each one promotion and two relegations; Legend zero promotion and two relegations. The Champion I promotion target is Titan III. Titan III → Titan II → Titan I → Legend. December six-clan Champion I had one promotion and zero relegations verified empirically; analogous January six-clan omissions and other leagues remain proposals, not verified rules. Existing December rules are not automatically activated for January. January actual rules, observed assignments, group sizes, verified race objectives remain gated on new evidence. Do not show December goals as January decisions. No January target hard-coded into Website. Existing race status and qualification fields remain authoritative when verified.

## Plain final outcome (December verified; actual production R1 stage passed)
| Clan | Final rank | Outcome | Expected next league |
|---|---:|---|---|
| BashNation | 3 | STAYED | Master III |
| Mad RaM | 2 | STAYED | Champion I |
| I Hawks | 7 | RELEGATED | Champion II |
| The Shadow Gate | 7 | RELEGATED | Master III |

These are verified December finalized standings and rule-derived transitions, not observed January assignments. Candidate adds these fields per clan inside existing schema-version-1 `clans` summary, **stage accepted; installation must be confirmed by the Core production acceptance report**. R1 preserves the three existing top-level scoring, qualification-rules and event-eligibility health flags. Null rank or league means unavailable; UNKNOWN outcome is not a failed season. When available, use final_rank, outcome, next_league_display_name; no Website calculation. Render plain complete-season statements only when rank and outcome known.

## Broadcast archive — immediate operator intake
Existing authorized private socket `/run/bnsn-archive-bridge.sock` remains read-only metadata, exact existing peer. Use `list_episodes` with optional exclusive `after`, limit 1–50, response `next_after`; `episode` for detail and revision metadata, `recognition` for per-episode occurrence paging with `offset`/ `next_offset`, and `summary` for inventory. All private, never automatic public PDF. The existing schema-2 recognition contract and earlier Core handoff remain authoritative. A genuine reviewed bundle with matching script/PDF/manifest and final video reference/hash is needed to seed first real episode. Core can directly import historical reviewed episodes with their original actual publication timestamps via the existing root-only archive commit operation after verification; the existing scheduled metadata bridge then exposes metadata without a Website release. PENDING artifacts are not published/reviewed evidence. No archive history rewritten. Existing historical unreconciled counts are 77 (73 reported aired / 3 unaired / 1 candidate) per prior production evidence. Cross-episode search, upload/quarantine, website-side mutation/retrieval, explicit public derivative approval/withdrawal are not yet authorized or implemented. Separate approval and bounded design needed; no changes to existing socket.

## Leadership and direct-read retirement
Family expansion and retiring leadership_v089.py remain Core priorities after Jan readiness and first real intake. The stage audits schema and retained observation coverage per clan without exposing member-level data. Core will reconcile coverage and field-level semantics, then deliver one scoped private leadership projection/socket for BashNation, Mad RaM, I Hawks, Shadow Gate (50-player max candidate). Unknown fields remain null; no inference of inactivity from missing evidence. Do not introduce new website DB dependencies. Existing website root direct-read job remains an unresolved migration, not a recommendation.

## Public wording
Stars is the public scoring label (total including win bonus). Existing private computational fields are not renamed; consumers should not expose their internal technical labels in public copy.

## Next coordination
Website may implement backwards-compatible display of the additive result fields when present, leave all unavailable data as unavailable, and prepare a private review of the first real broadcast bundle. Core will return production acceptance, actual wire examples when genuine data exists, and final installed contract/version after controlled deployment. No new production consumer permissions in this candidate.

### Reconciliation update
Production archive checks: 44/44 tests and actual read-only inventory passed; no genuine episode yet. Family player history coverage observed from Dec 5 through Dec 18 for Mad RaM (1,470 rows), I Hawks (1,116), and Shadow Gate (606). BashNation uses separate home-clan source (76 retained roster history rows). The family source has no home-clan rows; the home roster history has no away-clan rows. Counts are observations, not unique players or activity measurements. Scope-aware projection remains necessary.
