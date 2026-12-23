# TMS integration contract

> Phase 2 historical baseline. Read [Phase 2.1 verification](phase2.1.md) for the latest live contract and resolved limitations.

Base URL: https://d2fx6o52qv8n2b.cloudfront.net/ (public docs at `/`). All paths below are documented; authenticated response schemas are unverified. Examples are synthetic, not actual records. All authenticated calls use `Authorization: Bearer <key>`; do not log the header. The tenant-creation call is the documented key acquisition mechanism.

| Method/path | Documented query or body |
|---|---|
| POST `/v1/sandbox/tenants` | `{"name":"<sandbox name>"}` |
| GET `/v1/ndr` | `status=open` or `closed`, `page=1`, `per_page=50`; optional `awb` |
| GET `/v1/shipments/{awb}` | none; shipment status and timeline |
| POST `/v1/shipments/{awb}/reattempt` | `{"date":"YYYY-MM-DD","slot":"morning|afternoon|evening","note":"..."}` (one slot value) |
| POST `/v1/shipments/{awb}/address` | `{"line1":"...","landmark":"...","city":"...","pincode":"..."}` |
| POST `/v1/shipments/{awb}/payment-mode` | `{"mode":"prepaid"}` |
| POST `/v1/shipments/{awb}/rto` | `{"reason":"..."}` |
| POST `/v1/shipments/{awb}/opt-out` | `{}` |
| GET `/v1/pincodes/{pincode}` | none; serviceability |
| POST `/v1/webhooks` | `{"url":"..."}` |
| POST `/v1/sandbox/ndr` | `{"reason_code":"...","language":"...","customer_name":"..."}` |

`next_page: null` ends pagination. Exact envelope/field names beyond the documented `next_page` are unknown. Re-attempt dates are today through today+3 days in Asia/Kolkata, excluding Sunday; slots are morning/afternoon/evening. No exact hour ranges or slot availability are documented. Do not invent them. Revalidate date at execution, not just extraction. All writes accept `Idempotency-Key`; use the same key for retries of the same logical write.

## Client implementation

- Use HTTPX async client, explicit connect/read/write/pool timeouts, connection reuse, URL encoding, and a fixed configured base URL (no model-controlled URLs). Typed request DTOs; response adapters validated against live schemas after probes. Reject malformed/unknown critical fields rather than assuming success.
- Shared per-key limiter across API and workers: Redis atomic sliding-window (conservative target 28/minute, hard cap 30), keyed by HMAC fingerprint of the API key; count all requests including retries, polls and pincode lookups. If Redis unavailable, fail closed or use a single-worker fallback only if exclusive. Prioritize interactive writes and reconciliation over polling. Honor shared cooldown from 429 Retry-After (seconds or HTTP-date). Do not sleep while holding DB transaction locks.
- Bounded exponential backoff with full jitter for transient 5xx, timeouts and network errors; 429 respects Retry-After; 400/401/403/404/422 do not retry blindly. Handle 409 according to verified contract. Unknown write outcomes remain pending, not failed. Suggested initial retry budget: 4 attempts per processing cycle; durable delayed recovery beyond that. Use an overall request deadline and escalate unresolved operations.
- Polling is mandatory (client reports webhook drops). The seed has 50 records/page according to kickoff. Poll open NDR pages with `next_page` until null, persist progress, detect loops, deduplicate by actual event ID/version; if absent, use a verified stable composite and do not dedupe solely by AWB. Periodically reconcile closed/final statuses. Avoid unbounded full scans. If 2,000 events fit 50/page, 40 calls require more than one minute under the limit even before shipment lookups; queue and batch accordingly. This is an illustrative bound, not measured sandbox volume.
- Webhooks are optional for baseline; only enable after verifying authenticity and replay controls. If no signature is supported, treat webhook as an untrusted hint and fetch authoritative state. Polling remains fallback.

## Idempotent write protocol

1. On a confirmed proposal, create a durable operation row in the same transaction as the accepted confirmation and timeline event. Unique logical identity = tenant + NDR episode + proposal revision + action sequence. Generate a random UUID idempotency key once and store it with canonical payload hash and encrypted payload. Never reuse a key with different payload; never generate a fresh key just because a response was lost.
2. Serialize conflicting actions per shipment via DB-backed lease/fencing and transactional state checks. Claim operation; recheck opt-out, takeover, confirmation, date and current shipment eligibility. Use an outbox/lease worker so crashes can resume. Do not hold database locks over HTTP. Once a write is dispatched, takeover/STOP cannot guarantee cancellation of the in-flight remote action.
3. POST with persisted `Idempotency-Key`. On documented definitive success, record response evidence and update timeline. If response is malformed, lost, timed out or 5xx, mark `UNKNOWN` and GET shipment/timeline under the same limiter. If evidence proves this action applied, mark applied; otherwise replay only with original key while safe under verified idempotency lifetime. A coincidentally matching state alone is not proof of causation if prior identical actions exist.
4. If evidence is contradictory, key lifetime uncertain, or reconciliation cannot establish safe retry, keep pending and escalate. Never send a second logical reschedule to resolve uncertainty. Reconcile before any conflicting action. The customer sees a pending status, not a success claim.
5. For multi-action outcomes (address/payment then reattempt), each action gets its own stable key and dependency. Only execute next after predecessor confirmed; show partial success honestly. Verify whether a second action is actually needed against the sandbox and client SOP. Gold address_update and prepaid cases expect their own action; do not silently add a reschedule. TMS sends the prepaid payment link per kickoff; verify behavior, never fabricate a link.
6. On process crash after TMS success but before DB commit, recover the same ledger entry and key; reconcile. Record attempt count, masked errors, timestamps and outcome evidence. If the remote API cannot guarantee dedupe beyond retention, do not claim exactly-once delivery; prefer safety and human review.

## Exact evaluator interface (do not change)

Enabled only when `ENABLE_EVAL_HOOKS=true`; otherwise return 404. Do not require a separate ops session on these two routes when enabled, because the harness sends only the documented fields. Use HTTPS, request limits and tenant isolation; disable outside evaluation deployment.

`POST /api/eval/conversations`

Request: `{"awb":"<awb>","tms_api_key":"<key>"}`

Response: `{"conversation_id":"<opaque id>","messages":[{"text":"<opening>"}]}`

Read NDR by AWB and shipment from TMS using the provided key. Each tenant receives new AWB/NDR prefixes and fresh attempt times per pilot README; never use original archive IDs as live identifiers. Never substitute a default key or a fixture. Validate tenant/AWB and current NDR eligibility. Repeated start should reuse active episode conversation where appropriate; exact duplicate-start expectations to verify. Store credential encrypted or via secure reference, never return it. Disable request-body logging/tracing on eval endpoints.

`POST /api/eval/conversations/{id}/messages`

Request: `{"text":"<customer text>"}`

Response: `{"messages":[{"text":"<agent reply>"}]}`

Serialize turns, persist message, run agent policy, execute any confirmed TMS writes and reconciliation synchronously before returning success replies. Do not merely enqueue a write and return a success message. If remote outcome cannot be established within the bounded processing deadline, return truthful pending reply (or documented error policy after probe), keep operation durable, and escalate/reconcile. No additional mandatory request fields or extra success-response keys. Opaque conversation IDs must be unguessable; no cross-tenant access. Use the same engine as web chat. Customer message body has no client turn ID: do not globally dedupe identical text; use state/version guards and stable proposal operations to prevent double writes. Browser channel may use a client message ID separately.
