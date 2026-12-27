# ElevenLabs Conversational AI → NewCRM Integration — Implementation Plan

## Goal

Every time an ElevenLabs agent finishes a conversation on **WhatsApp** or the **website widget**, the CRM:

1. Receives the full transcript (user + agent turns) through the tenant's ElevenLabs **post-call webhook**.
2. Creates a new lead or attaches the conversation to the existing lead (matched by external id, phone or email).
3. Stores the conversation, every message, and the **audio recording** (fetched from ElevenLabs and stored in the Supabase media bucket) against the lead.
4. Records a journey event on the lead (`whatsapp.conversation_completed` / `webchat.conversation_completed`).
5. Lets tenant admins configure ElevenLabs credentials, channel mappings and **turn off the bot replies** from CRM settings (WhatsApp only — widget bot replies are managed in ElevenLabs because there is no documented API).
6. Captures lead attribution (`landing_page_url`, `referrer_url`, `utm_*`, `gclid`/`fbclid`/..., `extra_params`) into `lead_attributions` from the tracking data ElevenLabs echoes in the webhook (widget `dynamic_variables`, WhatsApp prefilled first message, optional `referral` object).

The integration is **multi-tenant, self-serve**: no ElevenLabs partnership. Each tenant creates its own ElevenLabs account, imports its WhatsApp number, creates a workspace webhook and an API key, and pastes them into CRM → Settings → ElevenLabs.

## Decisions (from product owner)

| # | Decision |
|---|---|
| 1 | Lead source is derived from the **channel**: WhatsApp chats → source **WhatsApp** (`slug: whatsapp`), website widget chats → source **Website** (`slug: website`). Both sources are auto-provisioned per tenant; a channel can optionally override the source. ElevenLabs does not send page URL / UTM metadata automatically, so attribution is captured from what it *does* echo: the website widget must pass `page_url`/`utm_*`/`gclid`/`fbclid` via `dynamic-variables` (returned in `conversation_initiation_client_data.dynamic_variables`), and the website WhatsApp icon can embed the tracking URL in the prefilled `wa.me` message (returned as the first transcript turn). Meta click-to-WhatsApp ad referral metadata (`ctwa_clid`, campaign/creative, `source_url`) is **not** exposed by ElevenLabs (per their WhatsApp FAQ), so CTWA ad attribution cannot be captured through ElevenLabs today. |
| 2 | **Audio recordings are required.** Audio is fetched via the ElevenLabs API (`GET /v1/convai/conversations/{id}/audio`) and stored in the existing Supabase media bucket (`CATALOG_STORAGE_BUCKET`, currently `nextcrm-media`). The `post_call_audio` webhook is **not** enabled (payload can exceed 50 MiB and the API body limit). |
| 3 | Manual free-form replies from the CRM are **not required**. Required: a per-channel switch to turn the bot's replies off. WhatsApp is supported via ElevenLabs `PATCH /v1/convai/whatsapp-accounts/{phone_number_id}` (`enable_messaging`). The website widget cannot be toggled from CRM (no documented API) — the UI shows this clearly. |
| 4 | The website widget is the ElevenLabs snippet; the CRM does not control it. Lead fields for widget chats therefore come from ElevenLabs **analysis data collection** + dynamic variables. |
| 5 | Same as point 1 (channel-based source; attribution from widget dynamic variables / WhatsApp prefilled message). |

## Architecture Overview

```
ElevenLabs (tenant workspace)
   │  POST post_call_transcription  (HMAC signed)
   ▼
POST /api/v1/webhooks/elevenlabs/{workspace_token}      (public, CSRF-exempt, signature verified first)
   │  verify ElevenLabs-Signature: t=<ts>,v0=<hex HMAC-SHA256(secret, "<t>.<raw body>")>
   │  idempotent via webhook_events (tenant, provider, event_type, external_event_id)
   ▼
Integrations · IngestionService
   ├─ resolve channel (whatsapp / website) from metadata + agent mapping
   ├─ extract contact fields (data_collection_results, dynamic_variables, whatsapp metadata)
   ├─ collect attribution inputs (widget dynamic_variables, WhatsApp first message, referral)
   ├─ find lead: crm_lead_id → channel identity → phone → email → create / update
   │     ├─ new lead uses auto-provisioned source "WhatsApp" / "Website" (or channel override)
   │     └─ attribution parsed via LeadService (create_lead / update_lead) → lead_attributions
   ├─ upsert conversations + conversation_messages (transcript)
   ├─ LeadService.record_event(...)
   └─ Background: fetch MP3 → upload to Supabase media bucket → audio_status = ready
   ▼
Inbox APIs (tenant members) ──► CRM Inbox + Lead drawer "Conversations" tab
```

### Data model (migration `0010_elevenlabs_inbox`)

| Table | Purpose |
|---|---|
| `elevenlabs_workspaces` | One row per tenant: encrypted `api_key_enc`, encrypted `webhook_secret_enc`, unique `webhook_token` (part of the webhook URL), `is_active`, `settings` JSONB, `last_verified_at`. |
| `elevenlabs_channels` | Per-tenant channel mapping: `channel` (`whatsapp` / `website`), `agent_id`, `phone_number_id` (WhatsApp), `label`, optional `lead_source_id`, `bot_enabled`, `is_active`. |
| `conversations` | One row per ElevenLabs conversation: `lead_id`, `channel`, unique `(tenant_id, external_conversation_id)`, contact fields, `summary`, `duration_seconds`, `started_at`/`ended_at`, `message_count`, audio fields (`audio_storage_path`, `audio_mime_type`, `audio_size_bytes`, `audio_status`, `audio_synced_at`), `metadata` JSONB. |
| `conversation_messages` | Transcript turns: `conversation_id`, `direction`, `sender`, `kind` (`text`/`voice`/`file`), `body`, `sequence`, `sent_at`, `duration_seconds`, `source_medium`, `attachment_metadata`, `metadata`. |
| `lead_channel_identities` | Stable channel identity → lead mapping: unique `(tenant_id, channel, external_user_id)` (WhatsApp user id, widget visitor id, ...). |
| `webhook_events` | Inbound webhook idempotency/audit log: unique `(tenant_id, provider, event_type, external_event_id)`, `status` (`processing`/`processed`/`failed`/`ignored`), `attempts`, `error_message`, `payload`. |

All tables are tenant-scoped, have `created_at`/`updated_at` + `set_updated_at()` triggers, and deny-by-default RLS (revoke `anon`/`authenticated`, single `service_role` policy).

### New backend modules

- `backend/libs/security/field_crypto.py` — Fernet encrypt/decrypt for `*_enc` columns (`INTEGRATION_ENCRYPTION_KEY`, fallback derived from `AUTH_JWT_SECRET_KEY` with a domain prefix).
- `backend/libs/common/config.py` — `ElevenLabsConfig` (`ELEVENLABS_*`) and `IntegrationsConfig` (`INTEGRATION_*`).
- `backend/libs/contracts/models/integration.py`, `conversation.py` — ORM models + column constants + serializers (registered in `migrations/env.py`).
- `backend/services/integrations/src/`
  - `adapters/elevenlabs.py` — signature verification, conversation audio download, WhatsApp account PATCH, API key check.
  - `adapters/supabase_media.py` — upload / signed URL / public URL to the media bucket (`ELEVENLABS_MEDIA_BUCKET` → `CATALOG_STORAGE_BUCKET` → `SUPABASE_STORAGE_BUCKET`).
  - `services/elevenlabs_service.py` — tenant workspace config (`GET`/`PUT`/verify) and channel CRUD + bot toggle.
  - `services/ingestion_service.py` — webhook event claim, contact extraction, lead match/create, transcript persistence, lead event.
  - `services/audio_service.py` — download recording from ElevenLabs and upload to Supabase; retryable, idempotent.
  - `api/routers.py` (`/api/v1/integrations/elevenlabs`), `api/webhooks.py` (`/api/v1/webhooks/elevenlabs/{token}`), `api/schemas.py`.
- `backend/services/inbox/src/` — read APIs for conversations, messages, recording URL, recording sync.
- Gateway: `backend/api_gateway/src/routes/integrations.py`, `inbox.py`; `main.py` includes routers + status entries; `csrf.py` adds `/api/v1/webhooks` to public endpoints.

### API endpoints

**Admin (tenant admin only):**

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/integrations/elevenlabs` | Workspace config summary (masked secrets, webhook token/path, channels). Auto-creates workspace/token on first read. |
| PUT | `/api/v1/integrations/elevenlabs` | Save/update `api_key`, `webhook_secret` (encrypted) and/or `is_active`. Omitted fields unchanged; empty string clears. |
| POST | `/api/v1/integrations/elevenlabs/verify` | Validate stored API key against ElevenLabs; updates `last_verified_at`. |
| POST | `/api/v1/integrations/elevenlabs/channels` | Add channel mapping (`channel`, `agent_id`, `phone_number_id?`, `label?`, `lead_source_id?`, `bot_enabled?`). |
| PATCH | `/api/v1/integrations/elevenlabs/channels/{id}` | Edit mapping; `bot_enabled` on WhatsApp calls ElevenLabs first. Website toggle rejected (manage in ElevenLabs). |
| DELETE | `/api/v1/integrations/elevenlabs/channels/{id}` | Remove mapping (conversations are kept). |

**Public webhook:**

| Method | Path | Description |
|---|---|---|
| POST | `/api/v1/webhooks/elevenlabs/{webhook_token}` | Verify signature over raw body → claim event → ingest → return 200 `{status, conversation_id, lead_id}`. 401 on bad signature (no retry), 5xx on transient failure (retried by ElevenLabs). |

**Inbox (any tenant member):**

| Method | Path | Description |
|---|---|---|
| GET | `/api/v1/inbox/conversations` | List conversations (filters `channel`, `status`, `lead_id`, `q`; pagination). Includes summary, contact, lead name, last message preview, audio status. |
| GET | `/api/v1/inbox/conversations/{id}` | Conversation detail with messages. |
| GET | `/api/v1/inbox/conversations/{id}/recording` | Recording URL (signed URL with TTL; public URL fallback). |
| POST | `/api/v1/inbox/conversations/{id}/recording/sync` | Retry download/upload from ElevenLabs (force refresh). |

### Ingestion rules (summary)

- **Signature**: `ElevenLabs-Signature` header `t=<unix>,v0=<hex>`; expected `hex = HMAC-SHA256(secret, f"{t}.{raw_body}")`; reject `|now - t| > ELEVENLABS_WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS` (default 1800s); constant-time compare. Verified **before** JSON parsing.
- **Events**: only `post_call_transcription` is processed. Other events (`post_call_audio`, `call_initiation_failure`, ...) are recorded as `ignored` and acknowledged 200.
- **Idempotency**: unique `(tenant_id, provider, event_type, external_event_id=conversation_id)`. Processed → 200 duplicate. Failed/processing → increment attempts and retry. Conversation/message upserts are also conflict-safe.
- **Channel detection**: WhatsApp metadata present or initiation source contains `whatsapp` → `whatsapp`; initiation source contains widget/web/website → `website`; otherwise configured channel by `agent_id`; fallback `website`. Unknown channel/agent combinations are auto-registered in `elevenlabs_channels` so they appear in settings.
- **Lead matching**: `crm_lead_id` dynamic variable → `lead_channel_identities` (channel + external user id) → `leads.phone` (digit-normalised; last-10 fallback) → `leads.email` (case-insensitive) → create new lead.
- **Source**: channel `lead_source_id` if configured, else auto-provisioned `WhatsApp` / `Website` source (found by slug or case-insensitive name, created once per tenant).
- **Attribution**: parsed with `parse_attribution` and written to `lead_attributions` on lead creation (`create_lead`) or merged into an existing lead (`update_lead`, non-empty values overwrite, emits `attribution.captured`). Inputs: (a) widget `conversation_initiation_client_data.dynamic_variables` — every variable except `system__*`, `secret__*` and contact/identity keys (`name`, `email`, `phone`, `user_id`, `crm_lead_id`, ...); camelCase keys are normalised; `page_url`/`landing_url`/`referrer_url`/`utm_*`/`gclid`/`fbclid`/`campaign_id`/`ad_id`/... map to columns, explicit variables override URL query params, unknown keys land in `extra_params`; (b) for WhatsApp, the first user turn of the transcript (prefilled `wa.me` `?text=` becomes this turn; a URL with query params sets `landing_page_url` + params, bare `key=value` pairs are parsed); (c) a `referral` / `whatsapp_referral` object if present in WhatsApp or call metadata (future-proofing for Meta CTWA referral data: `source_url`, `ctwa_clid`, `source_id` → `ad_id`). Empty/no tracking data writes no attribution row.
- **Contact fields**: `analysis.data_collection_results` (unwrap `{value, ...}`) + `conversation_initiation_client_data.dynamic_variables` + WhatsApp metadata (`customer_phone_number`, `whatsapp_user_id`, `whatsapp_phone_number_id`). Accepted aliases: name; email/email_address; phone/phone_number/customer_phone_number/mobile. New leads without a name become `WhatsApp Lead` / `Website Chat Lead`.
- **Messages**: user → `inbound`/`contact`; agent → `outbound`/`agent`. `source_medium=audio` → `kind=voice` with duration estimated from turn timestamps; `file_inputs` kept in `attachment_metadata`. `sent_at = started_at + time_in_call_secs`.
- **Lead event**: type `whatsapp.conversation_completed` (source `whatsapp`) or `webchat.conversation_completed` (source `api`), `external_id=external_conversation_id`, `duration_seconds=call_duration_secs`, payload = summary/counts/channel (no transcript in event payload; transcript lives in `conversation_messages`).
- **Audio**: after 200 response, background task downloads MP3 and uploads to `elevenlabs/recordings/{tenant_id}/{conversation_id}.mp3`, marks `audio_status=ready`; failures mark `failed` with a short sanitised error in `metadata.audio_error`. Manual sync endpoint retries.

## Phase Plan

### Phase 0 — Per-tenant ElevenLabs setup (manual, documented for admins)

For each client ElevenLabs account (no partnership needed):

1. Create the agent (WhatsApp + website widget) in ElevenLabs.
2. Import/connect the WhatsApp Business number; note the **phone number ID** and **agent ID**.
3. Create a **workspace webhook**:
   - URL: `https://<CRM_API_HOST>/api/v1/webhooks/elevenlabs/<webhook_token>` (token is shown in CRM → Settings → ElevenLabs).
   - Copy the generated **HMAC secret** into CRM.
   - Enable **retries**.
   - Subscribe to **`post_call_transcription` only**. Do **not** enable `post_call_audio` (CRM fetches audio through the API).
   - Attach the webhook to the agent (Post-call webhooks settings).
4. Create an ElevenLabs **API key** (`xi-api-key`) with Conversations read + WhatsApp account permissions and save it in CRM.
5. In the agent's **Analysis → Data collection**, add fields with ids/names `name`, `email`, `phone` so leads get populated for WhatsApp and especially the website widget.
6. **Attribution** (`lead_attributions`: source, campaign, `fbclid`, `gclid`, ...):
   - **Website widget** — ElevenLabs does **not** send the page URL, referrer or query params automatically. Pass them as widget `dynamic-variables` (returned in the webhook under `conversation_initiation_client_data.dynamic_variables`). Set them on the embedded element before the chat starts:

     ```html
     <script src="https://unpkg.com/@elevenlabs/convai-widget-embed" async type="text/javascript"></script>
     <elevenlabs-convai id="crm-chat" agent-id="YOUR_AGENT_ID"></elevenlabs-convai>
     <script>
       (function () {
         var TRACKING = ['utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content',
                         'gclid', 'gbraid', 'wbraid', 'fbclid', 'msclkid', 'ttclid', 'li_fat_id'];
         var current = { page_url: location.href };
         if (document.referrer) current.referrer_url = document.referrer;
         new URLSearchParams(location.search).forEach(function (value, key) {
           if (TRACKING.indexOf(key) !== -1 && value) current[key] = value;
         });
         var stored = {};
         try { stored = JSON.parse(sessionStorage.getItem('crm_attribution') || '{}'); } catch (e) {}
         // Current page wins for page_url/tracking params; first-touch fills the rest.
         var merged = Object.assign({}, stored, current);
         try { sessionStorage.setItem('crm_attribution', JSON.stringify(merged)); } catch (e) {}
         var apply = function () {
           var el = document.getElementById('crm-chat');
           if (el) el.setAttribute('dynamic-variables', JSON.stringify(merged));
         };
         if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', apply);
         else apply();
       })();
     </script>
     ```

     `page_url` → `landing_page_url` (its query params are parsed too); explicit `utm_*`/`gclid`/`fbclid`/... variables override URL params; unknown variables go to `extra_params`; `system__*`, `secret__*` and contact fields are ignored. Since ElevenLabs widget conversations do not run conversation-initiation webhooks or server-side hooks per conversation, this client-side attribute is the only way to attach page tracking.
   - **WhatsApp / Click-to-WhatsApp ads** — ElevenLabs does not expose Meta ad referral metadata (`ctwa_clid`, campaign/creative, `source_url`) to the agent, dynamic variables or webhooks (ElevenLabs WhatsApp FAQ), and the conversation-initiation webhook for inbound WhatsApp only carries `caller_id`/`called_number`. WhatsApp leads therefore get the channel source `WhatsApp` only, unless the first message contains a tracking URL (see next point).
   - **Website WhatsApp icon** — `wa.me` links carry no metadata, but the prefilled `?text=` becomes the chat's first user message, which the CRM parses for a URL (with query params) or `key=value` pairs. Include the landing URL when the page has tracking params:

     ```html
     <a id="wa-chat" href="https://wa.me/923001234567" target="_blank" rel="noopener">Chat on WhatsApp</a>
     <script>
       (function () {
         var TRACKING = ['utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content',
                         'gclid', 'gbraid', 'wbraid', 'fbclid', 'msclkid', 'ttclid', 'li_fat_id'];
         var params = new URLSearchParams(location.search);
         var hasTracking = TRACKING.some(function (key) { return params.get(key); });
         var text = 'Hi, I would like to know more.';
         if (hasTracking) text += ' ' + location.href;
         document.getElementById('wa-chat').href =
           'https://wa.me/923001234567?text=' + encodeURIComponent(text);
       })();
     </script>
     ```
7. Optional: add an "End conversation" tool to the agent so chats close promptly and webhooks fire sooner.
8. In CRM → Settings → ElevenLabs add a channel mapping per agent/number (or rely on auto-discovery) and optionally map a specific lead source; toggle the WhatsApp bot on/off from the channel list.
9. Production: ensure `SECURITY_TRUSTED_HOSTS` includes the API host and the CRM API is reachable over HTTPS.

### Phase 1 — Schema, models, config & crypto (backend foundation)

- Add `docs/elevenlabs-integration-plan.md` (this document).
- Add `IntegrationsConfig` + `ElevenLabsConfig` in `backend/libs/common/config.py`; document env vars in `backend/env.template`:
  - `INTEGRATION_ENCRYPTION_KEY` (Fernet key or passphrase; falls back to a key derived from `AUTH_JWT_SECRET_KEY`).
  - `ELEVENLABS_API_BASE_URL`, `ELEVENLABS_MEDIA_BUCKET`, `ELEVENLABS_WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS`, `ELEVENLABS_AUDIO_SYNC_ENABLED`, `ELEVENLABS_HTTP_TIMEOUT_SECONDS`.
- Add `backend/libs/security/field_crypto.py` (encrypt/decrypt `enc:v1:` values; never logs plaintext).
- Add ORM models `backend/libs/contracts/models/integration.py` and `conversation.py`; register both in `backend/libs/db/migrations/env.py`.
- Add migration `0010_elevenlabs_inbox` (down_revision `0009_lead_assignment_owner`): enums, 6 tables, indexes, updated_at triggers, RLS deny-by-default.

### Phase 2 — ElevenLabs adapters, admin config APIs & webhook ingestion

- Adapters:
  - `ElevenLabsAdapter` (signature verify, `get_conversation_audio`, `update_whatsapp_account`, `check_api_key`).
  - `SupabaseMediaAdapter` (upload, delete, signed URL, public URL; bucket resolution incl. `CATALOG_STORAGE_BUCKET=nextcrm-media`).
- Services:
  - `ElevenLabsService`: workspace auto-provision (`GET`), save credentials (`PUT`), verify key, channel create/update/delete, bot toggle (WhatsApp remote PATCH, website rejected).
  - `IngestionService`: signature-verified processing with idempotent webhook events, channel resolution, contact extraction, lead matching/creation with auto source, conversation + transcript persistence, lead journey event, background audio scheduling.
  - `AudioService`: download + upload + status transitions; manual sync.
- Routers + schemas:
  - Admin router `/api/v1/integrations/elevenlabs` (admin guard).
  - Public webhook router `/api/v1/webhooks/elevenlabs/{webhook_token}` (raw body read, verify-before-parse, `BackgroundTasks` for audio).
- Gateway wiring: new route modules, include routers, `/api/v1/status` entries, mount log update.
- CSRF: add `/api/v1/webhooks` to `CSRFProtectionMiddleware.PUBLIC_ENDPOINTS`.

### Phase 3 — Inbox read APIs

- `InboxService`: list/detail conversations with messages, lead join, last-message preview; recording URL (signed, fallback public); recording sync delegation to `AudioService`.
- Inbox router `/api/v1/inbox` (any tenant member) + schemas.
- Gateway route `inbox.py` mounted in `main.py`.

### Phase 4 — Frontend: Settings ElevenLabs panel, Inbox wiring, Lead conversations

- `frontend/src/lib/api/endpoints.ts`: add `integrations` and `inbox` endpoint groups.
- Settings → new **ElevenLabs** tab (admins; push `?tab=elevenlabs`):
  - Credentials card: API key + webhook secret password fields (write-only; shows "configured"), save, verify, active toggle.
  - Webhook URL (copyable) built from API base + returned webhook path; setup checklist (post_call_transcription only, retries on, no post_call_audio).
  - Channels table: channel tag, agent id, phone number id, label, mapped lead source (or auto WhatsApp/Website), bot-enabled Switch (WhatsApp toggles via API; website disabled with tooltip), edit/delete, add channel drawer.
- Inbox feature:
  - Replace mock data with real APIs (`api.ts`, `hooks.ts`), keep existing UI components/types via a normalizer.
  - `VoiceNotePlayer`: real `<audio>` playback and download when a recording URL is available (keeps simulated fallback for legacy mock voice notes).
  - Conversation list + thread pull from `/inbox/conversations`; composer disabled (read-only transcripts; no manual reply by decision).
  - Show conversation-level recording player + audio status (pending/ready/failed with retry).
- Lead drawer: add **Conversations** tab (edit mode) listing the lead's conversations with channel/date/summary/transcript/recording reuse of inbox components.

### Phase 5 — Verification & rollout

- `python -m compileall backend` and gateway import smoke test (with env satisfied) to confirm routes/middleware load.
- Apply migration `0010_elevenlabs_inbox` via `backend/scripts/run_migration.ps1`; confirm `alembic current`.
- Unit test signature verification (valid/invalid/stale) without network.
- End-to-end webhook simulation with a signed sample `post_call_transcription` payload against the local API: verify conversation, messages, lead, source, event, and duplicate delivery handling.
- Manual sync recording test once a tenant API key is configured.
- Frontend `npm run lint` + `npm run build`.
- Reminder: backend env additions require restarting `next-api` (container hot-reload watches source; env changes need restart).

### Deferred / out of scope (documented limitations)

- **Manual human replies from CRM** — not required; ElevenLabs-managed WhatsApp has no free-form reply API. Turning the bot off (`enable_messaging=false`) leaves messages unanswered in ElevenLabs (no forwarding to CRM).
- **Website widget bot toggle** — not exposed by ElevenLabs API; manage it in the ElevenLabs dashboard. CRM rejects toggle requests for website channels with a clear message.
- **Ad/CTWA attribution via ElevenLabs** — ElevenLabs does not expose Meta click-to-WhatsApp ad referral metadata (`ctwa_clid`, campaign/creative, `source_url`) to agents, dynamic variables or webhooks, and `wa.me` ad links carry no metadata. WhatsApp lead source stays channel-based (WhatsApp) unless the first message includes a tracking URL (website WhatsApp icon pattern above). Widget/website attribution works through widget `dynamic-variables`. The parser is future-proofed for a `referral` / `whatsapp_referral` object if ElevenLabs adds support.
- **`post_call_audio` webhook** — not used; recordings are fetched via API because of payload size limits.

## Implementation Status

All five phases are implemented.

| Phase | Status | Evidence |
|---|---|---|
| 1 — Schema, models, config & crypto | Done | Migration `0010_elevenlabs_inbox` applied; `alembic current` = `0010_elevenlabs_inbox (head)`. |
| 2 — Adapters, admin APIs & webhook ingestion | Done | Routes mounted (`/api/v1/integrations/elevenlabs*`, `/api/v1/webhooks/elevenlabs/{token}`); `/api/v1/status` reports `integrations` + `inbox` operational. |
| 3 — Inbox read APIs | Done | `/api/v1/inbox/conversations*` mounted; gateway smoke import lists all routes. |
| 4 — Frontend Settings, Inbox & Lead conversations | Done | Settings → ElevenLabs tab (admin), Inbox wired to real APIs with recording player/status, Lead drawer Conversations tab (edit mode). |
| 5 — Verification | Done | See checks below. |

Verification checks run:

- `python -m compileall` on gateway, integrations, inbox, contracts, security and common — exit 0.
- Gateway import smoke test in `next-api` — all routers mounted (health, auth, users, tenants, stages, sources, tags, catalog, leads, integrations, webhooks, inbox).
- Unit tests `backend/tests/unit/integrations/test_elevenlabs_signature.py` — 9 passed (valid, tampered body, wrong secret, stale/future timestamps, tolerance override, multiple `v0` signatures, uppercase hex, malformed headers), and `backend/tests/unit/integrations/test_elevenlabs_attribution.py` — 10 passed (widget dynamic variables → attribution columns, explicit override, contact/system/secret exclusion, camelCase, WhatsApp prefilled first message, referral object, no-tracking case). Run with `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest backend/tests/unit/integrations -q` locally because the installed `pytest-postgresql` plugin needs `pkg_resources`.
- Signed end-to-end webhook simulation against the running local API (temporary isolated tenant, cleaned up): invalid signature → 401; WhatsApp `post_call_transcription` → lead + source `whatsapp` + 3 voice messages (durations, `time_in_call_secs`, file attachment) + `whatsapp.conversation_completed` event + channel identity + auto-registered channel + `webhook_events` processed; duplicate delivery → `duplicate` with `attempts=1`; website widget chat → lead + source `website` + `webchat.conversation_completed`; `post_call_audio` → `ignored`; Inbox service list/detail returned both conversations and transcript.
- Frontend `npx tsc -b`, ESLint on touched features and `npm run build` — all clean.
- Manual sync recording test still requires a real tenant ElevenLabs API key (no audio key is stored in dev).
