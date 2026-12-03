// Copied from the Facilitator repo (packages/shared/src/schemas/reports.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';
import { CrmIdSchema } from './common';
import type { MeetingStatus } from './meetings';
import type { TaskDto, TaskStatus } from './tasks';

// ───────────── Customer timeline (Ticket 9) ─────────────

export const TimelineQuerySchema = z.object({
  /** Page backwards from this instant (exclusive). */
  before: z.iso.datetime({ offset: true }).optional(),
  limit: z.coerce.number().int().min(1).max(50).default(15),
});
export type TimelineQuery = z.input<typeof TimelineQuerySchema>;

export interface TimelineTask {
  id: string;
  title: string;
  status: TaskStatus;
  dueDate: string | null;
  overdue: boolean;
  assignee: { id: string; name: string } | null;
}

export interface TimelineMeeting {
  id: string;
  title: string;
  status: MeetingStatus;
  startAt: string;
  endAt: string;
  timezone: string;
  owner: { id: string; name: string };
  participants: { name: string; internal: boolean; inviteStatus: string }[];
  outcome: string | null;
  outcomeNotes: string | null;
  /** First lines of the saved/ready AI summary, else of the notes. */
  snippet: { source: 'AI_SUMMARY' | 'NOTES'; text: string } | null;
  actionItems: { open: number; done: number };
  tasks: TimelineTask[];
}

export type TimelineEntry = { kind: 'MEETING'; at: string; meeting: TimelineMeeting } | { kind: 'TASK'; at: string; task: TimelineTask };

export interface TimelineDto {
  /** Next meetings (soonest first); only on the first page. */
  upcoming: TimelineMeeting[];
  /** Past meetings and standalone tasks, newest first. */
  items: TimelineEntry[];
  nextBefore: string | null;
}

// ───────────── Reports (Ticket 10) ─────────────

export const REPORT_NAMES = ['summary', 'trend', 'by-employee', 'by-customer', 'follow-ups'] as const;
export type ReportName = (typeof REPORT_NAMES)[number];
export const GRANULARITIES = ['day', 'week', 'month'] as const;
export type Granularity = (typeof GRANULARITIES)[number];

/** Longest range a report covers (keeps aggregates bounded). */
export const REPORT_MAX_RANGE_DAYS = 400;

export const ReportQuerySchema = z
  .object({
    from: z.iso.datetime({ offset: true }),
    to: z.iso.datetime({ offset: true }),
    ownerId: CrmIdSchema.optional(),
    teamId: CrmIdSchema.optional(),
    companyId: CrmIdSchema.optional(),
    /** Trend bucket size; defaults by range length. */
    granularity: z.enum(GRANULARITIES).optional(),
  })
  .superRefine((v, ctx) => {
    const span = Date.parse(v.to) - Date.parse(v.from);
    if (span <= 0) ctx.addIssue({ code: 'custom', path: ['to'], message: '`to` must be after `from`' });
    else if (span > REPORT_MAX_RANGE_DAYS * 86_400_000) ctx.addIssue({ code: 'custom', path: ['to'], message: `Range can be at most ${REPORT_MAX_RANGE_DAYS} days` });
  });
export type ReportQuery = z.input<typeof ReportQuerySchema>;

export const ExportQuerySchema = ReportQuerySchema.and(z.object({ format: z.enum(['csv', 'xlsx']).default('csv') }));
export type ExportQuery = z.input<typeof ExportQuerySchema>;

export interface ReportSummaryDto {
  timezone: string;
  total: number;
  scheduled: number;
  completed: number;
  cancelled: number;
  /** Ended but never closed. */
  overdue: number;
  /** completed / (completed + cancelled + overdue), 0–100; null when nothing has ended. */
  completionRate: number | null;
  /** cancelled / total, 0–100; null when there are no meetings. */
  cancellationRate: number | null;
  avgDurationMin: number | null;
  followUps: { created: number; open: number; overdue: number; done: number };
}

export interface TrendPoint {
  /** Local date (YYYY-MM-DD) the bucket starts on. */
  period: string;
  scheduled: number;
  completed: number;
  cancelled: number;
  total: number;
}
export interface ReportTrendDto {
  timezone: string;
  granularity: Granularity;
  points: TrendPoint[];
}

export interface EmployeeRow {
  user: { id: string; name: string };
  team: string | null;
  total: number;
  scheduled: number;
  completed: number;
  cancelled: number;
  completionRate: number | null;
  followUpsCreated: number;
  followUpsOpen: number;
  followUpsOverdue: number;
}

export interface CustomerRow {
  company: { id: string; name: string };
  meetings: number;
  completed: number;
  lastMeetingAt: string | null;
  nextMeetingAt: string | null;
  openFollowUps: number;
}

export interface ReportRowsDto<T> {
  rows: T[];
}

export interface FollowUpsReportDto {
  open: number;
  overdue: number;
  items: TaskDto[];
}

/** Response when an export is too big to stream and is emailed instead. */
export interface ExportQueuedDto {
  queued: true;
  rows: number;
  message: string;
}
