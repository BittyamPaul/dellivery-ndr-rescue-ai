# Live release verification — 24 December 2026

Sanitized observations from deployed hackathon testing; private data and credentials omitted.

| Check | Observed result |
| --- | --- |
| HTTPS and dependency health | Pass: Render startup, PostgreSQL and Redis connected |
| Public evaluator | Pass: synthetic reschedule, one write, duplicate protection, STOP suppression |
| Operations | Dashboard accessible; unauthorized access denied |
| Gemini live smoke | Real provider request succeeded, no unconfirmed TMS write |
| Outbound voice | Twilio free trial; connected, consent accepted, spoken delivery request confirmed, call completed |
| Voice result | Conversation RESOLVED, exactly one operation; action REATTEMPT, status APPLIED |
| Trial security regression | Wrong/cross-call capabilities and duplicate writes rejected; unauthenticated callbacks denied |
| Latest local suite | 75 passed, 6 skipped: separate disposable PostgreSQL/Redis integration URLs missing (not failures) |
| Prior infrastructure | Earlier local disposable PostgreSQL and Redis checks passed |
| Pilot benchmark | 300/300 offline and model-enabled expected outcomes; 208/209 logical Gemini requests succeeded, one safe fallback; INR 1.51 paid-token-rate equivalent |

Voice used a synthetic sandbox case and expressly consenting verified recipient. Earlier proxy failures are not counted as successful interactive calls. The successful live run followed scoped callback capability fix c0cae75. Normal and status callbacks still require provider signatures.

Free hosting can sleep or hit quotas; availability through January 31 is not guaranteed. These checks do not prove real parcel delivery, held-out model accuracy, actual billed cost or production voice readiness.

[Public app](https://dellivery-ndr-rescue-ai.onrender.com/) | [Operations](https://dellivery-ndr-rescue-ai.onrender.com/ops) | [Health](https://dellivery-ndr-rescue-ai.onrender.com/healthz)
