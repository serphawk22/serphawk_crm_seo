// Copied from the Facilitator repo (packages/shared/src/schemas/integration.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';

// ───────────── API keys ─────────────

export const API_KEY_SCOPES = [
  'meetings:read',
  'meetings:write',
  'tasks:read',
  'tasks:write',
  'directory:read',
  'directory:write',
  'reports:read',
] as const;
export const ApiKeyScopeSchema = z.enum(API_KEY_SCOPES);
export type ApiKeyScope = z.infer<typeof ApiKeyScopeSchema>;
export const API_KEY_SCOPE_LABELS: Record<ApiKeyScope, string> = {
  'meetings:read': 'Read meetings, notes and summaries',
  'meetings:write': 'Create and change meetings',
  'tasks:read': 'Read tasks',
  'tasks:write': 'Create and change tasks',
  'directory:read': 'Read companies and contacts',
  'directory:write': 'Create and change companies and contacts',
  'reports:read': 'Read reports',
};

export const CreateApiKeyInputSchema = z.object({
  name: z.string().trim().min(1, 'Give the key a name').max(80),
  scopes: z.array(ApiKeyScopeSchema).min(1, 'Pick at least one permission'),
  expiresInDays: z.number().int().min(1).max(3650).nullable().optional(),
});
export type CreateApiKeyInput = z.input<typeof CreateApiKeyInputSchema>;

export interface ApiKeyDto {
  id: string;
  name: string;
  prefix: string;
  scopes: ApiKeyScope[];
  createdBy: { id: string; name: string } | null;
  lastUsedAt: string | null;
  expiresAt: string | null;
  revokedAt: string | null;
  createdAt: string;
}

/** Returned once, at creation; the plaintext key is never shown again. */
export interface ApiKeyCreatedDto {
  apiKey: ApiKeyDto;
  key: string;
}

// ───────────── Webhooks ─────────────

export const WEBHOOK_EVENTS = [
  'meeting.created',
  'meeting.updated',
  'meeting.cancelled',
  'meeting.completed',
  'meeting.deleted',
  'task.created',
  'task.updated',
  'summary.ready',
] as const;
export const WebhookEventSchema = z.enum(WEBHOOK_EVENTS);
export type WebhookEvent = z.infer<typeof WebhookEventSchema>;

export const CreateWebhookInputSchema = z.object({
  url: z.url({ protocol: /^https?$/, message: 'Enter a valid http(s) URL' }).max(2048),
  description: z.string().trim().max(200).nullable().optional(),
  events: z.array(WebhookEventSchema).min(1, 'Pick at least one event'),
});
export type CreateWebhookInput = z.input<typeof CreateWebhookInputSchema>;

export const UpdateWebhookInputSchema = CreateWebhookInputSchema.partial().extend({ active: z.boolean().optional() });
export type UpdateWebhookInput = z.input<typeof UpdateWebhookInputSchema>;

export interface WebhookEndpointDto {
  id: string;
  url: string;
  description: string | null;
  events: WebhookEvent[];
  active: boolean;
  failureCount: number;
  createdAt: string;
}

/** Returned at creation (and on rotation): the signing secret is shown once. */
export interface WebhookCreatedDto {
  endpoint: WebhookEndpointDto;
  secret: string;
}

export const WEBHOOK_DELIVERY_STATUSES = ['PENDING', 'SUCCESS', 'FAILED'] as const;
export interface WebhookDeliveryDto {
  id: string;
  event: string;
  status: (typeof WEBHOOK_DELIVERY_STATUSES)[number];
  attempts: number;
  lastStatusCode: number | null;
  lastError: string | null;
  deliveredAt: string | null;
  createdAt: string;
}

/**
 * Body POSTed to webhook endpoints. Verify with
 * `X-Facilitator-Signature: t=<unix>,v1=<hex hmac_sha256(secret, "<t>.<raw body>")>`.
 */
export interface WebhookPayload<T = Record<string, unknown>> {
  id: string;
  type: WebhookEvent | 'ping';
  createdAt: string;
  organizationId: string;
  data: T;
}
