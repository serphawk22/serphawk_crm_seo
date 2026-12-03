-- Migration 002: Link Facilitator action items and tasks to CRM tasks
ALTER TABLE fac_action_items ADD COLUMN IF NOT EXISTS crm_task_id INTEGER;
ALTER TABLE fac_action_items ADD COLUMN IF NOT EXISTS crm_sync_status TEXT NOT NULL DEFAULT 'NOT_SYNCED' CHECK (crm_sync_status IN ('NOT_SYNCED', 'PENDING', 'SYNCED', 'FAILED'));
ALTER TABLE fac_action_items ADD COLUMN IF NOT EXISTS crm_sync_error TEXT;
ALTER TABLE fac_action_items ADD COLUMN IF NOT EXISTS crm_synced_at TIMESTAMPTZ(3);

CREATE INDEX IF NOT EXISTS fac_action_items_crm_task_idx ON fac_action_items (tenant_id, crm_task_id);

ALTER TABLE fac_tasks ADD COLUMN IF NOT EXISTS crm_task_id INTEGER;
ALTER TABLE fac_tasks ADD COLUMN IF NOT EXISTS crm_sync_status TEXT NOT NULL DEFAULT 'NOT_SYNCED' CHECK (crm_sync_status IN ('NOT_SYNCED', 'PENDING', 'SYNCED', 'FAILED'));
ALTER TABLE fac_tasks ADD COLUMN IF NOT EXISTS crm_sync_error TEXT;
ALTER TABLE fac_tasks ADD COLUMN IF NOT EXISTS crm_synced_at TIMESTAMPTZ(3);

CREATE INDEX IF NOT EXISTS fac_tasks_crm_task_idx ON fac_tasks (tenant_id, crm_task_id);
