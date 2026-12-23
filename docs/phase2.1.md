# Phase 2.1 — Backend reliability and compliance verification

Date: 23 December 2026. This is a tested update to the Phase 2 package, not a final challenge submission. The original ZIP is unchanged.

## Before versus after

| Phase 2 limitation | Phase 2.1 outcome |
|---|---|
| TMS DNS/access failure | Resolved in the test environment. Authenticated tenant creation (201), live pagination (200), shipment read and pincode checks verified. |
| Unverified response schemas and write-back | Reschedule, address update, prepaid, RTO and opt-out executed through the evaluator on freshly generated synthetic NDRs. Response adapters now confirm the exact AWB and action-specific result rather than accepting arbitrary nonempty JSON. |
| Ambiguous successful writes / duplicate reschedules | PASS: same idempotency key replay yielded one remote timeline mutation; repeat after 125 seconds also yielded one mutation. Actual evaluator flow deliberately discarded the first successful remote response; the retry used the same key, one operation was APPLIED, a duplicate confirmation caused no write. |
| PostgreSQL and Redis integration untested | PASS: PostgreSQL 16.2 + Redis 7.4.2, actual transaction/concurrency/restart and distributed 28/minute cap/shared cooldown; Redis 6.2.14 also passed. Actual Uvicorn and polling worker processes ran with both services and ingested real sandbox NDRs. Exact Docker Compose image build/startup remains untested. |
| Exact automated hooks only locally tested | PASS: both exact response structures exercised through the app against a live synthetic shipment; confirmed outcome before success. Not all hidden evaluator scenarios were exercised. |
| Timeline was episode-scoped; incomplete agent events | Fixed: timeline aggregates all episodes of the same tenant/AWB fingerprint, includes agent message events, imports and deduplicates observed TMS events, and masks remote details; regression-tested. |
| Privacy/credential storage | Regression-tested: raw synthetic phone, key and AWB absent from SQLite bytes; encrypted conversation/event/action storage; sanitized validation responses and HTTP client URL log suppression. LLM prompt privacy still needs Phase 3 verification. |
| Unbuilt LLM agent, UI, public GitHub/deployment | Still outstanding by design. These are subsequent phases or release work, not backend infrastructure defects. |

## Test evidence

- Original 19 tests reproduced.
- Updated suite: 25 regression tests passed; two opt-in infrastructure tests skipped in the default SQLite run.
- Final full suite with actual PostgreSQL 16.2 and Redis 7.4.2: **27 tests passed**, no skipped tests. Earlier Redis 6.2.14 integration also passed.
- Separate live evaluator fault-injection integration: PASS. Live evaluator address, prepaid, RTO and opt-out, plus two real pages with distinct NDR IDs: PASS. Live TMS can return random HTTP 500s; the verification scripts use bounded read retries.
- Actual Uvicorn startup and scheduler poll into PostgreSQL: PASS. Readiness now checks both database and limiter; worker internal requests do not use external proxies. STOP can write through while an uncertain reschedule is pending, and the reschedule cannot be replayed after customer opt-out or takeover. Regression-tested.
- Live same-key replay at 125 seconds: PASS; keep the existing conservative 120-second replay window. No documented lifetime guarantee exists; do not extend the window based on one sample. Outside the window, escalate rather than blindly replay.
- The sandbox's observed NDR envelope is `data, page, per_page, total, next_page`; shipment reads include `awb, status, next_attempt, address, payment_mode, opted_out, timeline`. Timeline entries have `at, event, detail` and do not expose an operation key, so matching remote state alone must not prove causation.
- Verified reschedule status `REATTEMPT_SCHEDULED` with matching date/slot; corrected address includes all submitted fields; prepaid is `PREPAID_PENDING` with a payment link, not payment completed; RTO is `RTO_CONFIRMED`; opt-out is `opted_out: true`.
- Live valid/unserviceable and serviceable fixture pincode responses observed. Real server 429 behavior was not forced; 429 Retry-After and 5xx are covered by synthetic tests. No load test exceeded the service's cap.

## Reproduce

From repository root, with a generated private .env and installed backend dependencies:

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q -rs
cd ..
docker compose -f compose.phase21-test.yaml up -d --wait
# Load POSTGRES_PASSWORD from your private .env; do not paste or commit the password.
$env:TEST_DATABASE_URL = "postgresql+psycopg://ndrtest:<private-password>@127.0.0.1:15432/ndrtest"
$env:TEST_REDIS_URL = "redis://127.0.0.1:16379/0"
cd backend
..\.venv\Scripts\python.exe -m pytest -q tests/test_real_infra.py
cd ..
docker compose -f compose.phase21-test.yaml down
```

Use your own disposable sandbox key in the process environment (never real customer credentials) then run `python scripts/verify_live_phase21.py` and `python scripts/verify_live_actions_phase21.py`. Without a key, each script attempts to create a disposable tenant. It creates a fresh synthetic NDR, forces the loss of one successful write response, checks exact hooks, remote state and duplicate handling, and prints no customer data or secrets. Random sandbox failures can make any live attempt inconclusive; investigate before rerunning. Do not run production writes.

## Remaining release gates

1. Verify the exact API/worker Docker Compose image build and startup, plus deployment with HTTPS and production secrets. Add migration management and robust cross-worker recovery/closed-NDR reconciliation; the runtime schema is still a subset of the Phase 1 design.
2. Run broader real sandbox fault cases, including transient 429 behavior and operation recovery across service restart. The observed 125-second replay is evidence, not a contractual retention guarantee.
3. Phase 3: replace deterministic smoke policy with multilingual LLM extraction, validated structured actions, confirmation/negation/correction, abuse/refusal, tenant safety, PII masking before LLM calls, and 300-conversation evaluation.
4. Phase 4: customer chat and ops console with filters, takeover, full timeline and metrics; no live customer messaging currently.
5. Publish a freshly created public repository after auditing it for PII and secrets, deploy publicly, enable the evaluator flag for the evaluation deployment, run the final acceptance suite and document the demo.

**Decision:** Core backend blockers are sufficiently resolved to start Phase 3, while carrying the remaining release gates forward. No claim of zero limitations, production readiness or hidden-test success.
