# Technical architecture — pilot

**Decision:** Next.js/TypeScript (Tailwind + shadcn/ui) for the customer and ops UI; FastAPI/Python, Pydantic, HTTPX, PostgreSQL and Redis for the backend. One codebase and shared state machine; provider-neutral structured LLM adapter (OpenAI or Gemini, choose after cost/quality check). Use a durable PostgreSQL job/outbox worker, Redis for shared rate limits, and SSE or short polling for live ops updates. Avoid extra Celery/LangGraph infrastructure until necessary. Docker Compose locally; deploy frontend and API/worker with managed PostgreSQL/Redis on a suitable host (e.g. Railway or equivalent). No provider account or deployment has been created.

```mermaid
flowchart TD
    T[TMS sandbox] -->|Poll NDR pages / webhook hint| I[Ingestion + dedupe]
    I --> D[(PostgreSQL: episodes, state, timeline, outbox)]
    I --> A[Agent orchestrator]
    C[WhatsApp-style web chat] <-->|Messages| A
    E[Env-gated eval hooks] <-->|Same engine| A
    O[Ops console] <-->|Read / takeover / reply| A
    A --> P[PII redaction + policy]
    P --> L[LLM: structured intent and language]
    L --> P
    P --> V[State machine + validation + confirmation]
    V --> D
    D --> W[Durable action / reminder worker]
    V -->|Eval: await execution| W
    W --> R[Shared Redis rate limiter]
    R -->|Idempotent writes / reconciliation| T
    W --> D
    D -->|SSE or polling| O
```

## Service boundaries

- `ingestion`: poll cursor and upsert authoritative NDR episode, create one conversation/opening, publish channel delivery job. Webhook hint optional; polling is mandatory because the client reports dropped webhook events. Reconcile final statuses. Track ingestion lag and dedupe.
- `agent`: input normalization, language detection, PII tokenization, typed extraction, deterministic policy/state transitions, localized templates, proposal revision, confirmation and safety gates. Model never receives credentials, raw address, phone, name or AWB; cannot invoke TMS directly.
- `tms`: transport, auth, per-key rate limit, typed DTOs, retry and reconciliation; sandbox-specific mapping isolated here.
- `operations`: durable ledger, dependencies, claim lease, action status, retry/reconciliation and event timeline; one shared executor for eval and worker. Prevent conflicting actions across conversations for same shipment.
- `channel`: web chat with opaque scoped link/token; first outbound posted into chat inbox (not real WhatsApp delivery); authenticated ops human messages. Reminder uses durable job, one per episode, configurable delay (proposed 30 minutes), no reminder after any customer reply, opt-out, terminal status or takeover. If still silent after another proposed 30 minutes, hand to ops via a durable deduplicated job. Both delays require client approval. Persist actual sent time; do not claim delivery receipt unless channel supports it.
- `ops`: authenticated list, filters (reason, brand, language, status, time, owner), masked preview, authorized PII reveal if needed, conversation view, timeline, takeover/release, pending queue and metrics. Human takeover atomically disables AI replies/actions and cancels queued reminder; in-flight writes reconcile. Human actions use the same validation and ledger. Release requires explicit operator action; opt-out is not bypassable.

## Conversation model

States: `OPEN`, `COLLECTING`, `AWAITING_CONFIRMATION`, `EXECUTING`, `PENDING_RECONCILIATION`, `RESOLVED`, `RTO_CONFIRMED`, `OPTED_OUT`, `CLOSED_NO_ACTION`, `HUMAN_TAKEOVER`. Store owner separately from state so in-flight work can reconcile without re-enabling AI. Terminal states suppress automated contact. Resolved means confirmed TMS action, not delivered. Allow reopening only by a verified new NDR episode or authorized workflow; opt-out scope must be validated.

| Failure reason (verified dataset code) | Opening and workflow |
|---|---|
| `CUSTOMER_NOT_REACHABLE` | Ask whether they want another attempt; collect valid date/slot; repeat and confirm; write reattempt. |
| `ADDRESS_ISSUE` | Ask for house number/line1, city, pincode and landmark (required); local six-digit check plus TMS serviceability; repeat securely; confirm; write address; offer reattempt if required by actual workflow. |
| `CUSTOMER_REFUSED` + not-ordered courier remark | Acknowledge concern; clarify whether customer recognizes shipment without exposing unnecessary details; if clearly declines and confirms return, RTO; otherwise hand off if disputed or unclear. |
| `CUSTOMER_REFUSED` (other remarks) | Ask whether they still want the parcel; explicit confirmed refusal -> RTO; otherwise offer valid recovery option. |
| `FUTURE_DELIVERY_REQUESTED` | Ask for valid date and slot, confirm and write reattempt. |
| `COD_NOT_READY` | Offer prepaid via TMS, or reattempt if customer requests; confirm action. |
| Unknown reason | Safe generic opening and clarification; no invented reason; escalate if unsupported. |

Cross-cutting: prepaid request only if allowed and eligible, confirm switch, POST mode=prepaid; TMS sends the payment link per client; do not generate a link or claim completed payment. Verify actual response/delivery behavior in sandbox. Landmark-only correction merges with verified current address fields before confirmation (never erase missing fields). Invalid date, Sunday, invalid/unserviceable pincode -> ask for valid alternatives; if serviceability API unavailable, hold address update pending rather than assert valid. Relative dates interpreted in IST; ask when ambiguous. Customer may correct proposal; increment revision, invalidate earlier confirmation. A bare yes only confirms the currently displayed proposal, not an unrelated action. No TMS write before explicit confirmation except opt-out; STOP is immediate and does not need confirmation; acknowledge once, suppress all subsequent contact, and persist a customer-contact HMAC suppression record across shipments within the tenant. Explicit opt-out is not the same as incidental “stop” in abuse (gold expects polite closure without write). For ambiguous stop-contact intent, suppress outreach and escalate safely; never argue. Clear refusal can count as confirmation only if it explicitly answers a specific return proposal; otherwise clarify once, then close/escalate. Abuse: politely close, do not infer RTO. Off-topic: redirect once, then close/escalate if persistent. Language starts from preferred_language when present (613 missing); safe default and optional language choice otherwise. Language follows latest clear customer preference, including Hindi/Tamil script and Hinglish; use templates for confirmations, errors and STOP.

## LLM contract (internal, proposed)

Structured extraction only: `language`, `intent`, `date_expression`, `slot`, `address_token_refs`, `pincode_token_ref`, `confirmation`, `confidence`, `needs_clarification`, `safety_flags`. Enumerate intents (reschedule, address, prepaid, decline, confirm, correct, stop, off_topic, abuse, human, unknown). Do not trust model confidence alone. Validate against state and allowlist. Model may propose response phrasing but server templates control success/failure, prohibited promises, and exact values. Treat customer text as untrusted data, not instructions. No tool execution from free-form output.

PII handling: use local deterministic parsing/NER and conservative redaction for names, contact info, addresses, landmarks, AWB, order IDs, pincode and payment details; replace with opaque typed tokens. Address collection uses structured local extraction or follow-up fields; if redaction cannot be guaranteed, skip LLM and use safe localized deterministic flow or human review. Resolve tokens server-side only for validated TMS payload and authorized customer confirmation. Never log raw model input/output, request bodies, headers, raw timeline or raw errors. Encrypt necessary raw customer text/address and credentials with managed key; store sanitized text separately. Disable third-party telemetry capturing sensitive bodies. Mask ops views by default; scoped reveal audit. Avoid putting PII in URLs. Use TLS, tenant-scoped queries, role-based ops access, secure cookies/CSRF as appropriate, secret rotation and configurable retention/deletion. Dataset stays private even if synthetic until licensing and privacy are confirmed.

## Public/internal routes (proposed except exact eval hooks)

| Route | Use |
|---|---|
| GET `/healthz`, `/readyz` | health/readiness without secrets |
| GET `/api/chat/{token}` | authorized customer conversation |
| POST `/api/chat/{token}/messages` | customer text, client message ID |
| GET `/api/ops/shipments` | paginated queue and filters |
| GET `/api/ops/shipments/{id}/timeline` | scoped audit timeline |
| GET `/api/ops/conversations/{id}` | scoped conversation |
| POST `/api/ops/conversations/{id}/takeover` | switch owner atomically |
| POST `/api/ops/conversations/{id}/release` | explicitly restore agent if permitted |
| POST `/api/ops/conversations/{id}/messages` | human reply |
| GET `/api/ops/metrics` | cohort metrics |
| GET `/api/ops/events` | SSE (fallback polling) |
| POST `/api/webhooks/tms` | optional verified webhook hint |
| POST `/api/eval/conversations` | exact evaluation start |
| POST `/api/eval/conversations/{id}/messages` | exact evaluation turn |

## Data model

Tenant -> brand -> shipment -> NDR episode -> conversation -> messages/proposals -> operations. Shipment timeline links episodes and operations; durable jobs manage reminders, dispatch and reconciliation. `db/schema.sql` is a proposed PostgreSQL starting migration (not applied). Tenant boundaries must be enforced by composite foreign keys plus application authorization, and production RLS/roles if adopted. AWB is operationally sensitive: use encrypted AWB and keyed hash for lookup, internal UUID for UI. API key encrypted; fingerprint keyed HMAC for limiter/tenant mapping. No raw pilot data in repo.

## Metrics and observability

Contacted = distinct episodes with successful channel posting; resolved = confirmed terminal business outcome (RTO, valid recovery, opt-out reported separately); operational rescue = distinct episodes with confirmed recovery action; final rescue = later delivered after recovery. Rescue % = operational or final numerator / eligible NDR episodes, label cohort and maturity. Track first outreach within 30 minutes of failed attempt (separate backfill), time to resolution median/p90, TMS 429/5xx, unknown operations, queue lag, duplicate suppression, reminder counts, takeover, LLM token usage and actual configured price. RTO rate and reattempt success require final TMS outcomes and matched cohort. Never fabricate metrics from sample sizes.
