/* eslint-disable react-hooks/purity -- copied Facilitator code, linted in its own repo */
// Copied from the Facilitator repo (packages/meetings-ui/src/components/MeetingCalendar.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { DateSelectInfo, DatesSetInfo, EventClickInfo, EventDropInfo, EventInput, EventResizeDoneInfo } from '@fullcalendar/react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { AlertTriangle, Loader2, Search, X } from 'lucide-react-fac';
import { toast } from 'sonner';
import { ApiError } from '@/facilitator/sdk';
import {
  MEETING_STATUSES,
  MEETING_STATUS_LABELS,
  utcToZonedParts,
  zonedTimeToUtc,
  type CalendarEventDto,
  type CalendarQuery,
  type MeetingStatus,
} from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Input } from '@/facilitator/ui/components/input';
import { Label } from '@/facilitator/ui/components/label';
import { Switch } from '@/facilitator/ui/components/switch';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/facilitator/ui/components/dialog';
import { ErrorState } from '@/facilitator/ui/blocks/states';
import { cn } from '@/facilitator/ui/lib/utils';
import { EventCalendar } from '../calendar/event-calendar';
import { useFacilitator } from '../provider';
import { useActiveUsers, useCalendarEvents, useDebounced, useMeetingCache } from '../hooks';
import { durationLabel, errorMessage, formatDateTime, formatRange } from '../lib/format';
import { CompanyPicker, type PickedCompany } from './CompanyPicker';
import { MeetingPeekSheet } from './MeetingPeekSheet';

export const CALENDAR_VIEWS = ['dayGridMonth', 'timeGridWeek', 'timeGridDay', 'listWeek'] as const;
export type CalendarView = (typeof CALENDAR_VIEWS)[number];

/** Everything that defines what the calendar shows. Hosts typically mirror it in the URL. */
export interface CalendarState {
  view: CalendarView;
  /** YYYY-MM-DD inside the visible range. Empty = today. */
  date: string;
  status: MeetingStatus[];
  ownerId: string;
  teamId: string;
  companyId: string;
  q: string;
  mine: boolean;
}

export const DEFAULT_CALENDAR_STATE: CalendarState = {
  view: 'timeGridWeek',
  date: '',
  status: [],
  ownerId: '',
  teamId: '',
  companyId: '',
  q: '',
  mine: false,
};

/** Status colors; the legend and the event chips use the same values. */
export const STATUS_COLORS: Record<MeetingStatus, string> = {
  SCHEDULED: '#0284c7',
  COMPLETED: '#059669',
  CANCELLED: '#a3a3a3',
};

const MIN_DURATION = 5;
const MAX_DURATION = 24 * 60;

interface PendingChange {
  event: CalendarEventDto;
  startAt: string;
  durationMin: number;
  revert: () => void;
}

export interface MeetingCalendarProps {
  state: CalendarState;
  onStateChange: (next: CalendarState) => void;
  className?: string;
}

export function MeetingCalendar({ state, onStateChange, className }: MeetingCalendarProps) {
  const { currentUser, can, navigate, paths, client } = useFacilitator();
  const tz = currentUser.timezone || 'UTC';
  const [range, setRange] = useState<{ from: string; to: string } | null>(null);
  const [peek, setPeek] = useState<CalendarEventDto | null>(null);
  const [pending, setPending] = useState<PendingChange | null>(null);
  const [text, setText] = useState(state.q);
  const q = useDebounced(text.trim(), 300);
  const cache = useMeetingCache();
  const stateRef = useRef(state);
  useLayoutEffect(() => {
    stateRef.current = state;
  });

  // Push the debounced search text into the shared (URL) state.
  useEffect(() => {
    if (q !== stateRef.current.q) onStateChange({ ...stateRef.current, q });
  }, [q, onStateChange]);

  const query: CalendarQuery | null = range
    ? {
        ...range,
        status: state.status.length && state.status.length < MEETING_STATUSES.length ? state.status.join(',') : undefined,
        ownerId: state.ownerId || undefined,
        teamId: state.teamId || undefined,
        companyId: state.companyId || undefined,
        q: state.q || undefined,
        mine: state.mine ? 'true' : undefined,
      }
    : null;
  const events = useCalendarEvents(query);
  const byId = useMemo(() => new Map((events.data?.events ?? []).map((e) => [e.id, e])), [events.data]);

  const fcEvents = useMemo<EventInput[]>(
    () =>
      (events.data?.events ?? []).map((e) => ({
        id: e.id,
        title: e.title,
        start: e.startAt,
        end: e.endAt,
        color: STATUS_COLORS[e.status],
        editable: e.canEdit,
        classNames: e.status === 'CANCELLED' ? ['opacity-70'] : [],
      })),
    [events.data],
  );

  const onDatesSet = useCallback(
    (info: DatesSetInfo) => {
      const from = info.start.toISOString();
      const to = info.end.toISOString();
      setRange((r) => (r?.from === from && r.to === to ? r : { from, to }));
      const view = info.view.type as CalendarView;
      // The calendar's focus date (not the view start), so month → week keeps you on the same week.
      const date = isoDateIn(info.view.calendar.getDate(), tz);
      const s = stateRef.current;
      if (s.view !== view || (s.date && s.date !== date) || (!s.date && date !== isoDateIn(new Date(), tz))) {
        onStateChange({ ...s, view, date });
      }
    },
    [onStateChange, tz],
  );

  const proposeChange = (info: EventDropInfo | EventResizeDoneInfo) => {
    const ev = byId.get(info.event.id);
    const start = info.event.start;
    if (!ev || !start) return info.revert();
    const end = info.event.end ?? new Date(start.getTime() + ev.durationMin * 60_000);
    const durationMin = Math.round((end.getTime() - start.getTime()) / 60_000);
    if (durationMin < MIN_DURATION || durationMin > MAX_DURATION) {
      info.revert();
      toast.error('Meetings must be between 5 minutes and 24 hours long');
      return;
    }
    setPending({ event: ev, startAt: start.toISOString(), durationMin, revert: info.revert });
  };

  const reschedule = useMutation({
    mutationFn: (p: PendingChange) =>
      client.meetings.update(p.event.id, { startAt: p.startAt, durationMin: p.durationMin, version: p.event.version }),
    onSuccess: (res) => {
      cache.put(res.meeting);
      setPending(null);
      toast.success('Meeting rescheduled');
      for (const w of res.warnings) toast.warning(w.message);
    },
    onError: (e, p) => {
      p.revert();
      setPending(null);
      if (e instanceof ApiError && e.code === 'VERSION_CONFLICT') {
        toast.error('Someone else changed this meeting. The calendar has been refreshed.');
        void events.refetch();
      } else {
        toast.error(errorMessage(e));
      }
    },
  });

  const onSelect = (info: DateSelectInfo) => {
    if (!can('create', 'Meeting')) return;
    const durationMin = info.allDay ? undefined : Math.round((info.end.getTime() - info.start.getTime()) / 60_000);
    // Clicking a day in month view has no time: keep the date, pick 09:00 local.
    const start = info.allDay ? atLocalTime(info.start, tz, '09:00') : info.start;
    navigate(paths.newMeeting({ start: start.toISOString(), duration: durationMin ? String(durationMin) : undefined }));
  };

  const setStatus = (s: MeetingStatus) => {
    const current = state.status.length ? state.status : [...MEETING_STATUSES];
    const next = current.includes(s) ? current.filter((x) => x !== s) : [...current, s];
    onStateChange({ ...state, status: next.length === MEETING_STATUSES.length || next.length === 0 ? [] : next });
  };

  const filtersActive = Boolean(state.status.length || state.ownerId || state.teamId || state.companyId || state.q || state.mine);

  return (
    <div className={cn('grid gap-4', className)}>
      <CalendarFilters state={state} onStateChange={onStateChange} text={text} onTextChange={setText} onToggleStatus={setStatus} />

      {events.isError && <ErrorState error={events.error} onRetry={() => events.refetch()} />}
      {events.data?.truncated && (
        <p className="flex items-center gap-2 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800">
          <AlertTriangle className="size-4" /> Too many meetings to show at once. Narrow the filters or switch to a shorter view.
        </p>
      )}

      <div className="relative">
        {events.isFetching && (
          <Loader2 className="absolute top-5 right-5 z-10 size-4 animate-spin text-muted-foreground" aria-label="Loading" />
        )}
        <EventCalendar
          key={tz /* timezone changes need a fresh instance */}
          className="min-h-[640px]"
          height={720}
          timeZone={tz}
          availableViews={[...CALENDAR_VIEWS]}
          initialView={state.view}
          initialDate={state.date || undefined}
          firstDay={1}
          nowIndicator
          navLinks
          dayMaxEvents={3}
          scrollTime="08:00:00"
          selectable={can('create', 'Meeting')}
          selectMirror
          editable={false}
          eventDurationEditable
          snapDuration="00:15:00"
          events={fcEvents}
          datesSet={onDatesSet}
          select={onSelect}
          eventClick={(info: EventClickInfo) => {
            info.jsEvent.preventDefault();
            const ev = byId.get(info.event.id);
            if (ev) setPeek(ev);
          }}
          eventDrop={proposeChange}
          eventResize={proposeChange}
          addButton={
            can('create', 'Meeting')
              ? { text: 'Schedule', hint: 'Schedule a meeting', click: () => navigate(paths.newMeeting()) }
              : undefined
          }
        />
      </div>

      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-muted-foreground" aria-label="Legend">
        {MEETING_STATUSES.map((s) => (
          <span key={s} className="inline-flex items-center gap-2">
            <span className="size-2.5 rounded-full" style={{ backgroundColor: STATUS_COLORS[s] }} />
            {MEETING_STATUS_LABELS[s]}
          </span>
        ))}
        <span className="ms-auto text-xs">
          Times shown in {tz}
          {can('create', 'Meeting') && ' · drag across empty time to schedule'}
        </span>
        {filtersActive && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setText('');
              onStateChange({ ...DEFAULT_CALENDAR_STATE, view: state.view, date: state.date });
            }}
          >
            <X /> Clear filters
          </Button>
        )}
      </div>

      <MeetingPeekSheet event={peek} onOpenChange={(open) => !open && setPeek(null)} />

      <Dialog
        open={!!pending}
        onOpenChange={(open) => {
          if (!open && pending && !reschedule.isPending) {
            pending.revert();
            setPending(null);
          }
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Reschedule meeting?</DialogTitle>
            <DialogDescription>{pending?.event.title}</DialogDescription>
          </DialogHeader>
          {pending && (
            <div className="grid gap-2 text-sm">
              <p className="text-muted-foreground line-through decoration-muted-foreground/50">
                {formatDateTime(pending.event.startAt, tz)} · {durationLabel(pending.event.durationMin)}
              </p>
              <p className="font-medium">
                {formatDateTime(pending.startAt, tz)} ·{' '}
                {formatRange(pending.startAt, new Date(new Date(pending.startAt).getTime() + pending.durationMin * 60_000).toISOString(), tz)} ·{' '}
                {durationLabel(pending.durationMin)}
              </p>
              {pending.event.participantCount > 1 && (
                <p className="text-muted-foreground">Participants will be notified of the new time.</p>
              )}
              {new Date(pending.startAt).getTime() < Date.now() && (
                <p className="flex items-center gap-2 text-amber-700">
                  <AlertTriangle className="size-4" /> The new time is in the past.
                </p>
              )}
            </div>
          )}
          <DialogFooter>
            <Button
              variant="outline"
              disabled={reschedule.isPending}
              onClick={() => {
                pending?.revert();
                setPending(null);
              }}
            >
              Keep original time
            </Button>
            <Button disabled={reschedule.isPending} onClick={() => pending && reschedule.mutate(pending)}>
              {reschedule.isPending && <Loader2 className="animate-spin" />}
              Reschedule
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function CalendarFilters({
  state,
  onStateChange,
  text,
  onTextChange,
  onToggleStatus,
}: {
  state: CalendarState;
  onStateChange: (s: CalendarState) => void;
  text: string;
  onTextChange: (v: string) => void;
  onToggleStatus: (s: MeetingStatus) => void;
}) {
  const { currentUser, client } = useFacilitator();
  const canFilterPeople = currentUser.role !== 'MEMBER';
  const users = useActiveUsers(canFilterPeople);
  const teams = useQuery({
    queryKey: ['teams'],
    queryFn: client.teams.list,
    enabled: currentUser.role === 'ORG_ADMIN' || currentUser.role === 'VIEWER',
    staleTime: 60_000,
  });
  const company = useQuery({
    queryKey: ['companies', 'detail', state.companyId],
    queryFn: () => client.companies.get(state.companyId),
    enabled: !!state.companyId,
    staleTime: 60_000,
  });
  const picked: PickedCompany[] = state.companyId
    ? [{ id: state.companyId, name: company.data?.name ?? 'Loading…' }]
    : [];
  const activeStatuses = state.status.length ? state.status : MEETING_STATUSES;

  return (
    <div className="flex flex-wrap items-center gap-3">
      <div className="relative min-w-52 flex-1 sm:max-w-xs">
        <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted-foreground" />
        <Input
          aria-label="Search meetings"
          placeholder="Search title, company or person"
          className="pl-9"
          value={text}
          onChange={(e) => onTextChange(e.target.value)}
        />
      </div>

      <div role="group" aria-label="Status" className="inline-flex rounded-lg border bg-background p-1">
        {MEETING_STATUSES.map((s) => {
          const on = activeStatuses.includes(s);
          return (
            <button
              key={s}
              type="button"
              aria-pressed={on}
              onClick={() => onToggleStatus(s)}
              className={cn(
                'inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-sm transition-colors',
                on ? 'bg-muted font-medium text-foreground' : 'text-muted-foreground hover:text-foreground',
              )}
            >
              <span className="size-2 rounded-full" style={{ backgroundColor: on ? STATUS_COLORS[s] : 'transparent', boxShadow: `inset 0 0 0 1px ${STATUS_COLORS[s]}` }} />
              {MEETING_STATUS_LABELS[s]}
            </button>
          );
        })}
      </div>

      {canFilterPeople && (
        <select
          aria-label="Assigned employee"
          className="h-9 max-w-48 rounded-md border bg-background px-3 text-sm"
          value={state.ownerId}
          onChange={(e) => onStateChange({ ...state, ownerId: e.target.value })}
        >
          <option value="">Everyone</option>
          {(users.data ?? []).map((u) => (
            <option key={u.id} value={u.id}>
              {u.name}
            </option>
          ))}
        </select>
      )}

      {(teams.data?.length ?? 0) > 0 && (
        <select
          aria-label="Team"
          className="h-9 max-w-40 rounded-md border bg-background px-3 text-sm"
          value={state.teamId}
          onChange={(e) => onStateChange({ ...state, teamId: e.target.value })}
        >
          <option value="">All teams</option>
          {teams.data!.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </select>
      )}

      <div className="w-56">
        <CompanyPicker
          value={picked}
          max={1}
          ariaLabel="Filter by company"
          placeholder="Any company"
          onChange={(v) => onStateChange({ ...state, companyId: v[0]?.id ?? '' })}
        />
      </div>

      <div className="flex items-center gap-2">
        <Switch id="cal-mine" checked={state.mine} onCheckedChange={(mine) => onStateChange({ ...state, mine })} />
        <Label htmlFor="cal-mine" className="text-sm font-normal">
          Only mine
        </Label>
      </div>
    </div>
  );
}

/** YYYY-MM-DD of an instant in `timeZone`. */
function isoDateIn(d: Date, timeZone: string) {
  return utcToZonedParts(d, timeZone).date;
}

/** Same local date as `d` (in `timeZone`) at a given wall-clock time. */
function atLocalTime(d: Date, timeZone: string, time: string): Date {
  return zonedTimeToUtc(isoDateIn(d, timeZone), time, timeZone);
}
