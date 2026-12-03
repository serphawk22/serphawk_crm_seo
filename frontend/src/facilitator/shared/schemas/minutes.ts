// Copied from the Facilitator repo (packages/shared/src/schemas/minutes.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';
import { CrmIdSchema } from './common';
import type { TaskStatus } from './tasks';

export const PRIORITIES = ['LOW', 'MEDIUM', 'HIGH', 'URGENT'] as const;
export const PrioritySchema = z.enum(PRIORITIES);
export type Priority = z.infer<typeof PrioritySchema>;
export const PRIORITY_LABELS: Record<Priority, string> = { LOW: 'Low', MEDIUM: 'Medium', HIGH: 'High', URGENT: 'Urgent' };

export const MINUTES_ITEM_TYPES = ['DISCUSSION_POINT', 'DECISION'] as const;
export const MinutesItemTypeSchema = z.enum(MINUTES_ITEM_TYPES);
export type MinutesItemType = z.infer<typeof MinutesItemTypeSchema>;

export const ContentSourceSchema = z.enum(['MANUAL', 'AI']);
export type ContentSource = z.infer<typeof ContentSourceSchema>;

/** YYYY-MM-DD calendar date (due dates have no time or timezone). */
export const DateOnlySchema = z.string().regex(/^\d{4}-\d{2}-\d{2}$/, 'Use YYYY-MM-DD');

/** Upper bound for the stored TipTap document (JSON characters). */
export const MAX_NOTE_JSON_CHARS = 200_000;

// ───────────── Notes ─────────────

/** A TipTap/ProseMirror JSON document. Validated loosely; the server derives `contentText` itself. */
export const TipTapDocSchema = z
  .object({ type: z.literal('doc'), content: z.array(z.unknown()).optional() })
  .loose()
  .refine((d) => JSON.stringify(d).length <= MAX_NOTE_JSON_CHARS, 'Notes are too long');
export type TipTapDoc = z.infer<typeof TipTapDocSchema>;

export const SaveNotesInputSchema = z.object({
  content: TipTapDocSchema,
  /** The version you loaded (0 when no notes exist yet). */
  version: z.number().int().min(0),
});
export type SaveNotesInput = z.input<typeof SaveNotesInputSchema>;

export interface MeetingNotesDto {
  content: TipTapDoc | null;
  contentText: string;
  /** 0 = no notes saved yet. */
  version: number;
  updatedAt: string | null;
  updatedBy: { id: string; name: string } | null;
  canEdit: boolean;
}

// ───────────── Minutes items ─────────────

export const CreateMinutesItemInputSchema = z.object({
  type: MinutesItemTypeSchema,
  text: z.string().trim().min(1, 'Write something').max(2000),
});
export type CreateMinutesItemInput = z.input<typeof CreateMinutesItemInputSchema>;

export const UpdateMinutesItemInputSchema = z.object({ text: z.string().trim().min(1).max(2000) });
export type UpdateMinutesItemInput = z.input<typeof UpdateMinutesItemInputSchema>;

export const ReorderInputSchema = z.object({ ids: z.array(z.uuid()).min(1).max(500) });
export type ReorderInput = z.input<typeof ReorderInputSchema>;
export const ReorderMinutesInputSchema = ReorderInputSchema.extend({ type: MinutesItemTypeSchema });
export type ReorderMinutesInput = z.input<typeof ReorderMinutesInputSchema>;

export interface MinutesItemDto {
  id: string;
  type: MinutesItemType;
  text: string;
  position: number;
  source: ContentSource;
  createdAt: string;
}

// ───────────── Action items ─────────────

export const ACTION_ITEM_STATUSES = ['OPEN', 'DONE'] as const;
export const ActionItemStatusSchema = z.enum(ACTION_ITEM_STATUSES);
export type ActionItemStatus = z.infer<typeof ActionItemStatusSchema>;

const actionItemFields = {
  title: z.string().trim().min(1, 'Title is required').max(300),
  description: z.string().trim().max(5000).nullable().optional(),
  assigneeUserId: CrmIdSchema.nullable().optional(),
  /** Free-text owner (e.g. a customer contact) when not a user. */
  assigneeName: z.string().trim().max(200).nullable().optional(),
  dueDate: DateOnlySchema.nullable().optional(),
  priority: PrioritySchema.default('MEDIUM'),
};

export const CreateActionItemInputSchema = z.object(actionItemFields);
export type CreateActionItemInput = z.input<typeof CreateActionItemInputSchema>;

export const UpdateActionItemInputSchema = z
  .object({ ...actionItemFields, priority: PrioritySchema, status: ActionItemStatusSchema })
  .partial();
export type UpdateActionItemInput = z.input<typeof UpdateActionItemInputSchema>;

export interface ActionItemDto {
  id: string;
  meetingId: string;
  title: string;
  description: string | null;
  assignee: { id: string; name: string } | null;
  assigneeName: string | null;
  dueDate: string | null;
  priority: Priority;
  status: ActionItemStatus;
  position: number;
  source: ContentSource;
  task: {
    id: string;
    status: TaskStatus;
    priority?: string;
    dueDate?: string | null;
    assigneeName?: string | null;
    isCrm?: boolean;
    isUnavailable?: boolean;
    syncStatus?: 'NOT_SYNCED' | 'PENDING' | 'SYNCED' | 'FAILED' | string;
    syncError?: string | null;
  } | null;
  createdAt: string;
}

/** Everything on the "Notes & minutes" tab except the rich-text notes. */
export interface MinutesDto {
  discussionPoints: MinutesItemDto[];
  decisions: MinutesItemDto[];
  actionItems: ActionItemDto[];
  outcome: string | null;
  outcomeNotes: string | null;
  /** May edit minutes and action items (owner, internal participants, managers, admins). */
  canEdit: boolean;
  /** May convert action items to tasks. */
  canCreateTasks: boolean;
}

export const UpdateOutcomeInputSchema = z.object({
  outcome: z.string().trim().max(40).nullable(),
  outcomeNotes: z.string().trim().max(5000).nullable().optional(),
  version: z.number().int().positive(),
});
export type UpdateOutcomeInput = z.input<typeof UpdateOutcomeInputSchema>;
