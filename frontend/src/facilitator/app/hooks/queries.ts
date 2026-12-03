// Copied from the Facilitator repo (apps/next/src/hooks/queries.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useQuery } from '@tanstack/react-query';
import type { ActivityListQuery, UserListQuery } from '@/facilitator/shared';
import { api } from '@/facilitator/crm/api';

export const qk = {
  settings: ['org', 'settings'] as const,
  org: ['org'] as const,
  users: (q: Partial<UserListQuery> = {}) => ['users', q] as const,
  teams: ['teams'] as const,
  activity: (q: Partial<ActivityListQuery> = {}) => ['activity', q] as const,
};

export const useOrgSettings = () => useQuery({ queryKey: qk.settings, queryFn: api.org.getSettings });
export const useOrg = () => useQuery({ queryKey: qk.org, queryFn: api.org.get });
export const useUsers = (q: Partial<UserListQuery> = {}) =>
  useQuery({ queryKey: qk.users(q), queryFn: () => api.users.list(q) });
export const useTeams = () => useQuery({ queryKey: qk.teams, queryFn: api.teams.list });
