# G2 — Brand-specific policy configuration

G2 is implemented in the Phase 4 application. A trusted operations user can adjust policy for each observed tenant and brand at runtime, without changing source code or restarting the API.

## Configure

1. Start the application and sign into `/ops` using the private ADMIN_TOKEN.
2. Import NDRs from an authorized disposable TMS sandbox or create evaluator conversations.
3. Expand **Brand policy configuration**. Choose a tenant/brand pair.
4. Set tone (neutral, formal, friendly), one or more supported languages (English, Hindi, Hinglish, Tamil), default language from the selected set, and allowed recovery actions (reattempt, address correction, prepaid, RTO).
5. Save. The encrypted configuration persists in the runtime database and increments its revision. A new opening uses the configured tone and fallback language; existing conversation turns and reminders use the latest policy. Existing messages remain unchanged.

Opt-out is always allowed, cannot be disabled, and is handled before model inference. Unsupported-language or disallowed-action requests go to a human specialist; they do not create a TMS write. Menus and openings avoid advertising disabled actions. Brand settings cannot enable a refund, discount, free delivery, arbitrary tools or any other unsupported action. No model controls the policy. The operation ledger rechecks action authorization at claim; a policy change cannot reverse a previously committed or in-flight remote action, and an unauthorized recovery replay is blocked while the system attempts evidence reconciliation.

## API

- GET `/api/admin/brand-policies`: known tenant/brand combinations, effective policies, option vocabulary and unconditional STOP.
- PUT `/api/admin/brand-policies`: tenant, brand, tone, languages, default_language, allowed_actions. Rejects unrecognized brands, invalid options, duplicates and default-language mismatch; administrator authentication is required.
- GET `/api/admin/conversations/{id}`: effective brand policy for authorized operator inspection.

Default configuration is neutral, all four languages and all four recovery actions. It preserves Phase 4 behavior. Tenant and brand constitute the configuration key, so another tenant with the same brand is unaffected. This is the hackathon's trusted single global operations role, not production multi-user RBAC.

## Verification

58 automated tests with PostgreSQL 16.2 and Redis 6.2.14 passed. New cases cover validation, authorization, same-tenant and cross-tenant brand isolation, default-language fallback, formal/friendly style, safe action denial, confirmation after policy change, queued action cancellation, STOP and no-refund safeguards, and policy persistence across an actual PostgreSQL restart of the application.

Browser test: `scripts/verify_browser_phase4.py --brand-policy` saves the policy from the operations console, verifies persisted options and applies formal tone to the customer proposal. It exercises confirmation, one recovery action, operator takeover, reply, return to AI and STOP. `--live` uses a fresh disposable synthetic sandbox tenant. Neither test uses a real customer.


**Later verification (23 Dec):** G1 completed the live Gemini 3.5 Flash-Lite benchmark on the Phase 3 agent (300/300 expected outcomes, 208 real successful logical requests, one safe fallback) and measured-token cost. See [G1 live evaluation](g1-live-evaluation.md) for the current evidence; earlier pending statements are historical.
