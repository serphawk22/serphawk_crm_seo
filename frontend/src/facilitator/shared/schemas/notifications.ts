// Copied from the Facilitator repo (packages/shared/src/schemas/notifications.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';
import type { InviteStatus, LocationType, MeetingStatus } from './meetings';
import type { MeetingPlatform } from '../meeting-links';

export const NOTIFICATION_TYPES = [
  'INVITE',
  'UPDATE',
  'CANCELLATION',
  'CONFIRMATION',
  'REMINDER',
  'RSVP_RESPONSE',
  'OUTCOME_DIGEST',
  'TASK_ASSIGNED',
  'EXPORT_READY',
  'MINUTES_READY',
] as const;
export const NotificationTypeSchema = z.enum(NOTIFICATION_TYPES);
export type NotificationType = z.infer<typeof NotificationTypeSchema>;

/** What each email is, for the preferences page. Every type defaults to ON. */
export const NOTIFICATION_TYPE_INFO: Record<NotificationType, { label: string; description: string }> = {
  INVITE: { label: 'Invitations', description: 'When someone adds you to a meeting.' },
  UPDATE: { label: 'Meeting changes', description: 'Time, place, link or title changed on a meeting you attend.' },
  CANCELLATION: { label: 'Cancellations', description: 'A meeting you attend is cancelled, or you were removed from it.' },
  CONFIRMATION: { label: 'Scheduling confirmations', description: 'A copy when you schedule a meeting.' },
  REMINDER: { label: 'Reminders', description: 'Before your meetings start (times are set per meeting).' },
  RSVP_RESPONSE: { label: 'RSVP responses', description: 'When a participant accepts or declines your meeting.' },
  OUTCOME_DIGEST: { label: 'Needs-outcome digest', description: 'A morning email listing your meetings that still need an outcome.' },
  TASK_ASSIGNED: { label: 'Task assignments', description: 'When a follow-up task is assigned to you.' },
  EXPORT_READY: { label: 'Report exports', description: 'A download link when a large report export is ready.' },
  MINUTES_READY: { label: 'AI minutes ready', description: 'When AI has filled in the minutes of your meeting, so you can review them.' },
};

export interface NotificationPrefDto {
  type: NotificationType;
  email: boolean;
}

export const UpdateNotificationPrefsInputSchema = z.object({
  prefs: z
    .array(z.object({ type: NotificationTypeSchema, email: z.boolean() }))
    .min(1)
    .max(NOTIFICATION_TYPES.length),
});
export type UpdateNotificationPrefsInput = z.infer<typeof UpdateNotificationPrefsInputSchema>;

export const NOTIFICATION_STATUSES = ['QUEUED', 'SENT', 'FAILED', 'SKIPPED'] as const;
export type NotificationStatus = (typeof NOTIFICATION_STATUSES)[number];

/** Delivery log row, shown on the meeting's activity tab. */
export interface NotificationLogDto {
  id: string;
  type: NotificationType;
  status: NotificationStatus;
  recipientEmail: string;
  subject: string | null;
  error: string | null;
  sentAt: string | null;
  createdAt: string;
}

// ───────────── RSVP ─────────────

export const RsvpResponseSchema = z.enum(['ACCEPTED', 'DECLINED']);
export type RsvpResponse = z.infer<typeof RsvpResponseSchema>;
export const RsvpInputSchema = z.object({ response: RsvpResponseSchema });
export type RsvpInput = z.infer<typeof RsvpInputSchema>;

/** What the public (no-login) RSVP page shows. Deliberately minimal. */
export interface PublicRsvpDto {
  state: 'open' | 'expired' | 'cancelled';
  participant: { name: string; inviteStatus: InviteStatus; respondedAt: string | null };
  meeting: {
    title: string;
    status: MeetingStatus;
    startAt: string;
    endAt: string;
    timezone: string;
    locationType: LocationType;
    location: string | null;
    platform: MeetingPlatform | null;
    /** Only while the meeting is open. */
    meetingUrl: string | null;
    organizer: string;
  };
  org: { name: string; logoUrl: string | null; primaryColor: string };
}
