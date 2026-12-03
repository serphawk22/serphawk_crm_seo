// Copied from the Facilitator repo (packages/meetings-ui/src/provider.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { createContext, useContext, type ComponentType, type ReactNode } from 'react';
import type { FacilitatorClient } from '@/facilitator/sdk';
import type { Action, Role, Subject } from '@/facilitator/shared';

export interface FacilitatorPaths {
  meetings: () => string;
  meeting: (id: string) => string;
  editMeeting: (id: string) => string;
  /** `start` is an ISO instant, `duration` minutes (calendar slot selection). */
  newMeeting: (prefill?: { companyId?: string; contactId?: string; start?: string; duration?: string }) => string;
  calendar: () => string;
  tasks: () => string;
  /** Tasks page with one task open. */
  task: (id: string) => string;
  /** Host page of a company/contact, or null when the host has none (the name is shown as plain text). */
  company: (id: string) => string | null;
  contact: (id: string) => string | null;
}

export interface FacilitatorContextValue {
  client: FacilitatorClient;
  currentUser: { id: string; name: string; role: Role; timezone: string; teamId: string | null };
  /** UI gating only; the API is authoritative. */
  can: (action: Action, subject: Subject) => boolean;
  navigate: (to: string) => void;
  /** Host router's link component (e.g. react-router `Link`). */
  Link: ComponentType<{ to: string; className?: string; children: ReactNode }>;
  paths: FacilitatorPaths;
}

const Ctx = createContext<FacilitatorContextValue | null>(null);

/**
 * Everything the meetings UI needs from its host: API client, current user,
 * permissions and navigation. apps/web provides it from its auth + router;
 * the host CRM will provide it from its own.
 */
export function FacilitatorProvider({ value, children }: { value: FacilitatorContextValue; children: ReactNode }) {
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useFacilitator(): FacilitatorContextValue {
  const v = useContext(Ctx);
  if (!v) throw new Error('Wrap meetings UI in <FacilitatorProvider>');
  return v;
}
