// Copied from the Facilitator repo (packages/shared/src/schemas/tasks.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';
import { CrmIdSchema } from './common';
import { DateOnlySchema, PrioritySchema, type Priority } from './minutes';

export const TASK_STATUSES = ['TODO', 'IN_PROGRESS', 'DONE', 'CANCELLED'] as const;
export const TaskStatusSchema = z.enum(TASK_STATUSES);
export type TaskStatus = z.infer<typeof TaskStatusSchema>;
export const TASK_STATUS_LABELS: Record<TaskStatus, string> = {
  TODO: 'To do',
  IN_PROGRESS: 'In progress',
  DONE: 'Done',
  CANCELLED: 'Cancelled',
};

const taskFields = {
  title: z.string().trim().min(1, 'Title is required').max(300),
  description: z.string().trim().max(5000).nullable().optional(),
  assigneeId: CrmIdSchema.nullable().optional(),
  dueDate: DateOnlySchema.nullable().optional(),
  priority: PrioritySchema.default('MEDIUM'),
  meetingId: z.uuid().nullable().optional(),
  contactId: CrmIdSchema.nullable().optional(),
  companyId: CrmIdSchema.nullable().optional(),
};

export const CreateTaskInputSchema = z.object(taskFields);
export type CreateTaskInput = z.input<typeof CreateTaskInputSchema>;

export const UpdateTaskInputSchema = z
  .object({ ...taskFields, priority: PrioritySchema, status: TaskStatusSchema })
  .omit({ meetingId: true })
  .partial()
  .extend({ version: z.number().int().positive() });
export type UpdateTaskInput = z.input<typeof UpdateTaskInputSchema>;

/** Prefill for "Convert to task"; anything omitted is copied from the action item. */
export const ConvertActionItemInputSchema = z.object({
  title: z.string().trim().min(1).max(300).optional(),
  description: z.string().trim().max(5000).nullable().optional(),
  assigneeId: CrmIdSchema.nullable().optional(),
  dueDate: DateOnlySchema.nullable().optional(),
  priority: PrioritySchema.optional(),
});
export type ConvertActionItemInput = z.input<typeof ConvertActionItemInputSchema>;

export const BulkConvertInputSchema = z.object({
  actionItemIds: z.array(z.uuid()).min(1).max(100),
  /** Applied where the action item has no value of its own. */
  defaults: ConvertActionItemInputSchema.pick({ assigneeId: true, dueDate: true, priority: true }).optional(),
});
export type BulkConvertInput = z.input<typeof BulkConvertInputSchema>;

const csv = <T extends z.ZodType<string, string>>(item: T) =>
  z
    .string()
    .optional()
    .transform((v) => (v ? v.split(',').filter(Boolean) : undefined))
    .pipe(z.array(item).optional());

export const TaskListQuerySchema = z.object({
  status: csv(TaskStatusSchema),
  priority: csv(PrioritySchema),
  assigneeId: CrmIdSchema.optional(),
  /** Only tasks assigned to me. */
  mine: z
    .enum(['true', 'false'])
    .optional()
    .transform((v) => v === 'true'),
  /** Due-date buckets in the caller's timezone. */
  due: z.enum(['overdue', 'today', 'week', 'none']).optional(),
  meetingId: z.uuid().optional(),
  contactId: CrmIdSchema.optional(),
  companyId: CrmIdSchema.optional(),
  q: z.string().trim().max(100).optional(),
  sort: z.enum(['due', 'created', 'priority']).default('due'),
  cursor: z.string().optional(),
  limit: z.coerce.number().int().min(1).max(200).default(50),
});
export type TaskListQuery = z.input<typeof TaskListQuerySchema>;

export interface TaskDto {
  id: string;
  title: string;
  description: string | null;
  status: TaskStatus;
  priority: Priority;
  dueDate: string | null;
  /** Due before today in the caller's timezone and not finished. */
  overdue: boolean;
  assignee: { id: string; name: string } | null;
  createdBy: { id: string; name: string } | null;
  meeting: { id: string; title: string; startAt: string } | null;
  actionItemId: string | null;
  contact: { id: string; name: string } | null;
  company: { id: string; name: string } | null;
  completedAt: string | null;
  version: number;
  createdAt: string;
  updatedAt: string;
  can: { update: boolean; delete: boolean };
}

export interface TaskSummaryDto {
  open: number;
  overdue: number;
  dueToday: number;
  /** Next few open tasks by due date. */
  next: TaskDto[];
}
