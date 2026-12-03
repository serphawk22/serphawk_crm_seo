// Copied from the Facilitator repo (packages/shared/src/schemas/users.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';
import { RoleSchema, UserStatusSchema } from '../enums';
import { CrmIdSchema, TimezoneSchema } from './common';

export const UserDtoSchema = z.object({
  id: CrmIdSchema,
  email: z.email(),
  name: z.string(),
  role: RoleSchema,
  status: UserStatusSchema,
  teamId: CrmIdSchema.nullable(),
  timezone: z.string(),
  createdAt: z.string(),
});
export type UserDto = z.infer<typeof UserDtoSchema>;

export const InviteUserInputSchema = z.object({
  email: z.email().trim().toLowerCase(),
  name: z.string().trim().min(1).max(120),
  role: RoleSchema,
  teamId: CrmIdSchema.nullable().optional(),
});
export type InviteUserInput = z.infer<typeof InviteUserInputSchema>;

export const UpdateUserInputSchema = z.object({
  name: z.string().trim().min(1).max(120).optional(),
  role: RoleSchema.optional(),
  teamId: CrmIdSchema.nullable().optional(),
  timezone: TimezoneSchema.optional(),
  status: z.enum(['ACTIVE', 'DEACTIVATED']).optional(),
});
export type UpdateUserInput = z.infer<typeof UpdateUserInputSchema>;

export const UserListQuerySchema = z.object({
  q: z.string().trim().optional(),
  role: RoleSchema.optional(),
  teamId: CrmIdSchema.optional(),
  status: UserStatusSchema.optional(),
});
export type UserListQuery = z.infer<typeof UserListQuerySchema>;

export const TeamDtoSchema = z.object({
  id: CrmIdSchema,
  name: z.string(),
  memberCount: z.number().int(),
  createdAt: z.string(),
});
export type TeamDto = z.infer<typeof TeamDtoSchema>;

export const UpsertTeamInputSchema = z.object({
  name: z.string().trim().min(1).max(80),
});
export type UpsertTeamInput = z.infer<typeof UpsertTeamInputSchema>;
