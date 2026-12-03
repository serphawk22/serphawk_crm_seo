// Copied from the Facilitator repo (packages/shared/src/schemas/activity.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';
import { CrmIdSchema } from './common';

export const ActivityListQuerySchema = z.object({
  entityType: z.string().optional(),
  /** A Facilitator row id or a CRM record id, depending on entityType. */
  entityId: z.string().min(1).optional(),
  actorId: CrmIdSchema.optional(),
  action: z.string().optional(),
  from: z.iso.datetime().optional(),
  to: z.iso.datetime().optional(),
  cursor: z.string().optional(),
  limit: z.coerce.number().int().min(1).max(100).default(50),
});
export type ActivityListQuery = z.infer<typeof ActivityListQuerySchema>;

export type ActorType = 'USER' | 'SYSTEM' | 'API_KEY';

export interface ActivityDto {
  id: string;
  actorId: string | null;
  actorName: string | null;
  actorType: ActorType;
  entityType: string;
  entityId: string;
  action: string;
  changes: Record<string, { from: unknown; to: unknown }> | null;
  metadata: Record<string, unknown> | null;
  createdAt: string;
}
