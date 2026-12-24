# Dellivery NDR Rescue AI

**Recover failed deliveries through safe, multilingual AI conversations.**

[![Backend CI](https://github.com/BittyamPaul/dellivery-ndr-rescue-ai/actions/workflows/ci.yaml/badge.svg)](https://github.com/BittyamPaul/dellivery-ndr-rescue-ai/actions/workflows/ci.yaml)

[Live solution](https://dellivery-ndr-rescue-ai.onrender.com/) | [Operations console](https://dellivery-ndr-rescue-ai.onrender.com/ops) | [Health check](https://dellivery-ndr-rescue-ai.onrender.com/healthz) | [Architecture](ARCHITECTURE.md) | [Release evidence](reports/live-release-verification.md)

## Problem and solution

A non-delivery report (NDR) should start a recovery conversation, not end a delivery. NDR Rescue AI ingests failed deliveries from the challenge TMS sandbox, assists customers in English, Hindi, Hinglish and Tamil, and converts confirmed requests into safe, auditable actions. Operators can intervene and track recovery outcomes in one console.

The AI proposes and classifies; deterministic policies validate, request explicit confirmation and execute. A model response is never authority to write to TMS.

## What is implemented

| Area | Capability |
| --- | --- |
| Intake | Paginated NDR ingestion, deduplication, tenant isolation, recovery queue |
| Customer journey | WhatsApp-style multilingual web chat, reschedule, address correction, prepaid request, return, STOP |
| Safe execution | Pincode/serviceability, date and slot validation, exact proposal confirmation, durable idempotency, bounded retries |
| Operations | Masked queue, filters, timelines, KPIs, reminders, human takeover and release |
| G1 | Advisory Gemini integration, deterministic fallback and measured evaluation cost |
| G2 | Validated per-tenant/brand tone, language and allowed-action policies |
| Bonuses | Pincode check; Hindi/Tamil script replies; consent-gated outbound Twilio test call for no-reply cases |

## Verified results

| Evidence | Result |
| --- | --- |
| Public deployment | HTTPS app, health check, public evaluator on Render with PostgreSQL and Redis |
| Pilot benchmark | 300/300 expected outcomes offline and in model-enabled Phase 3 replay |
| Gemini | 208/209 logical requests succeeded; one safe fallback; deployed model request verified |
| Measured model cost | INR 1.51 paid-rate equivalent, not an invoice |
| Live sandbox web flow | Reschedule, exactly one write, duplicate protection, STOP suppression |
| Live Twilio test (24 Dec 2026) | Completed real call, keypad consent, spoken delivery request, final confirmation, one REATTEMPT APPLIED, case RESOLVED on free trial |
| Latest automated regression | 75 passed, 6 skipped (separate disposable PostgreSQL/Redis test URLs not configured) |

These are synthetic/pilot and sandbox results, not real customer deliveries, held-out model accuracy or guaranteed uptime. Earlier release tests exercised actual disposable PostgreSQL/Redis. See [evidence](reports/live-release-verification.md), [G1](docs/g1-live-evaluation.md), [G2](docs/g2-brand-policy.md) and [voice](docs/bonus-voice.md).

## System at a glance

```mermaid
flowchart LR
    C[Customer web chat] --> A[FastAPI]
    O[Operations console] --> A
    J[Judge evaluator] --> A
    V[Twilio test callbacks] --> A
    A --> S[Multilingual state machine]
    S <--> L[Advisory Gemini]
    S --> E[Confirmed action executor]
    E --> R[(Redis rate limit)]
    E --> T[TMS sandbox]
    A <--> D[(PostgreSQL)]
    E <--> D
```

## Try the live solution

1. Open the [live app](https://dellivery-ndr-rescue-ai.onrender.com/) or [operations console](https://dellivery-ndr-rescue-ai.onrender.com/ops). Free hosting may require a cold start.
2. The evaluator uses its own isolated TMS sandbox key. The operations console requires a private admin token; customers use scoped expiring invites issued by operators. There is no public default password.
3. Import a synthetic NDR, issue a customer link, request a date/slot, confirm the proposal and inspect the applied ledger entry. Repeat on another synthetic case to demonstrate STOP.
4. In the optional voice demo, an operator selects an eligible synthetic case and an expressly consenting, verified, allowlisted recipient. Initial consent and exact proposal confirmation are required by keypad. No real WhatsApp messages or automatic real customer calls are sent.

### Exact evaluator API

| Method and path | Request body | Response |
| --- | --- | --- |
| POST /api/eval/conversations | {"awb":"<sandbox AWB>","tms_api_key":"<your sandbox key>"} | {"conversation_id":"...","messages":[{"text":"..."}]} |
| POST /api/eval/conversations/{id}/messages | {"text":"..."} | {"messages":[{"text":"..."}]} |

Enabled only in the isolated challenge environment or explicit evaluator configuration; supplied key selects the sandbox tenant. Never use real customer data. See [TMS contract](docs/tms-contract.md).

## Quick start (Windows PowerShell)

```powershell
git clone https://github.com/BittyamPaul/dellivery-ndr-rescue-ai.git
cd dellivery-ndr-rescue-ai
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe scripts\init_env.py
.\.venv\Scripts\python.exe scripts\run_local.py
```

Open http://127.0.0.1:8000/ops using the generated private ADMIN_TOKEN in .env. Health: http://127.0.0.1:8000/healthz. Local development uses SQLite and a local limiter; use managed PostgreSQL and shared Redis for deployed operation. On Linux/macOS use .venv/bin/python and forward slashes. Docker Compose: initialize .env, then docker compose up --build; exact local Compose build/run not independently verified.

### Private configuration

Use .env.example; keep .env, credentials, contact numbers and pilot data outside Git.

| Environment variable | Purpose |
| --- | --- |
| DATA_ENCRYPTION_KEY, FINGERPRINT_KEY, ADMIN_TOKEN | Generated encryption, identity and operator secrets |
| DATABASE_URL, REDIS_URL | Durable PostgreSQL and shared TLS Redis |
| ENABLE_EVAL_HOOKS | true only for isolated evaluator |
| TMS_API_KEY | Optional disposable sandbox maintenance key |
| LLM_PROVIDER, LLM_MODEL, GEMINI_API_KEY | gemini / gemini-3.5-flash-lite, or none for offline |
| VOICE_ENABLED, VOICE_TRIAL_MODE | Off by default; enable for controlled tests only |
| TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER, VOICE_PUBLIC_BASE_URL, VOICE_TEST_ALLOWLIST | Private authorized telephony settings |
| MAINTENANCE_TOKEN | Narrow scheduled maintenance token |

See [deployment](docs/phase5-deployment.md) and [voice setup](docs/bonus-voice.md).

## Tests and evaluation

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q
```

Set TEST_DATABASE_URL and TEST_REDIS_URL to separate disposable instances for real-infrastructure tests. Never point them at deployed data. CI provisions both services and builds the image.

```bash
python eval/run_phase3.py "<private-pilot-pack.zip>" --output reports/local-phase3-eval.json
```

The private 300-case pilot is not redistributed. See [G1 live benchmark](docs/g1-live-evaluation.md) for budget-bounded provider replay and [acceptance plan](docs/acceptance.md) for the requirements matrix.

## Repository guide

| Path | Purpose |
| --- | --- |
| backend/app/ | API, policy, storage, executor, voice, UI |
| backend/tests/ | Regression, fault injection and voice tests |
| scripts/ | Env initialization, runners, sandbox/public verification |
| eval/ | Offline and model-enabled benchmark runners |
| reports/ | Sanitized aggregate results and evidence |
| docs/ | Requirement/design history, test protocols, deployment |
| backend/Dockerfile, render.yaml, compose.yaml | Deployment and local infrastructure |
| .github/workflows/ | CI and narrow optional maintenance |
| db/schema.sql | Historical design, not a runtime migration |

## Limitations and responsible use

Hackathon prototype on Render Free, managed Neon PostgreSQL and Upstash Redis. Cold starts and provider quotas affect availability; uptime through Jan 31 is not guaranteed. Automatic calling of real customers is intentionally disabled. Production needs consent/privacy review, individually provisioned tenant RBAC, migrations, reliable compute, monitoring and real channel enrollment. A resolved NDR does not establish parcel delivery.

[AI-assisted development disclosure](AI_USAGE.md) | [Full architecture](ARCHITECTURE.md)

**Project owner:** Bittyam Paul.
