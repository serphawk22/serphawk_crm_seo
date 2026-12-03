# Optional Recall.ai Meeting Bot Integration — Architecture & Activation Guide

## Overview
Recall.ai is integrated into the AI Meeting Facilitator as an **optional, disabled-by-default** recording and transcription provider.

- **Browser recording & OpenAI transcription** remain fully functional and independent.
- **GCS / RustFS (S3-compatible) storage** remains the permanent recording storage backend.
- **Recall.ai is never activated automatically** merely because credentials exist in the environment; both `FAC_RECALL_ENABLED=true` and the per-tenant SuperAdmin feature `facilitator_recall` (child of `facilitator`) must be enabled.

---

## Database Migration Status & Execution Order
As verified on the Neon PostgreSQL 18.7 staging database (`facilitator`):
- `001_init.sql`: Applied
- `002_crm_task_link.sql`: Applied (and `fac_settings.sync_crm_tasks` already exists and matches `FacSettings`)
- `003_export_links.sql`: **Pending** (`fac_export_links` + `fac_export_links_tenant_idx`)
- `004_recall_bots.sql`: **Pending** (`fac_recall_bots`, `fac_recall_webhook_events`, `fac_recall_bots_active_meeting_uidx`, `fac_ai_summaries_auto_transcript_uidx`)

Before applying migrations on staging or production:
1. Verify database identity and confirm a recent backup / restorable Neon branch exists.
2. Apply migrations in order using the direct (non-pooled) PostgreSQL URL (`FAC_DIRECT_URL`):
   - `addons/facilitator/migrations/003_export_links.sql`
   - `addons/facilitator/migrations/004_recall_bots.sql`
3. Record each applied migration version and SHA-256 checksum in `fac_schema_migrations`.

---

## Environment Variables
| Variable | Default | Purpose |
|---|---|---|
| `FAC_RECALL_ENABLED` | `false` | Master server switch (`true` to enable Recall.ai routes/UI). |
| `FAC_RECALL_API_KEY` | unset | Recall.ai API token (`Authorization: Token <key>`). |
| `FAC_RECALL_REGION` | `us-west-2` | Recall.ai API regional cluster (e.g., `us-west-2`, `us-east-1`, `eu-central-1`). |
| `FAC_RECALL_WEBHOOK_SECRET` | unset | Standard Webhooks / Svix signing secret (`whsec_...`). |

---

## Future Company Activation Steps (When Recall.ai Is Purchased)
1. **Obtain Credentials:** Create/obtain the Recall.ai API key, cluster region, and webhook signing secret (`whsec_...`) from the Recall.ai dashboard.
2. **Configure Webhook Endpoint:** Point Recall.ai webhooks to:
   `https://<your-api-domain>/facilitator/api/v1/public/webhooks/recall`
   Subscribe to bot, recording, and transcript lifecycle events (`bot.*`, `recording.*`, `transcript.*`).
3. **Set Environment Variables:** Set `FAC_RECALL_ENABLED=true`, `FAC_RECALL_API_KEY`, `FAC_RECALL_REGION`, and `FAC_RECALL_WEBHOOK_SECRET` in the target environment (staging first).
4. **Apply Pending Migrations:** After confirming a database backup/restore point, apply `003_export_links.sql` and `004_recall_bots.sql`.
5. **Enable Per-Tenant Feature:** In SuperAdmin tenant feature controls, enable `facilitator` and `facilitator_recall` for the authorized pilot tenant(s).
6. **Verify End-to-End:**
   - Manually launch a bot on a controlled test meeting from the AI Summary tab (`POST /facilitator/api/v1/meetings/{id}/ai/bot`).
   - Confirm Svix/Standard Webhooks signature verification (`200 OK`), `audio_mixed` download -> GCS/RustFS upload (`FacRecording` `source="BOT"`), transcript sync (`FacTranscript`), and automatic summary creation.
   - Verify OpenAI fallback when `transcript.failed` occurs with a stored recording.
   - Confirm the browser recorder still works independently when Recall is disabled for another tenant.
