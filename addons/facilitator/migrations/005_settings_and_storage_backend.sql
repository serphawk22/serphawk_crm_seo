-- Migration 005: Ensure fac_settings.sync_crm_tasks exists on fresh DBs and track per-recording/export storage backend
ALTER TABLE fac_settings
    ADD COLUMN IF NOT EXISTS sync_crm_tasks BOOLEAN NOT NULL DEFAULT TRUE;

ALTER TABLE fac_recordings
    ADD COLUMN IF NOT EXISTS storage_backend TEXT
    CHECK (storage_backend IS NULL OR storage_backend IN ('gcs', 'rustfs'));

ALTER TABLE fac_export_links
    ADD COLUMN IF NOT EXISTS storage_backend TEXT
    CHECK (storage_backend IS NULL OR storage_backend IN ('gcs', 'rustfs'));
