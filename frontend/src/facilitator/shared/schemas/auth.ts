// Copied from the Facilitator repo (packages/shared/src/schemas/auth.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';
import { CrmIdSchema } from './common';
import { RoleSchema } from '../enums';
import type { PermissionRule } from '../permissions';

export const PasswordSchema = z
  .string()
  .min(10, 'At least 10 characters')
  .max(128)
  .regex(/[a-z]/, 'Needs a lowercase letter')
  .regex(/[A-Z]/, 'Needs an uppercase letter')
  .regex(/[0-9]/, 'Needs a number');

export const LoginInputSchema = z.object({
  email: z.email().trim().toLowerCase(),
  password: z.string().min(1).max(128),
  /** Optional org slug when the same email exists in several orgs. */
  orgSlug: z.string().trim().toLowerCase().optional(),
});
export type LoginInput = z.infer<typeof LoginInputSchema>;

export const ForgotPasswordInputSchema = z.object({
  email: z.email().trim().toLowerCase(),
  orgSlug: z.string().trim().toLowerCase().optional(),
});
export type ForgotPasswordInput = z.infer<typeof ForgotPasswordInputSchema>;

export const ResetPasswordInputSchema = z.object({
  token: z.string().min(20),
  password: PasswordSchema,
});
export type ResetPasswordInput = z.infer<typeof ResetPasswordInputSchema>;

export const AcceptInviteInputSchema = z.object({
  token: z.string().min(20),
  name: z.string().trim().min(1).max(120),
  password: PasswordSchema,
});
export type AcceptInviteInput = z.infer<typeof AcceptInviteInputSchema>;

export const AuthUserSchema = z.object({
  id: CrmIdSchema,
  email: z.email(),
  name: z.string(),
  role: RoleSchema,
  teamId: CrmIdSchema.nullable(),
  timezone: z.string(),
  organization: z.object({
    id: CrmIdSchema,
    name: z.string(),
    slug: z.string(),
  }),
});
export type AuthUser = z.infer<typeof AuthUserSchema>;

export interface LoginResponse {
  accessToken: string;
  expiresIn: number;
  user: AuthUser;
}

// ───────────── Sign-in through the host CRM (AUTH_MODE=crm) ─────────────

/** `local`: Facilitator's own accounts. `crm`: identity comes from the host CRM's login. */
export const AUTH_MODES = ['local', 'crm'] as const;
export type AuthMode = (typeof AUTH_MODES)[number];

/** Public: tells the web app which sign-in to show. */
export interface AuthConfigDto {
  mode: AuthMode;
  /** Shown on the sign-in page, e.g. "SERP Hawk CRM". */
  crmName: string | null;
}

/** CRM credentials, checked by the CRM itself (Facilitator never stores them). */
export const CrmLoginInputSchema = z.object({
  email: z.email().trim().toLowerCase(),
  password: z.string().min(1).max(256),
});
export type CrmLoginInput = z.infer<typeof CrmLoginInputSchema>;

/** The CRM's own session token: used as the Bearer token for every Facilitator call. */
export interface CrmLoginResponse {
  token: string;
}

export interface MeResponse {
  user: AuthUser;
  permissions: PermissionRule[];
  modules: { meetings: boolean };
}
