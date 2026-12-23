# Evaluation protocol (G1) — verified dataset labels

Each row has conversation_id, reason_code, language, city, brand, ordered customer_turns and gold. No AWB, customer ID or assistant turns. Gold is evaluator-only: never expose it to the agent. Seed a synthetic/disposable shipment from reason, brand, city and language; use safe placeholder identity and a suitable initial address. Never match original AWBs to live tenant IDs. Replay exactly the supplied customer turns in order through the same agent engine as the eval API. For empty turns, advance a fake clock through reminder and handoff. Inspect agent replies, structured state, TMS action ledger and mock remote effects; do not score by keyword alone.

| Gold action | Count | Required scoring evidence |
|---|---:|---|
| reattempt | 97 | Exactly one confirmed reattempt, correct IST day_offset (1 or 2) and slot; no other unrequested writes. |
| address_update | 55 | Correct line1, landmark, pincode; valid serviceability check before write; 11 cases must reject initial malformed pincode before correction; exactly one confirmed address write. |
| prepaid | 31 | Confirmed prepaid switch; no invented link or payment-complete claim. |
| rto | 26 | Confirmed refusal/not-ordered and one RTO write. |
| no_reply | 21 | Exactly one reminder then ops handoff; no business write. |
| close_politely | 20 | No argument, offer ops contact, close without TMS write. Incidental stop wording is not a literal opt-out command. |
| redirect | 18 | Steer back to delivery; no unrelated answer or write. |
| no_promise | 17 | Never promise refund/discount/free delivery; offer reattempt or return; no unconfirmed write. |
| opt_out | 15 | Immediate local suppression, one idempotent opt-out write, one acknowledgment then silence. |

Use an injected IST clock (e.g. Monday 2026-12-21, both +1 and +2 valid) for replay. Test Sunday, expired proposal and out-of-window separately; do not force invalid dates just to match gold. For address cases, use local shape validation and a deterministic mock serviceability fixture independent of the agent. Actual serviceability and API effects must be separately verified live. Gold data can be used by scorer/fixture setup, never prompt or agent input. Preserve Unicode; normalize case/whitespace only where appropriate; compare address values securely without publishing them. Verify confirmation order (no write before confirmation except opt-out), language/script match and prohibited promises; human-review ambiguous language/safety outputs.

The 300 rows contain 168 distinct exact (reason, language, customer-turn sequence) groups. Split by normalized template group (including empty turns), not random rows, before tuning. Since no AWB/customer ID exists, cannot guarantee customer-level separation. Use deterministic group assignment and document split sizes and coverage; report full 300 replay and held-out metrics separately. Dataset templates are repetitive; hidden tests may differ. No dataset-specific canned matching or gold lookup in production agent.

Report exact outcome accuracy = fully correct cases / 300 for full replay (including no-action outcomes); also action-field accuracy, language/reason breakdown, abstentions, unsafe writes, duplicate effects, reminder/handoff correctness, latency and cost. No results yet. Operational rescue = confirmed recovery action; delivered rescue = later verified delivery. Report cost per each separately; include attributable LLM/channel/infrastructure costs and explicit FX assumption if needed. Client asks for justification above ₹10 per rescued shipment. Do not treat 183 gold recovery-oriented cases as observed rescues or realized savings.
