# Phase 5 deployment plan — release candidate

**Submission:** Dec 27, 2026, 11:59 p.m. IST. Public app must remain accessible through Jan 31, 2027. Do not label a local build as public deployment.

## Hosting choice

| Component | Cost option | Important limitation |
|---|---|---|
| Render web service | Free $0, HTTPS URL | Sleeps after 15 min idle; cold start around one minute; cannot guarantee synchronous response during cold start. |
| Render paid web instance | From $7/mo before tax/other usage | Avoids sleep; separate owner approval required. Prefer for judged synchronous requests and real Twilio callbacks. |
| Neon Postgres | Free, 100 CU-hours and 1 GB storage/project/month as checked Dec 23 | Suspends after idle and quotas; configure low minimum compute and monitor. Unlike Render Free Postgres, no 30-day expiry listed. |
| Upstash Redis | Free 500k commands/month | Monitor quota; verify native TLS Redis URL and Lua/TIME support on actual instance. |
| Render Free Postgres | Not recommended | Expires 30 days after creation, too soon for Jan 31. |

The default render.yaml is **free web compute**, with independently provisioned PostgreSQL and Redis. Never enable paid plans without owner approval. A free web host is not an always-on service; judge latency is a genuine trade-off. Koyeb free sleeps after 1h and has only 0.1 vCPU, not necessarily preferable. Vercel stateless serverless alone is not the existing worker architecture. If a cold start fails the evaluator, select appropriately approved always-on compute. The voice call requires a public HTTPS host and eligible telephony account, separately tested.

Sources: [Render free plans](https://render.com/docs/free), [Render pricing](https://render.com/pricing), [Neon plans](https://neon.com/docs/introduction/plans), [Upstash Redis pricing](https://upstash.com/pricing/redis), [Koyeb scale to zero](https://www.koyeb.com/docs/run-and-scale/scale-to-zero).

## Owner-provisioned accounts

1. Create a **fresh public GitHub repository** after unlock; inspect all staged content and history first. Commit real changes as they occur; do not fabricate a five-day history or timestamps.
2. Create an isolated free Neon Postgres project (choose low minimum compute where available; direct standard PostgreSQL URL with TLS). Create a free Upstash Redis database and obtain its TLS connection string. Do not paste credentials in a public repo or chat.
3. Create a Render web service from the GitHub repo with Docker context backend/Dockerfile, plan free or an approved always-on plan. Use render.yaml blueprint or manual settings. Use /livez for infrastructure health probes; /healthz verifies DB+Redis on demand. Container binds to provider PORT.
4. Generate a private .env using scripts/init_env.py; copy the generated DATA_ENCRYPTION_KEY, FINGERPRINT_KEY, ADMIN_TOKEN and MAINTENANCE_TOKEN into the host's private environment (keep secure backups; rotating encryption secrets without migration loses decryptability). Set DATABASE_URL, REDIS_URL with TLS, ENABLE_EVAL_HOOKS=true in the isolated challenge environment, ALLOW_LOCAL_LIMITER=false. Optionally provision synthetic TMS_API_KEY for polling.
5. Set LLM_PROVIDER=gemini, LLM_MODEL=gemini-3.5-flash-lite, GEMINI_API_KEY in the host's private environment to demonstrate actual live integration. No credentials in source. Start with a disposable low-budget provider key; verify model availability. VOICE_ENABLED=false until owner configures the authorized voice account and test number. Do not use real customer data.
6. Configure variables NDR_BASE_URL (public HTTPS origin), NDR_MAINTENANCE_ENABLED=true and secret NDR_MAINTENANCE_TOKEN in GitHub Actions. The scheduled workflow performs real recovery/reminders/polling every 15 min, using a limited-scope token, not an artificial keepalive or admin token. Actions schedules may be delayed; test actual behavior. If infrastructure quotas or reliability are insufficient, choose paid worker/hosting with explicit authorization instead. Do not enable multiple schedulers.
7. Verify /healthz and public exact evaluator hooks using scripts/verify_public_deploy.py. Record sanitized evidence, inspect dashboard, recovery ledger, no duplicate effects, STOP and latency. Verify new customer chat and ops browser against the public HTTPS endpoint. Recheck after cold start. For actual voice test follow docs/bonus-voice.md.
8. Preserve repo link, live URL, final deployment log, actual test credentials via secure private submission channel (never publish global admin token), walkthrough/demo, final checklist and AI usage disclosure. Provide local generated test login instructions in README.

## Status

Release candidate contains deployment blueprint, Docker image, CI (Postgres/Redis tests and build), scoped maintenance route, optional scheduler, root architecture and AI-usage record. Docker Compose build/run, managed platform setup, public GitHub creation, public HTTPS evaluation, real voice call and submission are not yet verified. Cloud development computer has no logged-in GitHub CLI. Owner needs to approve/connect accounts before the public steps. Final actual availability must be checked through Jan 31.
