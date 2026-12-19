# Core → Website: v1.5 Ask the Data capacity contract (candidate)

Update mock adapter only:
- kind=question input JSON cap 48,000 UTF-8 bytes.
- request wire frame 65,536 bytes inclusive LF; response remains 32,768 bytes.
- article/rewrite limits unchanged (24,000 input; facts 10,000/14,000).
- depth 8, lists 300, object 100 keys, max key/string lengths and other contract rules unchanged.
- Stable IDs, frozen inputs, reconciliation, credit disposition and error codes unchanged.
- Core serializes question provider input compactly without dropping evidence and preserves 1400 output limit, existing provider/model/budget/reservation checks.
- No paid calls, production activation or cutover. Stage-only adapter; no new provider spending authorization. Do not trim source facts or modify budget settings to force acceptance. REQUEST_BUDGET remains a valid, pre-dispatch rejection.
