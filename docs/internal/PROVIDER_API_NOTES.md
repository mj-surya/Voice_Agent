# Provider API notes (INTERNAL — engineering only)

> Never surface provider names, endpoints or IDs in the product UI. This file documents what the adapters in
> `backend/app/integrations/` call. Verified against official docs on **2026-12-26**. Re-verify before changing an adapter.

## Telephony provider (Exotel) — `integrations/telephony/`
Auth: HTTP Basic `api_key:api_token`. Hosts: India `api.in.exotel.com`, Singapore `api.exotel.com`.

| Purpose | Call | Notes |
|---|---|---|
| Validate credentials / phone inventory | `GET /v2_beta/Accounts/{sid}/IncomingPhoneNumbers` | Connection checks use number inventory because the platform API key does not need billing-data access. |
| Optional account balance | `GET /v1/Accounts/{sid}/Balance.json` | Returns `Account.BalanceData.{Balance,Currency,PricingPlan}`; not required for connection checks. |
| Search purchasable numbers | `GET /v2_beta/Accounts/{sid}/AvailablePhoneNumbers/{country}/{type}` | Optional `InRegion`, `Contains`, `IncomingSMS`; results include `phone_number`, `region`, `number_type`, `one_time_price`, `rental_price` and currency. A no-match response can be 404. |
| List purchased numbers | `GET /v2_beta/Accounts/{sid}/IncomingPhoneNumbers` | v2_beta, no `.json`. `{page,page_size,incoming_phone_numbers[]}` |
| Purchase number | `POST /v2_beta/Accounts/{sid}/IncomingPhoneNumbers` | `PhoneNumber`, `VoiceUrl?`, `FriendlyName?` (pick from Available Numbers first) |
| Assign number → flow | `PUT /v2_beta/Accounts/{sid}/IncomingPhoneNumbers/{exophone_sid}` | `VoiceUrl=http://my.exotel.com/{sid}/exoml/start_voice/{app_id}` |
| Connect call to flow | `POST /v1/Accounts/{sid}/Calls/connect.json` | `From, CallerId, Url, CallType=trans, TimeLimit≤14400, StatusCallback, StatusCallbackEvents[]` |
| Call details | `GET /v1/Accounts/{sid}/Calls/{CallSid}.json` | `Status, Duration, Price, RecordingUrl, StartTime, EndTime` |
| Bulk calls (cost reconciliation) | `GET /v1/Accounts/{sid}/Calls.json` | `DateCreated=gte:..;lte:..` (≤1 month), `PageSize≤100`, cursor from `Metadata.NextPageUri` |
| Status callbacks | (inbound to us) | **Not signed.** We use a secret token in the URL and re-fetch call details as the source of truth. Provider retries 2× on non-2xx |
| Inbound AI capability | Platform account must have an enabled Voicebot applet or an ExoML/Legs route. Account activation and shared flow provisioning are platform-level prerequisites; no customer setup is exposed. |

India number purchases need approved KYC on the provider account. Auralink searches and purchases through its platform-owned account; customers do not configure the provider.

## Voice AI engine (ElevenLabs) — `integrations/voice_ai/`
Base `https://api.elevenlabs.io`, header `xi-api-key`.

| Purpose | Call |
|---|---|
| Account | `GET /v1/user` |
| Usage (units, not currency) | `GET /v1/usage/character-stats` (ms timestamps; **deprecated** upstream — migrate to workspace analytics) |
| Voices | `GET /v2/voices` (`search, page_size≤100, next_page_token, voice_type…`) |
| Agents | `POST /v1/convai/agents/create` → `{agent_id}`; `GET/PATCH/DELETE /v1/convai/agents/{id}`; `POST /v1/convai/agents/{id}/duplicate` |
| Knowledge | `POST /v1/convai/knowledge-base/{file,url,text}` → `{id}`; `GET /v1/convai/knowledge-base`; `DELETE /v1/convai/knowledge-base/{id}?force=true`; attach via `conversation_config.agent.prompt.knowledge_base[] = {id,name,type}` |
| Browser test | `GET /v1/convai/conversation/get-signed-url?agent_id=` → `{signed_url}` |
| Conversations | `GET /v1/convai/conversations` (cursor, agent_id, call_start_after_unix…); `GET …/{id}` (cost in `metadata.cost_fiat` / `metadata.charging`, not `metadata.cost`); `GET …/{id}/audio` |
| Phone numbers | `POST /v1/convai/phone-numbers` with `provider:"exotel", phone_number, label, account_sid, api_key, api_token, api_subdomain, app_id` → `{phone_number_id}`; list returns a bare array; `PATCH /{id}` `{agent_id}` |
| Outbound via telephony | `POST /v1/convai/exotel/outbound-call` `{agent_id, agent_phone_number_id, to_number, conversation_initiation_client_data?}` |
| Batch calling | `POST /v1/convai/batch-calling/submit` `{call_name, agent_id, recipients[], agent_phone_number_id?, scheduled_time_unix?, target_concurrency_limit?}` |
| Post-call webhooks | Header `ElevenLabs-Signature: t=<ts>,v0=<hex>`; `v0 = HMAC-SHA256(secret, "<ts>.<raw body>")`; types `post_call_transcription`, `post_call_audio`, `call_initiation_failure` |

| Agent config (PATCH = partial merge) | `conversation_config.turn.{turn_timeout (7), silence_end_call_timeout (-1)}`, `tts.{voice_id, stability, similarity_boost (0.8), speed}`, `agent.{first_message, language, prompt.{prompt, llm, temperature, knowledge_base}}`, `conversation.max_duration_seconds`, `platform_settings.data_collection{id:{type, description}}` |
| TTS (previews) | `POST /v1/text-to-speech/{voice_id}` `{text, model_id}`; `eleven_flash_v2_5` used (turbo v2/v2.5 deprecated) |
| Instant voice clone | `POST /v1/voices/add` multipart `name, files[], remove_background_noise?, description?` → `{voice_id, requires_verification}`; no consent field upstream (ToS requires it) so Auralink records consent itself |
| Delete voice | `DELETE /v1/voices/{voice_id}` → `{status:"ok"}` |
| Knowledge status | No RAG index status on `GET /v1/convai/knowledge-base/{id}`; files ≤ 20 MB |
| Simulate conversation | `POST /v1/convai/agents/{id}/simulate-conversation` **deprecated** (removal 2026-10-31) — not used |
| Browser SDK | `@elevenlabs/client` 1.44.1: `Conversation.startSession({signedUrl, textOnly?, onConnect, onDisconnect, onMessage({message, role}), onError, onModeChange})`, `sendUserMessage`, `setMicMuted`, `endSession` |

| Register purchased number with voice engine (verified 2026-12) | `api_subdomain` = region host (`api.in.exotel.com` / `api.exotel.com`); `app_id` = trailing number of the ExoML flow URL (Voicebot applet flow); inbound agent = the number's assigned agent (`PATCH /v1/convai/phone-numbers/{id} {agent_id}`) |
| Voicebot applet stream URL | `wss://api.elevenlabs.io/v1/convai/conversation/exotel` (EU/IN residency hosts exist); one applet per account handles both legs |
| Post-call phone metadata | `metadata.phone_call {type:"exotel", direction, phone_number_id, agent_number, external_number, call_sid, stream_sid}`; `metadata.termination_reason` |
| Conversations list | `status` initiated/in-progress/processing/done/failed; `direction`; filter `agent_id`, `phone_number_ids`, `call_start_after_unix`; `has_more`/`next_cursor` |
| Exotel numbers list paging | `Page` (0-based), `PageSize` (default 50); envelope `incoming_phone_numbers[]` |

## Payment gateway (Razorpay) — `integrations/payments.py`
Webhook header `X-Razorpay-Signature` = hex HMAC-SHA256 of raw body with webhook secret; `X-Razorpay-Event-Id` used for idempotency.

Verified against the official API and integration pages on **2026-12-26**:

| Purpose | Call / rule | Product adapter behavior |
|---|---|---|
| Subscription plan | `POST /v1/plans` with `period`, `interval`, and `item.{name,amount,currency}` | Create one immutable remote plan per local plan version, cycle and GST rate. |
| Create subscription | `POST /v1/subscriptions` with `plan_id`, `total_count`, optional `start_at`, and `notes` | Local activation is still driven only by a verified webhook. |
| Cancel subscription | `POST /v1/subscriptions/{id}/cancel` with `cancel_at_cycle_end` | Existing paid plans are scheduled to end when a replacement starts. |
| One-time invoice/add-on order | `POST /v1/orders` with integer minor-unit `amount`, `currency`, `receipt`, and `notes` | Local invoice id is carried in notes to map the capture event. |
| Refund | `POST /v1/payments/{id}/refund` with minor-unit amount and receipt | A signed refund event completes accounting. Refund calls are never automatically retried. |
| Checkout | `https://checkout.razorpay.com/v1/checkout.js` | A short-lived local token opens hosted Checkout. Checkout callback signature is HMAC-SHA256 of `order_id|payment_id` or `subscription_id|payment_id`; callback only marks authorization pending webhook confirmation. |
| Subscription events | `subscription.activated`, `subscription.authenticated`, `subscription.charged`, `subscription.halted`, `subscription.cancelled`, `subscription.completed` | These update subscription state only after webhook HMAC verification. |
| Payment/order/refund events | `payment.captured`, `payment.failed`, `order.paid`, `invoice.paid`, `refund.created`, `refund.processed`, `refund.failed` | Captures, failures and refunds are idempotent by stored event id and remote object id. |

Primary references: [standard Checkout integration](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps), [subscription testing and API](https://razorpay.com/docs/my/payments/subscriptions/test), [subscription webhook events](https://razorpay.com/docs/webhooks/subscriptions), [payment webhook events](https://razorpay.com/docs/webhooks/orders), and [webhook verification](https://razorpay.com/docs/webhooks).

## Batch calling verification (not used for campaign dispatch)
Official list, get and cancel paths were checked on **2026-12-26**: `GET /v1/convai/batch-calling/workspace`, `GET /v1/convai/batch-calling/{batch_id}`, and `POST /v1/convai/batch-calling/{batch_id}/cancel`. Campaigns use individual outbound calls so DNC and consent can be re-checked immediately before each dial.
References: [list batches](https://elevenlabs.io/docs/api-reference/batch-calling/list), [get a batch](https://elevenlabs.io/docs/api-reference/batch-calling/get), [cancel a batch](https://elevenlabs.io/docs/api-reference/batch-calling/cancel).
