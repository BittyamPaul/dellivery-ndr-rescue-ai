# AI-assisted development record

Project owner: Bittyam Paul. The India AI Open FDE Build challenge permits AI-assisted development; the owner is responsible for the design, source review and walkthrough. This record reflects work performed with ChatGPT/Sara as of December 24, 2026; the owner should add any other AI tools, sessions, manual edits or later decisions before submission.

| Work | Assistance and validation |
|---|---|
| Phase 1 | Requirement/architecture mapping, discovery note, dataset profiling, planning. |
| Phase 2 / 2.1 | Existing Phase 2 foundation extended with TMS write-response validation, bounded recovery, per-shipment timeline, actual PostgreSQL/Redis and synthetic live sandbox tests. |
| Phase 3 | Multilingual parser and guardrails, optional Gemini/OpenAI structured adapter, 300-case offline evaluation, private test API setup with owner consent. |
| Phase 4 | Customer web chat, operations UI, scoped invite, human takeover, metrics and Chromium end-to-end tests against live synthetic sandbox. |
| G2 | Tenant/brand tone, language and action configuration and tests. |
| G1 | Verified Gemini 3.5 Flash-Lite on owner's test account, full 300 conversation evaluation, token-rate cost calculation and honest fallback reporting. |
| Bonus 3 | Optional Twilio call flow, signed callback tests, speech/DTMF safety with simulated telephony and live TMS; actual consented synthetic call verified end-to-end on December 24 after trial callback debugging and regression tests. |
| Phase 5 preparation | Deployment config, reproducibility, limited scheduler credentials, CI and updated implemented architecture. Public deployment, managed data services, evaluator and Gemini verified; final documentation prepared. |

The owner instructed the phased sequence, requested limitations be closed, authorized test-only live usage and consented to a controlled synthetic call on a verified test destination; the real call completed with one applied reattempt. Private pilot records, API keys, tokens, personal contact details and credentials must not be copied into GitHub or this log. No fictitious human work or backdated commits; repository history should reflect actual commit times.

## Owner walkthrough points
Explain TMS paging/rate limiting, state/owner transitions, confirmation revision and idempotency, cost accounting and the distinction between simulated rescues and final delivery; show the actual deployed evaluator, operations queue, recovery action and STOP. Discuss the verified trial-only voice restrictions, free hosting and distinction between observed health and continuous availability.
