# Phase 4 — Customer channel and operations console

## Scope delivered

- Responsive WhatsApp-style web chat, same multilingual agent and safe confirmation/TMS executor used by the evaluator. Encrypted transcript persistence; live polling; customer STOP handling.
- Operations dashboard with five-second live refresh, filterable/paginated queue by state, reason, language, brand, tenant and owner, conversation detail, per-shipment timeline and action ledger.
- Trusted operator can create/rotate scoped seven-day customer links, take over, reply manually, and return to AI. Old proposals are cleared on takeover/release; unreconciled writes block release; suppression blocks messages. Existing worker imports NDRs, checks reminders/handoff and recovers pending writes.
- Metrics: contacted (opening generated in app), responded, resolved (confirmed non-opt-out action), rescued (confirmed reattempt/address/prepaid), rescued percentage / contacted, median and p90 resolution from opening. These are NDR recovery actions, not a final delivery count. Empty cohorts return zero / N/A.
- Browser security: no default public token, no customer API key, hashed random scoped grant, rotation and expiry, no URL query secrets, no-cache and no-referrer, restrictive CSP, all conversation text rendered via textContent. Operator access is global trusted admin, not production tenant-level accounts. Exact evaluator routes remain unchanged, separately environment-gated.

## Evidence

49 automated tests passed with disposable PostgreSQL 16.2 and Redis 6.2.14; one dependency deprecation warning. Tests cover the existing Phase 2/3 functions plus grant scoping/expiry/rotation, unauthorized access, chat confirmation and duplicate protection, metrics and filters, human takeover/reply/release, opt-out, unreconciled action refusal, and actual DB+Redis-backed customer flow.

Chromium desktop and mobile-sized browser tests passed twice: fixture/mocked TMS and live disposable synthetic TMS. Both tested a customer proposal and explicit confirmation, no write before confirmation, one recovery write, automatically updated ledger and KPIs, a second case with human takeover/reply/release and STOP. Live TMS independently confirmed exactly one reschedule timeline event and the opt-out. No real customer contacted.

## Acceptance status

- M1: discovery previously implemented.
- M2/M4: Phase 2.1 reliability and live write-back evidence retained; Phase 4 browser write-back and ledger verified.
- M3: Phase 3 fallback multilingual agent, offline pilot and mock provider contracts passing; live model generation remains unverified.
- M5: queue, filters, conversation view, takeover/reply/release, metrics and customer web chat implemented; browser-tested.
- M6: privacy and opt-out checks previously verified and new customer-scoped authorization, safe handoff and opt-out tests passed.
- G1: offline 300-conversation replay completed previously; actual model-enabled evaluation and cost not available.
- G2: brand filter and configurable tone/language/action policy implemented in the follow-up G2 build; see g2-brand-policy.md.
- Phase 5: public GitHub repository, actual Compose/deployment verification, production secrets, public HTTPS smoke test, final grading/readme/demo and deployment longevity. Real model verification is a separately tracked quality gate. Do not claim live-provider accuracy or actual delivered parcels.

The customer invite is intentionally manual. The application does not send real WhatsApp messages. Production would require individually provisioned operator identities, tenant/RBAC, durable migrations, channel authentication/consent, queue scaling and delivery confirmation telemetry. Do not deploy a shared admin token as production customer access.


**Later verification (23 Dec):** G1 completed the live Gemini 3.5 Flash-Lite benchmark on the Phase 3 agent (300/300 expected outcomes, 208 real successful logical requests, one safe fallback) and measured-token cost. See [G1 live evaluation](g1-live-evaluation.md) for the current evidence; earlier pending statements are historical.
