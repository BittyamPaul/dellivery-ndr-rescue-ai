# Dellivery NDR Rescue — discovery note

**Status:** Client and dataset discovery complete, 23 December 2026. Authenticated sandbox behavior and application performance remain untested.

## Users and current process
Dellivery serves 2,000 D2C brands. Its 40-person Gurugram NDR desk calls customers from spreadsheets, reaches about 35%, and often reaches them after the courier marks the shipment for return. About 18% of COD shipments fail on the first attempt; each RTO costs brands ₹150–200 in freight. Customers need a multilingual, low-friction recovery channel. Desk agents need a queue, timeline and takeover; the ops head and brands need reliable recovery and cost metrics. The TMS is the system of record; courier apps consume its updated outcomes.

## Success measures
Four-week client targets: outreach to every NDR customer within 30 minutes of failed attempt; pilot-brand RTO rate from 31% to below 24%; re-attempt success above 70%; median resolution time under two hours. Finance wants justification above ₹10 per rescued shipment. These are targets, not measured pilot results. Confirm the RTO denominator with ops; report final RTO / eligible shipments in a matured cohort and NDR-cohort RTO separately. Re-attempt success = delivered after re-attempt / completed re-attempts with known outcome. Measure first outbound posting minus failed-attempt time (also ingestion lag), response rate separately from contact, resolved confirmed TMS outcomes, operational rescue versus delivered rescue, and cost per rescue with denominator and cost scope explicit. Backfilled old events are reported separately from fresh-event SLA.

## Scope and non-scope
Five-day scope: poll paginated NDRs even if webhook enabled; deduplicate by tenant/event ID; WhatsApp-style web chat in English, Hinglish, Hindi and Tamil; all five actual reason codes; structured recovery and confirmation; house number, landmark and valid serviceable pincode for address changes; prepaid via TMS-generated payment link; RTO on confirmed refusal/not-ordered; one reminder then ops handoff; STOP with immediate suppression and opt-out write; polite closure on abuse; no refund, discount or free-delivery promises. Provide live ops queue, filters, timelines, takeover, metrics and exact env-gated evaluation routes. Evaluate 300 labeled conversations; per-brand configuration if time permits. Out of scope: production WhatsApp onboarding, actual payment collection, refunds, routing, real customer outreach, production rollout and voice until mandatory gates pass.

## Risks and controls
- Flaky TMS, 30 RPM/key and lost successful write responses: shared limiter, bounded retries/backoff, persistent same-key idempotency, reconciliation, no duplicate reschedule. Poll despite webhook drops.
- Invalid dates or address: IST today through +3 days, no Sundays, three documented slots; validate house number, landmark, six-digit pincode and TMS serviceability before write. Never infer payment completion.
- Language ambiguity: 613 missing language preferences; adapt to customer language/script; deterministic confirmation and safe escalation. Distinguish explicit STOP from incidental word use in abuse.
- Privacy: no raw phone, address or other PII in third-party model prompts/logs; encrypted private data, tenant isolation, contact-level suppression, no raw dataset/secrets in public Git.
- Handoff/STOP races: cancel reminders and queued AI actions; reconcile already-dispatched writes. No response after opt-out acknowledgment.

## Open decisions
Confirm reminder and handoff timing (proposed 30 minutes each), KPI denominator, customer-wide TMS opt-out scope, live response schemas, idempotency retention, payment-link behavior and whether follow-on re-attempt is needed. The dataset has 2,000 unique NDR/AWB records and 300 labeled conversations; see `dataset-analysis.md`.

Sources: uploaded pilot `client_brief.md`, `kickoff_transcript.md`, `ndr_events.jsonl`, `sample_conversations.jsonl`, challenge brief, [TMS docs](https://d2fx6o52qv8n2b.cloudfront.net/).
