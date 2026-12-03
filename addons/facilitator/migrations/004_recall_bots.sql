-- Migration 004: Optional Recall.ai bot tracking, webhook idempotency, and auto-summary deduplication
CREATE TABLE IF NOT EXISTS fac_recall_bots (
    id                   TEXT PRIMARY KEY,
    tenant_id            INTEGER NOT NULL,
    meeting_id           TEXT NOT NULL REFERENCES fac_meetings(id) ON DELETE CASCADE,
    recall_bot_id        TEXT NOT NULL UNIQUE,
    status               TEXT NOT NULL DEFAULT 'STARTING'
                         CHECK (status IN ('STARTING','JOINING','RECORDING','PROCESSING','COMPLETED','FAILED','CANCELLED')),
    recording_status     TEXT NOT NULL DEFAULT 'NONE'
                         CHECK (recording_status IN ('NONE','PROCESSING','DONE','FAILED')),
    transcript_status    TEXT NOT NULL DEFAULT 'NONE'
                         CHECK (transcript_status IN ('NONE','PROCESSING','DONE','FAILED','FALLBACK_OPENAI')),
    meeting_url          TEXT NOT NULL,
    recall_recording_id  TEXT,
    recall_transcript_id TEXT,
    recording_id         TEXT REFERENCES fac_recordings(id) ON DELETE SET NULL,
    transcript_id        TEXT REFERENCES fac_transcripts(id) ON DELETE SET NULL,
    error                TEXT,
    created_by_user_id   INTEGER NOT NULL,
    created_at           TIMESTAMPTZ(3) NOT NULL DEFAULT now(),
    updated_at           TIMESTAMPTZ(3) NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS fac_recall_bots_tenant_meeting_idx ON fac_recall_bots (tenant_id, meeting_id);
CREATE UNIQUE INDEX IF NOT EXISTS fac_recall_bots_active_meeting_uidx
    ON fac_recall_bots (meeting_id)
    WHERE status IN ('STARTING','JOINING','RECORDING','PROCESSING');

CREATE TABLE IF NOT EXISTS fac_recall_webhook_events (
    event_id      TEXT PRIMARY KEY,
    event_type    TEXT NOT NULL,
    recall_bot_id TEXT,
    received_at   TIMESTAMPTZ(3) NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS fac_ai_summaries_auto_transcript_uidx
    ON fac_ai_summaries (transcript_id)
    WHERE auto = TRUE AND transcript_id IS NOT NULL;
