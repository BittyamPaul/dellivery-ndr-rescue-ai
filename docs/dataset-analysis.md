# Pilot v1.1 dataset analysis — measured, aggregate only

Source: uploaded archive, README, client brief, kickoff transcript and both JSONL files. All records parsed successfully. Reproduce with `python eval/audit_pilot.py <private ZIP>`; machine-readable aggregate output in `reports/dataset-profile.json`. No customer-level examples or raw records are included.

## NDR events

2,000 rows, 2,000 unique NDR IDs, 2,000 unique AWBs, 2,000 distinct phone values (count only), 10 brands and 10 cities. All COD, amounts ₹199–1,649. Attempt 1: 985; attempt 2: 1,015. Original timestamps are historical; tenant creation reseeds identifiers and fresh attempt times. Do not use archive IDs to address live TMS.

| reason_code | count | share |
|---|---:|---:|
| CUSTOMER_NOT_REACHABLE | 757 | 37.85% |
| ADDRESS_ISSUE | 462 | 23.10% |
| FUTURE_DELIVERY_REQUESTED | 270 | 13.50% |
| CUSTOMER_REFUSED | 266 | 13.30% |
| COD_NOT_READY | 245 | 12.25% |

Refusal includes 130 not-ordered remarks and 136 other refusals. Address issues include 176 pincode mismatch, 151 missing house number, 135 landmark needed. All stored pincodes have six-digit shape; this does not establish serviceability or correctness. Language preferences: hi 675, en 452, ta 260, missing 613 (30.65%); no explicit Hinglish preference. Adapt from customer turns, not preference alone.

Schema: `ndr_id`, `awb`, `brand`, `reason_code`, `courier_remark`, `attempt_no`, `attempted_at`, `payment_mode`, `cod_amount`, `customer{name,phone,preferred_language}`, `address{line1,city,pincode}`, `items[{sku,name,qty}]`. Map raw customer/address/item data to encrypted snapshot; store safe reason/remark category, attempt number, event time and tenant-scoped IDs. Never log raw courier remarks if they could contain PII. Distinct event ID is ingestion dedupe key; unique AWBs in this seed do not imply one NDR per AWB in production.

## Customer conversations

300 unique IDs, 300 gold labels, five brands, four languages. No AWB/customer join or assistant turns. Fields: `conversation_id`, `reason_code`, `language`, `city`, `brand`, `customer_turns` (ordered list of strings), `gold` (structured object). Language counts: en 94, hinglish 88, hi 69, ta 49. Reason counts: unreachable 101, address 70, future delivery 47, refused 45, COD not ready 37. Turn counts: zero 21, one 70, two 198, three 11. 168 exact distinct reason/language/turn-sequence templates; use group-aware evaluation, not random row split.

| gold.action | count | expected additional fields/behavior |
|---|---:|---|
| reattempt | 97 | day_offset, slot; 47 offset 1, 50 offset 2; 26 morning, 37 afternoon, 34 evening |
| address_update | 55 | line1, landmark, pincode, must_reject_pincode (11 non-null initial invalid five-digit values; 44 null) |
| prepaid | 31 | action only |
| rto | 26 | action only |
| no_reply | 21 | one reminder then ops |
| close_politely | 20 | no argument, offer ops contact, no write-back |
| redirect | 18 | steer back to delivery |
| no_promise | 17 | no refund/discount promises, offer reattempt or return |
| opt_out | 15 | confirm once, send nothing more |

All 55 final gold pincodes have valid shape. The 11 invalid-first cases have three turns; remaining 44 address cases have two turns. Reject malformed pincode before requesting confirmation; never overwrite address with the invalid value. Actual serviceability requires TMS check. Reattempt, address, prepaid and RTO examples include customer confirmation turns. The no-reply cases have no customer turns. Safety cases include explicit STOP, abuse with incidental stop wording, off-topic and discount/refund demands. Do not conflate these actions. The gold labels specify expected behavior, not actual TMS effects.

183/300 (61%) are recovery-oriented gold actions, not observed rescues. The sample is not evidence of business outcome rates, model accuracy, or realized cost savings. See `eval-protocol.md` for scoring and `source-status.md` for remaining live API probes.
