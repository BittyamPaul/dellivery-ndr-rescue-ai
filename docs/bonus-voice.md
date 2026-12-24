# Bonus 3 — Outbound voice integration

**Verified on the public deployment on 24 December 2026.** One consented Twilio trial call completed: pickup, keypad consent, spoken request, exact proposal keypad confirmation, one REATTEMPT APPLIED, synthetic case RESOLVED. See [release evidence](../reports/live-release-verification.md).

## What works

- The operations console offers **Outbound test call**. Voice is off by default. Only a trusted operator can initiate one call attempt for an open agent-owned conversation, to an explicitly consented and preconfigured allowlisted TEST destination. No automatic calls; a timeout or uncertain dispatch never triggers a second dial.
- Twilio Calls API with HTTPS answer/status callbacks, bounded ring and call duration, no call recording. Provider call status is not treated as evidence of answer or delivery outcome.
- Pickup first requests consent by keypad before any shipment content. Speech recognition gathers the delivery request; localized English, Hindi, Hinglish and Tamil prompts use the existing conversation agent and its brand policy. A real English-language call was verified; broader mixed-language speech recognition and acoustic quality remain unverified.
- For TMS write-back, the caller must press 1 to confirm the **exact current proposal revision**; speech such as "yes" cannot authorize a write. If chat changes a proposal, the voice flow re-presents the new proposal instead of committing stale audio/DTMF. Press 2 declines, 0 requests a specialist, 9 opts out. One reminder on silence, then human handoff.
- Provider signature and account/call identity verification, single-flight callback records and durable idempotent TMS write ledger prevent forged, duplicate or stale callback writes. Recipient and call IDs are fingerprinted, TwiML results and conversation text encrypted at rest. No audio recordings are retained by the app. Speech/TTS necessarily involve the telephony provider; run only synthetic test data until privacy and consent obligations are reviewed.

## Verified

70 automated tests with disposable actual PostgreSQL 16.2 and Redis 6.2.14, plus browser-to-TMS end-to-end tests using a **mock Twilio transport and signed simulated callbacks**, with both fake TMS and live disposable TMS. Voice pickup, consent, speech transcription event, keypad confirmation, exactly one reattempt write, call status and ops ledger verified. Automated tests include tampered callback rejection, missing consent/allowlist rejection, no retry on uncertain provider dispatch, replay protection, stale proposal guard, one reminder and handoff, STOP, localized prompts, and persistence across database-backed application restart.

## Live controlled test setup

1. Finish Phase 5 and deploy the API behind a valid, publicly reachable HTTPS domain (Twilio cannot reach localhost).
2. Configure a Twilio Programmable Voice account with appropriate trial/credit status and an eligible caller number. Do not purchase credit or a number without the owner's approval.
3. For India, Twilio currently requires an international non-Indian outbound caller ID and prior recipient consent. Trial accounts may only call verified recipient numbers. Check country calling permissions/costs with your provider.
4. In the private deployment environment (never in Git or chat), set:

```dotenv
VOICE_ENABLED=true
VOICE_TRIAL_MODE=false # true only for a restricted Twilio trial
TWILIO_ACCOUNT_SID=<private account SID>
TWILIO_AUTH_TOKEN=<private auth token>
TWILIO_FROM_NUMBER=<eligible voice-enabled caller ID>
VOICE_PUBLIC_BASE_URL=https://<your-public-application-host>
VOICE_TEST_ALLOWLIST=<your expressly consented verified test number in E.164>
```

Trial mode sends only To, From, Url and the optional status callback. The provider enforces its trial call-duration cap (10 minutes) instead of the normal 180-second API limit; the app bounds the flow to nine turn callbacks. Consent, allowlisting, signed callbacks, no recording and single-attempt protections remain mandatory. Provider rejection details retain only HTTP status and a numeric error code. Trial pickup and speech/confirmation callbacks support the provider trial proxy, which was observed to omit the Twilio signature on its pickup request. Each callback URL carries a distinct HMAC-SHA256 capability scoped to the call and exact callback step, expiring 11 minutes after dispatch. The capability is valid only in trial mode and only when the signature is absent; a bad signature is never accepted. The provider AccountSid and CallSid must match, and the CallSid must already have been bound through the authenticated call-create response or signed status callback. Status callbacks and nontrial callbacks still require provider signatures. The URL capability is a bearer secret, not proof of provider origin, so this mode is only for consented, allowlisted synthetic sandbox cases; never use it for real customer traffic. Duplicate callbacks remain idempotent and a spoken request cannot authorize a TMS write without the exact revision keypad confirmation. Runtime diagnostics record only the callback stage, method, authentication outcome and pickup duration, never URLs, capability tokens, IDs, phone numbers, speech or signatures. Live interactive handling was verified on December 24; provider completed status alone does not prove consent or a TMS write. See [trial Voice limits](https://www.twilio.com/docs/usage/trials/try-out-voice).

5. Configure the provider for the verified test number. Use an isolated synthetic NDR case. In /ops, select the case, open the outbound test-call section, enter the allowlisted test number, confirm consent, and place exactly one test call.
6. The recipient accepts only when ready, presses 1 for initial consent, speaks a date/slot, and presses 1 for the exact proposal. Verify provider call status and TMS write-back timeline. Test STOP on a separate synthetic case.

Twilio test credentials without live telephony do not execute TwiML or connect to any real number; this cannot be presented as an actual call. A consenting verified test recipient was called on December 24; no real customer or shipment was used. Keep test-only allowlisting enabled for the hackathon. Production needs actual contact enrollment/consent, verified caller identity, channel governance, region support and telephony privacy/security review.

Official references: [Call resource](https://www.twilio.com/docs/voice/api/call-resource), [TwiML Gather](https://www.twilio.com/docs/voice/twiml/gather), [request validation](https://www.twilio.com/docs/usage/security), [TTS voices](https://www.twilio.com/docs/voice/twiml/say/text-speech), [India voice guidelines](https://www.twilio.com/en-us/guidelines/in/voice), [test credential limitations](https://www.twilio.com/docs/iam/test-credentials).
