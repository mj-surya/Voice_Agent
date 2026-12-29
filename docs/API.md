# Auralink REST API (v1)

Base path: `/api/v1`. When `APP_ENV` isn't `production`, full interactive docs are at `/docs` and `/redoc`, and the schema is at `/openapi.json`.

**Request headers**

| Header | Value |
|---|---|
| `Authorization` | `Bearer <access token>` (15-minute JWT) |
| `X-Workspace-Id` | `<workspace id>`. Required on every workspace-scoped route. |
| `X-Requested-With` | `auralink`. Required on cookie-authenticated routes (`/auth/refresh`, `/auth/logout`). |

The refresh token is an httpOnly cookie scoped to `/api/v1/auth`.

**Error response**

```json
{"error": {"code": "...", "message": "...", "details": {"fields": {"email": "..."}}}, "correlation_id": "..."}
```

## Auth
| Method | Path | Notes |
|---|---|---|
| POST | /auth/register | Creates the user, a workspace and owner membership. Sends a verification email. |
| POST | /auth/login | Rate limited. Locks the account after 8 failed attempts. |
| POST | /auth/refresh | Rotates the refresh token. Reusing an old token revokes the session family. |
| POST | /auth/logout | |
| GET/PATCH | /auth/me | |
| POST | /auth/verify-email, /auth/resend-verification | |
| POST | /auth/forgot-password, /auth/reset-password | |
| POST | /auth/change-password | |
| GET | /auth/sessions | |
| DELETE | /auth/sessions/{id} | |
| POST/DELETE | /auth/delete-request | |
| GET | /auth/bootstrap-status | |
| POST | /auth/bootstrap-admin | |

## Workspace & team
| Method | Path |
|---|---|
| GET | /workspaces |
| POST | /workspaces |
| GET/PATCH | /workspace |
| PATCH | /workspace/onboarding |
| GET | /roles |
| GET | /meta/industries |
| GET | /workspace/members |
| PATCH/DELETE | /workspace/members/{id} |
| POST | /workspace/invitations |
| DELETE | /workspace/invitations/{id} |
| POST | /invitations/accept |
| GET | /audit-logs |

## Billing
| Method | Path |
|---|---|
| GET | /plans (public) |
| GET/POST | /billing/subscription |
| GET | /billing/invoices |
| GET | /billing/payments |
| POST | /billing/checkout `{plan_code, billing_cycle}` |
| POST | /billing/invoices/{invoice_id}/checkout |
| POST | /billing/extra-agents/checkout `{quantity}` |
| POST | /billing/subscription/cancel |

Checkout responses return a short-lived local checkout URL. Payment capture and subscription state change only after a verified payment webhook; the browser callback alone does not mark an invoice paid.

## CRM (`contacts.view` / `contacts.manage`)
| Method | Path | Notes |
|---|---|---|
| GET/POST | /contacts | List or add contacts. |
| PATCH/DELETE | /contacts/{id} | Update or remove a contact. |
| POST | /contacts/{id}/opt-out | Mark a contact opted out. |
| GET/POST | /contacts/suppressions | List or add do-not-call entries. |
| DELETE | /contacts/suppressions/{id} | Remove an entry. |
| POST | /contacts/import/preview | Preview mapped CSV/XLSX columns. |
| POST | /contacts/import | Import CSV/XLSX with explicit mapping or matching headers. |

Contact consent and suppression are checked immediately before outbound dials.

## Campaigns (`campaigns.view` / `campaigns.manage`)
| Method | Path | Notes |
|---|---|---|
| GET/POST | /campaigns | List or create a campaign from contacts/tags. |
| GET | /campaigns/{id} | Includes live counts by state. |
| POST | /campaigns/{id}/start, /pause, /resume, /cancel | Schedule and control dispatch. |

## Reports (`reports.view` / `reports.manage`)
| Method | Path | Notes |
|---|---|---|
| GET | /reports/analytics?start=&end=&agent_id= | Call outcomes, minutes, agent results and conversions. |
| GET/PUT | /reports/settings | Per-call opt-in and daily/weekly email summaries. |

## Dashboard & capabilities
| Method | Path |
|---|---|
| GET | /dashboard/summary?start=&end= |
| GET | /capabilities |

## Connections
| Method | Path | Notes |
|---|---|---|
| GET | /connections/phone-system | Returns the platform-managed service status; never accepts workspace provider credentials. |
| POST | /connections/phone-system/recheck | Re-check the platform service (`connections.manage`). |

## Agent Studio (`agents.view` to read; `agents.manage` to change; `calls.place` to test)
| Method | Path |
|---|---|
| GET | /agents/templates, /agents/options |
| GET/POST | /agents |
| GET/PUT/DELETE | /agents/{id} |
| POST | /agents/{id}/duplicate, /activate, /deactivate, /sync |
| GET | /agents/{id}/versions |
| POST | /agents/{id}/versions/{n}/restore |
| POST | /agents/{id}/preview-greeting → audio/mpeg |
| POST | /agents/{id}/test-session → `{session_id, connection_url, mode}` (short-lived signed URL) |
| POST | /agents/{id}/test-session/{session_id}/result |

Agent updates accept `language` as the default, `supported_languages` as the enabled set, and `language_voices` as optional voice overrides. The default language must be in the supported set and needs one default voice; other languages inherit that voice unless an override is selected. The voice engine receives an appropriate TTS model for each language preset and automatic language detection.

## Voice library
| Method | Path |
|---|---|
| GET | /voices?q=&language=&gender=&category=library\|cloned&page=&page_size= |
| GET | /voices/{id}/preview → audio/mpeg (proxied) |
| POST | /voices/{id}/speak `{text}` → audio/mpeg |
| POST | /voices/clone (multipart: name, description?, consent=true, consent_name, samples[]) |
| DELETE | /voices/{id} (own cloned voices that no agent uses) |
| POST | /admin/voices/sync (super admin) |

The voice list pages and searches the complete public shared library from the provider, while also including account and workspace voices. Public pages are imported into the local catalogue as they are browsed; verified-language metadata is retained so multilingual voices appear for each language they support. An agent needs one default voice; each other language may use that default or an optional voice override. The backend adds selected shared voices to the platform provider account before syncing the agent.

## Knowledge base (`knowledge.manage` to change)
| Method | Path |
|---|---|
| GET/POST | /knowledge-bases |
| GET/PATCH/DELETE | /knowledge-bases/{id} |
| POST | /knowledge-bases/{id}/documents/files (multipart `files`, ≤10 per request) |
| POST | /knowledge-bases/{id}/documents/url, /text, /faq |
| POST | /knowledge-bases/documents/{doc_id}/retry |
| PUT/DELETE | /knowledge-bases/documents/{doc_id} |

## Phone numbers (`numbers.view` / `numbers.manage`)
| Method | Path | Notes |
|---|---|---|
| GET | /numbers | Lists numbers owned by this workspace. |
| GET | /numbers/available?country=IN&number_type=Landline&region=KA&contains=1234 | Searches current provider inventory. `country` is an ISO country code; `number_type` is `Landline`, `Mobile` or `TollFree`; region and contains are optional. The response includes one-time and monthly provider charges. |
| POST | /numbers/purchase `{number, country, number_type, region?, label?}` | Rechecks availability, enforces plan capacity, buys and routes the number, and records provider cost. |
| PATCH | /numbers/{id} `{label}` | Rename an owned number. |
| DELETE | /numbers/{id} | Releases the provider number and removes its AI routing. |
| PUT | /numbers/{id}/agent `{agent_id, direction}` | Assign an active agent. |
| POST | /numbers/{id}/sync | Re-check routing. |

## Calls & conversations
| Method | Path |
|---|---|
| POST | /calls/test `{number_id, agent_id?, to_number}` (`calls.place`) |
| GET | /calls/live |
| GET | /conversations?q=&agent_id=&direction=&channel=&outcome=&start=&end=&page= |
| GET | /conversations/{id} |
| GET | /conversations/{id}/recording → audio |
| POST | /conversations/sync |

Test calls can use any saved, synced agent and any ready outbound number, including a draft agent or a number not yet assigned for inbound calls. The test destination is validated and suppression rules still apply.

## Admin (super admin only)
| Method | Path |
|---|---|
| GET | /admin/overview?include_demo= |
| GET | /admin/customers?q=&status= |
| GET | /admin/customers/{id} |
| POST | /admin/customers/{id}/suspend, /admin/customers/{id}/activate |
| PUT | /admin/customers/{id}/limits, /admin/customers/{id}/subscription |
| GET/POST | /admin/plans |
| PUT/DELETE | /admin/plans/{id} |
| GET | /admin/plans/{id}/versions |
| GET | /admin/settings |
| PUT | /admin/settings/{key} |
| GET | /admin/integrations |
| GET | /admin/webhooks |
| POST | /admin/webhooks/{id}/replay |
| GET | /admin/audit-logs |
| GET | /admin/finance?include_demo= | Currency-separated revenue, actual cost and estimates. |
| GET | /admin/finance/export.csv?include_demo= | Export actual revenue/cost ledger rows. |
| POST | /admin/finance/provider-invoices | Multipart provider invoice upload and estimate reconciliation. |
| GET | /admin/finance/provider-invoices/{id}/file | Download an uploaded provider invoice. |
| GET | /admin/payments?include_demo= | Recent captured payments. |
| POST | /admin/payments/{id}/refund `{amount, reason?}` | Request a partial or full refund; signed webhook confirms it. |

## Webhooks (called by providers)
| Method | Path | Verification |
|---|---|---|
| POST | /webhooks/telephony/{workspace_id}/{token} | URL token, then the call status is re-fetched from the provider |
| POST | /webhooks/voice-ai | HMAC signature header |
| POST | /webhooks/payments | HMAC signature header |

## Health
| Method | Path |
|---|---|
| GET | /health |
| GET | /health/ready |
| GET | /meta/app |

Maintenance mode blocks workspace-scoped routes with `503 maintenance_mode`; platform administrators and signed webhook/health routes remain available.
