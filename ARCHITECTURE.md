# Dellivery NDR Rescue AI — Architecture

**Implemented release | 24 December 2026**

A single FastAPI container serves the customer and operations UIs on Render. Durable PostgreSQL, shared Redis, advisory Gemini and restricted Twilio voice are independently managed. The historical proposal remains in docs/architecture.md.

## 1. Components and trust boundaries

```mermaid
flowchart TD
    C[Customer browser] -->|Scoped expiring token| API[FastAPI on Render]
    O[Operations browser] -->|Private admin bearer| API
    J[Challenge evaluator] -->|Isolated sandbox key| API
    M[Optional maintenance] -->|Narrow credential| API
    V[Twilio] -->|Signed or scoped trial callbacks| API
    API --> S[Multilingual state machine]
    S --> B[Brand and safety policy]
    B --> L[Allowlisted semantic features]
    L <--> G[Gemini advisory classifier]
    B --> E[Validated action executor]
    E --> R[(Upstash Redis)]
    E <--> T[TMS sandbox]
    API <--> D[(Neon PostgreSQL)]
    E <--> D
    API -->|One consented test dial| V
```

Gemini only receives allowlisted semantic features, not raw names, numbers, address, AWB, messages or credentials. It cannot authorize writes. Redis enforces 28 requests/minute/key below the TMS limit of 30. PostgreSQL stores encrypted sensitive data, hashed identity/token fingerprints and durable write state.

## 2. NDR recovery sequence

```mermaid
sequenceDiagram
    participant T as TMS sandbox
    participant A as Rescue API
    participant D as PostgreSQL
    participant C as Customer
    participant G as Advisory Gemini
    T->>A: Failed delivery event
    A->>D: Deduplicate and persist episode
    C->>A: Multilingual delivery request
    A->>G: Allowlisted semantic cues
    G-->>A: Advisory classification or fallback
    A->>A: Validate action, fields and brand policy
    A-->>C: Present exact revision proposal
    C->>A: Explicit confirmation
    A->>D: Reserve idempotent operation and shipment lock
    A->>T: Confirmed write within shared rate limit
    T-->>A: Verified response or ambiguous outcome
    A->>D: Applied or pending reconciliation
    A-->>C: Report verified outcome only
```

The decision path validates pincode/serviceability, address completeness, date/slot and applicable TMS contract. Confirmation binds to the current revision. Recovery reuses the same key in a bounded replay window; ambiguous or expired operations need review. STOP persists immediately even when TMS is unavailable.

## 3. Conversation state and ownership

```mermaid
stateDiagram-v2
    [*] --> COLLECTING
    COLLECTING --> COLLECTING_ADDRESS
    COLLECTING --> COLLECTING_SCHEDULE
    COLLECTING --> AWAITING_CONFIRMATION
    COLLECTING_ADDRESS --> AWAITING_CONFIRMATION
    COLLECTING_SCHEDULE --> AWAITING_CONFIRMATION
    AWAITING_CONFIRMATION --> COLLECTING: revise or decline
    AWAITING_CONFIRMATION --> EXECUTING: exact confirmation
    EXECUTING --> RESOLVED: verified action
    EXECUTING --> RTO_CONFIRMED: verified return
    EXECUTING --> PENDING_RECONCILIATION: ambiguous write
    PENDING_RECONCILIATION --> RESOLVED: verified reconciliation
    COLLECTING --> OPTED_OUT: STOP
    AWAITING_CONFIRMATION --> OPTED_OUT: STOP
    COLLECTING --> CLOSED_NO_ACTION
```

Simplified state diagram; agent/human ownership is independent. Takeover suspends autonomous actions; release waits for unresolved writes. One reminder and handoff handle no reply. Brand policy restricts permitted actions, never disables STOP.

## 4. Runtime data model

| Runtime table(s) | Responsibility |
| --- | --- |
| runtime_tenants | Tenant key fingerprint, encrypted TMS key, paging cursor |
| runtime_episodes | Tenant-scoped NDR/AWB/contact fingerprints and encrypted event |
| runtime_conversations, runtime_messages | State, language, owner, revisions, encrypted transcript |
| runtime_operations, runtime_shipment_locks | Durable idempotency, lease/fence and shipment serialization |
| runtime_timeline, runtime_remote_events | Sanitized event history and remote deduplication |
| runtime_suppressions | Tenant/contact STOP protection |
| runtime_llm_usage | Provider status, token counts, latency; no raw prompt |
| runtime_chat_grants | Hashed, expiring scoped customer tokens |
| runtime_brand_policies | Validated encrypted brand policy and revision |
| runtime_voice_calls, runtime_voice_steps | One test call, hashed identifiers, encrypted cached responses |

SQLAlchemy metadata creates runtime tables. db/schema.sql is a historical design, not a runtime migration. Production schema evolution needs a migration strategy.

## 5. Restricted voice bonus

```mermaid
sequenceDiagram
    participant O as Operator
    participant A as FastAPI
    participant V as Twilio
    participant C as Consenting test recipient
    participant T as TMS sandbox
    O->>A: Authorize one allowlisted synthetic call
    A->>V: Place call with HTTPS callback
    V->>C: Ring
    V->>A: Pickup callback
    A-->>V: Consent prompt
    C->>V: Press 1
    V->>A: Consent callback
    C->>V: Speak date and slot
    V->>A: Speech callback
    A-->>V: Exact proposal readback
    C->>V: Press 1 to confirm
    V->>A: Confirmation callback
    A->>T: One idempotent REATTEMPT
    T-->>A: Verified applied result
    A-->>V: Confirmation and end
```

Normal and status callbacks require provider signatures. The observed Twilio trial proxy omitted interactive callback signatures: trial-only support uses expiring HMAC-SHA256 URL capabilities scoped to the exact call and callback step, requires matching account and already-bound CallSid, and rejects invalid supplied signatures. A capability is a bearer secret, not proof of provider origin. Never use trial mode for real customers. Consent, keypad revision confirmation, stored replay protection, no recording and single attempt remain mandatory. Logs omit phone, speech, capability and URL.

**Verified 24 Dec:** Actual deployed call completed; consent accepted, spoken request confirmed, one REATTEMPT APPLIED and synthetic case RESOLVED. No paid upgrade. See [voice implementation](docs/bonus-voice.md) and [release evidence](reports/live-release-verification.md).

## 6. Security and operational trade-offs

| Risk | Mitigation |
| --- | --- |
| Unauthorized access | Scoped opaque customer invite, tenant fingerprints, private trusted operator bearer |
| Model or prompt injection | Advisory allowlisted classifier; deterministic validation and exact confirmation |
| Duplicate / ambiguous writes | Unique idempotency key, durable ledger, shipment lock, bounded same-key replay |
| Quota or failure | Shared rate limiter, retries, fallback, honest pending state |
| PII exposure | Encrypted records, masked views, model cue allowlist, redacted diagnostic logs |
| Unwanted contact | Persistent STOP; consented allowlisted test calls only |

A single global admin token suits trusted hackathon operators, not production tenant RBAC. Never disclose it publicly.

## 7. Deployment

- [Public application](https://dellivery-ndr-rescue-ai.onrender.com/) on Render Free, managed Neon PostgreSQL and Upstash Redis. Actual Gemini and controlled Twilio trial were verified.
- Docker honors provider PORT. /livez probes process; /healthz checks dependencies. Persistent data survives compute sleep.
- Optional GitHub maintenance invokes narrow recovery, reminders and isolated polling. Scheduling may be delayed; use one scheduler.
- Free compute may cold-start and have quota limits. One observed healthy deployment does not guarantee uptime through January 31. Always-on hosting requires owner approval.
- Blueprints default to no model and no voice; private runtime configuration enables verified services. No production credentials or recipient numbers in Git.

Production needs tenant RBAC, migrations, consent/privacy review, channel enrollment, dependable compute and monitoring. Benchmark outcomes are synthetic operational outcomes, not actual delivery rates.
