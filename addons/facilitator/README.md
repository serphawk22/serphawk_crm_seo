# Facilitator (CRM add-on)

Meeting management inside SERP Hawk CRM: meetings, calendar, dashboard, participants, invites/updates/cancellations
(+ICS), RSVP, reminders, notes and minutes, action items, Facilitator's own task list, recordings → transcripts →
AI summaries → automatic minutes, reports and CSV/XLSX exports.

- **Backend:** this folder. All routes are under `/facilitator/api/v1/...` (registered by `addons/__init__.py`,
  guarded so an error here never stops the CRM). Feature key `facilitator` (`modules/features.py`); default from
  `FACILITATOR_DEFAULT_ON`.
- **Frontend:** `frontend/src/facilitator/**` and pages under `frontend/src/app/facilitator/**`. The SDK calls
  `/api/backend/facilitator/...` (the CRM's Next.js proxy adds the CRM token and host signature). The CRM copy is
  the source of truth; do not re-run `frontend/scripts/sync-facilitator.mjs`.

## Data
- Own Postgres database **`facilitator`** (`FAC_DATABASE_URL`, migrations use `FAC_DIRECT_URL`). Tables `fac_*`,
  own SQLModel metadata, so the CRM's `create_all` never creates them in `neondb`.
- **Never writes to the CRM database.** Users, tenants, contacts, leads and clients are read from the CRM
  (`directory.py`). CRM ids are ints in the database and strings in JSON; "companies" are `client:<id>` / `lead:<id>`.
- Every tenant row has `tenant_id`; always use `FacSession` (tenant filter + stamping). Mutations write
  `fac_activity_log` (never notes/transcript/summary content).
- Migrations: `python -m addons.facilitator.migrate` (ledger `fac_schema_migrations`; refuses the CRM database).
  New schema change = new file `migrations/00N_<name>.sql`; never edit `001_init.sql`.

## Background jobs
Postgres queue `fac_jobs` (`FOR UPDATE SKIP LOCKED`, retries/backoff), no Redis. Locally the API runs the worker
in-process (`FAC_WORKER_IN_PROCESS=true`). In production run a separate worker:
`python -m addons.facilitator.worker` with `FAC_WORKER_IN_PROCESS=false` on the API.

## Environment (`FAC_*`, see `.env.example`)
| Name | Purpose |
|---|---|
| `FAC_DATABASE_URL`, `FAC_DIRECT_URL` | facilitator database (runtime / migrations) |
| `FACILITATOR_DEFAULT_ON` | feature on by default for tenants without a feature row |
| `FAC_EMAIL_MODE` | `dev` (SMTP to Mailpit), `fake` (tests), `live` (CRM mailer) |
| `FAC_SMTP_HOST`, `FAC_SMTP_PORT`, `FAC_MAIL_FROM` | dev SMTP |
| `FAC_STORAGE_BACKEND` | `auto` (default: GCS if `FAC_GCS_BUCKET` set, else RustFS), `gcs`, or `rustfs` |
| `FAC_GCS_BUCKET`, `FAC_GCS_PROJECT`, `FAC_GCS_CREDENTIALS_FILE`, `FAC_GCS_SIGNING_SERVICE_ACCOUNT` | Google Cloud Storage for recordings and exports (staging/prod). Bucket + CORS must be provisioned in GCP; changing providers does not migrate existing objects. |
| `FAC_S3_ENDPOINT`, `FAC_S3_PUBLIC_ENDPOINT`, `FAC_S3_REGION`, `FAC_S3_BUCKET`, `FAC_S3_ACCESS_KEY`, `FAC_S3_SECRET_KEY` | S3/RustFS recordings and exports (local dev) |
| `FAC_AI_FAKE` | fake AI (always on in tests) |
| `FAC_OPENAI_API_KEY` (else `OPENAI_API_KEY`), `FAC_OPENAI_SUMMARY_MODEL`, `FAC_OPENAI_TRANSCRIBE_MODEL` | OpenAI |
| `FAC_AI_RATE_LIMIT_PER_MIN` | AI requests per user per minute (default 10) |
| `FAC_FFMPEG_PATH`, `FAC_FFPROBE_PATH` | if ffmpeg is not on PATH |
| `FAC_APP_PUBLIC_URL`, `FAC_RSVP_PUBLIC_BASE` | links in emails (CRM frontend URL) |
| `FAC_RSVP_SECRET` | signs RSVP links (falls back to `SESSION_SECRET`) |
| `FAC_WORKER_IN_PROCESS`, `FAC_SCHEDULERS_ENABLED`, `FAC_WORKER_POLL_MS` | worker |

## Tests
Local Postgres (`host.docker.internal:5433`, user/pass `facilitator`, database `fac_py_test`, or
`FAC_TEST_DATABASE_URL`). Fake mailer and fake AI only.

```bash
MSYS_NO_PATHCONV=1 docker run --rm -v "D:\CRM\serphawk_crm_seo:/app" -w /app -e PYTHON_DOTENV_DISABLED=1 \
  -e DATABASE_URL=sqlite:////tmp/unused.db serphawk_crm_seo-api-ffmpeg \
  python -m unittest discover -s addons/facilitator/tests -t .
```

## Local run
The API container `serphawk_crm_api` runs from the local image `serphawk_crm_seo-api-ffmpeg`
(`D:/CRM/crm-api-ffmpeg/Dockerfile` = CRM image + ffmpeg, kept outside the repo). Mailpit UI http://localhost:8025,
RustFS (S3) :9000.

## Production checklist
- Railway (Nixpacks): `NIXPACKS_PKGS=ffmpeg` (transcription needs ffmpeg/ffprobe).
- Set `FAC_DATABASE_URL`/`FAC_DIRECT_URL`, `FAC_RSVP_SECRET`, `FAC_APP_PUBLIC_URL` (CRM frontend URL),
  `FAC_EMAIL_MODE=live`, S3/R2 credentials, OpenAI key and models.
- Run migrations once: `python -m addons.facilitator.migrate`.
- Separate worker service: `python -m addons.facilitator.worker`; API with `FAC_WORKER_IN_PROCESS=false`.
- The public RSVP endpoint has no rate limit yet.

### GCS Storage (Cloud Run / Staging & Production)
- Provision the bucket in GCP and set `FAC_STORAGE_BACKEND=gcs` (or `auto`) and `FAC_GCS_BUCKET=<bucket>` on both the API and worker services. (Changing providers does not migrate existing objects.)
- Enable `iamcredentials.googleapis.com` and grant the Cloud Run service account `roles/storage.objectAdmin` on the bucket plus `roles/iam.serviceAccountTokenCreator` on itself (or `FAC_GCS_SIGNING_SERVICE_ACCOUNT`) for keyless V4 `signBlob` URL signing.
- Signed URLs target the GCS **XML API** (`storage.googleapis.com`), which enforces bucket CORS rules (unlike the JSON API). Apply CORS via `gcloud storage buckets update gs://<BUCKET> --cors-file=cors.json`:
  ```json
  [
    {
      "origin": ["https://crm.serphawk.in"],
      "method": ["GET", "HEAD", "PUT", "OPTIONS"],
      "responseHeader": ["Content-Type", "Range", "ETag", "Content-Range", "Accept-Ranges", "Content-Length"],
      "maxAgeSeconds": 3600
    }
  ]
  ```
