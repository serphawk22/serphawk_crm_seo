-- Migration 003: Capability download links for large background exports (stores SHA-256 token hash only)
CREATE TABLE IF NOT EXISTS fac_export_links (
    id               TEXT PRIMARY KEY,
    tenant_id        INTEGER NOT NULL,
    user_id          INTEGER NOT NULL,
    token_hash       TEXT NOT NULL UNIQUE,
    storage_key      TEXT NOT NULL,
    filename         TEXT NOT NULL,
    expires_at       TIMESTAMPTZ(3) NOT NULL,
    download_count   INTEGER NOT NULL DEFAULT 0,
    last_accessed_at TIMESTAMPTZ(3),
    created_at       TIMESTAMPTZ(3) NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS fac_export_links_tenant_idx ON fac_export_links (tenant_id, expires_at);
