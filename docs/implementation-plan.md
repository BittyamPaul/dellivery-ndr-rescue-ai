# Five-day implementation and submission plan

## Day 1 — discovery and reliable integration

- Completed: private pilot ZIP, brief/transcript, dataset schemas, aggregate distributions, reason/language codes and gold labels reviewed; discovery and acceptance matrix revised.
- Create public GitHub repository after unlock; initialize frontend/backend, Docker Compose, `.env.example`, ignore private data, CI and secret scanning. No credentials or raw dataset in history.
- Create disposable sandbox tenant locally, verify authenticated response contracts and idempotency behavior. Implement TMS DTOs/client, shared rate limiter, retry policy, pagination, dedupe and schema migrations.
- Exit gate: authenticated lookup and paginated ingestion pass; same-key lost-response integration test demonstrates one remote effect; discovery ≤2 pages.

## Day 2 — agent and exact evaluator

- Implement state machine, failure openings, four languages, deterministic validation, PII redaction, structured LLM adapter and safe fallback. Confirm dates/slots/address/payment/RTO; STOP, abuse/off-topic, reminders.
- Implement durable proposal/action ledger and reconciliation; exact env-gated eval routes using supplied key and same engine. Test invalid dates, pincode, duplicate confirmations and unknown writes.
- Exit gate: full evaluator round trip for all five reasons and four languages on disposable cases; confirmed TMS effects, no duplicate writes, no PII leakage in prompts/logs.

## Day 3 — channel and operations console

- Build WhatsApp-style responsive chat with opaque scoped token; live ops list/filtering, conversation view, timeline, takeover/release, metrics. Add auth and tenant scope.
- Worker for reminders, no-reply handoff, dispatch and reconciliation; crash recovery and poller. SSE or polling; test human takeover and STOP races.
- Exit gate: browser-to-TMS end-to-end demo and visible timeline; one reminder only; operator can take over; metrics match fixtures.

## Day 4 — reliability and evaluation

- Execute acceptance matrix; fault injection (post-commit lost response, 429, concurrent messages, crashes, expired dates, partial actions), privacy canaries, tenant isolation, browser tests.
- Replay all 300 labeled conversations; publish aggregate accuracy, language/reason breakdown, token usage and cost/rescue, held-out methodology and failures. Add per-brand config if core passes. Pincode serviceability and native scripts prioritized over voice.
- Exit gate: all M1–M6 and evaluator tests pass or blockers documented; no unsafe writes or duplicate effects in tests.

## Day 5 — deploy and submit

- Deploy API/worker/frontend and managed DB/Redis; HTTPS, migrations, health checks, secrets, eval flag enabled only on evaluation environment. Verify actual public eval endpoints with disposable tenant, not just localhost.
- README with setup, architecture, env vars, run/test commands, demo workflow, tradeoffs and known limitations. Record demo showing successful rescue, failure recovery, STOP and takeover. Include sanitized aggregate eval report.
- Confirm public repo created after unlock; scan history for secrets/PII; verify deployment URL, exact hooks, and submission requirements. Voice only if all mandatory gates pass.

## Proposed repository structure

```text
dellivery-ndr-rescue/
├── README.md
├── .env.example
├── .gitignore
├── docker-compose.yml
├── .github/workflows/ci.yml
├── docs/
│   ├── discovery.md
│   ├── source-status.md
│   ├── dataset-analysis.md
│   ├── eval-protocol.md
│   ├── architecture.md
│   ├── tms-contract.md
│   ├── acceptance.md
│   └── implementation-plan.md
├── db/schema.sql
├── backend/
│   ├── pyproject.toml
│   ├── alembic/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── api/{eval,chat,ops,webhooks}.py
│   │   ├── tms/{client,schemas,limiter,reconcile}.py
│   │   ├── agent/{engine,state,policy,extractor,templates,validation}.py
│   │   ├── privacy/{redact,crypto}.py
│   │   ├── ingestion/poller.py
│   │   ├── operations/{ledger,executor}.py
│   │   ├── workers/{jobs,reminders}.py
│   │   ├── db/{models,session}.py
│   │   └── metrics/service.py
│   └── tests/{unit,integration,contract}/
├── frontend/
│   ├── app/chat/[token]/page.tsx
│   ├── app/ops/page.tsx
│   ├── app/ops/shipments/[id]/page.tsx
│   ├── components/{chat,ops}/
│   ├── lib/api.ts
│   └── tests/e2e/
├── eval/{audit_pilot,replay,scoring,report}.py
├── fixtures/synthetic/
└── reports/  # sanitized aggregate reports only
```

This tree is a plan, not a claim that the implementation files exist. Only Phase 1 documents and draft SQL are delivered now.

## Environment decisions (proposed)

`TMS_BASE_URL`, `DATABASE_URL`, `REDIS_URL`, `ENABLE_EVAL_HOOKS=false`, `LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`, `DATA_ENCRYPTION_KEY` or KMS reference, `KEY_HMAC_SECRET`, `OPS_AUTH_*`, `REMINDER_DELAY_SECONDS`, `PRIVATE_PILOT_PATH`. Normal pilot tenant keys provisioned securely, evaluator key supplied per request. Never commit actual `.env` or keys. Choose provider and deployment based on available accounts, costs and quality. Use IST for business date validation and UTC timestamps for storage.

## Priority / cut line

P0: M1–M6, exact eval hooks, lost-response safety, deployed demo. P0 also includes pincode serviceability (client explicitly requires it before address writes) and Hindi/Tamil script for actual customer messages. P1: G1 evaluation and G2 config. P2: outbound voice. Dataset is available; G1 implementation and execution remain outstanding. If live API testing is unavailable, use fault-injected mock but explicitly label unverified live contracts.
