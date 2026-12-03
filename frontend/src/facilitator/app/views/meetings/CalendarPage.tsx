'use client';

// Copied from the Facilitator repo (apps/next/src/views/meetings/CalendarPage.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'next/navigation';
import { useSetSearchParams } from '@/facilitator/app/hooks/useSetSearchParams';
import {
  CALENDAR_VIEWS,
  DEFAULT_CALENDAR_STATE,
  MeetingCalendar,
  type CalendarState,
  type CalendarView,
} from '@/facilitator/meetings-ui/calendar';
import { MEETING_STATUSES, type MeetingStatus } from '@/facilitator/shared';
import { ModuleDisabledState } from '@/facilitator/ui/blocks/states';
import { PageHeader } from '@/facilitator/ui/blocks/field';
import { useAuth } from '@/facilitator/crm/AuthProvider';

/** URL <-> calendar state, so views and filters survive reloads and can be shared as links. */
function parse(params: URLSearchParams): CalendarState {
  const view = params.get('view') as CalendarView | null;
  const date = params.get('date') ?? '';
  const status = (params.get('status') ?? '')
    .split(',')
    .filter((s): s is MeetingStatus => (MEETING_STATUSES as readonly string[]).includes(s));
  return {
    view: view && CALENDAR_VIEWS.includes(view) ? view : DEFAULT_CALENDAR_STATE.view,
    date: /^\d{4}-\d{2}-\d{2}$/.test(date) ? date : '',
    status,
    ownerId: params.get('owner') ?? '',
    teamId: params.get('team') ?? '',
    companyId: params.get('company') ?? '',
    q: params.get('q') ?? '',
    mine: params.get('mine') === '1',
  };
}

function serialize(s: CalendarState): URLSearchParams {
  const p = new URLSearchParams();
  if (s.view !== DEFAULT_CALENDAR_STATE.view) p.set('view', s.view);
  if (s.date) p.set('date', s.date);
  if (s.status.length) p.set('status', s.status.join(','));
  if (s.ownerId) p.set('owner', s.ownerId);
  if (s.teamId) p.set('team', s.teamId);
  if (s.companyId) p.set('company', s.companyId);
  if (s.q) p.set('q', s.q);
  if (s.mine) p.set('mine', '1');
  return p;
}

export function CalendarPage() {
  const { me } = useAuth();
  const params = useSearchParams();
  const setParams = useSetSearchParams();
  const state = useMemo(() => parse(params), [params]);
  const onStateChange = useCallback(
    (next: CalendarState) => setParams(serialize(next), { replace: true }),
    [setParams],
  );

  if (!me?.modules.meetings) return <ModuleDisabledState />;
  return (
    <>
      <PageHeader title="Calendar" description="Day, week and month views of the meetings you can see." />
      <MeetingCalendar state={state} onStateChange={onStateChange} />
    </>
  );
}
