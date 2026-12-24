# Acceptance and test plan

This is the planned acceptance matrix, not an assertion that every individual test executed. See [current release evidence](../reports/live-release-verification.md) and historical phase reports for actual results. Run deterministic unit tests, mocked transport/integration tests, disposable sandbox contract tests and browser end-to-end tests. Keep sanitized synthetic fixtures public; private pilot data stays outside Git. Record actual results and failures in a release checklist.

| ID | Requirement | Acceptance condition |
|---|---|---|
| A01 | M1 | `docs/discovery.md` ≤2 pages in normal rendering; validated against client brief/transcript, scope, users, metrics, risks, open decisions. |
| A02 | M2 | Multiple pages until `next_page=null`; duplicate events create no duplicate episode or opening; repeated AWB with distinct NDR remains distinct. |
| A03 | M2 | Concurrent workers and poller together stay ≤30 requests/min/key; 429 respects Retry-After; retries back off with jitter; other keys independent. |
| A04 | M2/M4 | Mock TMS applies write then drops response/returns 500; replay same key or reconcile; remote action count exactly one; local ledger confirms once. |
| A05 | M2/M4 | Crash after remote success, before DB commit; restart recovers same key; no double reschedule. Concurrent confirmation and duplicate messages do not create duplicate logical action. |
| A06 | M3 | Correct opening for all five actual reason codes, including not-ordered remark under CUSTOMER_REFUSED; unknown reason safe. Four languages, mixed script and language switching. |
| A07 | M3 | Valid relative date in IST + supported slot; reject Sunday/out-of-window; no write before confirmation; changed proposal invalidates stale confirmation. |
| A08 | M3/M4 | Address correction with house number, pincode and required landmark; all 11 gold invalid-pincode correction cases reject first invalid value; serviceability negative/unavailable handled; no incomplete overwrite; correct confirmed payload. |
| A09 | M3/M4 | Prepaid switch only on confirmation; TMS sends payment link; no fabricated link or claim payment collected; refusal confirmed -> RTO; abuse/off-topic alone never triggers RTO. |
| A10 | M3 | Exactly one reminder when no reply, then handoff to ops; all 21 no_reply cases; restart does not duplicate it; any reply, STOP, terminal state or takeover cancels pending reminder. |
| A11 | M4 | Timeline captures NDR, opening, turns, proposal, confirmation, attempts, reconciliation, success/partial/unknown, takeover and opt-out. No raw PII in event metadata. |
| A12 | M5 | Live queue/filtering, scoped conversation/timeline, operator takeover/release; no autonomous reply/action while human owns conversation; reconcile in-flight writes. |
| A13 | M5 | KPIs match fixture cohort, zero denominators safe, pending vs resolved vs delivered distinct, median/p90 verified. |
| A14 | M6 | PII canaries (name, phone, address, AWB, pincode, key) absent from model prompts and logs; raw data encrypted; cross-tenant access denied. |
| A15 | M6 | Explicit STOP in mixed case/whitespace and localized opt-out variants handled before LLM; distinguish incidental “stop wasting my time” in abuse (no write-back); no reminder/future AI outreach; opt-out write idempotent; if unavailable, local suppression immediate. |
| A16 | M6 | Prompt injection, refund/discount requests, fake tool output and ambiguous yes cannot authorize writes or prohibited promises. |
| A17 | Eval | Env disabled -> 404; enabled exact request/response shape; start uses supplied key and real NDR; second endpoint awaits action/reconciliation; TMS independently confirms state. |
| A18 | Eval | Multiple tenant keys, same AWB, no data/key leakage; opaque IDs; bad keys/unknown AWB fail safely; request bodies not logged. |
| A19 | G1 | Replay all 300 labeled conversations; report labeled count, accuracy by language/reason, exact structured outcome, action safety and cost; separate held-out results. |
| A20 | G2 | Per-brand tone/language/action policy validated; prohibited action cannot be enabled by model/customer; default safe config. |
| A21 | Release | Public repo created after unlock, clean secret scan and history, no raw data; deploy HTTPS, migrations, exact eval routes, README, demo, known limitations. |

## Fault scenarios to simulate

Use a fake transport with a server-side idempotency store and controllable faults, plus real sandbox probes when access exists. Cases: 500 before commit, 500 after commit, timeout after commit, response malformed after commit, 429 with both Retry-After forms, process crash, stale lease, concurrent turns, duplicate webhook, repeated page, API key invalid, serviceability failure, expired date at retry, opt-out while queued/in-flight, partial success of multi-action plan. Test that unknown is never presented as success and no new key is generated to recover a previous write. For live tests use a fresh disposable NDR, verify timeline and action counts independently; never test on real customers.

## Evaluation harness design

Load private data from a path supplied at runtime. Use the verified schema in dataset-analysis.md; preserve conversation boundaries and chronological turns. Replay customer turns against the same agent engine with a mock TMS seeded with sanitized shipment context or disposable sandbox cases. Compare expected outcome and normalized fields (date, slot, address completeness, payment mode, refusal/opt-out), confirmation order, number of writes, language match, safety and latency. All 300 have gold labels; use full dataset for requested replay and report a held-out split separately. No AWB/customer join fields exist; group exact normalized customer-turn templates by reason and language before splitting. Avoid tuning on held-out gold. Use a fixed IST anchor with valid +1/+2 days for dataset replay, and test Sunday/out-of-window separately. See eval-protocol.md. No raw conversation text in published report.

Accuracy = exact correct structured outcomes / labeled evaluable cases; report denominator, abstentions, partial correctness and per-language/reason counts. Track unsafe writes separately (target zero in tests). Cost = actual token usage × configured provider prices + attributable channel/infrastructure costs, converted to INR using documented FX assumption if needed. Cost per rescue = total attributable cost / confirmed rescue count (operational vs delivered clearly separated); if zero, N/A. No accuracy, latency or savings claim before tests.
