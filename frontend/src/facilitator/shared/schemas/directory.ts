// Copied from the Facilitator repo (packages/shared/src/schemas/directory.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { z } from 'zod';
import { CrmIdSchema } from './common';

const optionalText = (max: number) =>
  z
    .string()
    .trim()
    .max(max)
    .transform((v) => (v === '' ? null : v))
    .nullable()
    .optional();

const optionalEmail = z
  .union([z.literal(''), z.email().trim().toLowerCase()])
  .transform((v) => (v === '' ? null : v))
  .nullable()
  .optional();

// ───────────── Companies ─────────────

export const CompanyInputSchema = z.object({
  name: z.string().trim().min(1, 'Company name is required').max(200),
  domain: optionalText(200),
  industry: optionalText(100),
  website: optionalText(500),
  phone: optionalText(50),
});
export type CompanyInput = z.input<typeof CompanyInputSchema>;
export const UpdateCompanyInputSchema = CompanyInputSchema.partial();
export type UpdateCompanyInput = z.input<typeof UpdateCompanyInputSchema>;

export interface CompanyDto {
  id: string;
  name: string;
  domain: string | null;
  industry: string | null;
  website: string | null;
  phone: string | null;
  contactCount: number;
  externalId: string | null;
  externalSource: string | null;
  createdAt: string;
  updatedAt: string;
}

// ───────────── Contacts ─────────────

export const ContactInputSchema = z.object({
  firstName: z.string().trim().min(1, 'First name is required').max(100),
  lastName: z.string().trim().max(100).default(''),
  email: optionalEmail,
  phone: optionalText(50),
  title: optionalText(120),
  companyId: CrmIdSchema.nullable().optional(),
});
export type ContactInput = z.input<typeof ContactInputSchema>;
export const UpdateContactInputSchema = ContactInputSchema.partial();
export type UpdateContactInput = z.input<typeof UpdateContactInputSchema>;

export interface ContactDto {
  id: string;
  firstName: string;
  lastName: string;
  fullName: string;
  email: string | null;
  phone: string | null;
  title: string | null;
  company: { id: string; name: string } | null;
  externalId: string | null;
  externalSource: string | null;
  createdAt: string;
  updatedAt: string;
}

export const DirectoryListQuerySchema = z.object({
  q: z.string().trim().max(100).optional(),
  companyId: CrmIdSchema.optional(),
  cursor: z.string().optional(),
  limit: z.coerce.number().int().min(1).max(100).default(50),
});
export type DirectoryListQuery = z.input<typeof DirectoryListQuerySchema>;

export const DirectorySearchQuerySchema = z.object({
  q: z.string().trim().min(1).max(100),
  types: z
    .string()
    .optional()
    .transform((v) => (v ? v.split(',') : ['users', 'contacts', 'companies'])),
  limit: z.coerce.number().int().min(1).max(20).default(8),
});

export interface DirectorySearchResult {
  users: { id: string; name: string; email: string }[];
  contacts: { id: string; name: string; email: string | null; company: { id: string; name: string } | null }[];
  companies: { id: string; name: string; domain: string | null }[];
}
