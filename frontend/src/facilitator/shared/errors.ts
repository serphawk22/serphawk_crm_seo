// Copied from the Facilitator repo (packages/shared/src/errors.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
/** Machine-readable error codes returned as `{ code, message, details? }`. */
export const ERROR_CODES = {
  VALIDATION_FAILED: 'VALIDATION_FAILED',
  UNAUTHENTICATED: 'UNAUTHENTICATED',
  INVALID_CREDENTIALS: 'INVALID_CREDENTIALS',
  TOKEN_INVALID: 'TOKEN_INVALID',
  FORBIDDEN: 'FORBIDDEN',
  MODULE_DISABLED: 'MODULE_DISABLED',
  NOT_FOUND: 'NOT_FOUND',
  CONFLICT: 'CONFLICT',
  VERSION_CONFLICT: 'VERSION_CONFLICT',
  INVALID_STATE_TRANSITION: 'INVALID_STATE_TRANSITION',
  RATE_LIMITED: 'RATE_LIMITED',
  RSVP_EXPIRED: 'RSVP_EXPIRED',
  AI_DISABLED: 'AI_DISABLED',
  AI_NOT_CONFIGURED: 'AI_NOT_CONFIGURED',
  AI_FAILED: 'AI_FAILED',
  /** AUTH_MODE=crm: users, roles and sign-in are managed in the host CRM. */
  MANAGED_BY_CRM: 'MANAGED_BY_CRM',
  /** AUTH_MODE=crm: the host CRM could not be reached to confirm who is signed in. */
  CRM_UNAVAILABLE: 'CRM_UNAVAILABLE',
  INTERNAL: 'INTERNAL',
} as const;
export type ErrorCode = (typeof ERROR_CODES)[keyof typeof ERROR_CODES];

export interface ApiErrorBody {
  code: ErrorCode;
  message: string;
  details?: unknown;
}
