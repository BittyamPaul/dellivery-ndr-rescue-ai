# G1 — Live model evaluation and cost

**Verified 23 December 2026.** The previous provider blocker was resolved by choosing the eligible Gemini 3.5 Flash-Lite generation model. A five-case stratified pilot succeeded before the full replay. The full live run was executed through the Phase 3 agent/evaluator on the owner's computer. The G2 build uses the same LLM adapter and its default-brand offline regression also passed all 300 cases; a second live run of the G2 build was not performed, to avoid duplicate usage.

## Full run

300/300 expected outcomes, all four languages correct; no premature or duplicate writes. 183 synthetic recovery actions. 209 logical model requests (208 structured responses, one exhausted retries and used safe fallback). 249 HTTP attempts, 40 retries, 22 rate-limit errors and 19 service-unavailable errors. The model-enabled *system* score is 100%; this is not an isolated model-intent score, a hidden/held-out benchmark, or a real delivery rescue rate. The fixed labels and templates were seen during development. No raw personal data sent to the provider: the existing model adapter allowed only enumerated semantic cues.

## Measured token cost

35,274 input tokens and 2,270 output tokens, including reported thinking tokens. Google standard paid rates as checked on Dec 23: $0.30 per million input tokens and $2.50 per million output tokens. USD/INR reference 92.9061 (RBI/FBIL at 1 pm IST). Actual measured-token paid-rate equivalent:
- Total = (35,274 × $0.30 + 2,270 × $2.50)/1,000,000 = $0.0162572 ≈ ₹1.510393.
- Per synthetic recovery = ₹1.510393 / 183 ≈ ₹0.00825351 (under one paisa).
- Including separate successful smoke, pilot and interrupted attempt tokens, all measured work is about ₹1.66 at the standard paid rate.

This is not a billed invoice, neither a promise of future free access nor the cost of delivery, infrastructure or outbound channels. Google offers a free tier for this model; the account's actual billing tier/charge was not independently inspected or changed. Failed requests with no returned token metadata have no measured token cost. Actual billing and tax could differ.

Sources: [Gemini pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite), [RBI reference rate](https://rbi.org.in/home.aspx).

## Reproduce safely

Set private LLM_PROVIDER=gemini, LLM_MODEL=gemini-3.5-flash-lite, GEMINI_API_KEY in process environment (not Git or chat). Verify current pricing/quota; run the pilot before a full opt-in evaluation. Use the private pilot ZIP outside your public repository:

```bash
python eval/run_g1_live.py "<private-pilot-pack.zip>" --output reports/local-g1-pilot.json --pilot --input-usd-per-million 0.30 --output-usd-per-million 2.50 --inr-per-usd 92.9061
python eval/run_g1_live.py "<private-pilot-pack.zip>" --output reports/local-g1-live.json --input-usd-per-million 0.30 --output-usd-per-million 2.50 --inr-per-usd 92.9061 --budget-inr 25
```

The runner stops if the measured budget threshold, max-attempt threshold or three consecutive logical provider outages is reached. It only computes costs from returned usage; it cannot enforce a merchant-side invoice limit. No key creation or billing changes required.

See the sanitized aggregate JSON in reports/g1-live-eval.json. G1 offline evaluation, real-provider evaluation and measured-token cost calculation are complete. Public deployment and actual synthetic outbound voice have since been verified; see [current release evidence](../reports/live-release-verification.md).
