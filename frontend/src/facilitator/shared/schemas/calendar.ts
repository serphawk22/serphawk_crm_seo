// Copied from the Facilitator repo (packages/shared/src/schemas/calendar.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';
import { CrmIdSchema } from './common';
import { MeetingStatusSchema, type LocationType, type MeetingListItemDto, type MeetingStatus } from './meetings';
import type { MeetingPlatform } from '../meeting-links';

/** Largest window the calendar endpoint serves (a 6-week month grid plus slack). */
export const CALENDAR_MAX_RANGE_DAYS = 62;
/** Hard cap on events per calendar response; `truncated` is set when hit. */
export const CALENDAR_MAX_EVENTS = 2000;

const statusList = z
  .string()
  .optional()
  .transform((v) => (v ? v.split(',').filter(Boolean) : undefined))
  .pipe(z.array(MeetingStatusSchema).optional());

const boolParam = z
  .enum(['true', 'false'])
  .optional()
  .transform((v) => v === 'true');

export const CalendarQuerySchema = z
  .object({
    from: z.iso.datetime({ offset: true }),
    to: z.iso.datetime({ offset: true }),
    /** Comma-separated statuses. */
    status: statusList,
    ownerId: CrmIdSchema.optional(),
    teamId: CrmIdSchema.optional(),
    companyId: CrmIdSchema.optional(),
    q: z.string().trim().max(100).optional(),
    /** Only meetings the caller owns or attends. */
    mine: boolParam,
  })
  .superRefine((v, ctx) => {
    const span = new Date(v.to).getTime() - new Date(v.from).getTime();
    if (span <= 0) ctx.addIssue({ code: 'custom', path: ['to'], message: '`to` must be after `from`' });
    else if (span > CALENDAR_MAX_RANGE_DAYS * 86_400_000) {
      ctx.addIssue({ code: 'custom', path: ['to'], message: `Range can be at most ${CALENDAR_MAX_RANGE_DAYS} days` });
    }
  });
export type CalendarQuery = z.input<typeof CalendarQuerySchema>;

/** Lightweight meeting shape for calendar rendering. */
export interface CalendarEventDto {
  id: string;
  title: string;
  status: MeetingStatus;
  startAt: string;
  endAt: string;
  durationMin: number;
  timezone: string;
  locationType: LocationType;
  location: string | null;
  platform: MeetingPlatform | null;
  meetingUrl: string | null;
  owner: { id: string; name: string };
  companies: string[];
  participantCount: number;
  version: number;
  /** The caller may reschedule this meeting (drag/resize). */
  canEdit: boolean;
}

export interface CalendarResponse {
  events: CalendarEventDto[];
  /** More meetings matched than CALENDAR_MAX_EVENTS; narrow the filters. */
  truncated: boolean;
}

// ───────────── Dashboard ─────────────

export const DashboardQuerySchema = z.object({
  /** `mine` = meetings I own or attend; `all` = everything I'm allowed to see. */
  scope: z.enum(['mine', 'all']).default('mine'),
});
export type DashboardQuery = z.input<typeof DashboardQuerySchema>;

export interface DashboardKpis {
  /** Local-week bounds (Monday 00:00 → next Monday) in the caller's timezone. */
  from: string;
  to: string;
  total: number;
  scheduled: number;
  completed: number;
  cancelled: number;
  /** completed / (completed + cancelled + overdue scheduled), 0–100; null when nothing has finished yet. */
  completionRate: number | null;
}

export interface DashboardDto {
  timezone: string;
  scope: 'mine' | 'all';
  generatedAt: string;
  today: MeetingListItemDto[];
  /** Tomorrow through the next 7 days. */
  upcoming: MeetingListItemDto[];
  upcomingCount: number;
  /** Ended but still SCHEDULED, or completed without an outcome — things the caller can fix. */
  needsOutcome: (MeetingListItemDto & { reason: 'NOT_CLOSED' | 'NO_OUTCOME' })[];
  needsOutcomeCount: number;
  week: DashboardKpis;
  /** Wired up in Phase 4 (tasks). */
  followUps: { enabled: boolean; open: number; overdue: number };
}
