// Copied from the Facilitator repo (packages/meetings-ui/src/hooks.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useEffect, useState } from 'react';
import { keepPreviousData, useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query';
import type { CalendarQuery, DashboardQuery, MeetingDto, MeetingListQuery, TaskListQuery } from '@/facilitator/shared';
import { useFacilitator } from './provider';

/** Query keys. `org/settings` and `users` intentionally match apps/web so caches are shared. */
export const meetingKeys = {
  all: ['meetings'] as const,
  list: (q: MeetingListQuery) => ['meetings', 'list', q] as const,
  calendar: (q: CalendarQuery) => ['meetings', 'list', 'calendar', q] as const,
  dashboard: (q: DashboardQuery) => ['meetings', 'list', 'dashboard', q] as const,
  detail: (id: string) => ['meetings', 'detail', id] as const,
  activity: (id: string) => ['activity', { entityType: 'Meeting', entityId: id }] as const,
  settings: ['org', 'settings'] as const,
  activeUsers: ['users', { status: 'ACTIVE' }] as const,
  search: (q: string, types: string) => ['directory', 'search', q, types] as const,
  notes: (id: string) => ['meetings', 'detail', id, 'notes'] as const,
  minutes: (id: string) => ['meetings', 'detail', id, 'minutes'] as const,
  ai: (id: string) => ['meetings', 'detail', id, 'ai'] as const,
};

export const taskKeys = {
  all: ['tasks'] as const,
  list: (q: TaskListQuery) => ['tasks', 'list', q] as const,
  detail: (id: string) => ['tasks', 'detail', id] as const,
  summary: ['tasks', 'summary'] as const,
};

export function useNotes(meetingId: string) {
  const { client } = useFacilitator();
  return useQuery({ queryKey: meetingKeys.notes(meetingId), queryFn: () => client.minutes.notes(meetingId), refetchOnWindowFocus: false });
}

export function useMinutes(meetingId: string) {
  const { client } = useFacilitator();
  return useQuery({ queryKey: meetingKeys.minutes(meetingId), queryFn: () => client.minutes.get(meetingId) });
}

export function useTasks(query: TaskListQuery, enabled = true) {
  const { client } = useFacilitator();
  return useInfiniteQuery({
    queryKey: taskKeys.list(query),
    queryFn: ({ pageParam }) => client.tasks.list({ ...query, cursor: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.nextCursor ?? undefined,
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useTaskSummary(enabled = true) {
  const { client } = useFacilitator();
  return useQuery({ queryKey: taskKeys.summary, queryFn: client.tasks.summary, enabled, refetchInterval: 5 * 60_000 });
}

/** After any task or action-item change: tasks lists, summaries and the meeting's minutes. */
export function useTaskInvalidation() {
  const qc = useQueryClient();
  return (meetingId?: string | null) => {
    void qc.invalidateQueries({ queryKey: taskKeys.all });
    if (meetingId) void qc.invalidateQueries({ queryKey: meetingKeys.minutes(meetingId) });
  };
}

export function useOrgSettings() {
  const { client } = useFacilitator();
  return useQuery({ queryKey: meetingKeys.settings, queryFn: client.org.getSettings, staleTime: 60_000 });
}

export function useActiveUsers(enabled = true) {
  const { client } = useFacilitator();
  return useQuery({
    queryKey: meetingKeys.activeUsers,
    queryFn: () => client.users.list({ status: 'ACTIVE' }),
    enabled,
    staleTime: 60_000,
  });
}

export function useMeetings(query: MeetingListQuery) {
  const { client } = useFacilitator();
  return useInfiniteQuery({
    queryKey: meetingKeys.list(query),
    queryFn: ({ pageParam }) => client.meetings.list({ ...query, cursor: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.nextCursor ?? undefined,
    placeholderData: keepPreviousData,
  });
}

/** Calendar events for the visible range. Keyed under `meetings/list` so mutations refresh it. */
export function useCalendarEvents(query: CalendarQuery | null) {
  const { client } = useFacilitator();
  return useQuery({
    queryKey: meetingKeys.calendar(query ?? { from: '', to: '' }),
    queryFn: ({ signal }) => client.meetings.calendar(query!, signal),
    enabled: !!query,
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
}

export function useDashboard(query: DashboardQuery) {
  const { client } = useFacilitator();
  return useQuery({
    queryKey: meetingKeys.dashboard(query),
    queryFn: () => client.dashboard.get(query),
    placeholderData: keepPreviousData,
    refetchInterval: 5 * 60_000,
  });
}

export function useMeeting(id: string, { live = false }: { live?: boolean } = {}) {
  const { client } = useFacilitator();
  return useQuery({
    queryKey: meetingKeys.detail(id),
    queryFn: () => client.meetings.get(id),
    refetchInterval: live ? 30_000 : false,
  });
}

/** Writes a fresh meeting into the cache and invalidates lists. */
export function useMeetingCache() {
  const qc = useQueryClient();
  return {
    put(meeting: MeetingDto) {
      qc.setQueryData(meetingKeys.detail(meeting.id), meeting);
      void qc.invalidateQueries({ queryKey: ['meetings', 'list'] });
      void qc.invalidateQueries({ queryKey: ['activity'] });
    },
    drop(id: string) {
      qc.removeQueries({ queryKey: meetingKeys.detail(id) });
      void qc.invalidateQueries({ queryKey: ['meetings', 'list'] });
    },
  };
}

export function useDebounced<T>(value: T, delay = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), delay);
    return () => clearTimeout(t);
  }, [value, delay]);
  return v;
}

export function useDirectorySearch(text: string, types: ('users' | 'contacts' | 'companies')[]) {
  const { client } = useFacilitator();
  const q = useDebounced(text.trim());
  return useQuery({
    queryKey: meetingKeys.search(q, types.join(',')),
    queryFn: () => client.directory.search(q, types, 8),
    enabled: q.length >= 1,
    staleTime: 30_000,
    placeholderData: keepPreviousData,
  });
}

/** Re-renders every `ms` so time-dependent UI (Join button) stays current. */
export function useNow(ms = 30_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(t);
  }, [ms]);
  return now;
}
