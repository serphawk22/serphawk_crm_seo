"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Award,
  BellRing,
  Building2,
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  FileWarning,
  GitPullRequest,
  LogOut,
  MapPin,
  UserPlus,
  Users,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import {
  DateRange,
  EmptyState,
  HRCard,
  LoadingSkeleton,
  Notice,
  StatTile,
  StatusBadge,
  formatMinutes,
  label,
  subCardCls,
  thisMonth,
  useHR,
  type MemberProps,
} from "./shared";

type DashboardData = {
  headcount: number;
  status: Record<string, number>;
  department: Record<string, number>;
  designation: Record<string, number>;
  location: Record<string, number>;
  joiners: number;
  probations_due: number;
  completed_exits: number;
  attrition_percent: number | null;
  completed_onboardings: number;
  overdue_onboarding_tasks: number;
  onboarding_completed_tasks: number;
  onboarding_open_tasks: number;
  document_expiries: number;
  absent_days: number;
  incomplete_punches: number;
  attendance_exceptions: number;
  overtime_minutes: number;
  approved_leave_days: number;
  performance_status: Record<string, number>;
  employee_change_status: Record<string, number>;
  exit_pipeline: Record<string, number>;
  open_clearance_tasks: number;
  payroll_status?: Record<string, number>;
};

type Reminder = {
  kind: string;
  employee_id: number;
  due_on: string;
  view: string;
};

type AttentionItem = {
  key: string;
  title: string;
  detail: string;
  count: number;
  urgency: "rose" | "amber" | "indigo";
  href: string;
  cta: string;
  icon: LucideIcon;
};

function DistributionList({
  counts,
  resolveName,
  barColor,
}: {
  counts: Record<string, number> | undefined;
  resolveName: (key: string) => string;
  barColor: string;
}) {
  const entries = Object.entries(counts || {}).sort((a, b) => b[1] - a[1]);
  const total = entries.reduce((sum, [, count]) => sum + count, 0);
  if (!entries.length) {
    return <p className="text-xs text-slate-500 dark:text-zinc-400">No active distribution in this range.</p>;
  }
  return (
    <div className="space-y-2.5">
      {entries.map(([key, count]) => {
        const pct = total > 0 ? Math.round((count / total) * 100) : 0;
        return (
          <div key={key} className="space-y-1">
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="font-medium text-slate-700 dark:text-zinc-200 truncate">
                {resolveName(key)}
              </span>
              <span className="shrink-0 font-semibold text-slate-900 dark:text-white tabular-nums">
                {count} <span className="font-normal text-slate-400 dark:text-zinc-500">({pct}%)</span>
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-zinc-800">
              <div
                className={`h-full rounded-full ${barColor}`}
                style={{ width: `${Math.max(pct, 4)}%` }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function Overview({ access, revision, units, people }: MemberProps) {
  const [range, setRange] = useState(thisMonth);
  const data = useHR<DashboardData>("/dashboard?" + range, revision);
  const reminders = useHR<Reminder[]>("/reminders", revision);
  const d = data.data;

  const unitName = (idStr: string) =>
    units.find((u) => u.id === Number(idStr))?.name || idStr;
  const employeeName = (id: number) =>
    people.find((p) => p.id === id)?.name || `Employee #${id}`;

  const attention = useMemo<AttentionItem[]>(() => {
    if (!d) return [];
    const items: AttentionItem[] = [];
    if (d.overdue_onboarding_tasks > 0) {
      items.push({
        key: "overdue-onboarding",
        title: "Overdue onboarding tasks",
        detail: `${d.overdue_onboarding_tasks} task${d.overdue_onboarding_tasks === 1 ? "" : "s"} past due date`,
        count: d.overdue_onboarding_tasks,
        urgency: "rose",
        href: "/hrms?view=onboarding",
        cta: "Resolve onboarding",
        icon: AlertTriangle,
      });
    }
    if (d.attendance_exceptions > 0 || d.incomplete_punches > 0) {
      const totalEx = Math.max(d.attendance_exceptions, d.incomplete_punches);
      items.push({
        key: "attendance-exceptions",
        title: "Attendance exceptions",
        detail: `${d.incomplete_punches} incomplete punch${d.incomplete_punches === 1 ? "" : "es"} · ${d.attendance_exceptions} late/early/incomplete`,
        count: totalEx,
        urgency: "amber",
        href: "/hrms?view=time",
        cta: "Review attendance",
        icon: Clock,
      });
    }
    const pendingReviews =
      (d.performance_status?.Goals || 0) +
      (d.performance_status?.["Self submitted"] || 0) +
      (d.performance_status?.["Manager submitted"] || 0) +
      (d.performance_status?.Moderated || 0);
    if (pendingReviews > 0) {
      items.push({
        key: "pending-reviews",
        title: "In-progress performance reviews",
        detail: `${pendingReviews} review${pendingReviews === 1 ? "" : "s"} awaiting goals, assessment, or acknowledgement`,
        count: pendingReviews,
        urgency: "indigo",
        href: "/hrms?view=performance",
        cta: "Open reviews",
        icon: Award,
      });
    }
    const pendingChanges =
      (d.employee_change_status?.Pending || 0) +
      (d.employee_change_status?.Approved || 0);
    if (pendingChanges > 0) {
      items.push({
        key: "pending-changes",
        title: "Employee change requests",
        detail: `${d.employee_change_status?.Pending || 0} pending approval · ${d.employee_change_status?.Approved || 0} ready to apply`,
        count: pendingChanges,
        urgency: "amber",
        href: "/hrms?view=changes",
        cta: "Review changes",
        icon: GitPullRequest,
      });
    }
    const activeExits =
      (d.exit_pipeline?.["Pending manager"] || 0) +
      (d.exit_pipeline?.["Pending HR"] || 0) +
      (d.exit_pipeline?.Clearance || 0);
    if (activeExits > 0 || d.open_clearance_tasks > 0) {
      items.push({
        key: "exit-clearance",
        title: "Active separation & clearance",
        detail: `${activeExits} open case${activeExits === 1 ? "" : "s"} · ${d.open_clearance_tasks} clearance task${d.open_clearance_tasks === 1 ? "" : "s"}`,
        count: activeExits + d.open_clearance_tasks,
        urgency: "amber",
        href: "/hrms?view=exit",
        cta: "Open separation",
        icon: LogOut,
      });
    }
    if (d.document_expiries > 0 || d.probations_due > 0) {
      items.push({
        key: "docs-probation",
        title: "Probations & document expiries",
        detail: `${d.probations_due} probation${d.probations_due === 1 ? "" : "s"} ending · ${d.document_expiries} document${d.document_expiries === 1 ? "" : "s"} expiring`,
        count: d.document_expiries + d.probations_due,
        urgency: "indigo",
        href: "/hrms?view=employees",
        cta: "View employees",
        icon: FileWarning,
      });
    }
    if (access.payroll && d.payroll_status) {
      const pendingPayroll =
        (d.payroll_status.Draft || 0) + (d.payroll_status.Reviewed || 0);
      if (pendingPayroll > 0) {
        items.push({
          key: "pending-payroll",
          title: "Payroll runs awaiting completion",
          detail: `${d.payroll_status.Draft || 0} draft · ${d.payroll_status.Reviewed || 0} awaiting final approval`,
          count: pendingPayroll,
          urgency: "indigo",
          href: "/hrms?view=payroll",
          cta: "Open payroll",
          icon: Wallet,
        });
      }
    }
    if (d.onboarding_open_tasks > 0 && d.overdue_onboarding_tasks === 0) {
      items.push({
        key: "open-onboarding",
        title: "Open onboarding tasks",
        detail: `${d.onboarding_open_tasks} upcoming checklist item${d.onboarding_open_tasks === 1 ? "" : "s"} in progress`,
        count: d.onboarding_open_tasks,
        urgency: "indigo",
        href: "/hrms?view=onboarding",
        cta: "View checklist",
        icon: ClipboardCheck,
      });
    }
    return items;
  }, [d, access.payroll]);

  const urgencyStyles = {
    rose: "border-rose-200 dark:border-rose-900/60 bg-rose-50/70 dark:bg-rose-950/30 text-rose-900 dark:text-rose-100",
    amber: "border-amber-200 dark:border-amber-800/60 bg-amber-50/70 dark:bg-amber-950/30 text-amber-900 dark:text-amber-100",
    indigo: "border-indigo-200/80 dark:border-indigo-800/60 bg-indigo-50/60 dark:bg-indigo-950/30 text-indigo-900 dark:text-indigo-100",
  };

  const urgencyIconStyles = {
    rose: "bg-rose-500/15 text-rose-600 dark:text-rose-400",
    amber: "bg-amber-500/15 text-amber-600 dark:text-amber-400",
    indigo: "bg-indigo-500/15 text-indigo-600 dark:text-indigo-400",
  };

  return (
    <div className="space-y-4">
      {/* Period Selector */}
      <div className="rounded-2xl border border-slate-200/90 dark:border-white/10 bg-white dark:bg-[#111111]/95 px-4 py-3 shadow-2xs">
        <DateRange value={range} selected={setRange} />
      </div>

      {data.error && <Notice kind="error">{data.error}</Notice>}
      {data.loading && <LoadingSkeleton cards={4} rows={4} />}

      {d && (
        <>
          {/* 1. Needs Attention & Reminders (Top Priority) */}
          <div className="grid gap-4 lg:grid-cols-3">
            <HRCard
              title="Needs attention"
              subtitle="Prioritized action queue across onboarding, attendance, reviews, and approvals"
              icon={AlertTriangle}
              tone={attention.some((i) => i.urgency === "rose") ? "rose" : "amber"}
              className="lg:col-span-2"
              badge={
                attention.length > 0 ? (
                  <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-bold text-amber-700 dark:text-amber-300">
                    {attention.length} active
                  </span>
                ) : null
              }
            >
              {attention.length > 0 ? (
                <div className="grid gap-2.5 sm:grid-cols-2">
                  {attention.map((item) => {
                    const Icon = item.icon;
                    return (
                      <Link
                        key={item.key}
                        href={item.href}
                        className={`group flex items-start justify-between gap-3 rounded-xl border p-3 transition-all hover:-translate-y-0.5 hover:shadow-xs ${urgencyStyles[item.urgency]}`}
                      >
                        <div className="flex items-start gap-2.5 min-w-0">
                          <div className={`mt-0.5 rounded-lg p-1.5 shrink-0 ${urgencyIconStyles[item.urgency]}`}>
                            <Icon className="h-4 w-4" aria-hidden="true" />
                          </div>
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <p className="text-xs font-bold truncate">{item.title}</p>
                              <span className="rounded-full bg-white/80 dark:bg-black/30 px-1.5 py-0.5 text-[10px] font-bold tabular-nums">
                                {item.count}
                              </span>
                            </div>
                            <p className="mt-0.5 text-[11px] opacity-85 leading-snug">
                              {item.detail}
                            </p>
                            <span className="mt-1.5 inline-flex items-center gap-1 text-[11px] font-semibold underline-offset-2 group-hover:underline">
                              {item.cta}
                              <ArrowRight className="h-3 w-3" aria-hidden="true" />
                            </span>
                          </div>
                        </div>
                      </Link>
                    );
                  })}
                </div>
              ) : (
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-xl border border-emerald-200/70 dark:border-emerald-900/50 bg-emerald-50/60 dark:bg-emerald-950/25 p-3.5">
                  <div className="flex items-center gap-2.5">
                    <CheckCircle2 className="h-5 w-5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                    <div>
                      <p className="text-xs font-bold text-emerald-900 dark:text-emerald-200">
                        All caught up for this period
                      </p>
                      <p className="text-[11px] text-emerald-800/80 dark:text-emerald-300/80">
                        No overdue onboarding items, attendance exceptions, or pending approvals detected.
                      </p>
                    </div>
                  </div>
                  {(access.hr || access.employee_id) && (
                    <Link
                      href="/hrms?view=employees"
                      className="inline-flex items-center gap-1 text-xs font-semibold text-emerald-700 dark:text-emerald-300 hover:underline shrink-0"
                    >
                      Open directory <ArrowRight className="h-3.5 w-3.5" />
                    </Link>
                  )}
                </div>
              )}
            </HRCard>

            <HRCard
              title="Due & upcoming reminders"
              subtitle="Due onboarding items and 30-day document expiries"
              icon={BellRing}
              tone="indigo"
              badge={
                reminders.data?.length ? (
                  <span className="rounded-full bg-indigo-500/15 px-2 py-0.5 text-[10px] font-bold text-indigo-700 dark:text-indigo-300">
                    {reminders.data.length}
                  </span>
                ) : null
              }
            >
              {reminders.error && <Notice kind="error">{reminders.error}</Notice>}
              {reminders.loading && <LoadingSkeleton rows={2} />}
              {!reminders.loading && !reminders.error && !reminders.data?.length && (
                <EmptyState
                  icon={CalendarClock}
                  title="No reminders due"
                  description="Onboarding items due today or earlier and expiring documents will appear here."
                />
              )}
              {!!reminders.data?.length && (
                <ul className="space-y-2 max-h-60 overflow-y-auto pr-1">
                  {reminders.data.map((item, index) => (
                    <li key={`${item.kind}-${item.employee_id}-${index}`}>
                      <Link
                        href={"/hrms?view=" + item.view}
                        className={`${subCardCls} flex items-center justify-between gap-2 px-3 py-2 text-xs hover:border-indigo-400/60 transition-colors`}
                      >
                        <div className="min-w-0">
                          <p className="font-semibold text-slate-900 dark:text-white truncate">
                            {item.kind}
                          </p>
                          <p className="text-[11px] text-slate-500 dark:text-zinc-400 truncate">
                            {employeeName(item.employee_id)} · Due {item.due_on}
                          </p>
                        </div>
                        <ArrowRight className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400 shrink-0" />
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </HRCard>
          </div>

          {/* 2. Easy-to-Scan Summary Metrics */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <StatTile
              label="Active headcount"
              value={d.headcount}
              sub={`${d.joiners} joiner${d.joiners === 1 ? "" : "s"} in range`}
              icon={Users}
              tone="indigo"
              href={access.hr || access.employee_id ? "/hrms?view=employees" : undefined}
            />
            <StatTile
              label="Onboarding progress"
              value={`${d.onboarding_completed_tasks}/${d.onboarding_completed_tasks + d.onboarding_open_tasks}`}
              sub={`${d.overdue_onboarding_tasks} overdue · ${d.completed_onboardings} completed`}
              icon={ClipboardCheck}
              tone={d.overdue_onboarding_tasks > 0 ? "rose" : "emerald"}
              href="/hrms?view=onboarding"
            />
            <StatTile
              label="Attendance & leave"
              value={`${d.approved_leave_days}d leave`}
              sub={`${d.attendance_exceptions} exceptions · ${d.absent_days} absent · ${formatMinutes(d.overtime_minutes)} OT`}
              icon={Clock}
              tone={d.attendance_exceptions > 0 ? "amber" : "blue"}
              href={access.hr || access.employee_id ? "/hrms?view=time" : undefined}
            />
            <StatTile
              label="Probations & attrition"
              value={d.attrition_percent !== null ? `${d.attrition_percent}%` : "—"}
              sub={`${d.probations_due} probations due · ${d.completed_exits} exit${d.completed_exits === 1 ? "" : "s"}`}
              icon={UserPlus}
              tone="violet"
              href={access.hr || access.employee_id ? "/hrms?view=exit" : undefined}
            />
          </div>

          {/* 3. Workforce Breakdown & Lifecycle Summary */}
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            <HRCard title="By department" icon={Building2} tone="indigo">
              <DistributionList
                counts={d.department}
                resolveName={unitName}
                barColor="bg-indigo-500"
              />
            </HRCard>

            <HRCard title="By location & role" icon={MapPin} tone="blue">
              <div className="space-y-4">
                <div>
                  <p className="mb-2 text-[11px] font-bold uppercase tracking-wider text-slate-400 dark:text-zinc-500">
                    Locations
                  </p>
                  <DistributionList
                    counts={d.location}
                    resolveName={unitName}
                    barColor="bg-blue-500"
                  />
                </div>
                <div className="border-t border-slate-100 dark:border-white/10 pt-3">
                  <p className="mb-2 text-[11px] font-bold uppercase tracking-wider text-slate-400 dark:text-zinc-500">
                    Designations
                  </p>
                  <DistributionList
                    counts={d.designation}
                    resolveName={unitName}
                    barColor="bg-violet-500"
                  />
                </div>
              </div>
            </HRCard>

            <HRCard title="Statuses & active pipelines" icon={Award} tone="emerald">
              <div className="space-y-3 text-xs">
                <div>
                  <p className="mb-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-400 dark:text-zinc-500">
                    Employment status
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {Object.entries(d.status || {}).length ? (
                      Object.entries(d.status).map(([st, count]) => (
                        <span
                          key={st}
                          className="inline-flex items-center gap-1.5 rounded-full border border-slate-200/80 dark:border-white/10 bg-slate-50 dark:bg-zinc-900 px-2 py-0.5"
                        >
                          <StatusBadge status={st} className="border-0 bg-transparent p-0" />
                          <strong className="text-slate-900 dark:text-white tabular-nums">{count}</strong>
                        </span>
                      ))
                    ) : (
                      <span className="text-slate-500 dark:text-zinc-400">No employees yet.</span>
                    )}
                  </div>
                </div>

                {[
                  { title: "Performance reviews", data: d.performance_status, view: "performance" },
                  { title: "Change requests", data: d.employee_change_status, view: "changes" },
                  { title: "Separation pipeline", data: d.exit_pipeline, view: "exit" },
                  ...(access.payroll && d.payroll_status
                    ? [{ title: "Payroll runs", data: d.payroll_status, view: "payroll" }]
                    : []),
                ].map((section) => {
                  const entries = Object.entries(section.data || {});
                  return (
                    <div
                      key={section.title}
                      className="border-t border-slate-100 dark:border-white/10 pt-2.5 flex items-center justify-between gap-2"
                    >
                      <div className="min-w-0">
                        <p className="font-semibold text-slate-700 dark:text-zinc-200">
                          {section.title}
                        </p>
                        <p className="text-[11px] text-slate-500 dark:text-zinc-400 truncate">
                          {entries.length
                            ? entries.map(([k, v]) => `${label(k)}: ${v}`).join(" · ")
                            : "No activity in range"}
                        </p>
                      </div>
                      <Link
                        href={"/hrms?view=" + section.view}
                        className="shrink-0 text-[11px] font-semibold text-indigo-600 dark:text-indigo-400 hover:underline"
                      >
                        Open
                      </Link>
                    </div>
                  );
                })}
              </div>
            </HRCard>
          </div>
        </>
      )}
    </div>
  );
}
