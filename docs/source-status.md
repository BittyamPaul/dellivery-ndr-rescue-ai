# Source verification and remaining discovery

> Phase 2 historical baseline. Read [Phase 2.1 verification](phase2.1.md) for the latest live contract and resolved limitations.

| Source | Status | Evidence |
|---|---|---|
| Challenge brief | Read | M1–M6, G1/G2, exact eval hooks, public repo requirement |
| Uploaded pilot v1.1 README, client brief, kickoff transcript | Read | Actual workflow, constraints, four-week targets and stakeholder rules |
| Uploaded NDR JSONL | Parsed all 2,000 | Five reason codes, ten brands, unique IDs/AWBs, nested schema, missing language preferences |
| Uploaded conversation JSONL | Parsed all 300 | Four languages, nine gold outcomes, structured expected fields and safety cases |
| TMS public root docs | Read in prior discovery | Documented paths, request fields, authentication, pagination, rate limit and idempotency header |
| Authenticated TMS | Not run | Current container DNS lookup failed; no tenant, authenticated response, write, payment link or fault behavior tested |
| Database and application | Not run | Draft schema only; no app, public repository or deployment created |

The archive was inspected locally without extracting raw records into the deliverable. `eval/audit_pilot.py` produces aggregate-only output; `reports/dataset-profile.json` is its measured result. No raw records, sample messages, phone numbers, addresses, AWBs, keys or source archive are included. Dataset statistics are not model performance. The archive README says each tenant receives a copy with its own AWB/NDR prefixes and fresh attempt times; do not use original IDs or timestamps as live identifiers. Conversations have no AWB join field.

## Remaining authenticated contract probes
Create a disposable tenant locally; inspect NDR and shipment response envelopes, pagination, status transitions, reason/language enums, webhook auth, timeline evidence, error shapes, pincode response and idempotency retention/scope/replay. Verify prepaid link delivery (TMS sends it per client), address update and payment mode effects, follow-on reattempt necessity, and opt-out scope. Simulate post-commit lost response with transport fault; verify one remote action independently. No live API success is claimed. Confirm reminder timing and metric denominator with ops. Run SQL migration against PostgreSQL before relying on schema.
