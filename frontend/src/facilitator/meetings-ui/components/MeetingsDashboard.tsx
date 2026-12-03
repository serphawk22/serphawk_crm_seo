// Copied from the Facilitator repo (packages/meetings-ui/src/components/MeetingsDashboard.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useState, type ReactNode } from 'react';
import { AlertCircle, CalendarCheck2, CalendarClock, CalendarDays, CheckCircle2, ChevronRight, CircleSlash } from 'lucide-react-fac';
import type { DashboardDto, MeetingListItemDto } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Skeleton } from '@/facilitator/ui/components/skeleton';
import { ErrorState } from '@/facilitator/ui/blocks/states';
import { cn } from '@/facilitator/ui/lib/utils';
import { useFacilitator } from '../provider';
import { useDashboard, useTaskSummary } from '../hooks';
import { DueLabel, PriorityBadge } from './tasks/task-badges';
import { dayParts, formatRange } from '../lib/format';
import { WhereLabel } from './badges';
import { JoinMeetingButton } from './JoinMeetingButton';

type Scope = 'mine' | 'all';

/** Home dashboard: today, next 7 days, meetings that need closing, and week KPIs (Ticket 2). */
export function MeetingsDashboard() {
  const { currentUser, navigate, paths } = useFacilitator();
  // Members only see their own meetings anyway; others can widen to everything they're allowed to see.
  const canWiden = currentUser.role !== 'MEMBER';
  const [scope, setScope] = useState<Scope>('mine');
  const dash = useDashboard({ scope });
  const d = dash.data;

  if (dash.isError) return <ErrorState error={dash.error} onRetry={() => dash.refetch()} />;

  return (
    <div className={cn('grid gap-6', dash.isPlaceholderData && 'opacity-70')}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">This week</h2>
        {canWiden && (
          <div role="tablist" aria-label="Dashboard scope" className="inline-flex rounded-lg border bg-background p-1">
            {(
              [
                ['mine', 'My meetings'],
                ['all', currentUser.role === 'MANAGER' ? 'My team' : 'Everyone'],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                role="tab"
                aria-selected={scope === key}
                onClick={() => setScope(key)}
                className={cn(
                  'rounded-md px-3 py-1.5 text-sm transition-colors',
                  scope === key ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground',
                )}
              >
                {label}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Kpi icon={CalendarDays} label="Meetings" value={d?.week.total} hint="Mon–Sun" />
        <Kpi icon={CalendarClock} label="Scheduled" value={d?.week.scheduled} />
        <Kpi icon={CheckCircle2} label="Completed" value={d?.week.completed} tone="good" />
        <Kpi icon={CircleSlash} label="Cancelled" value={d?.week.cancelled} />
        <Kpi
          icon={CalendarCheck2}
          label="Completion rate"
          value={d ? (d.week.completionRate === null ? '—' : `${d.week.completionRate}%`) : undefined}
          hint="of meetings that have ended"
          className="col-span-2 lg:col-span-1"
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section
          title="Today"
          count={d?.today.length}
          action={
            <Button variant="ghost" size="sm" onClick={() => navigate(paths.calendar())}>
              Calendar <ChevronRight />
            </Button>
          }
        >
          <MeetingMiniList items={d?.today} empty="Nothing scheduled for today." showDate={false} />
        </Section>

        <Section
          title="Next 7 days"
          count={d?.upcomingCount}
          action={
            <Button variant="ghost" size="sm" onClick={() => navigate(paths.meetings())}>
              All meetings <ChevronRight />
            </Button>
          }
        >
          <MeetingMiniList items={d?.upcoming} empty="No meetings in the next 7 days." />
          {d && d.upcomingCount > d.upcoming.length && (
            <p className="px-1 pt-2 text-xs text-muted-foreground">+{d.upcomingCount - d.upcoming.length} more</p>
          )}
        </Section>

        <Section
          title="Needs an outcome"
          count={d?.needsOutcomeCount}
          tone={d?.needsOutcomeCount ? 'warn' : undefined}
          description="Meetings that have ended but are still open, or were completed without an outcome."
        >
          <MeetingMiniList
            items={d?.needsOutcome}
            empty="All caught up."
            badge={(m) =>
              (m as DashboardDto['needsOutcome'][number]).reason === 'NOT_CLOSED' ? (
                <span className="rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-700 ring-1 ring-amber-600/20 ring-inset">
                  Not closed
                </span>
              ) : (
                <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-medium text-muted-foreground">No outcome</span>
              )
            }
          />
        </Section>

        <FollowUps />
      </div>
    </div>
  );
}

function Kpi({
  icon: Icon,
  label,
  value,
  hint,
  tone,
  className,
}: {
  icon: typeof CalendarDays;
  label: string;
  value: number | string | undefined;
  hint?: string;
  tone?: 'good';
  className?: string;
}) {
  return (
    <div className={cn('rounded-xl border bg-card p-4', className)}>
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Icon className={cn('size-4', tone === 'good' && 'text-emerald-600')} />
        {label}
      </div>
      {value === undefined ? (
        <Skeleton className="mt-2 h-8 w-12" />
      ) : (
        <p className="mt-1 text-3xl font-semibold tabular-nums">{value}</p>
      )}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

function Section({
  title,
  count,
  description,
  action,
  tone,
  children,
}: {
  title: string;
  count?: number;
  description?: string;
  action?: ReactNode;
  tone?: 'warn';
  children: ReactNode;
}) {
  return (
    <section className="grid content-start gap-3" aria-label={title}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="flex items-center gap-2 font-semibold">
            {tone === 'warn' && <AlertCircle className="size-4 text-amber-600" />}
            {title}
            {count !== undefined && count > 0 && (
              <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-medium text-muted-foreground tabular-nums">{count}</span>
            )}
          </h3>
          {description && <p className="text-sm text-muted-foreground">{description}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

function MeetingMiniList({
  items,
  empty,
  showDate = true,
  badge,
}: {
  items: MeetingListItemDto[] | undefined;
  empty: string;
  showDate?: boolean;
  badge?: (m: MeetingListItemDto) => ReactNode;
}) {
  const { currentUser, navigate, paths } = useFacilitator();
  const tz = currentUser.timezone || 'UTC';
  if (!items) {
    return (
      <div className="grid gap-2 rounded-xl border p-3">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="h-10 w-full" />
        ))}
      </div>
    );
  }
  if (items.length === 0) {
    return <p className="rounded-xl border px-4 py-6 text-center text-sm text-muted-foreground">{empty}</p>;
  }
  return (
    <ul className="divide-y overflow-hidden rounded-xl border bg-card">
      {items.map((m) => {
        const d = dayParts(m.startAt, tz);
        return (
          <li key={m.id}>
            <div
              role="link"
              tabIndex={0}
              onClick={() => navigate(paths.meeting(m.id))}
              onKeyDown={(e) => (e.key === 'Enter' ? navigate(paths.meeting(m.id)) : undefined)}
              className="group flex cursor-pointer items-center gap-3 px-3 py-2.5 transition-colors hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none"
            >
              {showDate && (
                <div className="flex w-10 shrink-0 flex-col items-center rounded-md border py-0.5 text-center">
                  <span className="text-[10px] font-medium text-muted-foreground uppercase">{d.month}</span>
                  <span className="text-sm leading-tight font-semibold">{d.day}</span>
                </div>
              )}
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <p className="truncate text-sm font-medium group-hover:underline">{m.title}</p>
                  {badge?.(m)}
                </div>
                <div className="flex flex-wrap items-center gap-x-3 text-xs text-muted-foreground">
                  <span>
                    {showDate ? `${d.weekday} · ` : ''}
                    {formatRange(m.startAt, m.endAt, tz)}
                  </span>
                  <WhereLabel locationType={m.locationType} platform={m.platform} location={m.location} className="max-w-40" />
                  {m.companies.length > 0 && <span className="truncate">{m.companies.map((c) => c.name).join(', ')}</span>}
                </div>
              </div>
              <div className="shrink-0" onClick={(e) => e.stopPropagation()}>
                <JoinMeetingButton meeting={m} size="sm" showWhenEarly={false} />
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/** My open follow-up tasks (P4-04). */
function FollowUps() {
  const { navigate, paths, can } = useFacilitator();
  const summary = useTaskSummary(can('read', 'Task'));
  const s = summary.data;
  return (
    <Section
      title="My open follow-ups"
      count={s?.open}
      tone={s?.overdue ? 'warn' : undefined}
      description={s ? (s.overdue ? `${s.overdue} overdue · ${s.dueToday} due today` : `${s.dueToday} due today`) : 'Action items and tasks assigned to you.'}
      action={
        <Button variant="ghost" size="sm" onClick={() => navigate(paths.tasks())}>
          All tasks <ChevronRight />
        </Button>
      }
    >
      {!s ? (
        <div className="grid gap-2 rounded-xl border p-3">
          {[0, 1].map((i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      ) : s.next.length === 0 ? (
        <p className="rounded-xl border px-4 py-6 text-center text-sm text-muted-foreground">No open tasks. Nice.</p>
      ) : (
        <ul className="divide-y overflow-hidden rounded-xl border bg-card">
          {s.next.map((t) => (
            <li key={t.id}>
              <button
                onClick={() => navigate(paths.task(t.id))}
                className="flex w-full items-center gap-3 px-3 py-2.5 text-left transition-colors hover:bg-muted/50"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{t.title}</p>
                  <div className="flex flex-wrap items-center gap-x-3 text-xs text-muted-foreground">
                    <DueLabel dueDate={t.dueDate} overdue={t.overdue} />
                    {t.meeting && <span className="truncate">{t.meeting.title}</span>}
                  </div>
                </div>
                <PriorityBadge priority={t.priority} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}
