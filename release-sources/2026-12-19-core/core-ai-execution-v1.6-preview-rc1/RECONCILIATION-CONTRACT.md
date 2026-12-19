# AI-EXEC-001 v1.4 reconciliation addendum (stage only)

Same proposed socket /run/bnsn-ai-execution-website.sock, UTF-8 LF 32768-byte frame, schema_version 1; same exact peer UID. No production socket exists. New operation reconcile is strictly read-only and never calls provider or reserve/finish. It shares the execution lock; BUSY may be retried same ID. No listing, SQL, arbitrary job lookup or cross-service data.

Request exact fields:
```json
{"schema_version":1,"operation":"reconcile","request_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
```

Stable request_id is the existing 32 lowercase hex job identity. No kind/input or other fields accepted. All response common fields are unchanged (contract_status stage, paid_provider_calls_authorized false). On ok=true:
- operation=reconcile, request_id, state one of NO_RETAINED_ATTEMPTS, ACCEPTED, FAILED, PENDING, NEEDS_RECONCILIATION.
- fingerprint 64 hex or null; attempt_count 0,1,2; attempts array in ascending Core row ID order.
- Each attempt: sequence 1/2, generation_id, purpose (website_article/website_article_validation_retry/website_article_rewrite/website_data_question), status accepted/failed/pending, receipt_status VERIFIED/MISSING/NOT_SETTLED, usage_status KNOWN/UNKNOWN, usage {input_tokens,output_tokens} or null, reserved_cost_usd, ledger_estimated_cost_usd, cost_basis TOKEN_ESTIMATE/RESERVATION_OR_UNKNOWN, http_status integer or null, failure_code safe enum or null (unknown -> UNCLASSIFIED).
- all_usage_known boolean (false for no rows); known_usage = sum of known attempts only, null when none known. If not all known, never display as total actual usage. ledger_estimated_cost_usd is ledger's summed estimate/reservation, nullable for no retained rows, not provider invoice.
- credit_disposition RETAIN with any row, UNKNOWN with no retained rows; **never release credit based solely on this operation**. NO_RETAINED_ATTEMPTS means no row currently retained, not proof of no past provider charge.
- correction_blocked / correction_interrupted boolean. Interrupted correction must never automatically resume. Terminal failed/no receipt requires manual reconciliation. No generation output, source facts, headlines, provider response IDs, private logs or secrets returned.

Core only exposes exact Website gateway namespace; consistent fingerprint/purpose/service and maximum 2 rows. Bad rows or receipt mismatch returns RESULT_RECONCILE, malformed request INVALID_REQUEST, lock BUSY, other failures BACKEND_UNAVAILABLE/known safe codes. Pending usage retained as unknown even if a receipt was written before settlement. Legacy failed zero/zero with no explicit receipt usage is unknown. v1.4 failed receipt retains both token fields; valid pair allows known zero/zero.

Website credit report: join local immutable request ID with this read-only response. One credit per logical job; attempts list shows all Core reservations, not another charge. Display pending/unknown and estimated/reserved amounts distinctly. Use mock fixtures only. Do not cache as final if state pending/needs reconciliation. No direct canonical DB permission.

## Actual synthetic two-attempt response

```json
{
  "schema_version": 1,
  "contract_status": "stage",
  "ok": true,
  "paid_provider_calls_authorized": false,
  "operation": "reconcile",
  "request_id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "state": "ACCEPTED",
  "fingerprint": "1cdbe222dd50ee388cbcdb31f2dffab5af71cdd992eb9d1afd0ef32fedbeeb5d",
  "attempts": [
    {
      "sequence": 1,
      "generation_id": 1,
      "purpose": "website_article",
      "status": "failed",
      "receipt_status": "VERIFIED",
      "usage_status": "KNOWN",
      "usage": {
        "input_tokens": 500,
        "output_tokens": 100
      },
      "reserved_cost_usd": 0.05,
      "ledger_estimated_cost_usd": 0.001,
      "cost_basis": "TOKEN_ESTIMATE",
      "http_status": null,
      "failure_code": "VALIDATION_FAILED"
    },
    {
      "sequence": 2,
      "generation_id": 2,
      "purpose": "website_article_validation_retry",
      "status": "accepted",
      "receipt_status": "VERIFIED",
      "usage_status": "KNOWN",
      "usage": {
        "input_tokens": 500,
        "output_tokens": 100
      },
      "reserved_cost_usd": 0.05,
      "ledger_estimated_cost_usd": 0.001,
      "cost_basis": "TOKEN_ESTIMATE",
      "http_status": null,
      "failure_code": null
    }
  ],
  "attempt_count": 2,
  "all_usage_known": true,
  "known_usage": {
    "input_tokens": 1000,
    "output_tokens": 200
  },
  "ledger_estimated_cost_usd": 0.002,
  "credit_disposition": "RETAIN",
  "correction_blocked": false,
  "correction_interrupted": false
}
```
