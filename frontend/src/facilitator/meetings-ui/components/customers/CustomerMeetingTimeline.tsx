// Copied from the Facilitator repo (packages/meetings-ui/src/components/customers/CustomerMeetingTimeline.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useState } from 'react';
import { useInfiniteQuery } from '@tanstack/react-query';
import { CalendarClock, CalendarPlus, CheckSquare, ChevronDown, Loader2, Sparkles, StickyNote } from 'lucide-react-fac';
import type { TimelineEntry, TimelineMeeting, TimelineTask } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/facilitator/ui/components/card';
import { ErrorState, TableSkeleton } from '@/facilitator/ui/blocks/states';
import { cn } from '@/facilitator/ui/lib/utils';
import { useFacilitator } from '../../provider';
import { useOrgSettings } from '../../hooks';
import { formatDate, formatRange } from '../../lib/format';
import { MeetingStatusBadge } from '../badges';
import { DueLabel, TaskStatusBadge } from '../tasks/task-badges';

/**
 * Meeting history for a CRM record (Ticket 9): upcoming meetings, then a past timeline with
 * outcome, summary/notes snippet and follow-ups. Embeddable in the host CRM's customer page.
 */
export function CustomerMeetingTimeline({ companyId, contactId }: { companyId?: string; contactId?: string }) {
  const { client, can, navigate, paths } = useFacilitator();
  const timeline = useInfiniteQuery({
    queryKey: ['meetings', 'list', 'timeline', companyId ?? null, contactId ?? null],
    queryFn: ({ pageParam }) =>
      companyId ? client.customers.companyTimeline(companyId, { before: pageParam }) : client.customers.contactTimeline(contactId!, { before: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.nextBefore ?? undefined,
  });
  const pages = timeline.data?.pages ?? [];
  const upcoming = pages[0]?.upcoming ?? [];
  const items = pages.flatMap((p) => p.items);

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <CardTitle>Meetings &amp; follow-ups</CardTitle>
        {can('create', 'Meeting') && (
          <Button size="sm" variant="outline" onClick={() => navigate(paths.newMeeting({ companyId, contactId }))}>
            <CalendarPlus /> Schedule
          </Button>
        )}
      </CardHeader>
      <CardContent className="grid gap-6">
        {timeline.isPending ? (
          <TableSkeleton rows={4} />
        ) : timeline.isError ? (
          <ErrorState error={timeline.error} onRetry={() => timeline.refetch()} />
        ) : (
          <>
            <section className="grid gap-2" aria-label="Upcoming meetings">
              <h3 className="text-sm font-medium text-muted-foreground">Upcoming</h3>
              {upcoming.length === 0 ? (
                <p className="text-sm text-muted-foreground">Nothing scheduled.</p>
              ) : (
                upcoming.map((m) => <MeetingCard key={m.id} meeting={m} />)
              )}
            </section>
            <section className="grid gap-2" aria-label="History">
              <h3 className="text-sm font-medium text-muted-foreground">History</h3>
              {items.length === 0 ? (
                <p className="text-sm text-muted-foreground">No past meetings or tasks yet.</p>
              ) : (
                <ol className="relative grid gap-3 border-l pl-4">
                  {items.map((e) => (
                    <li key={e.kind === 'MEETING' ? e.meeting.id : e.task.id} className="relative">
                      <span className="absolute top-3 -left-[21px] size-2.5 rounded-full border-2 border-background bg-muted-foreground/50" aria-hidden />
                      <Entry entry={e} />
                    </li>
                  ))}
                </ol>
              )}
              {timeline.hasNextPage && (
                <Button variant="ghost" size="sm" className="w-fit" onClick={() => timeline.fetchNextPage()} disabled={timeline.isFetchingNextPage}>
                  {timeline.isFetchingNextPage && <Loader2 className="animate-spin" />}
                  Show older
                </Button>
              )}
            </section>
          </>
        )}
      </CardContent>
    </Card>
  );
}

function Entry({ entry }: { entry: TimelineEntry }) {
  if (entry.kind === 'MEETING') return <MeetingCard meeting={entry.meeting} />;
  return <TaskLine task={entry.task} standalone />;
}

function MeetingCard({ meeting: m }: { meeting: TimelineMeeting }) {
  const { currentUser, Link, paths } = useFacilitator();
  const settings = useOrgSettings();
  const [open, setOpen] = useState(false);
  const tz = currentUser.timezone || m.timezone;
  const outcome = settings.data?.outcomeOptions.find((o) => o.key === m.outcome);
  const hasDetail = m.participants.length > 0 || !!m.snippet || m.tasks.length > 0 || !!m.outcomeNotes;

  return (
    <article className="rounded-lg border bg-card">
      <div className="flex items-start gap-3 p-3">
        <CalendarClock className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Link to={paths.meeting(m.id)} className="truncate font-medium hover:underline">
              {m.title}
            </Link>
            {m.status !== 'SCHEDULED' && <MeetingStatusBadge status={m.status} />}
            {outcome && (
              <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-medium" style={outcome.color ? { color: outcome.color } : undefined}>
                {outcome.label}
              </span>
            )}
          </div>
          <p className="text-xs text-muted-foreground">
            {formatDate(m.startAt, tz, { dateStyle: 'medium' })} · {formatRange(m.startAt, m.endAt, tz)} · {m.owner.name}
            {m.actionItems.open + m.actionItems.done > 0 && ` · ${m.actionItems.done}/${m.actionItems.open + m.actionItems.done} action items done`}
          </p>
          {m.snippet && !open && <p className="mt-1 line-clamp-2 text-sm text-muted-foreground">{m.snippet.text}</p>}
        </div>
        {hasDetail && (
          <Button variant="ghost" size="icon" className="size-7" aria-expanded={open} aria-label={open ? 'Hide details' : 'Show details'} onClick={() => setOpen((o) => !o)}>
            <ChevronDown className={cn('size-4 transition-transform', open && 'rotate-180')} />
          </Button>
        )}
      </div>
      {open && (
        <div className="grid gap-3 border-t px-3 py-3 text-sm">
          {m.participants.length > 0 && (
            <p>
              <span className="text-muted-foreground">With </span>
              {m.participants.map((p) => p.name).join(', ')}
            </p>
          )}
          {m.snippet && (
            <p className="flex gap-2">
              {m.snippet.source === 'AI_SUMMARY' ? <Sparkles className="mt-0.5 size-4 shrink-0 text-violet-500" aria-label="AI summary" /> : <StickyNote className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-label="Notes" />}
              <span>{m.snippet.text}</span>
            </p>
          )}
          {m.outcomeNotes && <p className="text-muted-foreground">Outcome: {m.outcomeNotes}</p>}
          {m.tasks.length > 0 && (
            <div className="grid gap-1.5">
              <p className="text-xs font-medium text-muted-foreground">Follow-ups</p>
              {m.tasks.map((t) => (
                <TaskLine key={t.id} task={t} />
              ))}
            </div>
          )}
        </div>
      )}
    </article>
  );
}

function TaskLine({ task: t, standalone }: { task: TimelineTask; standalone?: boolean }) {
  const { Link, paths } = useFacilitator();
  return (
    <div className={cn('flex flex-wrap items-center gap-2', standalone && 'rounded-lg border bg-card p-3')}>
      <CheckSquare className="size-4 shrink-0 text-muted-foreground" />
      <Link to={paths.task(t.id)} className={cn('min-w-0 flex-1 truncate text-sm hover:underline', t.status === 'DONE' && 'text-muted-foreground line-through')}>
        {t.title}
      </Link>
      <DueLabel dueDate={t.dueDate} overdue={t.overdue} />
      {t.assignee && <span className="text-xs text-muted-foreground">{t.assignee.name}</span>}
      <TaskStatusBadge status={t.status} />
    </div>
  );
}
