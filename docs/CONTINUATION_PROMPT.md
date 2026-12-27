# Auralink — continuation prompt

Paste everything below the line into a new session to pick up where development stopped.

---

You are continuing development of **Auralink**: a multi-tenant, white-label AI voice agent SaaS for Indian businesses. Phases 1–6 are implemented. Live account acceptance and a PostgreSQL-backed RLS run remain separate verification steps.

## Where the code is
- Project root: this repository root (`auralink/`).
- **Never read, print or package `backend/.env`.** It can hold real provider keys; packages include only `.env.example`.
- The final archive is generated only after the full verification suite passes.
- Read these first:
  - `auralink/README.md`
  - `auralink/docs/FEATURE_MATRIX.md`: the source of truth for status.
  - `auralink/docs/API.md`
  - `auralink/docs/DEPLOYMENT.md`
  - `auralink/docs/internal/PROVIDER_API_NOTES.md`: verified upstream endpoints. This is internal only.

## Stack
- **Backend:** FastAPI, SQLAlchemy 2, Alembic, Celery, Redis.
  - Redis is optional locally: tasks run eagerly when `REDIS_URL` is empty.
  - Database: SQLite locally, PostgreSQL in production.
  - Auth: Argon2 password hashing, PyJWT, Fernet encryption, httpx.
  - Backend dependencies are installed with the host Python; do not package local Python environment artifacts.
- **Frontend:** React, TypeScript, Vite, Tailwind v4, Radix primitives (shadcn-style), TanStack Query, React Hook Form + Zod, Recharts, sonner, lucide.
  - The voice SDK `@elevenlabs/client` 1.44.1 is lazy-loaded only for browser tests.
- **Deployment:** direct host services behind nginx (`deploy/nginx`), start scripts `start-local-windows.bat` and `start-local-macos-linux.sh`; Docker assets and workspace virtualenv artifacts have been removed.
- **Providers**, hidden behind adapters in `backend/app/integrations/`:
  - Telephony: Exotel, in `telephony/`.
  - Voice AI: ElevenLabs Agents, in `voice_ai/`.
  - Payments: Razorpay, in `payments.py`.

## Non-negotiable rules (from the original spec)
- **White-label:**
  - Never show the names Exotel, ElevenLabs or Razorpay anywhere in the customer or admin UI or API responses.
  - Never show provider URLs, IDs, logos or credentials.
  - Provider names may appear only inside `app/integrations/` and internal docs.
  - Tests scan responses for brand names. Keep doing that.
- **Don't invent endpoints:** verify against the current official docs before implementing any provider call. Record verified facts in `PROVIDER_API_NOTES.md`.
  - The `web-fetch` or general-purpose agents work well for this verification.
- **Never return or log secrets:**
  - Credentials are Fernet-encrypted in `integration_credentials`.
  - Master keys come only from env vars.
- **No fake data:**
  - Never hardcode success, fake costs or simulated profit.
  - Demo data must carry `is_demo=True` and be labelled "Demo" in the UI.
  - Estimates stay separate from actuals, and GST stays separate from revenue and profit.
- **Every button must work:** each visible control performs its action or is clearly marked unavailable.
  - Remove controls that can't be wired. The transfer-to-human setting was removed for this reason.
- **Friendly errors only:** go through `integrations/errors.friendly` / `to_app_error`. Never show raw upstream errors.
- **Testing:**
  - Automated tests mock providers at the HTTP layer with `HttpClient.transport` (`mock_http`).
  - Live accounts are used only for controlled acceptance tests, and only with my explicit go-ahead.
- **A feature isn't done just because its UI exists:** it needs a backend, tests and an updated FEATURE_MATRIX row with an honest status.
  - Statuses: ✅ implemented and tested, 🔑 awaiting credentials, 🏢 needs upstream activation, ⬜ not implemented.

## Architecture conventions (follow them)
- **Tenancy:**
  - `get_workspace_context` (header `X-Workspace-Id`) calls `bind_workspace`. A `do_orm_execute` hook then filters every `TenantScoped` model automatically.
  - `before_flush` stamps new rows with the workspace and raises `CrossTenantWrite` on writes to another workspace.
  - Cross-tenant reads need `.execution_options(skip_tenant_filter=True)`.
  - PostgreSQL RLS is also enabled on tenant and finance tables. Trusted cross-tenant operations call `bind_admin`; workspace operations set the transaction-local `auralink.workspace_id` scope.
  - Another tenant's object returns **404**, never 403.
- **Permissions:** `require_permission("x.y")`. The catalogue lives in `app/core/permissions.py` (21 permissions, 7 roles).
- **Errors:** `AppError(message, code, status, details)`. The envelope is `{"error":{code,message,details:{fields}},"correlation_id"}`.
- **Audit and limits:**
  - Record every meaningful mutation with `audit.record(...)`.
  - Plan limits go through `services/entitlements.ensure_capacity`. A limit returns 402; concurrency returns 429.
- **Money and time:** money uses `Numeric(14,2)` / `Decimal`; datetimes use the `UTCDateTime` type (always aware UTC).
- **Migrations:**
- Hand-written Alembic files with batch mode for SQLite (`0001`–`0007`). PostgreSQL RLS is enabled by migration `0006`; `0007` adds the report-delivery workspace index.
  - Verify each with `alembic upgrade head`, `alembic downgrade -1`, `alembic upgrade head` and `alembic check`.
- **Background work:** Celery tasks in `app/workers/tasks.py`. Beat covers phone-system checks, failed webhooks, conversation/cost sync, campaign dispatch, report delivery, billing cycles and dunning reminders.
- **Webhooks:**
  - Stored idempotently on unique `(source, idempotency_key)`, then processed by a task.
  - After 6 failures an event becomes `dead` and an admin can replay it.
- **Frontend:**
  - API client: `src/lib/api.ts` (`get/post/put/patch/del/upload/audioUrl`). The access token lives in memory; the refresh token is an httpOnly cookie.
  - Shared UI: `src/components/ui/*`.
  - Pages live in `src/pages/*` and are wired in `src/App.tsx`. Sidebar `soon` flags are in `components/layout/AppShell.tsx`.
  - Tests use `src/test/utils.tsx` (`mockFetch`, `renderApp`).

## Phase status

### Phase 1: Foundation ✅ COMPLETE
- Monorepo, config and production-safety guard; JSON logging with correlation IDs; security headers, CORS and rate limiting.
- 46-table schema with migrations and seed data: 7 roles, 21 permissions, and 3 plans (Starter ₹2,999, Growth ₹9,999, Scale ₹24,999).
- **Auth:** register, email verification, login with lockout, refresh rotation with reuse detection, sessions, password reset, invites, account deletion request.
- **Workspaces:** team management, RBAC, tenant isolation, audit log.
- **Billing:** plan selection with a 14-day trial, and usage meters.
- **Phone system:** platform-managed service status. Workspace users do not enter provider credentials or configure call flows.
- **Customer app:** dashboard with KPIs, charts, CSV export and a setup checklist; settings.
- **Admin console:**
  - Overview, customers (suspend, limits, plan and discount changes), versioned plans, platform settings, white-labelled infrastructure status, event delivery with dead-letter replay, audit log.
  - Profit calculation from actual costs only.
- **Webhooks:** telephony callbacks (URL token plus re-fetch), voice-AI post-call webhooks (HMAC), payment webhooks (HMAC, stored for replay).
- **Demo workspace:** labelled demo data.
- **Deployment:** direct host services, nginx, backup script and start scripts; no Docker assets.

### Phase 2: Agent Studio, voice library, knowledge base ✅ COMPLETE
- **Agent Studio:**
  - 12 industry templates; CRUD and duplicate; editor tabs for basics, voice, behaviour, knowledge, advanced, test and versions.
  - Multiple supported languages with one default, a voice selection for each enabled language, and automatic language switching.
  - Version on every save, with restore.
  - Activation checks; an active agent is deactivated automatically if it becomes invalid.
  - Sync to the voice engine with a status (pending, published or failed). Drafts work without a key.
  - Greeting preview, played through the backend.
  - Browser voice and text tests: a signed URL plus the SDK. Text mode uses `textOnly`, because the server-side simulate endpoint is deprecated.
- **Voice library:** full public shared catalogue served by provider pagination and search; verified multilingual metadata is saved for each browsed voice. The agent requires one default voice, with optional per-language overrides. Chosen shared voices are added to the platform provider account before agent sync. Search, previews and custom-text playback run through the backend, with cloning consent audited.
- **Knowledge base:**
  - CRUD; multi-file upload (PDF, DOCX, TXT, CSV; contents checked; 20 MB per file, 50 MB per request); web page, text and FAQ sources.
  - Background processing with retry; agents re-sync when their sources change.
  - Files are stored under `STORAGE_DIR`, shared by the API and worker through persistent host storage.
- **Onboarding:** steps 4–7.

### Phase 3: Phone numbers, AI calls, conversations ✅ COMPLETE
- **Numbers:**
  - Search and purchase available numbers inside Auralink, with provider charges shown, plan checks, managed routing and cost storage.
  - The platform-owned flow is assigned automatically, then the number is registered with the voice engine.
  - Assign an active agent; routing health and re-check; release the rented provider number in-app.
- **Inbound calls:** answered by the number's assigned agent. Call records are created from post-call `metadata.phone_call`.
- **Outbound test calls:** validation, rate limit, plan concurrency limit, failures recorded. Agent Studio provides a phone test form with any saved/synced agent, ready outbound number and destination; draft agents and unassigned outbound numbers can be tested before inbound activation.
- **Ingest:** shared by the webhook and the 10-minute backfill `sync_recent`, which also closes stale calls.
- **Conversations:** list with filters, search, paging and CSV export; detail with transcript, summary, captured data and call details; recording proxy (audited); manual sync.
- **Onboarding:** step 8 (go live), a checklist driven by real state.

### Current automated checks
- Backend: run the full pytest suite from `backend`.
- Frontend: run Vitest, strict TypeScript check and production Vite build from `frontend`.
- Latest checks: 78 backend tests passed; 34 frontend tests passed; TypeScript and production build pass.
- npm and Python dependency audits report no known vulnerabilities.
- Provider paths are covered with HTTP mocks; no live account acceptance has been run.

## Completed phases

### Phase 4: CRM, campaigns, reports ✅ IMPLEMENTED
- **Leads and contacts (CRM):**
  - CSV/XLSX import with column mapping, validation and E.164 normalisation.
  - Duplicate detection; tags, notes and lead status; consent fields.
  - Do-not-call list and opt-outs, enforced everywhere.
  - Models already exist; check `app/models/crm.py`.
- **Call campaigns:**
  - Audience from contacts or tags; agent and number; schedule with timezone; calling hours.
  - Concurrency limit; retries for no-answer or busy; DNC and consent checks before each dial.
  - Pause, resume and cancel; live progress.
  - Dispatch per call so DNC and consent are checked immediately before each dial. Campaigns use `outbound_call` with concurrency, scheduling, retry and cancellation controls.
- **Post-call email reports** to the workspace (opt-in per agent), and daily or weekly summary emails. Email service: `services/email.py`.
- **Business analytics page:** agent performance, outcomes, minutes and conversion, from real data only.
- `contacts`, `campaigns` and `reports` routes/pages are wired; the capability registry and Phase 4 tests cover these paths.

### Phase 5: Payments and finance ✅ IMPLEMENTED
- **Payments:**
  - Checkout, subscription activation, renewals, invoices with GST kept separate, refunds, payment history.
  - Process verified stored payment webhooks; activation, capture and refunds are idempotent.
  - Overage minutes and extra agents billed according to plan fields.
  - Dunning, and a past-due state with restriction.
- **Finance admin:**
  - Provider cost sync: telephony call `Price` from the call-details API, and voice-engine `cost_fiat` from conversations. Credits must never be treated as money.
  - Provider invoice upload, reconciliation of estimates against actuals.
  - Finance page supports currency-separated actuals, estimates, provider invoice uploads, reconciliation and CSV exports. No currency conversion is invented.

### Phase 6: Hardening and launch ✅ IMPLEMENTED
- PostgreSQL row-level security migration and transaction-local workspace/admin scoping.
- Maintenance mode blocks workspace APIs while leaving platform administration available.
- Optional: business hours and after-hours behaviour, and transfer to a human. They remain out of the customer UI; any future support must use a platform-owned flow.
- Security review and regression coverage for maintenance, tenant binding and duplicate webhook bursts.
- Controlled live acceptance tests with real accounts, and only with my explicit approval:
  1. Confirm the platform-managed phone service is ready.
  2. Search and purchase a number in Auralink.
  3. Assign the number to an active agent.
  4. Run an inbound call.
  5. Run an outbound test call.
  6. Check the post-call ingest.
  7. Check the recording.
  8. Run a payment test in test mode.
- Final docs and application ZIP are produced after the complete suite passes.

### Verification limits
- The current RLS and number-release migrations have not been executed against a PostgreSQL instance in this workspace. Run it and exercise cross-tenant reads/writes with a non-owner production role before launch.
- Provider credentials are not configured in the test environment. Checkout, live calling, provider cost sync and SMTP delivery have not been accepted against live accounts.
- Controlled live acceptance still requires my explicit go-ahead.

## How to run and verify
- **Backend:**
  ```
  cd auralink/backend
  # Set PYTHONPATH to the private dependency package directory created by the local start script.
  # Windows: $env:PYTHONPATH = "$env:LOCALAPPDATA\Auralink\python-packages;$PWD"
  # macOS/Linux: export PYTHONPATH="${XDG_CACHE_HOME:-$HOME/.cache}/auralink/python-packages:$PWD"
  python -m app.cli migrate
  python -m pytest -q -p no:logging
  ```
  To run the API locally: `python -m uvicorn app.main:app --port 8000`.
- **Frontend:**
  ```
  cd auralink/frontend
  npx tsc --noEmit
  npx vitest run
  npx vite build
  ```
  The dev server is defined in `.claude/launch.json` at the working-folder root (name `auralink-web`, port 5173, proxies `/api` to port 8000).
- **CLI:**
  - Admin account: `python -m app.cli create-admin --email= --name= --password=`
  - Demo workspace: `python -m app.cli seed-demo`
  - Local test accounts exist only in the local `auralink.db`. Use `example.com` addresses; `.test` and `.local` are rejected by the email validator.
- **Browser checks:** use test accounts on localhost only. Never submit made-up credentials to real providers.
- **Packaging:**
  - Zip the `auralink/` folder, excluding `node_modules`, `__pycache__`, `dist`, `.pytest_cache`, `.claude`, `storage`, `.env*` (but keep `.env.example`), `*.db`, `*.pyc`, `*.dump` and `*.pem`.
  - Then run `testzip()`, scan the entries for forbidden files, extract to a scratch folder, and run `migrate` plus the backend tests from the extracted copy.

## Known limitations to keep in mind
- **Knowledge status:** a source is "ready" once the voice engine accepts it; the engine reports no indexing status.
- **Browser tests:** they connect directly to the voice engine with a short-lived signed URL. Its host is visible in browser developer tools, but never in the UI.
- **Post-call phone metadata in webhooks:** this is inferred from the shared model. The backfill uses the documented conversation API.
- **Telephony status callbacks are unsigned:** they need a secret URL token, and the status is re-fetched from the API.
- **Model tiers:** the mapping in `services/agents.py` (`MODEL_TIERS`) should be re-checked when the engine's model list changes.

## Working style
- Show a short phase plan first, then work through it.
- Report status honestly, including what wasn't verified.
- Update FEATURE_MATRIX, API.md and README at the end of each phase, and deliver a tested ZIP.
