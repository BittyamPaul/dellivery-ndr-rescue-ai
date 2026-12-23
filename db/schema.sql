-- Proposed PostgreSQL 15+ baseline; not yet applied or integration-tested.
-- Application generates encrypted ciphertext and keyed HMACs; never store raw secrets.
BEGIN;
CREATE TABLE tenants (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    key_fingerprint text NOT NULL UNIQUE,
    api_key_ciphertext bytea NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE brands (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL REFERENCES tenants(id),
    external_brand_ref text NOT NULL, policy jsonb NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (tenant_id,id), UNIQUE (tenant_id,external_brand_ref)
);
CREATE TABLE shipments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL REFERENCES tenants(id),
    brand_id uuid, awb_hmac text NOT NULL, awb_ciphertext bytea NOT NULL,
    private_snapshot_ciphertext bytea, customer_contact_hmac text, tms_status text, opted_out_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id,id), UNIQUE (tenant_id,awb_hmac),
    FOREIGN KEY (tenant_id,brand_id) REFERENCES brands(tenant_id,id)
);
CREATE TABLE contact_suppressions (
    tenant_id uuid NOT NULL REFERENCES tenants(id), customer_contact_hmac text NOT NULL,
    suppressed_at timestamptz NOT NULL DEFAULT now(), reason text NOT NULL DEFAULT 'OPT_OUT',
    PRIMARY KEY (tenant_id,customer_contact_hmac)
);
CREATE INDEX shipments_contact ON shipments(tenant_id,customer_contact_hmac);
CREATE TABLE ndr_episodes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL,
    shipment_id uuid NOT NULL, event_identity text NOT NULL,
    reason_code text NOT NULL, language text, tms_status text,
    attempt_no integer CHECK (attempt_no > 0), courier_remark_code text,
    event_at timestamptz, ingested_at timestamptz NOT NULL DEFAULT now(),
    contacted_at timestamptz, first_reply_at timestamptz, resolved_at timestamptz,
    operational_rescue_at timestamptz, delivered_after_rescue_at timestamptz, final_rto_at timestamptz,
    resolution_kind text, closed_at timestamptz,
    UNIQUE (tenant_id,id), UNIQUE (tenant_id,shipment_id,id),
    UNIQUE (tenant_id,event_identity),
    FOREIGN KEY (tenant_id,shipment_id) REFERENCES shipments(tenant_id,id)
);
CREATE TABLE ops_users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL REFERENCES tenants(id),
    auth_subject text NOT NULL, role text NOT NULL CHECK (role IN ('agent','supervisor','admin')),
    UNIQUE (tenant_id,id), UNIQUE (tenant_id,auth_subject)
);
CREATE TABLE conversations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL,
    episode_id uuid NOT NULL, state text NOT NULL CHECK (state IN (
        'OPEN','COLLECTING','AWAITING_CONFIRMATION','EXECUTING','PENDING_RECONCILIATION',
        'RESOLVED','RTO_CONFIRMED','OPTED_OUT','CLOSED_NO_ACTION','HUMAN_TAKEOVER')),
    owner text NOT NULL DEFAULT 'agent' CHECK (owner IN ('agent','human')),
    operator_id uuid, language text, version bigint NOT NULL DEFAULT 0,
    chat_token_hash text UNIQUE, reminder_sent_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id,id), UNIQUE (tenant_id,episode_id), UNIQUE (tenant_id,episode_id,id),
    FOREIGN KEY (tenant_id,episode_id) REFERENCES ndr_episodes(tenant_id,id),
    FOREIGN KEY (tenant_id,operator_id) REFERENCES ops_users(tenant_id,id)
);
CREATE TABLE messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL,
    conversation_id uuid NOT NULL, turn_seq bigint NOT NULL,
    sender text NOT NULL CHECK (sender IN ('customer','agent','human','system')),
    redacted_text text NOT NULL, private_text_ciphertext bytea,
    client_message_id text, created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id,id), UNIQUE (tenant_id,conversation_id,id),
    UNIQUE (tenant_id,conversation_id,turn_seq), UNIQUE (tenant_id,conversation_id,client_message_id),
    FOREIGN KEY (tenant_id,conversation_id) REFERENCES conversations(tenant_id,id)
);
CREATE TABLE proposals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL,
    conversation_id uuid NOT NULL, revision integer NOT NULL CHECK (revision > 0),
    state text NOT NULL CHECK (state IN ('PENDING','CONFIRMED','SUPERSEDED','CANCELLED')),
    payload_ciphertext bytea NOT NULL, payload_hmac text NOT NULL,
    confirmation_message_id uuid, created_at timestamptz NOT NULL DEFAULT now(), confirmed_at timestamptz,
    UNIQUE (tenant_id,id), UNIQUE (tenant_id,conversation_id,id), UNIQUE (tenant_id,conversation_id,revision),
    FOREIGN KEY (tenant_id,conversation_id) REFERENCES conversations(tenant_id,id),
    FOREIGN KEY (tenant_id,conversation_id,confirmation_message_id) REFERENCES messages(tenant_id,conversation_id,id),
    CHECK (state <> 'CONFIRMED' OR (confirmed_at IS NOT NULL AND confirmation_message_id IS NOT NULL))
);
CREATE UNIQUE INDEX one_pending_proposal ON proposals(tenant_id,conversation_id) WHERE state='PENDING';
CREATE TABLE operations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL,
    shipment_id uuid NOT NULL, episode_id uuid NOT NULL, conversation_id uuid NOT NULL,
    proposal_id uuid, sequence_no integer NOT NULL CHECK (sequence_no > 0),
    action text NOT NULL CHECK (action IN ('REATTEMPT','ADDRESS','PREPAID','RTO','OPT_OUT')),
    idempotency_key uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,
    payload_ciphertext bytea NOT NULL, payload_hmac text NOT NULL,
    status text NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED','DISPATCHING','UNKNOWN','APPLIED','REJECTED','CANCELLED','NEEDS_REVIEW')),
    depends_on_id uuid, attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    first_dispatch_at timestamptz, next_attempt_at timestamptz NOT NULL DEFAULT now(),
    applied_at timestamptz, lease_until timestamptz, fence bigint NOT NULL DEFAULT 0,
    evidence_redacted jsonb NOT NULL DEFAULT '{}'::jsonb, last_error_code text,
    created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id,id), UNIQUE (tenant_id,shipment_id,id),
    UNIQUE (tenant_id,proposal_id,sequence_no),
    FOREIGN KEY (tenant_id,shipment_id,episode_id) REFERENCES ndr_episodes(tenant_id,shipment_id,id),
    FOREIGN KEY (tenant_id,episode_id,conversation_id) REFERENCES conversations(tenant_id,episode_id,id),
    FOREIGN KEY (tenant_id,conversation_id,proposal_id) REFERENCES proposals(tenant_id,conversation_id,id),
    FOREIGN KEY (tenant_id,shipment_id,depends_on_id) REFERENCES operations(tenant_id,shipment_id,id),
    CHECK (action='OPT_OUT' OR proposal_id IS NOT NULL),
    CHECK (depends_on_id IS NULL OR depends_on_id <> id)
);
CREATE UNIQUE INDEX one_opt_out_operation ON operations(tenant_id,shipment_id) WHERE action='OPT_OUT';
-- Serialize dispatch at shipment scope, including UNKNOWN operations. Review must explicitly resolve/block later writes.
CREATE UNIQUE INDEX one_inflight_operation ON operations(tenant_id,shipment_id) WHERE status IN ('DISPATCHING','UNKNOWN','NEEDS_REVIEW');
CREATE TABLE timeline_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, tenant_id uuid NOT NULL,
    shipment_id uuid NOT NULL, episode_id uuid, operation_id uuid,
    event_type text NOT NULL, actor_type text NOT NULL, metadata_redacted jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (tenant_id,shipment_id) REFERENCES shipments(tenant_id,id),
    FOREIGN KEY (tenant_id,shipment_id,episode_id) REFERENCES ndr_episodes(tenant_id,shipment_id,id),
    FOREIGN KEY (tenant_id,shipment_id,operation_id) REFERENCES operations(tenant_id,shipment_id,id)
);
CREATE TABLE jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL REFERENCES tenants(id),
    episode_id uuid, operation_id uuid, kind text NOT NULL CHECK (kind IN ('OPENING','REMINDER','HANDOFF','ACTION','RECONCILE','POLL')),
    dedupe_key text NOT NULL, status text NOT NULL DEFAULT 'READY' CHECK (status IN ('READY','LEASED','DONE','CANCELLED','DEAD')),
    run_at timestamptz NOT NULL DEFAULT now(), lease_until timestamptz, fence bigint NOT NULL DEFAULT 0,
    attempts integer NOT NULL DEFAULT 0, last_error_code text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant_id,dedupe_key),
    FOREIGN KEY (tenant_id,episode_id) REFERENCES ndr_episodes(tenant_id,id),
    FOREIGN KEY (tenant_id,operation_id) REFERENCES operations(tenant_id,id)
);
CREATE UNIQUE INDEX one_reminder_job ON jobs(tenant_id,episode_id) WHERE kind='REMINDER';
CREATE UNIQUE INDEX one_handoff_job ON jobs(tenant_id,episode_id) WHERE kind='HANDOFF';
CREATE UNIQUE INDEX one_opening_job ON jobs(tenant_id,episode_id) WHERE kind='OPENING';
CREATE TABLE llm_usage (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, tenant_id uuid NOT NULL,
    conversation_id uuid NOT NULL, provider text NOT NULL, model text NOT NULL,
    input_tokens integer NOT NULL CHECK (input_tokens >= 0), output_tokens integer NOT NULL CHECK (output_tokens >= 0),
    cost_inr numeric(16,6) CHECK (cost_inr >= 0), price_version text,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (tenant_id,conversation_id) REFERENCES conversations(tenant_id,id)
);
CREATE TABLE poll_cursors (
    tenant_id uuid NOT NULL REFERENCES tenants(id), stream text NOT NULL,
    next_page text, last_completed_at timestamptz, updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id,stream)
);
CREATE INDEX ndr_queue ON ndr_episodes(tenant_id,closed_at,reason_code,ingested_at DESC);
CREATE INDEX ndr_shipment ON ndr_episodes(tenant_id,shipment_id,ingested_at DESC);
CREATE INDEX conversations_queue ON conversations(tenant_id,owner,state,updated_at DESC);
CREATE INDEX timeline_by_shipment ON timeline_events(tenant_id,shipment_id,created_at,id);
CREATE INDEX jobs_due ON jobs(run_at) WHERE status IN ('READY','LEASED');
CREATE INDEX operations_due ON operations(next_attempt_at) WHERE status IN ('QUEUED','UNKNOWN','DISPATCHING');
COMMIT;
-- Application transactions must enforce proposal confirmation, allowed transitions, tenant authorization,
-- job/operation scope consistency, acyclic dependencies, lease fencing, and immutable action key/payload.
-- Contact HMAC must be computed from canonical phone with tenant-scoped secret; check suppression before any outbound.
-- STOP immediately sets local suppression even if a prior action is UNKNOWN; remote opt-out waits for safe dispatch.
-- Apply row-level security/role policies and encrypted key management before deployment; not included here.
