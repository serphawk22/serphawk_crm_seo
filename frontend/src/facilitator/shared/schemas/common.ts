// Copied from the Facilitator repo (packages/shared/src/schemas/common.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';

/** Facilitator's own row ids (meetings, notes, minutes/action items, tasks, recordings, summaries, ...). */
export const IdSchema = z.uuid();

/**
 * Ids of CRM records, sent as strings: users, contacts and teams are integer ids ("12"), companies are CRM
 * clients or leads ("client:12" / "lead:5"). Never UUIDs.
 */
export const CrmIdSchema = z.string().trim().min(1).max(64);

export const PaginationQuerySchema = z.object({
  cursor: z.string().optional(),
  limit: z.coerce.number().int().min(1).max(100).default(25),
});
export type PaginationQuery = z.infer<typeof PaginationQuerySchema>;

export interface Paginated<T> {
  items: T[];
  nextCursor: string | null;
}

/** IANA timezone, validated with Intl. */
export const TimezoneSchema = z.string().refine(
  (tz) => {
    try {
      new Intl.DateTimeFormat('en-US', { timeZone: tz });
      return true;
    } catch {
      return false;
    }
  },
  { message: 'Invalid IANA timezone' },
);

export const HexColorSchema = z
  .string()
  .regex(/^#[0-9a-fA-F]{6}$/, 'Must be a hex color like #1a2b3c');
