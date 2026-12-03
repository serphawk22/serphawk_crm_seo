'use client';

import { useMemo, type ReactNode } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { FacilitatorProvider, type FacilitatorContextValue } from '@/facilitator/meetings-ui';
import { useAuth } from './AuthProvider';
import { api } from './api';

function qs(params?: Record<string, string | undefined>) {
  const entries = Object.entries(params ?? {}).filter((e): e is [string, string] => !!e[1]);
  return entries.length ? `?${new URLSearchParams(entries)}` : '';
}

/** Where Facilitator's pages live in the CRM. */
export const FACILITATOR_BASE = '/facilitator';

/** CRM pages Facilitator links to (company records); these are used as they are, never under /facilitator. */
const CRM_PAGE_PREFIXES = ['/admin/clients/', '/leads/'];

/** Facilitator path → CRM path ("/" is the dashboard). CRM page paths pass through unchanged. */
export function facilitatorHref(path: string): string {
  if (path === '/' || path === '') return `${FACILITATOR_BASE}/dashboard`;
  if (CRM_PAGE_PREFIXES.some((prefix) => path.startsWith(prefix))) return path;
  return path.startsWith(`${FACILITATOR_BASE}/`) ? path : `${FACILITATOR_BASE}${path}`;
}

export const paths: FacilitatorContextValue['paths'] = {
  meetings: () => `${FACILITATOR_BASE}/meetings`,
  meeting: (id) => `${FACILITATOR_BASE}/meetings/${id}`,
  editMeeting: (id) => `${FACILITATOR_BASE}/meetings/${id}/edit`,
  newMeeting: (prefill) => `${FACILITATOR_BASE}/meetings/new${qs(prefill)}`,
  calendar: () => `${FACILITATOR_BASE}/calendar`,
  tasks: () => `/tasks`,
  task: (id) => `/tasks?task=${id}`,
  company: crmCompanyHref,
  // The CRM has no contact detail page: contacts are shown as plain text.
  contact: () => null,
};

/**
 * Facilitator companies are CRM records: `client:<ClientProfile id>` → the CRM client page,
 * `lead:<Lead id>` → the CRM lead page. Anything else has no page (plain text).
 */
export function crmCompanyHref(id: string): string | null {
  const m = /^(client|lead):([1-9][0-9]*)$/.exec(id);
  if (!m) return null;
  return m[1] === 'client' ? `/admin/clients/${m[2]}` : `/leads/${m[2]}`;
}

/** Adapts the CRM's router and the Facilitator session to the embeddable meetings UI. */
export function FacilitatorBridge({ children }: { children: ReactNode }) {
  const { me, can } = useAuth();
  const router = useRouter();
  const value = useMemo<FacilitatorContextValue | null>(
    () =>
      me
        ? {
            client: api,
            currentUser: {
              id: me.user.id,
              name: me.user.name,
              role: me.user.role,
              timezone: me.user.timezone,
              teamId: me.user.teamId,
            },
            can,
            navigate: (to) => router.push(facilitatorHref(to)),
            Link: ({ to, className, children: c }) => (
              <Link href={facilitatorHref(to)} className={className}>
                {c}
              </Link>
            ),
            paths,
          }
        : null,
    [me, can, router],
  );
  if (!value) return null;
  return <FacilitatorProvider value={value}>{children}</FacilitatorProvider>;
}
