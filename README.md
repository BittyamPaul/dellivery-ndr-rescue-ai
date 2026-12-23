# Dellivery NDR Rescue AI

**Multilingual AI-assisted recovery for failed deliveries.**

[![CI](https://github.com/BittyamPaul/dellivery-ndr-rescue-ai/actions/workflows/ci.yaml/badge.svg)](https://github.com/BittyamPaul/dellivery-ndr-rescue-ai/actions/workflows/ci.yaml)

[Architecture](ARCHITECTURE.md) · [Quick start](#quick-start-windows-powershell) · [Live evaluation](docs/g1-live-evaluation.md) · [Deployment](docs/phase5-deployment.md) · [AI usage](AI_USAGE.md)

## Overview

A failed delivery is an opportunity to recover a shipment, not just close a ticket. NDR Rescue AI turns non-delivery reports into secure, multilingual customer conversations and actionable operations workflows, with explicit customer confirmation before any TMS write.

| Capability | Implementation |
| --- | --- |
| Customer experience | Responsive, WhatsApp-style web chat in English, Hindi, Hinglish and Tamil |
| Recovery actions | Reschedule, correct address, prepaid, return and opt-out |
| Operations | Live queue, filters, timeline, KPIs, human takeover and brand policies |
| Reliability | Redis rate limiting, durable write ledger, idempotent recovery and bounded retries |
| Privacy | Encrypted sensitive records, masked views, scoped chat links and unconditional STOP |
| Voice bonus | Consent-gated outbound voice flow; simulated telephony verified, real dial-out pending |

## Verified results

| Check | Result |
| --- | --- |
| Automated tests | **75/75 passed**, including real PostgreSQL and Redis |
| Offline pilot evaluation | **300/300 expected outcomes** |
| Model-enabled pilot evaluation | **300/300 expected outcomes**; 208 of 209 logical Gemini requests succeeded, 1 safe fallback |
| Paid-rate equivalent | **INR 1.51** for the measured benchmark, not an inspected invoice |
| Live sandbox | Browser-to-TMS reschedule, explicit confirmation, exactly one write |
| Deployment | Local app verified; public HTTPS and Docker CI acceptance pending |

Results are from synthetic/pilot and sandbox tests, not actual customer deliveries. See [release evidence](reports/phase5-readiness.txt) and [acceptance checklist](docs/acceptance.md).

## System architecture

```mermaid
flowchart LR
    C[Customer chat] --> A[FastAPI]
    O[Operations console] --> A
    J[Evaluator] --> A
    A --> S[Multilingual state machine]
    S <--> L[Advisory LLM]
    S --> E[Validated action executor]
    E --> R[(Redis rate limiter)]
    E --> T[TMS sandbox]
    A <--> D[(PostgreSQL)]
    E --> D
```

The LLM provides advisory classification only; deterministic safety checks govern every business write. Read the [architecture](ARCHITECTURE.md) for state, security, recovery and deployment design.

## Evaluation and implementation notes

The live model-enabled replay used Gemini 3.5 Flash-Lite with 35,274 input and 2,270 output tokens, and one safe local fallback. The offline replay and default brand-policy regression also passed. See [G1 evaluation](docs/g1-live-evaluation.md), [G2 brand policies](docs/g2-brand-policy.md), [voice bonus](docs/bonus-voice.md) and [Phase 4 verification](docs/phase4.md).

## Quick start (Windows PowerShell)

From the extracted repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe scripts\init_env.py
```

Edit `.env` privately: set `ENABLE_EVAL_HOOKS=true` only for the evaluation environment; optionally set `TMS_API_KEY` to your own sandbox key for the poll worker. Do not paste keys into GitHub or chat. The script generates encryption/fingerprint/admin secrets; preserve them securely across restarts. Then:

```powershell
.\.venv\Scripts\python.exe scripts\run_local.py
```

In a second terminal, `Invoke-RestMethod http://127.0.0.1:8000/healthz` checks startup. This runs one API process with SQLite and a local limiter. The local runner does not automatically launch the scheduler; the operations console provides manual reminder and recovery checks for local demos. For tests (no sandbox key required):

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q
```

Linux/macOS: substitute `.venv/bin/python` for `.\.venv\Scripts\python.exe` and use forward slashes. To start the PostgreSQL + Redis + API + scheduler configuration, install Docker, generate `.env` as above, then `docker compose up --build`. Docker binds the API to localhost. The Compose configuration itself has not been executed. PostgreSQL 16.2 and Redis 7.4.2 passed real integration checks using disposable local servers (Redis 6.2.14 also passed). The same API and scheduler processes ran with those services. The exact Docker Compose image build/startup remains a release check. Do not use local limiter mode with multiple workers or replicas.

## Sandbox contract check

`python scripts/probe_tms.py` creates a disposable sandbox tenant if `TMS_API_KEY` is not set in the process environment. It prints field names and record count only. It does not save the new key. For an existing tenant, export its key privately before running. The API docs are at https://d2fx6o52qv8n2b.cloudfront.net/. Phase 2.1 resolved the network blocker in this environment and verified live response envelopes, all five write types, prepaid-link presence, and one same-key replay after 125 seconds. The TMS timeline does not expose idempotency keys in the observed response; ambiguous outcomes continue to use same-key replay and fail closed when the configured window expires. Run `python scripts/verify_live_phase21.py` and `python scripts/verify_live_actions_phase21.py` with your own disposable sandbox key in `TMS_API_KEY` to reproduce the evaluator tests. Without a key, the scripts attempt to create an isolated sandbox tenant. They never print credentials or customer fields. Never use a production TMS.

## Exact evaluator API

`POST /api/eval/conversations` — `{"awb":"<live sandbox AWB>","tms_api_key":"<your key>"}` → `{"conversation_id":"...","messages":[{"text":"..."}]}`.

`POST /api/eval/conversations/{id}/messages` — `{"text":"..."}` → `{"messages":[{"text":"..."}]}`.

Both are disabled by default. The evaluator uses its own tenant key, not a shared fallback. The multilingual state machine asks for explicit confirmation and waits for a bounded TMS write/reconciliation. Free-form or pipe-delimited addresses, pincode corrections and incremental schedule collection are handled locally. Configure an optional LLM for privacy-preserving intent classification; the model never writes to TMS or receives raw customer details. Do not use real customer data.

## Enable the GenAI provider

The default `LLM_PROVIDER=none` uses the tested deterministic multilingual engine, with no model API usage. To enable the advisory LLM, privately edit your local `.env`:

```dotenv
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
GEMINI_API_KEY=<your private API key>
LLM_TIMEOUT_SECONDS=12
```

Or use `LLM_PROVIDER=openai`, an eligible structured-output model ID and `OPENAI_API_KEY`. Never publish or paste credentials into chat. Provider subscriptions are separate from API availability and billing. Set the same variables in the process environment to run `python scripts/probe_llm.py` (one billable-capable synthetic test). For an explicitly opted-in model-backed pilot evaluation, add `--llm` to the command below; check API usage and rate limits first. The default replay is offline.

```powershell
.\.venv\Scripts\python.exe eval/run_phase3.py "<private-pilot-pack.zip>" --output reports\local-phase3-eval.json
```

See [G1 live evaluation](docs/g1-live-evaluation.md) for the bounded retry/cost runner and observed cost. No raw gold/customer records are passed to the model. Keep the original private pilot ZIP outside the public repo. Outputs are aggregate only.

## Try the end-to-end web application

1. Open http://127.0.0.1:8000/ops in Chrome.
2. Enter the private `ADMIN_TOKEN` from your local `.env` (the token is generated by `scripts/init_env.py`). No public default password.
3. Expand **Sandbox intake and maintenance**, enter a disposable sandbox TMS key, and click **Import NDR queue**. Alternatively, an evaluator-started conversation appears on the dashboard. Never use a production key.
4. Select a conversation, then **Issue customer link** and **Open chat**. The customer token is random, limited to that conversation, and expires after seven days. Issuing a new link invalidates the old one.
5. Chat with the rescue assistant, confirm a proposed action, and inspect the updated conversation, shipment timeline, write ledger and KPI. The dashboard refreshes every five seconds.
6. For an open case, click **Take over**, reply as a human, and **Return to AI** after unresolved operations are reconciled. STOP suppresses further outreach, including human replies. No real WhatsApp integration or automatic outbound messages are sent.

For an isolated repeatable browser test:

```bash
python -m pip install playwright
# Set CHROMIUM_PATH to the installed Chromium executable (default /usr/bin/chromium).
python scripts/verify_browser_phase4.py
# Explicit opt-in: creates fresh synthetic shipments in a disposable sandbox tenant.
python scripts/verify_browser_phase4.py --brand-policy --live
```

Use the **Brand policy configuration** panel to customize tone, languages and allowed recovery actions for a selected tenant/brand. STOP is never disabled.

## Admin routes

All `/api/admin/*` routes require `Authorization: Bearer <ADMIN_TOKEN>`. The single admin token is a global operator token, not production tenant RBAC.

| Route | Purpose |
|---|---|
| POST `/api/admin/poll` | `{"tms_api_key":"...","max_pages":2}`; ingest open NDRs and persist cursor |
| POST `/api/admin/recover` | Resume queued, unknown or expired-lease operations |
| POST `/api/admin/reminders` | Create one reminder and later assign no-reply cases to human |
| GET `/api/admin/conversations` | Masked queue with state, reason, language, brand, tenant, owner filters and pagination |
| GET / PUT `/api/admin/brand-policies` | Read and save validated tenant/brand runtime configuration |
| GET `/api/admin/metrics` | Cohort counts and recovery / resolution-time metrics |
| GET `/api/admin/conversations/{id}` | Authorized conversation and write ledger |
| POST `/api/admin/conversations/{id}/invite` | Issue or rotate a time-limited customer token |
| POST `/api/admin/conversations/{id}/reply` | Human reply only during active takeover |
| POST `/api/admin/conversations/{id}/release` | Return to AI with fresh proposal; deny unresolved writes |
| GET `/api/admin/conversations/{id}/timeline` | Per-shipment event history across NDR episodes |
| POST `/api/admin/conversations/{id}/takeover` | Suspend autonomous actions |
| GET `/api/admin/llm-usage` | Aggregate provider calls, tokens, latency and statuses (no text) |

`python -m app.worker` (from `backend`, with `ADMIN_TOKEN`, optional `TMS_API_KEY` and `INTERNAL_API_URL` exported) invokes these routes periodically. Run one scheduler. No actual WhatsApp messages are sent; the integrated web chat fetches its persisted conversation with a scoped bearer token. GET `/api/chat` and POST `/api/chat/messages` are customer-token authenticated.

## Repository layout

```
backend/app/        FastAPI, TMS client, policy, storage, executor, scheduler
backend/tests/      Synthetic integration and fault-injection tests
backend/Dockerfile  API container
compose.yaml        Local PostgreSQL and Redis configuration
scripts/            Secret initialization, local runner, sandbox probe
docs/               Phase 1 discovery, architecture, contracts, Phase 2 notes
db/schema.sql       Phase 1 proposed target schema (not applied by runtime)
eval/               Phase 1 private dataset audit script
reports/            Aggregate profile and Phase 2/2.1 test evidence
```

The SQLAlchemy runtime schema is a smaller implementation subset with `runtime_` table names, automatically created on startup. The Phase 1 SQL schema remains a design reference; do not apply it as the runtime migration. Phase 4 adds grant and brand policy tables via metadata.create_all; migrations, production multi-user tenant RBAC, final delivery/outcome tracking and production-grade event management remain release or future work. Current operations access is a trusted single global administrator; do not give this secret to customers.

## Deployment (Phase 5)

See [deployment plan](docs/phase5-deployment.md), [implemented architecture](ARCHITECTURE.md) and [AI-assisted development log](AI_USAGE.md). The release candidate includes a Render blueprint, a single container binding `PORT`, GitHub CI and an optional narrow authenticated maintenance endpoint. The default Render free plan may sleep; use an owner-approved always-on plan if evaluation or voice callback latency is unacceptable. Use durable external PostgreSQL and Redis; do not use SQLite or an expiring 30-day database on the publicly hosted app.

The public source repository is on GitHub; public HTTPS deployment and final acceptance are pending. Actual judge credentials must be provided privately to authorized judges, not committed. For local testing, run `scripts/init_env.py`, then use the generated `ADMIN_TOKEN` from your private .env at `/ops`; the evaluator supplies its own sandbox key to the exact env-gated API, and the admin issues a scoped customer link. The global admin token must not be exposed publicly.

### Public GitHub setup

For a fresh local clone, use:

```bash
git clone https://github.com/BittyamPaul/dellivery-ndr-rescue-ai.git
cd dellivery-ndr-rescue-ai
```

Inspect staged files before committing; `.env`, private pilot ZIP/JSONL, databases and caches must not be included. This package contains no raw pilot dataset or credentials. Use the published repository as the source of truth for subsequent release changes.

See [Phase 2.1 verification and remaining gaps](docs/phase2.1.md), [Phase 2 historical implementation notes](docs/phase2.md), [discovery](docs/discovery.md), [TMS contract](docs/tms-contract.md), and [test output](reports/phase2-test-results.txt).
