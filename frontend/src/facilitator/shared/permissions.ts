// Copied from the Facilitator repo (packages/shared/src/permissions.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
/**
 * Permission vocabulary shared by API (CASL abilities) and web (UI gating).
 * Rules themselves live in the API AbilityFactory; the web receives packed rules from /auth/me.
 */
export const ACTIONS = ['manage', 'create', 'read', 'update', 'delete'] as const;
export type Action = (typeof ACTIONS)[number];

export const SUBJECTS = [
  'all',
  'Organization',
  'OrgSettings',
  'User',
  'Team',
  'ActivityLog',
  'Contact',
  'Company',
  'Meeting',
  'MeetingNote',
  'AiSummary',
  'Task',
  'Report',
  'ApiKey',
  'Webhook',
] as const;
export type Subject = (typeof SUBJECTS)[number];

/** Serializable CASL rule (subset of @casl/ability RawRule). */
export interface PermissionRule {
  action: Action | Action[];
  subject: Subject | Subject[];
  conditions?: Record<string, unknown>;
  fields?: string[];
  inverted?: boolean;
}
