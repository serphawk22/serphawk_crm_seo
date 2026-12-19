-- Preserve SCM HB contact rows, but hide their unlinked legacy copies from AllyTech.
-- Exact legacy Contact Id matches identify the copied rows. Contacts tied to AllyTech
-- leads, clients, accounts, activities, or relationships stay visible.
ALTER TABLE contacts
    ADD COLUMN IF NOT EXISTS hidden_from_tenant BOOLEAN NOT NULL DEFAULT FALSE;

WITH company_ids AS (
    SELECT
        (SELECT tenant_id FROM tenant_domains WHERE slug = 'scmhub' AND retired = FALSE) AS scmhub_id,
        (SELECT tenant_id FROM tenant_domains WHERE slug = 'allytech' AND retired = FALSE) AS allytech_id
)
UPDATE contacts AS ally
SET hidden_from_tenant = TRUE
FROM company_ids AS ids
WHERE ids.scmhub_id IS NOT NULL
  AND ids.allytech_id IS NOT NULL
  AND ally.tenant_id = ids.allytech_id
  AND ally.hidden_from_tenant IS FALSE
  AND NULLIF(ally.custom_fields::jsonb ->> 'Contact Id', '') IS NOT NULL
  AND EXISTS (
      SELECT 1
      FROM contacts AS scm
      WHERE scm.tenant_id = ids.scmhub_id
        AND scm.custom_fields::jsonb ->> 'Contact Id' = ally.custom_fields::jsonb ->> 'Contact Id'
  )
  AND ally.lead_id IS NULL
  AND ally.client_id IS NULL
  AND ally.account_id IS NULL
  AND ally.parent_contact_id IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM contacts child
      WHERE child.parent_contact_id = ally.id
        AND child.tenant_id = ids.allytech_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM contact_lead_links link
      WHERE link.contact_id = ally.id
        AND link.tenant_id = ids.allytech_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM contact_client_links link
      WHERE link.contact_id = ally.id
        AND link.tenant_id = ids.allytech_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM meetings meeting
      WHERE meeting.contact_id = ally.id
        AND meeting.tenant_id = ids.allytech_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM follow_ups followup
      WHERE followup.contact_id = ally.id
        AND followup.tenant_id = ids.allytech_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM followup_reminder_calls reminder
      WHERE reminder.contact_id = ally.id
        AND reminder.tenant_id = ids.allytech_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM inbox_messages message
      WHERE message.contact_id = ally.id
        AND message.tenant_id = ids.allytech_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM cases support_case
      WHERE support_case.contact_id = ally.id
        AND support_case.tenant_id = ids.allytech_id
  )
  AND NOT EXISTS (
      SELECT 1 FROM quotes quote
      WHERE quote.contact_id = ally.id
        AND quote.tenant_id = ids.allytech_id
  );
