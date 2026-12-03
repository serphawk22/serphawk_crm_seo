// Copied from the Facilitator repo (packages/shared/src/schemas/org.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';
import { CrmIdSchema, HexColorSchema, TimezoneSchema } from './common';
import { NotificationTypeSchema } from './notifications';

export const REMINDER_OFFSETS = [15, 30, 60] as const;
export type ReminderOffset = (typeof REMINDER_OFFSETS)[number];
export const MEETING_PLATFORMS = ['GOOGLE_MEET', 'ZOOM', 'TEAMS', 'CUSTOM'] as const;
export const LOCATION_TYPES = ['IN_PERSON', 'ONLINE', 'PHONE'] as const;

export const BrandingSchema = z.object({
  logoUrl: z.url().nullable(),
  primaryColor: HexColorSchema,
  accentColor: HexColorSchema,
  emailSenderName: z.string().max(80).nullable(),
  replyTo: z.email().nullable(),
  emailFooter: z.string().max(500).nullable(),
});
export type Branding = z.infer<typeof BrandingSchema>;

export const DEFAULT_BRANDING: Branding = {
  logoUrl: null,
  primaryColor: '#2563eb',
  accentColor: '#0f172a',
  emailSenderName: null,
  replyTo: null,
  emailFooter: null,
};

export const LabeledOptionSchema = z.object({
  key: z
    .string()
    .trim()
    .min(1)
    .max(40)
    .regex(/^[A-Z0-9_]+$/, 'UPPER_SNAKE_CASE'),
  label: z.string().trim().min(1).max(60),
  color: HexColorSchema.optional(),
});
export type LabeledOption = z.infer<typeof LabeledOptionSchema>;

export const ReminderOffsetSchema = z.union([z.literal(15), z.literal(30), z.literal(60)]);

export const OrgSettingsSchema = z.object({
  meetingModuleEnabled: z.boolean(),
  defaultDurationMin: z
    .number()
    .int()
    .min(5)
    .max(24 * 60),
  defaultReminderOffsets: z.array(ReminderOffsetSchema),
  defaultLocationType: z.enum(LOCATION_TYPES),
  allowedPlatforms: z.array(z.enum(MEETING_PLATFORMS)).min(1),
  joinWindowMinutes: z.number().int().min(0).max(120),
  aiEnabled: z.boolean(),
  recordingEnabled: z.boolean(),
  recordingRetentionDays: z.number().int().min(1).max(3650),
  aiAutoSummarize: z.boolean(),
  aiAutoApplyMinutes: z.boolean(),
  syncCrmTasks: z.boolean(),
  disabledNotifications: z.array(NotificationTypeSchema),
  meetingTypes: z.array(LabeledOptionSchema),
  outcomeOptions: z.array(LabeledOptionSchema),
  branding: BrandingSchema,
});
export type OrgSettings = z.infer<typeof OrgSettingsSchema>;

export const UpdateOrgSettingsInputSchema = OrgSettingsSchema.partial().extend({
  branding: BrandingSchema.partial().optional(),
});
export type UpdateOrgSettingsInput = z.infer<typeof UpdateOrgSettingsInputSchema>;

export const OrganizationDtoSchema = z.object({
  id: CrmIdSchema,
  name: z.string(),
  slug: z.string(),
  timezone: z.string(),
});
export type OrganizationDto = z.infer<typeof OrganizationDtoSchema>;

export const UpdateOrganizationInputSchema = z.object({
  name: z.string().trim().min(1).max(120).optional(),
  timezone: TimezoneSchema.optional(),
});
export type UpdateOrganizationInput = z.infer<typeof UpdateOrganizationInputSchema>;

export const LOGO_MIME_TYPES = ['image/png', 'image/jpeg', 'image/webp'] as const;
export const MAX_LOGO_BYTES = 1024 * 1024;
export const LogoUploadInputSchema = z.object({
  mimeType: z.enum(LOGO_MIME_TYPES, { message: 'Use a PNG, JPEG or WebP image' }),
  sizeBytes: z.number().int().positive().max(MAX_LOGO_BYTES, 'Logos can be at most 1 MB'),
});
export type LogoUploadInput = z.input<typeof LogoUploadInputSchema>;
export interface LogoUploadDto {
  uploadUrl: string;
  headers: Record<string, string>;
  /** Public URL to store in branding.logoUrl once the upload finished. */
  logoUrl: string;
}

export const BrandingPreviewInputSchema = z.object({ branding: BrandingSchema.partial() });
export type BrandingPreviewInput = z.input<typeof BrandingPreviewInputSchema>;
