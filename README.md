# Auralink

Auralink is a multi-tenant, white-label SaaS platform for AI voice agents. Businesses use it to set up AI agents that answer and place phone calls.

> **Release status: Phase 6 (full application), built on Phases 1–5.** The application includes:
> - accounts and authentication
> - workspaces, roles and tenant isolation
> - the database schema and migrations
> - the provider adapter layer
> - the platform-managed phone service and number marketplace
> - the dashboard
> - billing trials, paid checkout, invoices and payment history
> - CRM contacts, consent-safe campaigns, analytics and opt-in email reports
> - platform finance, actual cost sync, invoice reconciliation and exports
> - the admin console (customers, plans, finance, settings, audit log and event delivery)
>
> Phase 2 adds Agent Studio, the voice library and knowledge base. Phase 3 adds number routing, inbound and outbound calls, conversations and recordings. Phase 4 adds CRM, campaigns and reports. Phase 5 adds payment processing and finance. Phase 6 adds PostgreSQL row-level security and maintenance enforcement. **[docs/FEATURE_MATRIX.md](docs/FEATURE_MATRIX.md)** lists the implementation evidence and remaining acceptance limits.

## Quick start (local)

Requirements: **Python 3.11+** (tested on 3.14) and **Node.js 20+** (tested on 24).

```bash
# Windows
start-local-windows.bat
# macOS / Linux
./start-local-macos-linux.sh
```

The script does the following:
1. Installs backend dependencies into a private package folder outside the project.
2. Copies `backend/.env.example` to `backend/.env` if no `.env` exists.
3. Runs migrations.
4. Seeds reference data and the **demo workspace**.
5. Starts the API on <http://localhost:8000> and the web app on <http://localhost:5173>.

Interactive API docs are at <http://localhost:8000/docs> in development.

### First steps
1. **Create the platform administrator:**
   ```bash
   cd backend
   # Windows PowerShell
   $env:PYTHONPATH = "$env:LOCALAPPDATA\Auralink\python-packages;$PWD"
   python -m app.cli create-admin
   # macOS/Linux
   export PYTHONPATH="${XDG_CACHE_HOME:-$HOME/.cache}/auralink/python-packages:$PWD"
   python3 -m app.cli create-admin
   ```
   Alternatively, set `ADMIN_BOOTSTRAP_TOKEN` and call `POST /api/v1/auth/bootstrap-admin` once.
2. **Register a customer** at <http://localhost:5173/register>. Onboarding starts automatically.
3. **Open the demo workspace (optional).** Sign in as `demo@example.com` with password `DemoAuralink2026` (override with `DEMO_PASSWORD`). Every row in it is flagged `is_demo`, and the UI shows a "simulated data" banner. Demo data is excluded from admin financial figures. The seed refuses to run when `DEMO_MODE=false`.
4. **Configure platform services** in `backend/.env` privately. Restart the API afterwards.
   - The voice AI, payment and Exotel keys stay on the server.
   - Workspaces search, buy and manage phone numbers inside Auralink; customers never enter provider keys or configure a call flow.

Emails (verification, reset, invitations) are printed to the API log while `EMAIL_BACKEND=console` is set. Set SMTP variables to send them for real.

## Architecture

```
auralink/
  backend/                 FastAPI · SQLAlchemy 2 · Alembic · Celery
    app/core/              config, db, security (Argon2/JWT), crypto (Fernet), tenancy, errors, logging, rate limiting
    app/models/            46 tables (identity, billing, agents, telephony, crm, calls, finance, platform)
    app/api/routes/        auth, workspaces/team, billing, CRM, campaigns, reports, dashboard, admin, webhooks, health
    app/services/          auth, billing, campaigns, CRM, reports, finance, entitlements, connections, audit, email
    app/integrations/      provider adapters (internal only)
      base.py              HTTP client: timeouts, retry/backoff, error classification
      errors.py            provider error -> customer-friendly message
      capabilities.py      registry of implemented / awaiting credentials / requires activation / not implemented
      telephony/           client, accounts, numbers, calls, webhooks, voicebot, billing
      voice_ai/            client, agents, voices, knowledge, conversations, phone, usage, webhooks, analysis
      payments.py
    app/workers/           Celery app + tasks (webhook processing, retries, dead-letter, periodic re-checks)
    alembic/               migrations
    tests/                 pytest suite
  frontend/                React 18 · TypeScript · Vite · Tailwind v4 · TanStack Query · RHF + Zod · Recharts · Radix
  deploy/                  nginx (local/prod), backups, env templates
  docs/                    feature matrix, deployment, API, internal provider notes
```

Key design decisions:
- **Tenant isolation is enforced in the backend, not the UI.** Each request binds its SQLAlchemy session to the caller's workspace. The ORM adds a `workspace_id` filter and refuses cross-tenant writes. PostgreSQL adds row-level security as a second layer. A user who requests another tenant's workspace gets a 404.
- **White-label.** Provider names, endpoints and IDs live only in `app/integrations/` and in `docs/internal/`. Customer and admin responses contain friendly, generic messages. A test checks that the admin infrastructure page never contains provider brand names.
- **Honesty.**
  - Unbuilt features are listed in the capability registry and shown as "not available yet".
  - Provider account activation and KYC are platform-level prerequisites; workspaces do not need to contact or configure a phone provider.
  - Gross profit is calculated from **actual** costs only. Estimates are reported separately, GST is separate from profit, and currencies are not combined without an exchange rate.
  - Paid subscription status can only come from verified payment webhooks.
- **Secrets.** Telephony credentials are platform environment settings and are never returned to workspaces. Other encrypted integration data uses Fernet (`ENCRYPTION_KEY`). Logs scrub token, password and key patterns.
- **Webhooks.** Every webhook is verified, stored once (unique `(source, idempotency_key)`), processed by a worker with retries, and marked `dead` after 6 failures. Dead events can be replayed from the admin console.
  - Telephony callbacks are unsigned upstream, so they need a secret URL token. The authoritative call status is then re-fetched from the API.

## Tests

```bash
cd backend
# Windows PowerShell: $env:PYTHONPATH = "$env:LOCALAPPDATA\Auralink\python-packages;$PWD"
# macOS/Linux: export PYTHONPATH="${XDG_CACHE_HOME:-$HOME/.cache}/auralink/python-packages:$PWD"
python -m pytest -q -p no:logging
cd frontend && npm test -- --run
cd frontend && npm run typecheck && npm run build
```

External services are mocked at the HTTP-transport layer (`HttpClient.transport = httpx.MockTransport(...)`). PostgreSQL row-level security and live provider acceptance need separate checks against configured services. Controlled live tests require explicit approval.

## Deployment
See **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** for direct Linux host deployment. It covers PostgreSQL, Redis, Celery worker and beat, Nginx with TLS, migrations, backups and monitoring.
For a temporary Render demo, see **[docs/RENDER_TEMP_DEMO.md](docs/RENDER_TEMP_DEMO.md)**. It deploys a free frontend, API and Postgres database from `render.yaml` and lists the Free tier limits.

## Configuration
Every setting is in `backend/.env.example`. In production the API **refuses to start** if any of these are true:
- `SECRET_KEY` is weak or the default
- `ENCRYPTION_KEY` is missing
- the database is SQLite
- `DEMO_MODE=true`
