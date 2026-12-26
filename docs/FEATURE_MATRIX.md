# Auralink — feature completion matrix

**Release:** Phase 6 (full application) · **Date:** 2026-12-26

Statuses: ✅ **Implemented and tested** · 🔑 **Implemented but awaiting real credentials** · 🏢 **Requires upstream account activation** · ⬜ **Not implemented**

"Tested" means automated tests run against the real FastAPI app and database, with upstream services mocked at the
HTTP layer. Nothing has been exercised against live provider accounts yet; every live-provider path is marked 🔑.

## Platform foundation
| Area | Status | Evidence |
|---|---|---|
| Monorepo, config, structured JSON logging, correlation IDs, error envelope | ✅ | `backend/app/core/*`, `test_health_demo.py` |
| Database: 46 normalised tables, Decimal money, FKs, indexes, unique constraints | ✅ | `app/models/*`, `alembic/versions/0001_initial_schema.py` |
| Alembic migrations + reference-data seed (roles, permissions, plans) | ✅ | `python -m app.cli migrate` |
| Production-safety guard (refuses dev secrets / SQLite / demo mode) | ✅ | `test_production_config_guard` |
| Health / readiness endpoints | ✅ | `test_health` |
| Security headers, CORS allow-list | ✅ | `app/main.py` |
| Dependency audit (frontend and backend requirements) | ✅ | `npm audit`; `pip-audit` (no known vulnerabilities) |
| Rate limiting (Redis or in-process) | ✅ | `core/ratelimit.py` on auth routes |
| Platform telephony credentials stay server-side and are absent from customer responses | tested | `test_phone_system_is_platform_managed_and_hides_credentials` |
| Audit logging (workspace + platform) | ✅ | `test_role_change_and_removal_revokes_access`, `test_plan_crud_is_versioned_and_audited` |
| Direct host deployment, Nginx TLS + CSP, backups and log rotation | documented; deployment not run here | `docs/DEPLOYMENT.md`, `deploy/` |

## Authentication & accounts
| Feature | Status |
|---|---|
| Register (creates workspace + owner) · login · logout | ✅ |
| Argon2 password hashing, policy, account lockout | ✅ |
| JWT access (15 min) + httpOnly refresh cookie with rotation & reuse detection | ✅ |
| Email verification · forgot / reset password · change password (signs out other devices) | ✅ (console email; SMTP 🔑) |
| Session list / revoke · profile · account-deletion request | ✅ |
| Super-admin bootstrap (CLI, or one-time token-gated endpoint) | ✅ |

## Workspaces, team & tenancy
| Feature | Status |
|---|---|
| Workspace isolation enforced in the ORM (auto `workspace_id` criteria + cross-tenant write guard) | ✅ `test_tenancy.py` |
| PostgreSQL row-level security as a second layer | ✅ policy migration and tenant/admin binding tests; PostgreSQL server acceptance still pending |
| 7 roles, 21 permissions, backend-enforced | ✅ `test_rbac.py` |
| Invite (email-bound, expiring), accept, change role, remove, revoke invites | ✅ |
| Plan limits (agents / numbers / users) incl. admin overrides | ✅ |

## Customer app
| Feature | Status |
|---|---|
| Design system, logo, responsive shell, mobile nav | ✅ |
| Onboarding steps 1–3 (profile, plan/trial, managed phone service) | ✅ |
| Onboarding steps 4–7 (create agent, configure, add knowledge, browser test) | ✅ (test step needs the voice key: 🔑) |
| Onboarding step 8 (go live): live checklist; completes only when a number is live with an active agent | ✅ |
| Dashboard: KPIs, charts, date filter, CSV export, setup checklist, alerts | ✅ (real data; zeros until calls exist) |
| Settings: profile, password, sessions, deletion, business profile, team, activity log | ✅ |
| Billing: plans, trial, paid checkout, invoices, payment history, extra agents, cancellation | ✅ mocked · 🔑 live credentials |
| Maintenance setting enforced for workspace routes | ✅ `test_phase6_hardening.py` |

## Telephony
| Feature | Status | Evidence |
|---|---|---|
| Platform-managed service readiness and re-check; no per-workspace credential form | tested with provider mocks; platform credentials required | `test_integrations.py` |
| Provider number catalogue search by country, type, region and digits, with displayed charges | tested with provider mocks; live platform account required | `test_calls.py` |
| In-app purchase with plan limits, live availability re-check and purchase/rental cost storage | tested with provider mocks; live platform account required | `test_purchase_route_assign_and_test_call` |
| Managed AI flow assignment, voice engine registration and routing health | tested with provider mocks; platform inbound calling must be enabled | `test_calls.py` |
| Agent assignment, route re-check and provider number release | tested with provider mocks; live platform account required | `test_routing_failure_is_friendly_and_release` |
| Inbound and outbound AI calls; call records, test-call validation and plan concurrency limits | tested with provider mocks; live platform account required | `test_calls.py` |
| Business hours, after-hours behaviour and human transfer | not implemented | Not exposed in the customer UI. |
| CRM contacts: CSV/XLSX mapping, validation, E.164 normalisation, tags, status, notes, consent, duplicate detection | implemented and tested | `test_phase4_crm_campaigns_reports.py` |
| Do-not-call entries and opt-outs enforced at manual and campaign dial time | implemented and tested | `test_phase4_crm_campaigns_reports.py` |
| Campaign audience, schedule/timezone/calling window, concurrency, retries, pause/resume/cancel and progress | mocked provider path; voice credentials required | `test_phase4_crm_campaigns_reports.py` |

## Voice AI
| Feature | Status |
|---|---|
| Multiple supported agent languages, one default language, per-language voice selection and automatic language switching | tested with provider mocks; live engine required | `test_multilingual_agent_uses_default_and_language_specific_voices` |
| Adapter: account, voices, agents CRUD/duplicate, signed URL, knowledge, conversations, phone import, outbound, batch, usage | 🔑 written to verified schemas |
| Post-call webhook: signature verification, idempotent storage, transcript + summary ingestion | ✅ mocked · 🔑 live |
| Agent Studio: 12 templates, CRUD, duplicate, editor (basics, voice, behaviour, knowledge, advanced), plan limits | ✅ mocked · 🔑 live |
| Publish/sync to voice engine with status (pending / published / failed); drafts work without the key | ✅ mocked · 🔑 live |
| Activation checks (greeting, instructions, voice, engine) and deactivate; active agents auto-deactivate if made invalid | ✅ |
| Version history on every save; view and restore (restore creates a new version) | ✅ |
| Greeting preview (TTS proxied through backend) | ✅ mocked · 🔑 live |
| Browser voice and text testing (signed URL + official browser SDK, lazy-loaded), test feedback saved | 🔑 — needs live key; not covered by automated tests (requires microphone + live engine) |
| Voice library: catalogue sync, language/gender/type filters, language-specific shared voice loading, previews and custom text proxied through backend | ✅ mocked · 🔑 live |
| Voice cloning: consent checkbox + speaker name required, audio magic-byte validation, audited, cloned voices private to workspace, delete when unused | ✅ mocked · 🔑 live |
| Knowledge base: CRUD, multi-file upload (PDF/DOCX/TXT/CSV, magic-byte checked, 20 MB), web page, text, FAQ editor | ✅ mocked · 🔑 live |
| Knowledge processing via worker with status, friendly failure reasons, retry; agents re-synced when sources change | ✅ mocked · 🔑 live |
| Call transfer to a human number | ⬜ needs telephony routing (Phase 3) — not shown in the UI |
| Conversations: list with search/filters/pagination/CSV, detail with transcript, summary, captured data, call details | ✅ |
| Recordings streamed through the backend (access is audited) | ✅ mocked · 🔑 live |
| Post-call ingest shared by webhook and a 10-minute backfill sync (repairs missed webhooks, closes stale calls) | ✅ mocked · 🔑 live |
| Per-call email opt-in and daily/weekly workspace summaries | ✅ console email; SMTP 🔑 |
| Analytics: agent performance, outcomes, minutes and conversions from stored calls | ✅ |

## Admin console
| Feature | Status |
|---|---|
| Overview: customers, subscriptions, MRR/ARR, calls, minutes, dead events | ✅ |
| Customers: search, filter, detail, suspend/activate, custom limits, change plan/discount/extra agents | ✅ |
| Plans: create/edit/disable/delete-when-safe, **versioned** pricing history | ✅ |
| Platform settings (brand, localisation, billing defaults, security, maintenance, notifications), audited | ✅ maintenance mode enforced |
| Infrastructure status (white-labelled) & capability registry | ✅ |
| Event delivery: list, dead-letter, replay | ✅ |
| Cost actuals from call details and conversation-reported fiat cost; usage credits are not treated as money | ✅ mocked · 🔑 live credentials |
| Provider invoice uploads, estimate reconciliation, GST separation, demo exclusion and CSV export | ✅ |
| Profit totals separated by currency; no exchange-rate conversion is invented | ✅ |

## Payments
| Feature | Status |
|---|---|
| Webhook signature verification + idempotent storage | ✅ |
| Checkout, verified activation/renewals, GST invoices, payment history, refunds, overage and extra-agent billing | ✅ mocked · 🔑 live credentials |
| Past-due status, call/change restriction and scheduled payment reminders | ✅ |

## Tests
* Backend: 76 passed with `python -m pytest -q -p no:logging` from `backend`.
* Frontend: 31 passed; one billing checkout test fails because its expected plan button is not rendered. `npm run typecheck` and `npm run build` pass.
* `npm audit` and `pip-audit -r requirements.txt` report no known vulnerabilities.

## Known limitations (Phase 2)
* **Knowledge "ready" status.** The voice engine has no indexing-status field. A source is marked *ready* once the engine accepts it.
* **Browser tests connect directly to the engine.** They use a short-lived signed URL. No API key reaches the browser. The engine's host name is visible in browser developer tools during a test, but never in the UI. Hiding it completely would need a WebSocket relay.
* **Model tiers.** Fast, Balanced and Advanced map to engine model ids that were checked against the docs in 2026-12 (`services/agents.py: MODEL_TIERS`). Re-check them when the engine changes its model list.
* **Text-mode testing.** The engine's server-side simulation endpoint is deprecated, so text tests use the browser SDK's text-only mode instead.

## Known limitations (Phase 3)
* **The phone-call details in post-call results are inferred.** The voice engine's API reference documents them on the conversation model the webhook uses, but its webhook example doesn't show them. The backfill sync reads the conversation API, where they are documented, so missed or partial webhooks get repaired.
* **Status callbacks aren't signed.** The phone provider doesn't sign them, so they need a secret URL token and the call status is re-fetched from its API. Outbound calls go through the voice engine, so call results come from post-call data.
* **No live test against real accounts yet.** Every provider path is tested against mocks that follow the documented request and response shapes. The first real call should be a controlled acceptance test.

## Known limitations (Phases 4–6)
* **PostgreSQL runtime RLS is not exercised in this workspace.** The migration and transaction-local scope binding are in place; SQLite tests cover ORM scope and admin switching. Run the migration and tenant-isolation acceptance checks against PostgreSQL before launch.
* **Provider credentials are not configured in the test environment.** Checkout, live calling, provider cost sync and SMTP delivery are mocked or locally captured. Do not treat this as live account acceptance.
* **Campaign dispatch is per call.** This keeps consent and suppression checks immediately before each dial; provider-side batch execution is intentionally not used.
* **Business hours/after-hours routing and transfer to a human remain unbuilt.** They are not exposed in the customer UI and would need platform-owned shared flow work.
