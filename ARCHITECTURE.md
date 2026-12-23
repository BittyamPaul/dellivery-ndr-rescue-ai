# Dellivery NDR Rescue AI — implemented system

This is the actual release-candidate architecture, replacing the initial Phase 1 design sketch in docs/architecture.md. The application intentionally uses a single FastAPI process serving a responsive HTML/CSS/JavaScript customer chat and operations console. PostgreSQL is durable state and Redis is a shared rate limiter. Docker packages the app. The external LLM is advisory only; deterministic validation and confirmation govern every business write.

```mermaid
flowchart TD
    O[Operations browser] -->|Private admin token| A[FastAPI]
    C[Customer browser] -->|Scoped expiring token| A
    J[Hackathon evaluator] -->|Exact env-gated API| A
    M[Scheduled maintenance] -->|Separate limited token| A
    V[Optional telephony provider] -->|Signed callbacks| A
    A --> S[Multilingual state machine]
    S --> P[Allowlisted semantic classifier]
    P --> L[Gemini or OpenAI]
    S --> D[(PostgreSQL encrypted state)]
    S --> E[Idempotent action executor]
    E --> R[(Redis sliding-window rate limit)]
    R --> T[TMS sandbox]
    T --> E
    E --> D
    D --> O
```

## Runtime data model

| Table | Purpose |
|---|---|
| runtime_tenants | HMAC tenant key fingerprint, encrypted TMS API key, page cursor |
| runtime_episodes | Tenant-scoped NDR/AWB/contact fingerprints, encrypted event, safe reason/brand |
| runtime_conversations | Conversation state, language, owner, encrypted proposal, revision/milestones |
| runtime_messages | Sequenced encrypted transcript and non-sensitive redacted placeholder |
| runtime_operations | Durable action ledger, encrypted payload, unique idempotency key, status/lease/fence |
| runtime_shipment_locks | Serializes in-flight logical changes per tenant and shipment |
| runtime_timeline / runtime_remote_events | Audit events and deduplicated sanitized remote timeline imports |
| runtime_suppressions | Tenant and contact keyed STOP protection |
| runtime_llm_usage | Provider status, token counts, elapsed time; no prompt or PII |
| runtime_chat_grants | Hashed opaque token scoped to one conversation with expiry |
| runtime_brand_policies | Encrypted validated per-tenant brand policy and revision |
| runtime_voice_calls / runtime_voice_steps | One consented test attempt per conversation, hashed call identities, encrypted cached callback response |

SQLAlchemy metadata creates missing runtime tables on startup; no schema evolution migration has been validated in a production database. Use a fresh isolated PostgreSQL project for this release. The initial db/schema.sql is a historical proposal, not a migration to apply over the runtime schema.

## State and safety

Conversation states include COLLECTING, COLLECTING_ADDRESS, COLLECTING_SCHEDULE, AWAITING_CONFIRMATION, EXECUTING, PENDING_RECONCILIATION, RESOLVED, RTO_CONFIRMED, OPTED_OUT and CLOSED_NO_ACTION. Owner (agent/human) is separate. A proposed action uses an incrementing conversation revision; a confirmation cannot attach to a changed proposal. Brand policy is restrictive and cannot enable refunds, arbitrary actions or disable STOP.

Only safe enumerated features reach the external LLM. Names, phone, address, AWB, raw messages, credentials and payment links are not sent. The LLM cannot dispatch TMS writes. A verified result specific to each action is required before success; same-key recovery is bounded, and expired or ambiguous operations need review. Shared Redis enforces at most 28 requests/minute/key, leaving headroom below the TMS limit of 30. Customer STOP persists suppression independently of remote availability.

Customer link fragments contain scoped random tokens, hashed at rest; operator authentication is a private global admin token with no public default. Telephony, disabled by default, is synthetic-test-only and explicitly allowlisted. The live benchmark used the Phase 3 agent and verified 300 expected outcomes, not isolated-model accuracy or delivered parcel outcomes. A trusted administrator can see authorized synthetic transcripts; production would require individually provisioned accounts with tenant RBAC, consent and stronger operational controls.

## Deployment and trade-offs

- Docker image is a non-root single worker and honors the provider PORT. Static UI is built into the API; one URL simplifies the evaluator and telephony callbacks.
- Preferred demo stack: Render web service plus a non-expiring managed Postgres (Neon Free subject to quota) and TLS Redis (Upstash Free subject to quota). Render free compute sleeps, so cold-start latency matters; a paid web instance is more dependable for synchronous evaluator and voice callbacks. No hosting choice or spending has been authorized yet.
- Scheduled maintenance invokes recovery, reminder/handoff and an optionally configured isolated TMS poll through a dedicated narrow token. It is not a second global admin credential. GitHub Actions scheduling can be delayed; actual SLA must be verified after deployment. Docker Compose also supports a local separate worker.
- /livez is the process probe and does not keep external DB awake; /healthz checks dependencies on demand. The API normalizes managed postgres URLs to psycopg and revalidates pooled connections.
- PostgreSQL durable state survives compute sleep; never use SQLite on an ephemeral deployed filesystem. Neither a free tier nor a public URL guarantees uptime.
- Actual timestamps and tenant identifiers are not public logs. Test credentials and evaluator secrets must be delivered privately to authorized judges and not committed.

The final public deployment, cold-start timing, actual credentials, evaluation acceptance, outbound phone call and availability through Jan 31 remain to be demonstrated.
