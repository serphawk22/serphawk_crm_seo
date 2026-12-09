"use client";

import { useMemo, useState } from "react";
import {
  AlertCircle,
  Calendar,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Clock,
  Coffee,
  FileCheck2,
  LogIn,
  LogOut,
  Plus,
  Settings2,
  Timer,
  Wallet,
} from "lucide-react";
import {
  DataTable,
  DateRange,
  EmptyState,
  HRCard,
  HRDialog,
  HRForm,
  LoadingSkeleton,
  Notice,
  Run,
  StatTile,
  StatusBadge,
  btnPrimary,
  btnSecondary,
  cardCls,
  dateField,
  display,
  filterSelectCls,
  formatMinutes,
  localDay,
  numericId,
  peopleOptions,
  reason,
  select,
  send,
  subCardCls,
  thisMonth,
  useHR,
  type Input,
  type MemberProps,
  type Row,
} from "./shared";

const noteField: Input = {
  name: "note",
  label: "Comment",
  required: true,
  type: "textarea",
};

const WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function formatWeekdays(days: unknown): string {
  if (!Array.isArray(days)) return display(days);
  return days
    .map((d) => WEEKDAY_NAMES[Number(d)] ?? String(d))
    .join(", ");
}

function LeaveCalendar({
  rows,
  name,
}: {
  rows: Row[];
  name: (id: unknown) => unknown;
}) {
  const [month, setMonth] = useState(() => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), 1);
  });
  const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const todayStr = localDay(new Date());
  const move = (direction: number) =>
    setMonth(new Date(month.getFullYear(), month.getMonth() + direction, 1));

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button type="button" className={btnSecondary} onClick={() => move(-1)}>
          <ChevronLeft className="h-3.5 w-3.5" />
          <span>Previous</span>
        </button>
        <p className="text-sm font-bold text-slate-900 dark:text-white">
          {month.toLocaleDateString(undefined, { month: "long", year: "numeric" })}
        </p>
        <button type="button" className={btnSecondary} onClick={() => move(1)}>
          <span>Next</span>
          <ChevronRight className="h-3.5 w-3.5" />
        </button>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-7">
        {Array.from({ length: days }, (_, index) => {
          const day = [month.getFullYear(), month.getMonth() + 1, index + 1]
            .map((value) => String(value).padStart(2, "0"))
            .join("-");
          const isToday = day === todayStr;
          const approved = rows.filter(
            (row) =>
              row.status === "Approved" &&
              Array.isArray(row.working_dates) &&
              row.working_dates.includes(day),
          );
          return (
            <div
              key={day}
              className={`min-h-[68px] rounded-xl border p-2 text-xs ${
                isToday
                  ? "border-indigo-500 bg-indigo-50/60 dark:bg-indigo-950/30"
                  : "border-slate-200/80 dark:border-white/10 bg-slate-50/40 dark:bg-zinc-900/50"
              }`}
            >
              <time
                dateTime={day}
                className={`block text-[11px] font-semibold ${
                  isToday
                    ? "text-indigo-700 dark:text-indigo-300"
                    : "text-slate-500 dark:text-zinc-400"
                }`}
              >
                {new Date(month.getFullYear(), month.getMonth(), index + 1).toLocaleDateString(
                  undefined,
                  { weekday: "short", day: "numeric" },
                )}
              </time>
              <div className="mt-1 space-y-1">
                {approved.map((row) => (
                  <p
                    className="truncate rounded bg-indigo-500/10 px-1.5 py-0.5 text-[11px] font-semibold text-indigo-700 dark:text-indigo-300"
                    key={row.id}
                  >
                    {String(name(row.employee_id))}
                  </p>
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function Timeoff(props: MemberProps) {
  const { access, people, units, revision, changed } = props;
  const [subTab, setSubTab] = useState<"attendance" | "leave" | "balances" | "setup">("attendance");
  const [range, setRange] = useState(thisMonth);
  const [employee, setEmployee] = useState<number | null>(access.employee_id);
  const [balanceEmployee, setBalanceEmployee] = useState<number | null>(access.employee_id);
  const [leaveFilter, setLeaveFilter] = useState<string>("All");

  // Modal state
  const [corrOpen, setCorrOpen] = useState(false);
  const [reviewCorr, setReviewCorr] = useState<Row | null>(null);
  const [leaveOpen, setLeaveOpen] = useState(false);
  const [reviewLeave, setReviewLeave] = useState<{ row: Row; options: string[] } | null>(null);
  const [scheduleOpen, setScheduleOpen] = useState(false);
  const [txnOpen, setTxnOpen] = useState(false);
  const [policyOpen, setPolicyOpen] = useState(false);
  const [holidayOpen, setHolidayOpen] = useState(false);

  const attendance = useHR<{ days: Row[]; totals: Record<string, number> }>(
    "/attendance?" + range + (employee ? "&employee_id=" + employee : ""),
    revision,
  );
  const corrections = useHR<Row[]>("/attendance/corrections", revision);
  const schedules = useHR<Row[]>(access.hr ? "/schedules" : null, revision);
  const holidays = useHR<Row[]>("/holidays", revision);
  const leave = useHR<Row[]>("/leave/requests", revision);
  const policies = useHR<(Row & { name: string })[]>("/leave/types", revision);
  const balances = useHR<Row[]>(
    balanceEmployee ? "/employees/" + balanceEmployee + "/leave-balances" : null,
    revision,
  );
  const ledger = useHR<Row[]>(
    balanceEmployee ? "/employees/" + balanceEmployee + "/leave-ledger" : null,
    revision,
  );
  const supporting = useHR<Row[]>(
    access.employee_id ? "/employees/" + access.employee_id + "/documents" : null,
    revision,
  );

  const name = (id: unknown) =>
    people.find((item) => item.id === Number(id))?.name || `Employee #${id}`;
  const policyById = (id: unknown) =>
    policies.data?.find((item) => item.id === Number(id));

  const todayStr = localDay(new Date());
  const myTodayRow = useMemo(
    () =>
      access.employee_id
        ? attendance.data?.days.find(
            (d) => d.employee_id === access.employee_id && d.day === todayStr,
          )
        : undefined,
    [attendance.data, access.employee_id, todayStr],
  );
  const latestPunch = useMemo(() => {
    const punches = myTodayRow?.punches;
    if (!Array.isArray(punches) || !punches.length) return null;
    return punches[punches.length - 1] as { kind: string; at: string };
  }, [myTodayRow]);

  const pendingCorrCount = (corrections.data || []).filter((c) => c.status === "Pending").length;
  const pendingLeaveCount = (leave.data || []).filter((l) => l.status === "Pending").length;
  const incompleteCount = (attendance.data?.days || []).filter((d) => Boolean(d.incomplete)).length;

  const filteredLeave = useMemo(() => {
    const rows = leave.data || [];
    if (leaveFilter === "All") return rows;
    return rows.filter((r) => r.status === leaveFilter);
  }, [leave.data, leaveFilter]);

  const managesEmployee = (id: unknown) =>
    access.employee_id !== null && people.some(
      (person) => person.id === id && person.manager_id === access.employee_id,
    );

  const leaveReviewer = (row: Row) => {
    const policy = policyById(row.type_id);
    if (!policy) return null;
    return policy.approval === "HR" || (policy.approval === "Manager then HR" && row.manager_approved)
      ? "HR"
      : "Manager";
  };

  const canReviewLeave = (row: Row) => {
    const reviewer = leaveReviewer(row);
    return row.employee_id !== access.employee_id && (
      reviewer === "HR" ? access.hr : reviewer === "Manager" && managesEmployee(row.employee_id)
    );
  };

  const leaveNextOwner = (row: Row): string => {
    if (row.status !== "Pending") return "Closed";
    const reviewer = leaveReviewer(row);
    if (!reviewer) return "Pending review";
    return canReviewLeave(row) ? "You (" + reviewer + ")" : reviewer;
  };

  return (
    <div className="space-y-4">
      {!people.length && (
        <Notice kind="info">
          Link an employee profile in Administration or Employees to use attendance and leave self-service.
        </Notice>
      )}

      {/* Sub-navigation */}
      <div
        role="tablist"
        aria-label="Attendance and leave sections"
        className={`${cardCls} flex items-center gap-1 overflow-x-auto p-1.5`}
      >
        {(
          [
            {
              key: "attendance",
              label: "Attendance & corrections",
              badge: pendingCorrCount + incompleteCount,
              Icon: Clock,
            },
            {
              key: "leave",
              label: "Leave requests & calendar",
              badge: pendingLeaveCount,
              Icon: CalendarDays,
            },
            { key: "balances", label: "Balances & ledger", badge: 0, Icon: Wallet },
            {
              key: "setup",
              label: access.hr ? "Schedules, policies & holidays" : "Holiday calendar",
              badge: 0,
              Icon: Settings2,
            },
          ] as const
        ).map(({ key, label: text, badge, Icon }) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={subTab === key}
            onClick={() => setSubTab(key)}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold whitespace-nowrap transition-colors cursor-pointer ${
              subTab === key
                ? "bg-indigo-600 text-white shadow-2xs"
                : "text-slate-600 dark:text-zinc-400 hover:bg-slate-100 dark:hover:bg-zinc-800"
            }`}
          >
            <Icon className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{text}</span>
            {badge > 0 && (
              <span
                className={`rounded-full px-1.5 py-0.2 text-[10px] font-bold ${
                  subTab === key
                    ? "bg-white/20 text-white"
                    : "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                }`}
              >
                {badge}
              </span>
            )}
          </button>
        ))}
      </div>

      {/* ── TAB 1: ATTENDANCE & CORRECTIONS ── */}
      {subTab === "attendance" && (
        <div className="space-y-4">
          {access.employee_id && (
            <HRCard
              title="Today's web clock"
              subtitle={
                latestPunch
                  ? `Latest punch today: ${latestPunch.kind} at ${new Date(latestPunch.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`
                  : "No punches recorded yet for today."
              }
              icon={Timer}
              tone="indigo"
              right={
                <div className="flex flex-wrap items-center gap-2">
                  <Run
                    title="Check in"
                    variant="primary"
                    action={() => send("/attendance/punch", { kind: "In" })}
                    changed={() => changed("Checked in.")}
                  />
                  <Run
                    title="Break start"
                    action={() => send("/attendance/punch", { kind: "Break start" })}
                    changed={() => changed("Break started.")}
                  />
                  <Run
                    title="Break end"
                    action={() => send("/attendance/punch", { kind: "Break end" })}
                    changed={() => changed("Break ended.")}
                  />
                  <Run
                    title="Check out"
                    action={() => send("/attendance/punch", { kind: "Out" })}
                    changed={() => changed("Checked out.")}
                  />
                </div>
              }
            >
              <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600 dark:text-zinc-400">
                <span className="inline-flex items-center gap-1">
                  <LogIn className="h-3.5 w-3.5 text-emerald-500" /> Check in starts your shift
                </span>
                <span className="inline-flex items-center gap-1">
                  <Coffee className="h-3.5 w-3.5 text-amber-500" /> Break start/end must be paired
                </span>
                <span className="inline-flex items-center gap-1">
                  <LogOut className="h-3.5 w-3.5 text-rose-500" /> Check out closes the day
                </span>
              </div>
            </HRCard>
          )}

          {/* Totals Strip */}
          {attendance.data && (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              <StatTile
                label="Work time"
                value={formatMinutes(attendance.data.totals.work_minutes)}
                icon={Clock}
                tone="indigo"
              />
              <StatTile
                label="Break time"
                value={formatMinutes(attendance.data.totals.break_minutes)}
                icon={Coffee}
                tone="slate"
              />
              <StatTile
                label="Late arrival"
                value={formatMinutes(attendance.data.totals.late_minutes)}
                icon={AlertCircle}
                tone={attendance.data.totals.late_minutes > 0 ? "amber" : "emerald"}
              />
              <StatTile
                label="Early exit"
                value={formatMinutes(attendance.data.totals.early_minutes)}
                icon={LogOut}
                tone={attendance.data.totals.early_minutes > 0 ? "amber" : "emerald"}
              />
              <StatTile
                label="Overtime"
                value={formatMinutes(attendance.data.totals.overtime_minutes)}
                icon={Timer}
                tone="blue"
              />
              <StatTile
                label="Incomplete days"
                value={incompleteCount}
                icon={AlertCircle}
                tone={incompleteCount > 0 ? "rose" : "emerald"}
              />
            </div>
          )}

          <HRCard
            title="Attendance log"
            subtitle="Daily work hours, breaks, exceptions, and punch completeness"
            icon={Clock}
            tone="blue"
            right={
              <div className="flex items-center gap-2">
                <label htmlFor="hrms-att-employee" className="sr-only">
                  Filter attendance by employee
                </label>
                <select
                  id="hrms-att-employee"
                  className={filterSelectCls}
                  value={employee || ""}
                  onChange={(event) => setEmployee(numericId(event.target.value))}
                >
                  <option value="">All visible employees</option>
                  {people.map((row) => (
                    <option key={row.id} value={row.id}>
                      {row.name}
                    </option>
                  ))}
                </select>
              </div>
            }
          >
            <div className="mb-4 border-b border-slate-100 dark:border-white/10 pb-3">
              <DateRange value={range} selected={setRange} />
            </div>

            {attendance.error && <Notice kind="error">{attendance.error}</Notice>}
            {attendance.loading && <LoadingSkeleton rows={4} />}

            {!attendance.loading && !attendance.error && (
              <DataTable
                rows={attendance.data?.days}
                columns={[
                  {
                    key: "employee",
                    header: "Employee",
                    render: (row) => (
                      <span className="font-semibold text-slate-900 dark:text-white">
                        {String(name(row.employee_id))}
                      </span>
                    ),
                  },
                  {
                    key: "day",
                    header: "Date",
                    render: (row) => <span className="tabular-nums">{display(row.day)}</span>,
                  },
                  {
                    key: "work",
                    header: "Work",
                    render: (row) => (
                      <span className="font-medium tabular-nums">
                        {formatMinutes(row.work_minutes)}
                      </span>
                    ),
                  },
                  {
                    key: "break",
                    header: "Break",
                    render: (row) => (
                      <span className="tabular-nums">{formatMinutes(row.break_minutes)}</span>
                    ),
                  },
                  {
                    key: "late",
                    header: "Late / Early",
                    render: (row) => (
                      <span className="tabular-nums text-slate-600 dark:text-zinc-300">
                        {formatMinutes(row.late_minutes)} / {formatMinutes(row.early_minutes)}
                      </span>
                    ),
                  },
                  {
                    key: "overtime",
                    header: "Overtime",
                    render: (row) => (
                      <span className="tabular-nums">{formatMinutes(row.overtime_minutes)}</span>
                    ),
                  },
                  {
                    key: "status",
                    header: "Status",
                    render: (row) => (
                      <StatusBadge status={row.incomplete ? "Incomplete" : "Complete"} />
                    ),
                  },
                ]}
                empty={
                  <EmptyState
                    icon={Clock}
                    title="No attendance entries in this range"
                    description="Check-in punches or adjust the date filter above."
                  />
                }
              />
            )}
          </HRCard>

          {/* Attendance Corrections */}
          <HRCard
            title="Attendance corrections"
            subtitle="Missed or incorrect punch adjustments awaiting manager or HR approval"
            icon={FileCheck2}
            tone="amber"
            badge={
              pendingCorrCount > 0 ? (
                <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-bold text-amber-700 dark:text-amber-300">
                  {pendingCorrCount} pending
                </span>
              ) : null
            }
            right={
              access.employee_id && (
                <button type="button" className={btnPrimary} onClick={() => setCorrOpen(true)}>
                  <Plus className="h-3.5 w-3.5" />
                  <span>Request correction</span>
                </button>
              )
            }
          >
            {corrections.error && <Notice kind="error">{corrections.error}</Notice>}
            {corrections.loading && <LoadingSkeleton rows={3} />}
            {!corrections.loading && !corrections.error && (
              <DataTable
                rows={corrections.data}
                columns={[
                  {
                    key: "employee",
                    header: "Employee",
                    render: (row) => (
                      <span className="font-semibold text-slate-900 dark:text-white">
                        {String(name(row.employee_id))}
                      </span>
                    ),
                  },
                  { key: "reason", header: "Reason", render: (row) => display(row.reason) },
                  {
                    key: "owner",
                    header: "Next step owner",
                    render: (row) =>
                      row.status === "Pending"
                        ? row.employee_id === access.employee_id
                          ? "Manager / HR"
                          : access.hr || access.manages_team
                            ? "You (Reviewer)"
                            : "Manager / HR"
                        : "Closed",
                  },
                  {
                    key: "status",
                    header: "Status",
                    render: (row) => <StatusBadge status={String(row.status)} />,
                  },
                  {
                    key: "review_note",
                    header: "Review note",
                    render: (row) => display(row.review_note),
                  },
                ]}
                actions={(row) =>
                  row.status === "Pending" &&
                  row.employee_id !== access.employee_id &&
                  (access.hr || access.manages_team) ? (
                    <button
                      type="button"
                      className={btnPrimary}
                      onClick={() => setReviewCorr(row)}
                    >
                      Review punches
                    </button>
                  ) : null
                }
                empty={
                  <EmptyState
                    icon={FileCheck2}
                    title="No attendance correction requests"
                    description="Submitted punch correction requests will appear here."
                  />
                }
              />
            )}
          </HRCard>
        </div>
      )}

      {/* ── TAB 2: LEAVE REQUESTS & CALENDAR ── */}
      {subTab === "leave" && (
        <div className="space-y-4">
          <HRCard
            title="Leave requests"
            subtitle="Track pending leave approvals, next-step owners, and team availability"
            icon={CalendarDays}
            tone="indigo"
            right={
              access.employee_id && (
                <button type="button" className={btnPrimary} onClick={() => setLeaveOpen(true)}>
                  <Plus className="h-3.5 w-3.5" />
                  <span>Request leave</span>
                </button>
              )
            }
          >
            <div className="mb-4 flex flex-wrap items-center gap-1.5">
              {["All", "Pending", "Approved", "Rejected", "Withdrawn", "Cancelled"].map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setLeaveFilter(st)}
                  className={`rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                    leaveFilter === st
                      ? "bg-indigo-600 text-white shadow-2xs"
                      : "bg-slate-100 dark:bg-zinc-800 text-slate-600 dark:text-zinc-300 hover:bg-slate-200 dark:hover:bg-zinc-700"
                  }`}
                >
                  {st}
                </button>
              ))}
            </div>

            {leave.error && <Notice kind="error">{leave.error}</Notice>}
            {leave.loading && <LoadingSkeleton rows={3} />}
            {!leave.loading && !leave.error && (
              <DataTable
                rows={filteredLeave}
                columns={[
                  {
                    key: "employee",
                    header: "Employee",
                    render: (row) => (
                      <span className="font-semibold text-slate-900 dark:text-white">
                        {String(name(row.employee_id))}
                      </span>
                    ),
                  },
                  {
                    key: "leave_type",
                    header: "Leave type",
                    render: (row) => policyById(row.type_id)?.name || `Type #${row.type_id}`,
                  },
                  {
                    key: "dates",
                    header: "Dates",
                    render: (row) => (
                      <div>
                        <span className="tabular-nums font-medium">
                          {display(row.starts_on)} → {display(row.ends_on)}
                        </span>
                        {Array.isArray(row.working_dates) && (
                          <span className="block text-[11px] text-slate-500 dark:text-zinc-400">
                            {row.working_dates.length} working day{row.working_dates.length === 1 ? "" : "s"}
                          </span>
                        )}
                      </div>
                    ),
                  },
                  {
                    key: "owner",
                    header: "Next step",
                    render: (row) => (
                      <span className="text-slate-700 dark:text-zinc-300">
                        {leaveNextOwner(row)}
                      </span>
                    ),
                  },
                  {
                    key: "status",
                    header: "Status",
                    render: (row) => <StatusBadge status={String(row.status)} />,
                  },
                  { key: "reason", header: "Reason", render: (row) => display(row.reason) },
                ]}
                actions={(row) => {
                  const own = row.employee_id === access.employee_id;
                  const options =
                    row.status === "Pending"
                      ? own
                        ? ["Withdraw"]
                        : canReviewLeave(row)
                          ? ["Approve", "Reject"]
                          : []
                      : row.status === "Approved" && (access.hr || managesEmployee(row.employee_id))
                        ? ["Cancel"]
                        : [];
                  return options.length > 0 ? (
                    <button
                      type="button"
                      className={btnSecondary}
                      onClick={() => setReviewLeave({ row, options })}
                    >
                      {own ? "Withdraw" : "Decide"}
                    </button>
                  ) : null;
                }}
                empty={
                  <EmptyState
                    icon={CalendarDays}
                    title="No leave requests"
                    description="Leave requests submitted by you or your team will appear here."
                    action={
                      access.employee_id ? (
                        <button type="button" className={btnPrimary} onClick={() => setLeaveOpen(true)}>
                          <Plus className="h-3.5 w-3.5" /> Request leave
                        </button>
                      ) : undefined
                    }
                  />
                }
              />
            )}
          </HRCard>

          <HRCard
            title="Approved team leave calendar"
            subtitle="Monthly overview of approved time off across visible employees"
            icon={Calendar}
            tone="blue"
          >
            <LeaveCalendar rows={leave.data || []} name={name} />
          </HRCard>
        </div>
      )}

      {/* ── TAB 3: BALANCES & LEDGER ── */}
      {subTab === "balances" && (
        <div className="space-y-4">
          <HRCard
            title="Leave balances & transactions"
            subtitle="Current remaining leave days and ledger history per employee"
            icon={Wallet}
            tone="emerald"
            right={
              <div className="flex flex-wrap items-center gap-2">
                <label htmlFor="hrms-balance-employee" className="sr-only">
                  Select employee for balances
                </label>
                <select
                  id="hrms-balance-employee"
                  className={filterSelectCls}
                  value={balanceEmployee || ""}
                  onChange={(event) => setBalanceEmployee(numericId(event.target.value))}
                >
                  <option value="">Select employee</option>
                  {people.map((row) => (
                    <option key={row.id} value={row.id}>
                      {row.name}
                    </option>
                  ))}
                </select>
                {access.hr && balanceEmployee && (
                  <button type="button" className={btnPrimary} onClick={() => setTxnOpen(true)}>
                    <Plus className="h-3.5 w-3.5" />
                    <span>Record transaction</span>
                  </button>
                )}
              </div>
            }
          >
            {!balanceEmployee ? (
              <EmptyState
                icon={Wallet}
                title="Select an employee"
                description="Choose an employee above to view leave balances and ledger entries."
              />
            ) : (
              <div className="space-y-5">
                {balances.error && <Notice kind="error">{balances.error}</Notice>}
                {balances.loading && <LoadingSkeleton cards={3} rows={0} />}
                {!balances.loading && !balances.error && (
                  <>
                    {balances.data?.length ? (
                      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                        {balances.data.map((row) => (
                          <div key={String(row.type_id)} className={`${subCardCls} p-3.5`}>
                            <p className="text-xs font-semibold text-slate-600 dark:text-zinc-300">
                              {String(row.name)}
                            </p>
                            <p className="mt-1 text-2xl font-bold text-slate-900 dark:text-white tabular-nums">
                              {String(row.remaining)}{" "}
                              <span className="text-xs font-medium text-slate-500 dark:text-zinc-400">
                                days
                              </span>
                            </p>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <EmptyState
                        icon={Wallet}
                        title="No leave policies configured"
                        description="HR can add leave policies in the Schedules, policies & holidays tab."
                      />
                    )}
                  </>
                )}

                <div className="border-t border-slate-100 dark:border-white/10 pt-4">
                  <h3 className="mb-3 text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-zinc-400">
                    Ledger history
                  </h3>
                  {ledger.error && <Notice kind="error">{ledger.error}</Notice>}
                  {ledger.loading && <LoadingSkeleton rows={3} />}
                  {!ledger.loading && !ledger.error && (
                    <DataTable
                      rows={ledger.data}
                      columns={[
                        { key: "effective_on", header: "Effective on", render: (row) => display(row.effective_on) },
                        { key: "reference", header: "Reference", render: (row) => <span className="font-medium">{display(row.reference)}</span> },
                        {
                          key: "units",
                          header: "Days",
                          render: (row) => {
                            const n = Number(row.units || 0);
                            return (
                              <span
                                className={`font-bold tabular-nums ${
                                  n > 0
                                    ? "text-emerald-600 dark:text-emerald-400"
                                    : n < 0
                                      ? "text-rose-600 dark:text-rose-400"
                                      : ""
                                }`}
                              >
                                {n > 0 ? `+${n}` : n}
                              </span>
                            );
                          },
                        },
                        { key: "reason", header: "Reason", render: (row) => display(row.reason) },
                      ]}
                      empty={
                        <EmptyState
                          icon={Wallet}
                          title="No ledger entries yet"
                          description="Grants, accruals, and approved leave deductions will appear here."
                        />
                      }
                    />
                  )}
                </div>
              </div>
            )}
          </HRCard>
        </div>
      )}

      {/* ── TAB 4: SCHEDULES, POLICIES & HOLIDAYS ── */}
      {subTab === "setup" && (
        <div className="space-y-4">
          {access.hr && (
            <HRCard
              title="Work schedules"
              subtitle="Shift start/end times, timezones, and department or employee overrides"
              icon={Clock}
              tone="indigo"
              right={
                <button type="button" className={btnPrimary} onClick={() => setScheduleOpen(true)}>
                  <Plus className="h-3.5 w-3.5" />
                  <span>Create schedule</span>
                </button>
              }
            >
              {schedules.error && <Notice kind="error">{schedules.error}</Notice>}
              {schedules.loading && <LoadingSkeleton rows={2} />}
              {!schedules.loading && !schedules.error && (
                <DataTable
                  rows={schedules.data}
                  columns={[
                    { key: "name", header: "Schedule", render: (row) => <span className="font-semibold">{display(row.name)}</span> },
                    { key: "hours", header: "Hours", render: (row) => `${display(row.starts)} – ${display(row.ends)}` },
                    { key: "timezone", header: "Timezone", render: (row) => display(row.timezone) },
                    { key: "weekdays", header: "Working days", render: (row) => formatWeekdays(row.weekdays) },
                    { key: "grace_minutes", header: "Grace", render: (row) => `${display(row.grace_minutes)} min` },
                  ]}
                  empty={
                    <EmptyState
                      icon={Clock}
                      title="No custom schedules yet"
                      description="Create a default or team-specific work schedule to track late arrivals and absences."
                    />
                  }
                />
              )}
            </HRCard>
          )}

          {access.hr && (
            <HRCard
              title="Leave policies"
              subtitle="Leave types, approval chains, accrual rules, and carry-forward limits"
              icon={FileCheck2}
              tone="blue"
              right={
                <button type="button" className={btnPrimary} onClick={() => setPolicyOpen(true)}>
                  <Plus className="h-3.5 w-3.5" />
                  <span>Add or update policy</span>
                </button>
              }
            >
              {policies.error && <Notice kind="error">{policies.error}</Notice>}
              {policies.loading && <LoadingSkeleton rows={2} />}
              {!policies.loading && !policies.error && (
                <DataTable
                  rows={policies.data}
                  columns={[
                    { key: "name", header: "Policy", render: (row) => <span className="font-semibold">{display(row.name)}</span> },
                    { key: "paid", header: "Pay", render: (row) => <StatusBadge status={row.paid ? "Paid" : "Unpaid"} /> },
                    { key: "approval", header: "Approval flow", render: (row) => display(row.approval) },
                    { key: "accrual", header: "Accrual", render: (row) => `${display(row.accrual_per_period)}d` },
                    { key: "carry", header: "Carry-forward", render: (row) => `${display(row.carry_forward_limit)}d` },
                    { key: "encashment", header: "Encashment", render: (row) => <StatusBadge status={Boolean(row.encashment)} /> },
                  ]}
                  empty={
                    <EmptyState
                      icon={FileCheck2}
                      title="No leave policies yet"
                      description="Define paid or unpaid leave types and their approval workflows."
                    />
                  }
                />
              )}
            </HRCard>
          )}

          <HRCard
            title="Holiday calendar"
            subtitle="Company-wide non-working days excluded from leave deductions and absences"
            icon={Calendar}
            tone="emerald"
            right={
              access.hr && (
                <button type="button" className={btnPrimary} onClick={() => setHolidayOpen(true)}>
                  <Plus className="h-3.5 w-3.5" />
                  <span>Add holiday</span>
                </button>
              )
            }
          >
            {holidays.error && <Notice kind="error">{holidays.error}</Notice>}
            {holidays.loading && <LoadingSkeleton rows={2} />}
            {!holidays.loading && !holidays.error && (
              <DataTable
                rows={holidays.data}
                columns={[
                  { key: "day", header: "Date", render: (row) => <span className="font-semibold tabular-nums">{display(row.day)}</span> },
                  { key: "title", header: "Holiday", render: (row) => display(row.title) },
                ]}
                empty={
                  <EmptyState
                    icon={Calendar}
                    title="No holidays listed"
                    description="Public and company holidays will appear here."
                  />
                }
              />
            )}
          </HRCard>
        </div>
      )}

      {/* ── DIALOGS ── */}
      {access.employee_id && (
        <HRDialog
          open={corrOpen}
          onClose={() => setCorrOpen(false)}
          title="Request attendance correction"
          description="Provide corrected ISO timestamps with timezone offset in chronological order."
        >
          <HRForm
            fields={[
              dateField("day", "Attendance day"),
              {
                name: "punches",
                label: "Corrected punches",
                type: "textarea",
                required: true,
                placeholder: "2026-12-07T09:00:00+05:30\n2026-12-07T18:00:00+05:30",
                help: "One ISO timestamp with offset per line: check-in, optional break pairs, then check-out.",
              },
              reason,
            ]}
            label="Submit correction"
            onCancel={() => setCorrOpen(false)}
            validate={(body) => {
              const lines = String(body.punches || "")
                .split("\n")
                .map((v) => v.trim())
                .filter(Boolean);
              if (lines.length < 2 || lines.length % 2 !== 0) {
                return { punches: "Enter an even number of timestamps (check-in/out and optional break pairs)." };
              }
              return null;
            }}
            onSave={async (body) => {
              const punches = String(body.punches)
                .split("\n")
                .map((value) => value.trim())
                .filter(Boolean);
              await send("/attendance/corrections", {
                day: body.day,
                reason: body.reason,
                punches,
              });
              setCorrOpen(false);
              changed("Attendance correction submitted.");
            }}
          />
        </HRDialog>
      )}

      <HRDialog
        open={Boolean(reviewCorr)}
        onClose={() => setReviewCorr(null)}
        title="Review attendance correction"
        description={
          reviewCorr ? `Submitted by ${String(name(reviewCorr.employee_id))}` : ""
        }
      >
        {reviewCorr && (
          <div className="space-y-4">
            <div className={`${subCardCls} p-3 text-xs space-y-1`}>
              <p className="font-semibold text-slate-700 dark:text-zinc-200">Proposed punches</p>
              <p className="break-words text-slate-600 dark:text-zinc-300">
                {display(reviewCorr.proposed)}
              </p>
            </div>
            <HRForm
              fields={[select("decision", "Decision", ["Approve", "Reject"]), noteField]}
              label="Save decision"
              onCancel={() => setReviewCorr(null)}
              onSave={async (body) => {
                await send("/attendance/corrections/" + reviewCorr.id + "/decision", body);
                setReviewCorr(null);
                changed("Correction decision recorded.");
              }}
            />
          </div>
        )}
      </HRDialog>

      {access.employee_id && (
        <HRDialog
          open={leaveOpen}
          onClose={() => setLeaveOpen(false)}
          title="Request leave"
          description="Select leave type, dates, and an optional supporting document."
        >
          <HRForm
            fields={[
              select("type_id", "Leave type", peopleOptions(policies.data || [])),
              dateField("starts_on", "From"),
              dateField("ends_on", "Through"),
              select(
                "document_id",
                "Supporting document",
                supporting.data
                  ?.filter((row) => row.category === "Supporting")
                  .map((row) => ({ value: row.id, label: String(row.filename) })),
                false,
              ),
              reason,
            ]}
            label="Submit leave request"
            onCancel={() => setLeaveOpen(false)}
            validate={(body) => {
              if (body.starts_on && body.ends_on && String(body.ends_on) < String(body.starts_on)) {
                return { ends_on: "End date must be on or after start date." };
              }
              return null;
            }}
            onSave={async (body) => {
              await send("/leave/requests", {
                ...body,
                type_id: Number(body.type_id),
                document_id: numericId(body.document_id),
              });
              setLeaveOpen(false);
              changed("Leave request submitted.");
            }}
          />
        </HRDialog>
      )}

      <HRDialog
        open={Boolean(reviewLeave)}
        onClose={() => setReviewLeave(null)}
        title="Leave decision"
        description={
          reviewLeave
            ? `${String(name(reviewLeave.row.employee_id))} · ${display(reviewLeave.row.starts_on)} to ${display(reviewLeave.row.ends_on)}`
            : ""
        }
      >
        {reviewLeave && (
          <HRForm
            fields={[select("decision", "Decision", reviewLeave.options), noteField]}
            label="Save decision"
            onCancel={() => setReviewLeave(null)}
            onSave={async (body) => {
              await send("/leave/requests/" + reviewLeave.row.id + "/decision", body);
              setReviewLeave(null);
              changed("Leave request updated.");
            }}
          />
        )}
      </HRDialog>

      {access.hr && (
        <HRDialog
          open={scheduleOpen}
          onClose={() => setScheduleOpen(false)}
          title="Create work schedule"
          description="Configure shift hours, timezone, working weekdays, and optional overrides."
        >
          <HRForm
            values={{
              weekdays: "0,1,2,3,4",
              timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
              grace_minutes: 0,
            }}
            fields={[
              { name: "name", label: "Schedule name", required: true },
              { name: "timezone", label: "IANA timezone", required: true },
              { name: "starts", label: "Start time (HH:MM)", required: true, placeholder: "09:00" },
              { name: "ends", label: "End time (HH:MM)", required: true, placeholder: "18:00" },
              {
                name: "weekdays",
                label: "Working days (0 Monday through 6 Sunday)",
                type: "tags",
                required: true,
              },
              { name: "grace_minutes", label: "Late grace minutes", type: "number", min: 0 },
              select("employee_id", "Employee override", peopleOptions(people), false),
              select(
                "department_id",
                "Department override",
                peopleOptions(units.filter((row) => row.kind === "Department")),
                false,
              ),
              select(
                "location_id",
                "Location override",
                peopleOptions(units.filter((row) => row.kind === "Location")),
                false,
              ),
            ]}
            label="Save schedule"
            onCancel={() => setScheduleOpen(false)}
            onSave={async (body) => {
              await send("/schedules", {
                ...body,
                weekdays: Array.isArray(body.weekdays) ? body.weekdays.map(Number) : [],
                grace_minutes: Number(body.grace_minutes || 0),
                employee_id: numericId(body.employee_id),
                department_id: numericId(body.department_id),
                location_id: numericId(body.location_id),
              });
              setScheduleOpen(false);
              changed("Work schedule created.");
            }}
          />
        </HRDialog>
      )}

      {access.hr && balanceEmployee && (
        <HRDialog
          open={txnOpen}
          onClose={() => setTxnOpen(false)}
          title="Record leave transaction"
          description={`Post a grant, accrual, carry forward, encashment, or adjustment for ${String(name(balanceEmployee))}.`}
        >
          <HRForm
            fields={[
              select("type_id", "Leave type", peopleOptions(policies.data || [])),
              { name: "reference", label: "Period or adjustment reference", required: true },
              select("kind", "Transaction", [
                "Grant",
                "Accrual",
                "Carry forward",
                "Encashment",
                "Adjustment",
              ]),
              dateField("effective_on", "Effective date"),
              { name: "units", label: "Days", type: "number", required: true },
              reason,
            ]}
            label="Post transaction"
            onCancel={() => setTxnOpen(false)}
            onSave={async (body) => {
              await send("/employees/" + balanceEmployee + "/leave-ledger", {
                ...body,
                type_id: Number(body.type_id),
              });
              setTxnOpen(false);
              changed("Leave ledger updated.");
            }}
          />
        </HRDialog>
      )}

      {access.hr && (
        <HRDialog
          open={policyOpen}
          onClose={() => setPolicyOpen(false)}
          title="Add or update leave policy"
          description="Configure approval routing, eligibility, accrual, and carry-forward limits."
        >
          <HRForm
            values={{
              accrual_per_period: 0,
              carry_forward_limit: 0,
              leave_year_month: 1,
              paid: true,
            }}
            fields={[
              { name: "name", label: "Leave type name", required: true },
              select("approval", "Approvals", ["Manager", "HR", "Manager then HR"]),
              {
                name: "eligibility",
                label: "Eligible employment types",
                type: "multi",
                options: peopleOptions(units.filter((row) => row.kind === "Employment type")),
              },
              { name: "accrual_per_period", label: "Days per accrual", type: "number", min: 0 },
              { name: "carry_forward_limit", label: "Carry-forward limit", type: "number", min: 0 },
              {
                name: "leave_year_month",
                label: "Leave year starts in month",
                type: "number",
                min: 1,
                max: 12,
              },
              { name: "paid", label: "Paid leave", type: "check" },
              { name: "requires_document", label: "Supporting document required", type: "check" },
              { name: "encashment", label: "Allow encashment", type: "check" },
            ]}
            label="Save leave policy"
            onCancel={() => setPolicyOpen(false)}
            onSave={async (body) => {
              await send(
                "/leave/types",
                {
                  ...body,
                  accrual_per_period: body.accrual_per_period ?? 0,
                  carry_forward_limit: body.carry_forward_limit ?? 0,
                  leave_year_month: body.leave_year_month ?? 1,
                },
                "PUT",
              );
              setPolicyOpen(false);
              changed("Leave policy saved.");
            }}
          />
        </HRDialog>
      )}

      {access.hr && (
        <HRDialog
          open={holidayOpen}
          onClose={() => setHolidayOpen(false)}
          title="Add or update holiday"
          description="Set a company holiday date and title."
        >
          <HRForm
            fields={[
              dateField("day", "Holiday date"),
              { name: "title", label: "Holiday name", required: true },
            ]}
            label="Save holiday"
            onCancel={() => setHolidayOpen(false)}
            onSave={async (body) => {
              await send("/holidays", body, "PUT");
              setHolidayOpen(false);
              changed("Holiday saved.");
            }}
          />
        </HRDialog>
      )}
    </div>
  );
}
