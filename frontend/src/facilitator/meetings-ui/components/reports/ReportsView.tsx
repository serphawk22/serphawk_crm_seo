// Copied from the Facilitator repo (packages/meetings-ui/src/components/reports/ReportsView.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useMemo, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Download, Loader2 } from 'lucide-react-fac';
import { toast } from 'sonner';
import {
  addDays,
  utcToZonedParts,
  zonedTimeToUtc,
  zonedWeekRange,
  type ReportName,
  type ReportQuery,
  type ReportSummaryDto,
  type TrendPoint,
} from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/facilitator/ui/components/card';
import { Input } from '@/facilitator/ui/components/input';
import { Skeleton } from '@/facilitator/ui/components/skeleton';
import { ErrorState } from '@/facilitator/ui/blocks/states';
import { cn } from '@/facilitator/ui/lib/utils';
import { useFacilitator } from '../../provider';
import { useActiveUsers } from '../../hooks';
import { errorMessage } from '../../lib/format';
import { CompanyPicker, type PickedCompany } from '../CompanyPicker';
import { DueLabel } from '../tasks/task-badges';

// Validated categorical slots (dataviz reference palette, slots aqua/blue/orange; light + dark).
const SERIES = [
  { key: 'completed', label: 'Completed', var: 'var(--series-completed)' },
  { key: 'scheduled', label: 'Scheduled', var: 'var(--series-scheduled)' },
  { key: 'cancelled', label: 'Cancelled', var: 'var(--series-cancelled)' },
] as const;
const SERIES_VARS =
  '[--series-completed:#00b894] [--series-scheduled:#257de0] [--series-cancelled:#f47230] dark:[--series-completed:#00a888] dark:[--series-scheduled:#338ced] dark:[--series-cancelled:#e76624]';

export type RangePreset = 'week' | 'month' | 'last30' | 'quarter' | 'custom';
export interface ReportsState {
  preset: RangePreset;
  /** YYYY-MM-DD, inclusive, for the custom preset. */
  start: string;
  end: string;
  ownerId: string;
  teamId: string;
  companyId: string;
}
export const DEFAULT_REPORTS_STATE: ReportsState = { preset: 'month', start: '', end: '', ownerId: '', teamId: '', companyId: '' };

const PRESETS: { key: RangePreset; label: string }[] = [
  { key: 'week', label: 'This week' },
  { key: 'month', label: 'This month' },
  { key: 'last30', label: 'Last 30 days' },
  { key: 'quarter', label: 'This quarter' },
  { key: 'custom', label: 'Custom' },
];

/** [from, to) in UTC for a preset, computed in the user's timezone. */
export function rangeFor(s: ReportsState, tz: string, now = new Date()): { from: string; to: string } {
  const today = utcToZonedParts(now, tz).date;
  const at = (d: string) => zonedTimeToUtc(d, '00:00', tz).toISOString();
  switch (s.preset) {
    case 'week': {
      const w = zonedWeekRange(now, tz);
      return { from: w.start.toISOString(), to: w.end.toISOString() };
    }
    case 'last30':
      return { from: at(addDays(today, -29)), to: at(addDays(today, 1)) };
    case 'quarter': {
      const [y, m] = today.split('-').map(Number) as [number, number];
      const qStart = Math.floor((m - 1) / 3) * 3 + 1;
      const next = qStart + 3 > 12 ? `${y + 1}-01-01` : `${y}-${String(qStart + 3).padStart(2, '0')}-01`;
      return { from: at(`${y}-${String(qStart).padStart(2, '0')}-01`), to: at(next) };
    }
    case 'custom':
    case 'month':
    default: {
      // An incomplete custom range shows this month until both dates are set.
      if (s.preset === 'custom' && s.start && s.end && s.end >= s.start) return { from: at(s.start), to: at(addDays(s.end, 1)) };
      const [y, m] = today.split('-').map(Number) as [number, number];
      const next = m === 12 ? `${y + 1}-01-01` : `${y}-${String(m + 1).padStart(2, '0')}-01`;
      return { from: at(`${today.slice(0, 7)}-01`), to: at(next) };
    }
  }
}

/** Analytics page body (Ticket 10). Host owns the state (URL). */
export function ReportsView({ state, onStateChange }: { state: ReportsState; onStateChange: (s: ReportsState) => void }) {
  const { client, currentUser } = useFacilitator();
  const tz = currentUser.timezone || 'UTC';
  const range = useMemo(() => rangeFor(state, tz), [state, tz]);
  const query: ReportQuery = { ...range, ownerId: state.ownerId || undefined, teamId: state.teamId || undefined, companyId: state.companyId || undefined };
  const key = ['reports', query] as const;
  const summary = useQuery({ queryKey: [...key, 'summary'], queryFn: () => client.reports.summary(query) });
  const trend = useQuery({ queryKey: [...key, 'trend'], queryFn: () => client.reports.trend(query) });
  const employees = useQuery({ queryKey: [...key, 'employees'], queryFn: () => client.reports.byEmployee(query) });
  const customers = useQuery({ queryKey: [...key, 'customers'], queryFn: () => client.reports.byCustomer(query) });
  const followUps = useQuery({ queryKey: [...key, 'followups'], queryFn: () => client.reports.followUps(query) });

  return (
    <div className={cn('grid gap-6', SERIES_VARS)}>
      <Filters state={state} onStateChange={onStateChange} />
      {summary.isError ? <ErrorState error={summary.error} onRetry={() => summary.refetch()} /> : <Kpis s={summary.data} />}

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-row items-start justify-between gap-2">
            <div>
              <CardTitle>Meetings over time</CardTitle>
              <CardDescription>By {trend.data?.granularity ?? 'day'}, in {tz}</CardDescription>
            </div>
            <ExportButtons name="trend" query={query} />
          </CardHeader>
          <CardContent>{trend.data ? <TrendChart points={trend.data.points} granularity={trend.data.granularity} /> : <Skeleton className="h-56 w-full" />}</CardContent>
        </Card>
        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-2">
            <CardTitle>Status split</CardTitle>
            <ExportButtons name="summary" query={query} />
          </CardHeader>
          <CardContent>{summary.data ? <StatusSplit s={summary.data} /> : <Skeleton className="h-20 w-full" />}</CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-2">
          <CardTitle>By employee</CardTitle>
          <ExportButtons name="by-employee" query={query} />
        </CardHeader>
        <CardContent>
          <Table
            loading={employees.isPending}
            label="Meetings by employee"
            head={['Employee', 'Team', 'Meetings', 'Completed', 'Cancelled', 'Completion', 'Follow-ups', 'Open', 'Overdue']}
            rows={(employees.data?.rows ?? []).map((r) => [
              r.user.name,
              r.team ?? '—',
              r.total,
              r.completed,
              r.cancelled,
              r.completionRate === null ? '—' : `${r.completionRate}%`,
              r.followUpsCreated,
              r.followUpsOpen,
              r.followUpsOverdue,
            ])}
            empty="No meetings in this range."
          />
        </CardContent>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-2">
            <CardTitle>By customer</CardTitle>
            <ExportButtons name="by-customer" query={query} />
          </CardHeader>
          <CardContent>
            <Table
              loading={customers.isPending}
              label="Meetings by customer"
              head={['Company', 'Meetings', 'Last', 'Next', 'Open']}
              rows={(customers.data?.rows ?? []).map((r) => [
                r.company.name,
                r.meetings,
                r.lastMeetingAt ? new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeZone: tz }).format(new Date(r.lastMeetingAt)) : '—',
                r.nextMeetingAt ? new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeZone: tz }).format(new Date(r.nextMeetingAt)) : '—',
                r.openFollowUps,
              ])}
              empty="No customer meetings in this range."
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-2">
            <div>
              <CardTitle>Pending follow-ups</CardTitle>
              {followUps.data && (
                <CardDescription>
                  {followUps.data.open} open · {followUps.data.overdue} overdue
                </CardDescription>
              )}
            </div>
            <ExportButtons name="follow-ups" query={query} />
          </CardHeader>
          <CardContent>
            <Table
              loading={followUps.isPending}
              label="Pending follow-ups"
              head={['Task', 'Assignee', 'Due', 'Meeting']}
              rows={(followUps.data?.items ?? []).slice(0, 20).map((t) => [t.title, t.assignee?.name ?? '—', <DueLabel key="d" dueDate={t.dueDate} overdue={t.overdue} />, t.meeting?.title ?? '—'])}
              empty="No pending follow-ups."
            />
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function Filters({ state, onStateChange }: { state: ReportsState; onStateChange: (s: ReportsState) => void }) {
  const { currentUser, client } = useFacilitator();
  const canPick = currentUser.role !== 'MEMBER';
  const users = useActiveUsers(canPick);
  const teams = useQuery({ queryKey: ['teams'], queryFn: client.teams.list, enabled: canPick, staleTime: 60_000 });
  const company = useQuery({ queryKey: ['companies', 'detail', state.companyId], queryFn: () => client.companies.get(state.companyId), enabled: !!state.companyId });
  const picked: PickedCompany[] = state.companyId ? [{ id: state.companyId, name: company.data?.name ?? 'Loading…' }] : [];
  return (
    <div className="flex flex-wrap items-center gap-3" role="group" aria-label="Report filters">
      <div role="tablist" aria-label="Date range" className="inline-flex flex-wrap rounded-lg border bg-background p-1">
        {PRESETS.map((p) => (
          <button
            key={p.key}
            role="tab"
            aria-selected={state.preset === p.key}
            onClick={() => onStateChange({ ...state, preset: p.key })}
            className={cn('rounded-md px-3 py-1.5 text-sm transition-colors', state.preset === p.key ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground')}
          >
            {p.label}
          </button>
        ))}
      </div>
      {state.preset === 'custom' && (
        <>
          <Input type="date" aria-label="From" className="w-40" value={state.start} onChange={(e) => onStateChange({ ...state, start: e.target.value })} />
          <Input type="date" aria-label="To" className="w-40" value={state.end} onChange={(e) => onStateChange({ ...state, end: e.target.value })} />
        </>
      )}
      {canPick && (
        <select aria-label="Employee" className="h-9 max-w-44 rounded-md border bg-background px-3 text-sm" value={state.ownerId} onChange={(e) => onStateChange({ ...state, ownerId: e.target.value })}>
          <option value="">All employees</option>
          {(users.data ?? []).map((u) => (
            <option key={u.id} value={u.id}>
              {u.name}
            </option>
          ))}
        </select>
      )}
      {canPick && (teams.data?.length ?? 0) > 0 && (
        <select aria-label="Team" className="h-9 max-w-40 rounded-md border bg-background px-3 text-sm" value={state.teamId} onChange={(e) => onStateChange({ ...state, teamId: e.target.value })}>
          <option value="">All teams</option>
          {teams.data!.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </select>
      )}
      <div className="w-56">
        <CompanyPicker value={picked} max={1} ariaLabel="Filter by company" placeholder="Any company" onChange={(v) => onStateChange({ ...state, companyId: v[0]?.id ?? '' })} />
      </div>
    </div>
  );
}

function Kpis({ s }: { s: ReportSummaryDto | undefined }) {
  const tiles: { label: string; value: string | number | undefined; hint?: string }[] = [
    { label: 'Meetings', value: s?.total },
    { label: 'Completed', value: s?.completed },
    { label: 'Cancelled', value: s?.cancelled },
    { label: 'Completion rate', value: s ? (s.completionRate === null ? '—' : `${s.completionRate}%`) : undefined, hint: s?.overdue ? `${s.overdue} ended but not closed` : 'of meetings that ended' },
    { label: 'Cancellation rate', value: s ? (s.cancellationRate === null ? '—' : `${s.cancellationRate}%`) : undefined },
    { label: 'Open follow-ups', value: s?.followUps.open, hint: s ? `${s.followUps.overdue} overdue` : undefined },
  ];
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6" aria-label="Key figures">
      {tiles.map((t) => (
        <div key={t.label} className="rounded-xl border bg-card p-4">
          <p className="text-sm text-muted-foreground">{t.label}</p>
          {t.value === undefined ? <Skeleton className="mt-2 h-8 w-14" /> : <p className="mt-1 text-3xl font-semibold">{t.value}</p>}
          {t.hint && <p className="text-xs text-muted-foreground">{t.hint}</p>}
        </div>
      ))}
    </div>
  );
}

/** Tall segmented bar: one whole split into its statuses (no donut). */
function StatusSplit({ s }: { s: ReportSummaryDto }) {
  const parts = SERIES.map((x) => ({ ...x, value: s[x.key] })).filter((p) => p.value > 0);
  if (!s.total) return <p className="text-sm text-muted-foreground">No meetings in this range.</p>;
  return (
    <div className="grid gap-3">
      <div className="flex h-7 gap-0.5" role="img" aria-label={parts.map((p) => `${p.label} ${p.value} (${Math.round((p.value / s.total) * 100)}%)`).join(', ')}>
        {parts.map((p) => {
          const share = Math.round((p.value / s.total) * 100);
          return (
            <div key={p.key} className="flex items-center rounded px-1.5 text-xs font-semibold text-white" style={{ width: `${(p.value / s.total) * 100}%`, background: p.var }} title={`${p.label}: ${p.value} (${share}%)`}>
              {share >= 12 && `${share}%`}
            </div>
          );
        })}
      </div>
      <Legend values={Object.fromEntries(SERIES.map((x) => [x.key, s[x.key]]))} />
      {s.avgDurationMin !== null && <p className="text-xs text-muted-foreground">Completed meetings averaged {s.avgDurationMin} minutes.</p>}
    </div>
  );
}

function Legend({ values }: { values?: Record<string, number> }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm" aria-label="Legend">
      {SERIES.map((x) => (
        <li key={x.key} className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm" style={{ background: x.var }} aria-hidden />
          {x.label}
          {values && <span className="text-muted-foreground">{values[x.key]}</span>}
        </li>
      ))}
    </ul>
  );
}

/** Stacked bars (completed / scheduled / cancelled), one axis, recessive grid, hover tooltip. */
function TrendChart({ points, granularity }: { points: TrendPoint[]; granularity: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 640;
  const H = 220;
  const pad = { l: 32, r: 8, t: 8, b: 24 };
  const max = Math.max(1, ...points.map((p) => p.total));
  const nice = max <= 4 ? max : Math.ceil(max / 4) * 4;
  const slot = (W - pad.l - pad.r) / Math.max(1, points.length);
  const barW = Math.max(2, Math.min(24, slot * 0.6));
  const y = (v: number) => pad.t + (H - pad.t - pad.b) * (1 - v / nice);
  // Counts are whole numbers: every integer for small scales, else 0 / half / max (nice is a multiple of 4).
  const ticks = nice <= 4 ? Array.from({ length: nice + 1 }, (_, i) => i) : [0, nice / 2, nice];
  const labelEvery = Math.ceil(points.length / 8);
  const fmt = (period: string) =>
    granularity === 'month'
      ? new Intl.DateTimeFormat(undefined, { month: 'short', year: '2-digit', timeZone: 'UTC' }).format(new Date(`${period}T00:00:00Z`))
      : new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', timeZone: 'UTC' }).format(new Date(`${period}T00:00:00Z`));
  const total = points.reduce((a, p) => a + p.total, 0);
  const h = hover !== null ? points[hover] : null;

  if (!total) return <p className="py-16 text-center text-sm text-muted-foreground">No meetings in this range.</p>;
  return (
    <div className="grid gap-3">
      <div className="relative">
        <svg viewBox={`0 0 ${W} ${H}`} className="h-56 w-full" role="img" aria-label={`Meetings per ${granularity}: ${total} in total`} onMouseLeave={() => setHover(null)}>
          {ticks.map((v) => (
            <g key={v}>
              <line x1={pad.l} x2={W - pad.r} y1={y(v)} y2={y(v)} className="stroke-border" strokeWidth={1} />
              <text x={pad.l - 6} y={y(v) + 4} textAnchor="end" className="fill-muted-foreground text-[10px] tabular-nums">
                {v}
              </text>
            </g>
          ))}
          {points.map((p, i) => {
            const cx = pad.l + slot * i + slot / 2;
            let acc = 0;
            const segs = SERIES.map((s) => ({ s, v: p[s.key] })).filter((x) => x.v > 0);
            return (
              <g key={p.period}>
                {segs.map(({ s, v }, j) => {
                  const top = y(acc + v);
                  const bottom = y(acc);
                  acc += v;
                  const last = j === segs.length - 1;
                  // 2px surface gap between stacked segments; rounded data-end on the top segment only.
                  const hgt = Math.max(1, bottom - top - (j > 0 ? 2 : 0));
                  return last ? (
                    <path key={s.key} d={roundedTop(cx - barW / 2, top, barW, hgt, Math.min(4, barW / 2, hgt))} style={{ fill: s.var }} />
                  ) : (
                    <rect key={s.key} x={cx - barW / 2} y={top} width={barW} height={hgt} style={{ fill: s.var }} />
                  );
                })}
                {i % labelEvery === 0 && (
                  <text x={cx} y={H - 6} textAnchor="middle" className="fill-muted-foreground text-[10px]">
                    {fmt(p.period)}
                  </text>
                )}
                {/* Hit target wider than the mark. */}
                <rect x={pad.l + slot * i} y={pad.t} width={slot} height={H - pad.t - pad.b} fill="transparent" onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} tabIndex={0} aria-label={`${fmt(p.period)}: ${p.total} meetings, ${p.completed} completed, ${p.scheduled} scheduled, ${p.cancelled} cancelled`} />
                {hover === i && <rect x={pad.l + slot * i} y={pad.t} width={slot} height={H - pad.t - pad.b} className="fill-foreground/5" pointerEvents="none" />}
              </g>
            );
          })}
        </svg>
        {h && (
          <div
            className="pointer-events-none absolute top-0 rounded-md border bg-popover px-3 py-2 text-xs shadow-md"
            style={{ left: `${Math.min(80, ((hover! + 0.5) / points.length) * 100)}%` }}
            role="tooltip"
          >
            <p className="font-medium">
              {fmt(h.period)} · {h.total} meeting{h.total === 1 ? '' : 's'}
            </p>
            {SERIES.map((s) => (
              <p key={s.key} className="flex items-center gap-1.5">
                <span className="size-2 rounded-sm" style={{ background: s.var }} />
                {s.label} <span className="ms-auto ps-3 tabular-nums">{h[s.key]}</span>
              </p>
            ))}
          </div>
        )}
      </div>
      <Legend />
    </div>
  );
}

function roundedTop(x: number, y: number, w: number, h: number, r: number) {
  return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
}

function Table({ head, rows, label, loading, empty }: { head: string[]; rows: React.ReactNode[][]; label: string; loading: boolean; empty: string }) {
  if (loading) return <Skeleton className="h-24 w-full" />;
  if (!rows.length) return <p className="text-sm text-muted-foreground">{empty}</p>;
  return (
    <div className="overflow-x-auto rounded-lg border">
      <table className="w-full text-sm" aria-label={label}>
        <thead className="bg-muted/40 text-left text-xs text-muted-foreground">
          <tr>
            {head.map((h, i) => (
              <th key={h} className={cn('px-3 py-2 font-medium whitespace-nowrap', i > 0 && typeof rows[0]?.[i] === 'number' && 'text-right')}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((c, j) => (
                <td key={j} className={cn('px-3 py-2', j > 0 && 'whitespace-nowrap', typeof c === 'number' && 'text-right tabular-nums')}>
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ExportButtons({ name, query }: { name: ReportName; query: ReportQuery }) {
  const { client } = useFacilitator();
  const run = useMutation({
    mutationFn: (format: 'csv' | 'xlsx') => client.reports.export(name, query, format),
    onSuccess: (res) => {
      if ('queued' in res) return toast.success(res.message);
      const url = URL.createObjectURL(res.blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = res.filename ?? `${name}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <div className="flex shrink-0 gap-1">
      {(['csv', 'xlsx'] as const).map((f) => (
        <Button key={f} variant="ghost" size="sm" disabled={run.isPending} onClick={() => run.mutate(f)} aria-label={`Export ${name} as ${f.toUpperCase()}`}>
          {run.isPending && run.variables === f ? <Loader2 className="animate-spin" /> : <Download />}
          {f.toUpperCase()}
        </Button>
      ))}
    </div>
  );
}
