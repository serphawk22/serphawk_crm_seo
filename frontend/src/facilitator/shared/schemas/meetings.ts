// Copied from the Facilitator repo (packages/shared/src/schemas/meetings.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';
import { PLATFORMS, validateMeetingLink } from '../meeting-links';
import { CrmIdSchema, TimezoneSchema } from './common';
import { ReminderOffsetSchema } from './org';

export const MEETING_STATUSES = ['SCHEDULED', 'COMPLETED', 'CANCELLED'] as const;
export const MeetingStatusSchema = z.enum(MEETING_STATUSES);
export type MeetingStatus = z.infer<typeof MeetingStatusSchema>;

export const MEETING_STATUS_LABELS: Record<MeetingStatus, string> = {
  SCHEDULED: 'Scheduled',
  COMPLETED: 'Completed',
  CANCELLED: 'Cancelled',
};

export const LocationTypeSchema = z.enum(['IN_PERSON', 'ONLINE', 'PHONE']);
export type LocationType = z.infer<typeof LocationTypeSchema>;
export const LOCATION_TYPE_LABELS: Record<LocationType, string> = {
  IN_PERSON: 'In person',
  ONLINE: 'Online',
  PHONE: 'Phone call',
};

export const MeetingPlatformSchema = z.enum(PLATFORMS);
export const ParticipantRoleSchema = z.enum(['ORGANIZER', 'REQUIRED', 'OPTIONAL']);
export type ParticipantRole = z.infer<typeof ParticipantRoleSchema>;
export const InviteStatusSchema = z.enum(['PENDING', 'ACCEPTED', 'DECLINED']);
export type InviteStatus = z.infer<typeof InviteStatusSchema>;

export const MAX_PARTICIPANTS = 100;
export const MAX_COMPANIES = 10;

// ───────────── Participants ─────────────

const participantCommon = {
  role: z.enum(['REQUIRED', 'OPTIONAL']).default('REQUIRED'),
  sendInvite: z.boolean().default(true),
};

export const ParticipantInputSchema = z.discriminatedUnion('kind', [
  z.object({ kind: z.literal('USER'), userId: CrmIdSchema, ...participantCommon }),
  z.object({ kind: z.literal('CONTACT'), contactId: CrmIdSchema, ...participantCommon }),
  z.object({
    kind: z.literal('GUEST'),
    email: z.email().trim().toLowerCase(),
    name: z.string().trim().min(1).max(200),
    /** Also create a CRM contact for this guest. */
    saveAsContact: z.boolean().default(false),
    companyId: CrmIdSchema.nullable().optional(),
    ...participantCommon,
  }),
]);
export type ParticipantInput = z.input<typeof ParticipantInputSchema>;

export interface ParticipantDto {
  id: string;
  kind: 'INTERNAL' | 'EXTERNAL';
  userId: string | null;
  contactId: string | null;
  name: string;
  email: string | null;
  company: { id: string; name: string } | null;
  role: ParticipantRole;
  sendInvite: boolean;
  inviteStatus: InviteStatus;
  invitedAt: string | null;
  respondedAt: string | null;
}

// ───────────── Meetings ─────────────

const meetingFields = {
  title: z.string().trim().min(1, 'Title is required').max(200),
  description: z.string().trim().max(5000).nullable().optional(),
  meetingType: z.string().trim().max(40).nullable().optional(),
  /** UTC instant (ISO-8601). Forms convert wall-clock + timezone with zonedTimeToUtc(). */
  startAt: z.iso.datetime({ offset: true }),
  durationMin: z
    .number()
    .int()
    .min(5, 'At least 5 minutes')
    .max(24 * 60, 'At most 24 hours'),
  timezone: TimezoneSchema,
  locationType: LocationTypeSchema,
  /** Address (IN_PERSON) or dial-in number (PHONE). */
  location: z.string().trim().max(500).nullable().optional(),
  platform: MeetingPlatformSchema.nullable().optional(),
  meetingUrl: z.string().trim().max(2048).nullable().optional(),
  ownerId: CrmIdSchema.optional(),
  companyIds: z.array(CrmIdSchema).max(MAX_COMPANIES).optional(),
  /** Minutes before start to email reminders. Omitted on create ⇒ org default. */
  reminderOffsets: z
    .array(ReminderOffsetSchema)
    .max(3)
    .transform((v) => [...new Set(v)].sort((a, b) => b - a))
    .optional(),
};

type LinkFields = {
  locationType?: LocationType;
  platform?: string | null;
  meetingUrl?: string | null;
};

/** Shared refinement: validate the link against the chosen platform. */
function refineLink(v: LinkFields, ctx: z.RefinementCtx) {
  if (v.meetingUrl) {
    const result = validateMeetingLink(v.meetingUrl, (v.platform as never) ?? null);
    if (!result.ok) ctx.addIssue({ code: 'custom', path: ['meetingUrl'], message: result.error });
  }
}

export const MeetingFieldsSchema = z.object(meetingFields);

export const CreateMeetingInputSchema = MeetingFieldsSchema.extend({
  participants: z.array(ParticipantInputSchema).max(MAX_PARTICIPANTS).default([]),
}).superRefine(refineLink);
export type CreateMeetingInput = z.input<typeof CreateMeetingInputSchema>;

export const UpdateMeetingInputSchema = MeetingFieldsSchema.partial()
  .extend({
    /** Full replacement list; existing participants (matched by user/contact/email) keep their RSVP state. */
    participants: z.array(ParticipantInputSchema).max(MAX_PARTICIPANTS).optional(),
    /** Optimistic concurrency: the `version` you loaded. */
    version: z.number().int().positive(),
  })
  .superRefine(refineLink);
export type UpdateMeetingInput = z.input<typeof UpdateMeetingInputSchema>;

export const CompleteMeetingInputSchema = z.object({
  version: z.number().int().positive(),
  outcome: z.string().trim().max(40).nullable().optional(),
  outcomeNotes: z.string().trim().max(5000).nullable().optional(),
});
export type CompleteMeetingInput = z.input<typeof CompleteMeetingInputSchema>;

export const CancelMeetingInputSchema = z.object({
  version: z.number().int().positive(),
  reason: z.string().trim().min(1, 'Please give a reason').max(500),
});
export type CancelMeetingInput = z.input<typeof CancelMeetingInputSchema>;

export const VersionInputSchema = z.object({ version: z.number().int().positive() });
export type VersionInput = z.input<typeof VersionInputSchema>;

export const MeetingListQuerySchema = z.object({
  from: z.iso.datetime({ offset: true }).optional(),
  to: z.iso.datetime({ offset: true }).optional(),
  /** Comma-separated statuses. */
  status: z
    .string()
    .optional()
    .transform((v) => (v ? v.split(',').filter(Boolean) : undefined))
    .pipe(z.array(MeetingStatusSchema).optional()),
  scope: z.enum(['upcoming', 'past', 'all']).default('all'),
  ownerId: CrmIdSchema.optional(),
  companyId: CrmIdSchema.optional(),
  contactId: CrmIdSchema.optional(),
  q: z.string().trim().max(100).optional(),
  /** Only meetings the caller owns or attends. */
  mine: z
    .enum(['true', 'false'])
    .optional()
    .transform((v) => v === 'true'),
  cursor: z.string().optional(),
  limit: z.coerce.number().int().min(1).max(100).default(25),
});
export type MeetingListQuery = z.input<typeof MeetingListQuerySchema>;

export interface MeetingPermissions {
  update: boolean;
  delete: boolean;
  /** Reinstate a cancelled meeting (admins & managers). */
  reinstate: boolean;
}

export interface MeetingListItemDto {
  id: string;
  title: string;
  status: MeetingStatus;
  startAt: string;
  endAt: string;
  durationMin: number;
  timezone: string;
  locationType: LocationType;
  location: string | null;
  platform: z.infer<typeof MeetingPlatformSchema> | null;
  meetingUrl: string | null;
  meetingType: string | null;
  owner: { id: string; name: string };
  companies: { id: string; name: string }[];
  participantCount: number;
}

export interface MeetingDto extends MeetingListItemDto {
  description: string | null;
  platformMeetingId: string | null;
  passcode: string | null;
  createdBy: { id: string; name: string } | null;
  participants: ParticipantDto[];
  outcome: string | null;
  outcomeNotes: string | null;
  cancelReason: string | null;
  completedAt: string | null;
  cancelledAt: string | null;
  sequence: number;
  version: number;
  reminderOffsets: number[];
  createdAt: string;
  updatedAt: string;
  can: MeetingPermissions;
}

export interface MeetingWarning {
  code: 'OWNER_OVERLAP';
  message: string;
  meetingIds: string[];
}

export interface MeetingMutationResponse {
  meeting: MeetingDto;
  warnings: MeetingWarning[];
}
