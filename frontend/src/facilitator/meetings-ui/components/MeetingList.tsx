// Copied from the Facilitator repo (packages/meetings-ui/src/components/MeetingList.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useState } from 'react';
import { Building2, CalendarPlus, Loader2, Search, Users } from 'lucide-react-fac';
import type { MeetingListItemDto, MeetingListQuery, MeetingStatus } from '@/facilitator/shared';
import { MEETING_STATUS_LABELS } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Input } from '@/facilitator/ui/components/input';
import { Switch } from '@/facilitator/ui/components/switch';
import { Label } from '@/facilitator/ui/components/label';
import { EmptyState, ErrorState, TableSkeleton } from '@/facilitator/ui/blocks/states';
import { cn } from '@/facilitator/ui/lib/utils';
import { useFacilitator } from '../provider';
import { useDebounced, useMeetings } from '../hooks';
import { dayParts, formatRange } from '../lib/format';
import { MeetingStatusBadge, WhereLabel } from './badges';
import { JoinMeetingButton } from './JoinMeetingButton';

type Scope = 'upcoming' | 'past' | 'all';
const SCOPES: { key: Scope; label: string }[] = [
  { key: 'upcoming', label: 'Upcoming' },
  { key: 'past', label: 'Past' },
  { key: 'all', label: 'All' },
];

export interface MeetingListProps {
  /** Fixed filters, e.g. a company or contact profile. */
  filters?: Pick<MeetingListQuery, 'companyId' | 'contactId' | 'ownerId'>;
  defaultScope?: Scope;
  /** Hide the toolbar and show a fixed number of rows (profile widgets). */
  compact?: boolean;
  limit?: number;
  emptyText?: string;
  /** Hide the per-row company names (e.g. on a company's own page). */
  hideCompanies?: boolean;
}

export function MeetingList({ filters, defaultScope = 'upcoming', compact, limit, emptyText, hideCompanies }: MeetingListProps) {
  const { navigate, paths, can } = useFacilitator();
  const [scope, setScope] = useState<Scope>(defaultScope);
  const [text, setText] = useState('');
  const [status, setStatus] = useState<MeetingStatus | ''>('');
  const [mine, setMine] = useState(false);
  const q = useDebounced(text.trim());

  const query: MeetingListQuery = {
    ...filters,
    scope,
    q: q || undefined,
    status: status || undefined,
    mine: mine ? 'true' : undefined,
    limit: limit ?? 20,
  };
  const meetings = useMeetings(query);
  const items = meetings.data?.pages.flatMap((p) => p.items) ?? [];
  const filtered = Boolean(q || status || mine);

  return (
    <div className="grid gap-4">
      {!compact && (
        <div className="flex flex-wrap items-center gap-3">
          <div role="tablist" aria-label="Time range" className="inline-flex rounded-lg border bg-background p-1">
            {SCOPES.map((s) => (
              <button
                key={s.key}
                role="tab"
                aria-selected={scope === s.key}
                onClick={() => setScope(s.key)}
                className={cn(
                  'rounded-md px-3 py-1.5 text-sm transition-colors',
                  scope === s.key ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground',
                )}
              >
                {s.label}
              </button>
            ))}
          </div>
          <div className="relative min-w-56 flex-1 sm:max-w-xs">
            <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted-foreground" />
            <Input
              aria-label="Search meetings"
              placeholder="Search title, company or person"
              className="pl-9"
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
          </div>
          <select
            aria-label="Filter by status"
            className="h-9 rounded-md border bg-background px-3 text-sm"
            value={status}
            onChange={(e) => setStatus(e.target.value as MeetingStatus | '')}
          >
            <option value="">All statuses</option>
            {(Object.keys(MEETING_STATUS_LABELS) as MeetingStatus[]).map((s) => (
              <option key={s} value={s}>
                {MEETING_STATUS_LABELS[s]}
              </option>
            ))}
          </select>
          <div className="flex items-center gap-2">
            <Switch id="only-mine" checked={mine} onCheckedChange={setMine} />
            <Label htmlFor="only-mine" className="text-sm font-normal">
              Only mine
            </Label>
          </div>
        </div>
      )}

      {meetings.isPending ? (
        <TableSkeleton rows={compact ? 3 : 6} />
      ) : meetings.isError ? (
        <ErrorState error={meetings.error} onRetry={() => meetings.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          title={filtered ? 'No meetings match these filters' : (emptyText ?? (scope === 'past' ? 'No past meetings' : 'No upcoming meetings'))}
          action={
            !filtered && can('create', 'Meeting') && scope !== 'past' ? (
              <Button size="sm" onClick={() => navigate(paths.newMeeting(filters))}>
                <CalendarPlus /> Schedule a meeting
              </Button>
            ) : undefined
          }
        />
      ) : (
        <ul className={cn('divide-y overflow-hidden rounded-xl border bg-card', meetings.isPlaceholderData && 'opacity-60')}>
          {items.map((m) => (
            <MeetingRow key={m.id} meeting={m} hideCompanies={hideCompanies} onOpen={() => navigate(paths.meeting(m.id))} />
          ))}
        </ul>
      )}

      {!compact && meetings.hasNextPage && (
        <div className="flex justify-center">
          <Button variant="outline" onClick={() => meetings.fetchNextPage()} disabled={meetings.isFetchingNextPage}>
            {meetings.isFetchingNextPage && <Loader2 className="animate-spin" />}
            Load more
          </Button>
        </div>
      )}
    </div>
  );
}

function MeetingRow({ meeting: m, onOpen, hideCompanies }: { meeting: MeetingListItemDto; onOpen: () => void; hideCompanies?: boolean }) {
  const { currentUser } = useFacilitator();
  const tz = currentUser.timezone || m.timezone;
  const d = dayParts(m.startAt, tz);
  const cancelled = m.status === 'CANCELLED';
  return (
    <li>
      <div
        role="link"
        tabIndex={0}
        onClick={onOpen}
        onKeyDown={(e) => (e.key === 'Enter' ? onOpen() : undefined)}
        className="group flex cursor-pointer items-center gap-4 px-4 py-3 transition-colors hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none"
      >
        <div className={cn('flex w-12 shrink-0 flex-col items-center rounded-lg border py-1 text-center', cancelled && 'opacity-50')}>
          <span className="text-[10px] font-medium text-muted-foreground uppercase">{d.month}</span>
          <span className="text-lg leading-tight font-semibold">{d.day}</span>
          <span className="text-[10px] text-muted-foreground">{d.weekday}</span>
        </div>
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className={cn('truncate font-medium group-hover:underline', cancelled && 'text-muted-foreground line-through')}>{m.title}</p>
            {m.status !== 'SCHEDULED' && <MeetingStatusBadge status={m.status} />}
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted-foreground">
            <span>{formatRange(m.startAt, m.endAt, tz)}</span>
            <WhereLabel locationType={m.locationType} platform={m.platform} location={m.location} className="max-w-48" />
            {!hideCompanies && m.companies.length > 0 && (
              <span className="inline-flex min-w-0 items-center gap-1.5">
                <Building2 className="size-3.5 shrink-0" />
                <span className="truncate">{m.companies.map((c) => c.name).join(', ')}</span>
              </span>
            )}
            <span className="inline-flex items-center gap-1.5">
              <Users className="size-3.5" /> {m.participantCount}
            </span>
            <span className="hidden truncate lg:inline">· {m.owner.name}</span>
          </div>
        </div>
        <div className="hidden shrink-0 sm:block">
          <JoinMeetingButton meeting={m} size="sm" showWhenEarly={false} />
        </div>
      </div>
    </li>
  );
}
