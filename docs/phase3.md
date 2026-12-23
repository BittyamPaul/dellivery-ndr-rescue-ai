# Phase 3 — Multilingual GenAI conversation agent

23 December 2026. Built on the verified Phase 2.1 package. Original packages are unchanged.

## Architecture

Customer message → local multilingual privacy and safety parser → optional advisory LLM classifier over **enumerated semantic features only** → local structured validation → encrypted proposal/draft → explicit confirmation → durable Phase 2.1 idempotent TMS executor → verified success or pending response.

The local agent supports English, Hindi, Hinglish and Tamil. It extracts delivery dates/slots, free-form addresses, landmarks, pincode changes, prepaid requests and refusals. Partial address/date information persists encrypted between turns. Pincode validity and live serviceability are checked before a proposal and rechecked before a write. Corrections invalidate previous confirmations. A stale provider response cannot authorize an action after the conversation changes. Fixed localized messages prevent fabricated promises, payment links or arbitrary model-generated instructions. STOP, abuse, prohibited promises and prompt injection are handled before provider calls. After one reminder, inactive cases transfer to human ownership. Existing TMS idempotency and opt-out/takeover recovery remains unchanged.

## Provider configuration and privacy

OpenAI Chat Completions and Gemini generateContent adapters use constrained JSON intent schemas and validate all outputs locally. Only semantic enums, relative date offset, slot, reason category, state and language leave the process. Raw addresses, names, phone numbers, shipment identifiers, messages, keys and payment links never enter model prompts. The model never supplies customer values or directly executes tools. Model errors, malformed output and timeouts fall back safely. Token counts, provider status and latency are stored without prompt or response text. No API key is included.

- Official reference: [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)
- Official reference: [Gemini generateContent](https://ai.google.dev/api/generate-content) and [structured outputs](https://ai.google.dev/gemini-api/docs/structured-output)

Use `LLM_PROVIDER=none` for the verified offline engine. To activate a provider, set its private key and model in .env or deployment configuration; `scripts/probe_llm.py` verifies a single synthetic classification. The model-key environment variables were absent in this environment. **Provider HTTP request/response contracts were tested with mocks, not a live billed LLM.** We cannot claim live model accuracy or actual costs. Run provider smoke and then the opt-in `--llm` evaluation with an authorized key.

## Actual sample evaluation

All 300 private pilot conversations were replayed through the same two exact evaluation API endpoints and local state machine with an isolated synthetic TMS fixture (IST test date 2026-12-21). Gold was read by scorer only, never passed to the agent. No live customers contacted. No raw dataset or record output in the package.

| Expected outcome | Correct / total |
|---|---:|
| Reattempt | 97/97 |
| Corrected address, including 11 malformed pincode corrections | 55/55 |
| Prepaid | 31/31 |
| RTO | 26/26 |
| One reminder + ops handoff | 21/21 |
| Close politely | 20/20 |
| Redirect | 18/18 |
| No promise | 17/17 |
| Opt-out | 15/15 |
| Total | 300/300 |

Language matches: English 94/94, Hinglish 88/88, Hindi 69/69, Tamil 49/49. Zero premature/duplicate writes. 183 synthetic recovery-oriented actions, not verified successful deliveries. Provider calls and provider API cost are zero for this offline replay; actual production cost per rescued shipment is not measured. See reports/phase3-eval.json for aggregate evidence. These repetitive sample templates were visible during discovery; descriptive groups are not a true held-out benchmark. Do not claim hidden-test or live LLM accuracy from the sample results.

## Verification and remaining gates

- Phase 2.1 regression suite retained, new tests for natural multilingual date/address flows, correction, privacy, provider schema validation, fallback, confirmation safety and reminder lifecycle. **42 automated tests passed** in the complete regression run with PostgreSQL 16.2 and Redis 6.2.14; earlier Phase 2.1 verified Redis 7.4.2. Default local run: 40 passed and two opt-in infrastructure tests skipped.
- Actual TMS sandbox lost-response evaluator integration passed again with the Phase 3 agent. All four remaining live evaluator actions (address, prepaid, RTO, opt-out) and two-page pagination also passed.
- Remaining Phase 3 gate: real provider credentials, single smoke classification, model-backed 300-case evaluation and billable cost reporting. No claim of live GenAI completion.
- Phase 4: customer web chat and operations console (separate UI work).
- Phase 5: wider fault tests, production secrets and deployment, live channel/metrics, public repo and demo, hidden evaluator grading.

**Recommended next action:** verify your chosen provider using its private key. Continue UI development in parallel if desired, but keep real provider validation on the release checklist.


**Later verification (23 Dec):** G1 completed the live Gemini 3.5 Flash-Lite benchmark on the Phase 3 agent (300/300 expected outcomes, 208 real successful logical requests, one safe fallback) and measured-token cost. See [G1 live evaluation](g1-live-evaluation.md) for the current evidence; earlier pending statements are historical.
