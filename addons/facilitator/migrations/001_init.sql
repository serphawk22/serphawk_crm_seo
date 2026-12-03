-- Facilitator (Python add-on) initial schema. Runs in the separate `facilitator` database only.
-- Every tenant table carries tenant_id (CRM tenants.id) + an index. CRM rows are referenced by plain
-- INTEGER columns (no cross-database foreign keys). Facilitator ids are UUID (v7) strings.

CREATE TABLE fac_settings (
    tenant_id                INTEGER PRIMARY KEY,
    default_duration_min     INTEGER NOT NULL DEFAULT 30 CHECK (default_duration_min BETWEEN 5 AND 1440),
    default_reminder_offsets JSONB   NOT NULL DEFAULT '[15]',
    default_location_type    TEXT    NOT NULL DEFAULT 'ONLINE' CHECK (default_location_type IN ('IN_PERSON','ONLINE','PHONE')),
    allowed_platforms        JSONB   NOT NULL DEFAULT '["GOOGLE_MEET","ZOOM","TEAMS","CUSTOM"]',
    join_window_minutes      INTEGER NOT NULL DEFAULT 15 CHECK (join_window_minutes BETWEEN 0 AND 120),
    ai_enabled               BOOLEAN NOT NULL DEFAULT TRUE,
    recording_enabled        BOOLEAN NOT NULL DEFAULT TRUE,
    recording_retention_days INTEGER NOT NULL DEFAULT 90 CHECK (recording_retention_days BETWEEN 1 AND 3650),
    ai_auto_summarize        BOOLEAN NOT NULL DEFAULT TRUE,
    ai_auto_apply_minutes    BOOLEAN NOT NULL DEFAULT TRUE,
    disabled_notifications   JSONB   NOT NULL DEFAULT '[]',
    meeting_types            JSONB   NOT NULL DEFAULT '[]',
    outcome_options          JSONB   NOT NULL DEFAULT '[]',
    branding                 JSONB   NOT NULL DEFAULT '{}',
    created_at               TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    updated_at               TIMESTAMPTZ(3) NOT NULL DEFAULT now()
);

CREATE TABLE fac_meetings (
    id                  TEXT PRIMARY KEY,
    tenant_id           INTEGER NOT NULL,
    title               TEXT NOT NULL,
    description         TEXT,
    meeting_type        TEXT,
    start_at            TIMESTAMPTZ(3) NOT NULL,
    end_at              TIMESTAMPTZ(3) NOT NULL,
    duration_min        INTEGER NOT NULL,
    timezone            TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'SCHEDULED' CHECK (status IN ('SCHEDULED','COMPLETED','CANCELLED')),
    location_type       TEXT NOT NULL CHECK (location_type IN ('IN_PERSON','ONLINE','PHONE')),
    location            TEXT,
    platform            TEXT CHECK (platform IS NULL OR platform IN ('GOOGLE_MEET','ZOOM','TEAMS','CUSTOM')),
    meeting_url         TEXT,
    platform_meeting_id TEXT,
    passcode            TEXT,
    owner_user_id       INTEGER NOT NULL,
    created_by_user_id  INTEGER,
    outcome             TEXT,
    outcome_notes       TEXT,
    cancel_reason       TEXT,
    completed_at        TIMESTAMPTZ(3),
    cancelled_at        TIMESTAMPTZ(3),
    ics_uid             TEXT NOT NULL UNIQUE,
    sequence            INTEGER NOT NULL DEFAULT 0,
    version             INTEGER NOT NULL DEFAULT 1,
    reminder_offsets    JSONB NOT NULL DEFAULT '[]',
    notified_snapshot   JSONB,
    created_at          TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    deleted_at          TIMESTAMPTZ(3),
    CHECK (end_at > start_at)
);
CREATE INDEX fac_meetings_tenant_start_idx ON fac_meetings (tenant_id, start_at);
CREATE INDEX fac_meetings_tenant_owner_start_idx ON fac_meetings (tenant_id, owner_user_id, start_at);
CREATE INDEX fac_meetings_tenant_status_start_idx ON fac_meetings (tenant_id, status, start_at);

CREATE TABLE fac_meeting_companies (
    id         TEXT PRIMARY KEY,
    tenant_id  INTEGER NOT NULL,
    meeting_id TEXT NOT NULL REFERENCES fac_meetings(id) ON DELETE CASCADE,
    client_id  INTEGER,
    lead_id    INTEGER,
    created_at TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    CHECK ((client_id IS NULL) <> (lead_id IS NULL))
);
CREATE UNIQUE INDEX fac_meeting_companies_client_uq ON fac_meeting_companies (meeting_id, client_id) WHERE client_id IS NOT NULL;
CREATE UNIQUE INDEX fac_meeting_companies_lead_uq ON fac_meeting_companies (meeting_id, lead_id) WHERE lead_id IS NOT NULL;
CREATE INDEX fac_meeting_companies_tenant_client_idx ON fac_meeting_companies (tenant_id, client_id);
CREATE INDEX fac_meeting_companies_tenant_lead_idx ON fac_meeting_companies (tenant_id, lead_id);

CREATE TABLE fac_participants (
    id                     TEXT PRIMARY KEY,
    tenant_id              INTEGER NOT NULL,
    meeting_id             TEXT NOT NULL REFERENCES fac_meetings(id) ON DELETE CASCADE,
    kind                   TEXT NOT NULL CHECK (kind IN ('INTERNAL','EXTERNAL')),
    user_id                INTEGER,
    contact_id             INTEGER,
    email                  TEXT,
    name                   TEXT NOT NULL,
    role                   TEXT NOT NULL DEFAULT 'REQUIRED' CHECK (role IN ('ORGANIZER','REQUIRED','OPTIONAL')),
    send_invite            BOOLEAN NOT NULL DEFAULT TRUE,
    invite_status          TEXT NOT NULL DEFAULT 'PENDING' CHECK (invite_status IN ('PENDING','ACCEPTED','DECLINED')),
    rsvp_token_hash        TEXT UNIQUE,
    rsvp_nonce             TEXT NOT NULL DEFAULT (gen_random_uuid())::text,
    last_notified_sequence INTEGER,
    invited_at             TIMESTAMPTZ(3),
    responded_at           TIMESTAMPTZ(3),
    created_at             TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    updated_at             TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    UNIQUE (meeting_id, user_id),
    UNIQUE (meeting_id, contact_id),
    UNIQUE (meeting_id, email)
);
CREATE INDEX fac_participants_tenant_user_idx ON fac_participants (tenant_id, user_id);
CREATE INDEX fac_participants_tenant_contact_idx ON fac_participants (tenant_id, contact_id);
CREATE INDEX fac_participants_meeting_idx ON fac_participants (meeting_id);

CREATE TABLE fac_notes (
    id                 TEXT PRIMARY KEY,
    tenant_id          INTEGER NOT NULL,
    meeting_id         TEXT NOT NULL UNIQUE REFERENCES fac_meetings(id) ON DELETE CASCADE,
    content            JSONB NOT NULL DEFAULT '{}',
    content_text       TEXT NOT NULL DEFAULT '',
    version            INTEGER NOT NULL DEFAULT 1,
    updated_by_user_id INTEGER,
    ai_summary_id      TEXT,
    created_at         TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ(3) NOT NULL DEFAULT now()
);
CREATE INDEX fac_notes_tenant_idx ON fac_notes (tenant_id);

CREATE TABLE fac_minutes_items (
    id                 TEXT PRIMARY KEY,
    tenant_id          INTEGER NOT NULL,
    meeting_id         TEXT NOT NULL REFERENCES fac_meetings(id) ON DELETE CASCADE,
    type               TEXT NOT NULL CHECK (type IN ('DISCUSSION_POINT','DECISION')),
    text               TEXT NOT NULL,
    position           INTEGER NOT NULL DEFAULT 0,
    source             TEXT NOT NULL DEFAULT 'MANUAL' CHECK (source IN ('MANUAL','AI')),
    created_by_user_id INTEGER,
    created_at         TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ(3) NOT NULL DEFAULT now()
);
CREATE INDEX fac_minutes_items_tenant_meeting_idx ON fac_minutes_items (tenant_id, meeting_id, type, position);

CREATE TABLE fac_action_items (
    id                 TEXT PRIMARY KEY,
    tenant_id          INTEGER NOT NULL,
    meeting_id         TEXT NOT NULL REFERENCES fac_meetings(id) ON DELETE CASCADE,
    title              TEXT NOT NULL,
    description        TEXT,
    assignee_user_id   INTEGER,
    assignee_name      TEXT,
    due_date           DATE,
    priority           TEXT NOT NULL DEFAULT 'MEDIUM' CHECK (priority IN ('LOW','MEDIUM','HIGH','URGENT')),
    status             TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','DONE')),
    position           INTEGER NOT NULL DEFAULT 0,
    source             TEXT NOT NULL DEFAULT 'MANUAL' CHECK (source IN ('MANUAL','AI')),
    created_by_user_id INTEGER,
    completed_at       TIMESTAMPTZ(3),
    created_at         TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ(3) NOT NULL DEFAULT now()
);
CREATE INDEX fac_action_items_tenant_meeting_idx ON fac_action_items (tenant_id, meeting_id, position);
CREATE INDEX fac_action_items_tenant_assignee_idx ON fac_action_items (tenant_id, assignee_user_id);

CREATE TABLE fac_tasks (
    id                 TEXT PRIMARY KEY,
    tenant_id          INTEGER NOT NULL,
    title              TEXT NOT NULL,
    description        TEXT,
    assignee_user_id   INTEGER,
    due_date           DATE,
    priority           TEXT NOT NULL DEFAULT 'MEDIUM' CHECK (priority IN ('LOW','MEDIUM','HIGH','URGENT')),
    status             TEXT NOT NULL DEFAULT 'TODO' CHECK (status IN ('TODO','IN_PROGRESS','DONE','CANCELLED')),
    meeting_id         TEXT REFERENCES fac_meetings(id) ON DELETE SET NULL,
    action_item_id     TEXT UNIQUE REFERENCES fac_action_items(id) ON DELETE SET NULL,
    contact_id         INTEGER,
    client_id          INTEGER,
    lead_id            INTEGER,
    created_by_user_id INTEGER,
    completed_at       TIMESTAMPTZ(3),
    version            INTEGER NOT NULL DEFAULT 1,
    created_at         TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    deleted_at         TIMESTAMPTZ(3)
);
CREATE INDEX fac_tasks_tenant_assignee_status_due_idx ON fac_tasks (tenant_id, assignee_user_id, status, due_date);
CREATE INDEX fac_tasks_tenant_status_due_idx ON fac_tasks (tenant_id, status, due_date);
CREATE INDEX fac_tasks_tenant_meeting_idx ON fac_tasks (tenant_id, meeting_id);
CREATE INDEX fac_tasks_tenant_contact_idx ON fac_tasks (tenant_id, contact_id);
CREATE INDEX fac_tasks_tenant_client_idx ON fac_tasks (tenant_id, client_id);
CREATE INDEX fac_tasks_tenant_lead_idx ON fac_tasks (tenant_id, lead_id);

CREATE TABLE fac_recordings (
    id                           TEXT PRIMARY KEY,
    tenant_id                    INTEGER NOT NULL,
    meeting_id                   TEXT NOT NULL REFERENCES fac_meetings(id) ON DELETE CASCADE,
    storage_key                  TEXT NOT NULL UNIQUE,
    filename                     TEXT NOT NULL,
    mime_type                    TEXT NOT NULL,
    size_bytes                   BIGINT NOT NULL,
    duration_sec                 INTEGER,
    status                       TEXT NOT NULL DEFAULT 'PENDING_UPLOAD'
                                 CHECK (status IN ('PENDING_UPLOAD','UPLOADED','PROCESSING','TRANSCRIBED','FAILED','EXPIRED')),
    source                       TEXT NOT NULL DEFAULT 'UPLOAD' CHECK (source IN ('UPLOAD','RECORDER','BOT')),
    error                        TEXT,
    consent_confirmed_by_user_id INTEGER NOT NULL,
    consent_confirmed_at         TIMESTAMPTZ(3) NOT NULL,
    uploaded_by_user_id          INTEGER NOT NULL,
    expires_at                   TIMESTAMPTZ(3) NOT NULL,
    audio_deleted_at             TIMESTAMPTZ(3),
    created_at                   TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    updated_at                   TIMESTAMPTZ(3) NOT NULL DEFAULT now()
);
CREATE INDEX fac_recordings_tenant_meeting_idx ON fac_recordings (tenant_id, meeting_id);
CREATE INDEX fac_recordings_status_expires_idx ON fac_recordings (status, expires_at);

CREATE TABLE fac_transcripts (
    id                 TEXT PRIMARY KEY,
    tenant_id          INTEGER NOT NULL,
    meeting_id         TEXT NOT NULL REFERENCES fac_meetings(id) ON DELETE CASCADE,
    recording_id       TEXT UNIQUE REFERENCES fac_recordings(id) ON DELETE SET NULL,
    source             TEXT NOT NULL CHECK (source IN ('RECORDING','PASTE','UPLOAD_TEXT')),
    text               TEXT NOT NULL,
    edited_text        TEXT,
    segments           JSONB,
    language           TEXT,
    model              TEXT,
    created_by_user_id INTEGER,
    created_at         TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ(3) NOT NULL DEFAULT now()
);
CREATE INDEX fac_transcripts_tenant_meeting_created_idx ON fac_transcripts (tenant_id, meeting_id, created_at DESC);

CREATE TABLE fac_ai_summaries (
    id                   TEXT PRIMARY KEY,
    tenant_id            INTEGER NOT NULL,
    meeting_id           TEXT NOT NULL REFERENCES fac_meetings(id) ON DELETE CASCADE,
    version              INTEGER NOT NULL,
    status               TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','PROCESSING','READY','FAILED')),
    input_sources        JSONB NOT NULL DEFAULT '[]',
    transcript_id        TEXT,
    model                TEXT,
    prompt_version       TEXT NOT NULL,
    output               JSONB,
    edited_output        JSONB,
    is_saved             BOOLEAN NOT NULL DEFAULT FALSE,
    saved_by_user_id     INTEGER,
    saved_at             TIMESTAMPTZ(3),
    input_tokens         INTEGER,
    output_tokens        INTEGER,
    error                TEXT,
    requested_by_user_id INTEGER,
    auto                 BOOLEAN NOT NULL DEFAULT FALSE,
    auto_applied         BOOLEAN NOT NULL DEFAULT FALSE,
    created_at           TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    updated_at           TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    UNIQUE (meeting_id, version)
);
CREATE INDEX fac_ai_summaries_tenant_created_idx ON fac_ai_summaries (tenant_id, created_at DESC);

CREATE TABLE fac_notification_logs (
    id                  TEXT PRIMARY KEY,
    tenant_id           INTEGER NOT NULL,
    dedupe_key          TEXT NOT NULL UNIQUE,
    type                TEXT NOT NULL CHECK (type IN ('INVITE','UPDATE','CANCELLATION','CONFIRMATION','REMINDER',
                                                      'RSVP_RESPONSE','OUTCOME_DIGEST','TASK_ASSIGNED','EXPORT_READY','MINUTES_READY')),
    channel             TEXT NOT NULL DEFAULT 'EMAIL',
    status              TEXT NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED','SENT','FAILED','SKIPPED')),
    meeting_id          TEXT REFERENCES fac_meetings(id) ON DELETE SET NULL,
    participant_id      TEXT,
    user_id             INTEGER,
    recipient_email     TEXT NOT NULL,
    subject             TEXT,
    job_id              TEXT,
    attempts            INTEGER NOT NULL DEFAULT 0,
    error               TEXT,
    provider_message_id TEXT,
    sent_at             TIMESTAMPTZ(3),
    created_at          TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ(3) NOT NULL DEFAULT now()
);
CREATE INDEX fac_notification_logs_tenant_meeting_created_idx ON fac_notification_logs (tenant_id, meeting_id, created_at DESC);
CREATE INDEX fac_notification_logs_tenant_created_idx ON fac_notification_logs (tenant_id, created_at DESC);

CREATE TABLE fac_notification_prefs (
    tenant_id  INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    type       TEXT NOT NULL CHECK (type IN ('INVITE','UPDATE','CANCELLATION','CONFIRMATION','REMINDER',
                                             'RSVP_RESPONSE','OUTCOME_DIGEST','TASK_ASSIGNED','EXPORT_READY','MINUTES_READY')),
    email      BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, user_id, type)
);
CREATE INDEX fac_notification_prefs_tenant_idx ON fac_notification_prefs (tenant_id);

CREATE TABLE fac_activity_log (
    id            TEXT PRIMARY KEY,
    tenant_id     INTEGER NOT NULL,
    actor_user_id INTEGER,
    actor_type    TEXT NOT NULL DEFAULT 'USER' CHECK (actor_type IN ('USER','SYSTEM')),
    entity_type   TEXT NOT NULL,
    entity_id     TEXT NOT NULL,
    action        TEXT NOT NULL,
    changes       JSONB,
    metadata      JSONB,
    ip            TEXT,
    user_agent    TEXT,
    request_id    TEXT,
    created_at    TIMESTAMPTZ(3) NOT NULL DEFAULT now()
);
CREATE INDEX fac_activity_log_tenant_entity_idx ON fac_activity_log (tenant_id, entity_type, entity_id, created_at DESC);
CREATE INDEX fac_activity_log_tenant_created_idx ON fac_activity_log (tenant_id, created_at DESC);
CREATE INDEX fac_activity_log_tenant_actor_idx ON fac_activity_log (tenant_id, actor_user_id);

CREATE TABLE fac_jobs (
    id           TEXT PRIMARY KEY,
    tenant_id    INTEGER,
    type         TEXT NOT NULL,
    payload      JSONB NOT NULL DEFAULT '{}',
    status       TEXT NOT NULL DEFAULT 'QUEUED' CHECK (status IN ('QUEUED','RUNNING','DONE','FAILED')),
    run_at       TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    attempts     INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    locked_at    TIMESTAMPTZ(3),
    locked_by    TEXT,
    last_error   TEXT,
    dedupe_key   TEXT,
    finished_at  TIMESTAMPTZ(3),
    created_at   TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ(3) NOT NULL DEFAULT now()
);
-- The worker's claim query: due QUEUED jobs in run_at order.
CREATE INDEX fac_jobs_due_idx ON fac_jobs (run_at) WHERE status = 'QUEUED';
CREATE INDEX fac_jobs_running_idx ON fac_jobs (locked_at) WHERE status = 'RUNNING';
CREATE INDEX fac_jobs_tenant_idx ON fac_jobs (tenant_id);
-- At most one pending job per dedupe key (debounce / "already queued").
CREATE UNIQUE INDEX fac_jobs_dedupe_pending_uq ON fac_jobs (dedupe_key) WHERE status = 'QUEUED' AND dedupe_key IS NOT NULL;
