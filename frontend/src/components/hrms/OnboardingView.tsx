"use client";

import { useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Plus,
  RotateCcw,
  Search,
  UserCheck,
  X,
} from "lucide-react";
import {
  DataTable,
  EmptyState,
  HRCard,
  HRDialog,
  HRForm,
  LoadingSkeleton,
  Notice,
  StatTile,
  StatusBadge,
  btnGhost,
  btnPrimary,
  btnSecondary,
  dateField,
  display,
  filterSelectCls,
  inputCls,
  localDay,
  numericId,
  peopleOptions,
  select,
  send,
  subCardCls,
  useHR,
  type MemberProps,
  type Row,
} from "./shared";

type EnrichedOnboarding = Row & {
  completed: boolean;
  overdue: boolean;
  status: string;
  employeeName: string;
  ownerName: string;
  isMine: boolean;
  canAct: boolean;
};

export function Onboarding({ access, staff, people, revision, changed }: MemberProps) {
  const searchParams = useSearchParams();
  const initialEmp = numericId(searchParams.get("employee_id"));

  const tasks = useHR<Row[]>("/onboarding", revision);
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<"All" | "Pending" | "Overdue" | "Complete">("All");
  const [employeeFilter, setEmployeeFilter] = useState<string>(initialEmp ? String(initialEmp) : "All");
  const [mineOnly, setMineOnly] = useState(false);
  const [assignOpen, setAssignOpen] = useState(false);
  const [activeTask, setActiveTask] = useState<Row | null>(null);

  const todayStr = localDay(new Date());

  const enriched = useMemo<EnrichedOnboarding[]>(() => {
    return (tasks.data || []).map((row) => {
      const completed = Boolean(row.completed_at);
      const due = String(row.due_on || "");
      const overdue = !completed && Boolean(due) && due < todayStr;
      const status = completed ? "Complete" : overdue ? "Overdue" : "Pending";
      const employeeName =
        people.find((e) => e.id === row.employee_id)?.name || `Employee #${row.employee_id}`;
      const ownerName =
        staff.find((m) => m.id === row.owner_id)?.name ||
        (row.owner_id === access.user_id ? "You" : `User #${row.owner_id}`);
      return {
        ...row,
        completed,
        overdue,
        status,
        employeeName,
        ownerName,
        isMine: row.owner_id === access.user_id,
        canAct: access.hr || row.owner_id === access.user_id,
      };
    });
  }, [tasks.data, people, staff, access.user_id, access.hr, todayStr]);

  const progressByEmployee = useMemo(() => {
    const map = new Map<number, { id: number; name: string; done: number; total: number; overdue: number }>();
    for (const row of enriched) {
      const id = Number(row.employee_id);
      const entry = map.get(id) || { id, name: row.employeeName, done: 0, total: 0, overdue: 0 };
      entry.total += 1;
      if (row.completed) entry.done += 1;
      if (row.overdue) entry.overdue += 1;
      map.set(id, entry);
    }
    return Array.from(map.values());
  }, [enriched]);

  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return enriched.filter((row) => {
      if (statusFilter !== "All" && row.status !== statusFilter) return false;
      if (employeeFilter !== "All" && String(row.employee_id) !== employeeFilter) return false;
      if (mineOnly && !row.isMine) return false;
      if (!q) return true;
      return [row.title, row.kind, row.employeeName, row.ownerName, row.remarks]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(q);
    });
  }, [enriched, statusFilter, employeeFilter, mineOnly, searchQuery]);

  const totalCount = enriched.length;
  const completedCount = enriched.filter((r) => r.completed).length;
  const overdueCount = enriched.filter((r) => r.overdue).length;
  const pendingCount = totalCount - completedCount;
  const completionPct = totalCount ? Math.round((completedCount / totalCount) * 100) : 0;
  const hasFilters = Boolean(
    searchQuery || statusFilter !== "All" || employeeFilter !== "All" || mineOnly,
  );

  return (
    <div className="space-y-4">
      {/* Progress Summary Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatTile
          label="Total checklist items"
          value={totalCount}
          sub={`${completionPct}% complete`}
          icon={ClipboardCheck}
          tone="indigo"
        />
        <StatTile
          label="Pending"
          value={pendingCount}
          sub="Awaiting completion"
          icon={Clock}
          tone="amber"
          onClick={() => setStatusFilter(statusFilter === "Pending" ? "All" : "Pending")}
        />
        <StatTile
          label="Overdue"
          value={overdueCount}
          sub={overdueCount ? "Needs immediate follow-up" : "On schedule"}
          icon={AlertTriangle}
          tone={overdueCount ? "rose" : "emerald"}
          onClick={() => setStatusFilter(statusFilter === "Overdue" ? "All" : "Overdue")}
        />
        <StatTile
          label="Completed"
          value={completedCount}
          icon={CheckCircle2}
          tone="emerald"
          onClick={() => setStatusFilter(statusFilter === "Complete" ? "All" : "Complete")}
        />
      </div>

      {/* Per-Employee Progress Strip */}
      {progressByEmployee.length > 0 && (
        <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
          {progressByEmployee.map((item) => {
            const pct = Math.round((item.done / item.total) * 100);
            const selected = employeeFilter === String(item.id);
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setEmployeeFilter(selected ? "All" : String(item.id))}
                className={`${subCardCls} p-3 text-left transition-all cursor-pointer ${
                  selected
                    ? "border-indigo-500 ring-2 ring-indigo-500/20"
                    : "hover:border-indigo-400/60"
                }`}
              >
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="font-semibold text-slate-900 dark:text-white truncate">
                    {item.name}
                  </span>
                  <span className="shrink-0 font-bold text-slate-700 dark:text-zinc-200 tabular-nums">
                    {item.done}/{item.total}
                  </span>
                </div>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-zinc-800">
                  <div
                    className={`h-full rounded-full ${
                      item.overdue > 0 ? "bg-rose-500" : pct === 100 ? "bg-emerald-500" : "bg-indigo-500"
                    }`}
                    style={{ width: `${Math.max(pct, 4)}%` }}
                  />
                </div>
                <p className="mt-1.5 text-[11px] text-slate-500 dark:text-zinc-400">
                  {item.overdue > 0
                    ? `${item.overdue} overdue`
                    : pct === 100
                      ? "All items complete"
                      : `${pct}% complete`}
                </p>
              </button>
            );
          })}
        </div>
      )}

      <HRCard
        title="Onboarding checklist"
        subtitle="Track new-hire tasks, next-step owners, due dates, and verification remarks"
        icon={ClipboardCheck}
        tone="indigo"
        badge={
          <span className="rounded-full bg-slate-100 dark:bg-zinc-800 px-2 py-0.5 text-[11px] font-semibold text-slate-600 dark:text-zinc-300">
            {filtered.length} items
          </span>
        }
        right={
          access.hr && (
            <button type="button" className={btnPrimary} onClick={() => setAssignOpen(true)}>
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Assign item</span>
            </button>
          )
        }
      >
        {/* Filter Toolbar */}
        <div className="mb-4 flex flex-wrap items-center gap-2.5">
          <div className="relative w-full sm:w-64">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              id="hrms-onboarding-search"
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search task, employee, or owner…"
              className={inputCls + " pl-8"}
            />
          </div>

          <div className="flex items-center gap-1 flex-wrap">
            {(["All", "Pending", "Overdue", "Complete"] as const).map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setStatusFilter(st)}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                  statusFilter === st
                    ? "bg-indigo-600 text-white shadow-2xs"
                    : "bg-slate-100 dark:bg-zinc-800 text-slate-600 dark:text-zinc-300 hover:bg-slate-200 dark:hover:bg-zinc-700"
                }`}
              >
                {st}
              </button>
            ))}
          </div>

          {people.length > 0 && (
            <>
              <label htmlFor="hrms-onboarding-employee" className="sr-only">
                Filter by employee
              </label>
              <select
                id="hrms-onboarding-employee"
                value={employeeFilter}
                onChange={(e) => setEmployeeFilter(e.target.value)}
                className={filterSelectCls}
              >
                <option value="All">All employees</option>
                {people.map((p) => (
                  <option key={p.id} value={String(p.id)}>
                    {p.name}
                  </option>
                ))}
              </select>
            </>
          )}

          <button
            type="button"
            onClick={() => setMineOnly((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
              mineOnly
                ? "border-indigo-500 bg-indigo-50 dark:bg-indigo-950/40 text-indigo-700 dark:text-indigo-300"
                : "border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-zinc-900 text-slate-600 dark:text-zinc-300 hover:bg-slate-100 dark:hover:bg-zinc-800"
            }`}
          >
            <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Assigned to me</span>
          </button>

          {hasFilters && (
            <button
              type="button"
              className={btnGhost + " text-rose-600 dark:text-rose-400"}
              onClick={() => {
                setSearchQuery("");
                setStatusFilter("All");
                setEmployeeFilter("All");
                setMineOnly(false);
              }}
            >
              <X className="h-3.5 w-3.5" />
              <span>Reset</span>
            </button>
          )}
        </div>

        {tasks.error && <Notice kind="error">{tasks.error}</Notice>}
        {tasks.loading && <LoadingSkeleton rows={4} />}

        {!tasks.loading && !tasks.error && (
          <DataTable
            rows={filtered}
            columns={[
              {
                key: "title",
                header: "Task",
                render: (row) => (
                  <div className="min-w-0">
                    <p className="font-semibold text-slate-900 dark:text-white">
                      {String(row.title)}
                    </p>
                    <p className="mt-0.5 text-[11px] text-slate-500 dark:text-zinc-400">
                      {String(row.kind)}
                    </p>
                  </div>
                ),
              },
              {
                key: "employee",
                header: "Employee",
                render: (row) => (
                  <span className="font-medium text-slate-800 dark:text-zinc-200">
                    {row.employeeName}
                  </span>
                ),
              },
              {
                key: "owner",
                header: "Next step owner",
                render: (row) => (
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="text-slate-700 dark:text-zinc-200">{row.ownerName}</span>
                    {row.isMine && (
                      <span className="rounded-full bg-indigo-500/10 px-1.5 py-0.2 text-[10px] font-bold text-indigo-700 dark:text-indigo-300">
                        You
                      </span>
                    )}
                  </div>
                ),
              },
              {
                key: "due_on",
                header: "Due date",
                render: (row) => (
                  <span
                    className={`tabular-nums ${
                      row.overdue
                        ? "font-semibold text-rose-600 dark:text-rose-400"
                        : "text-slate-600 dark:text-zinc-300"
                    }`}
                  >
                    {display(row.due_on)}
                  </span>
                ),
              },
              {
                key: "status",
                header: "Status",
                render: (row) => <StatusBadge status={row.status} />,
              },
              {
                key: "remarks",
                header: "Remarks",
                render: (row) => (
                  <span className="text-slate-500 dark:text-zinc-400">
                    {display(row.remarks)}
                  </span>
                ),
              },
            ]}
            actions={(row) =>
              row.canAct ? (
                <button
                  type="button"
                  className={row.completed ? btnSecondary : btnPrimary}
                  onClick={() => setActiveTask(row)}
                >
                  {row.completed ? (
                    <>
                      <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Reopen</span>
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Complete</span>
                    </>
                  )}
                </button>
              ) : (
                <span className="text-[11px] text-slate-400 dark:text-zinc-500">
                  Owned by {row.ownerName}
                </span>
              )
            }
            empty={
              <EmptyState
                icon={ClipboardCheck}
                title={hasFilters ? "No matching onboarding items" : "No onboarding tasks yet"}
                description={
                  hasFilters
                    ? "Adjust your filters to see other onboarding items."
                    : access.hr
                      ? "Assign induction, policy acknowledgement, or verification tasks to get new hires started."
                      : "Onboarding items assigned to you or your team will appear here."
                }
                action={
                  hasFilters ? (
                    <button
                      type="button"
                      className={btnSecondary}
                      onClick={() => {
                        setSearchQuery("");
                        setStatusFilter("All");
                        setEmployeeFilter("All");
                        setMineOnly(false);
                      }}
                    >
                      Clear filters
                    </button>
                  ) : access.hr ? (
                    <button type="button" className={btnPrimary} onClick={() => setAssignOpen(true)}>
                      <Plus className="h-3.5 w-3.5" /> Assign onboarding item
                    </button>
                  ) : undefined
                }
              />
            }
          />
        )}
      </HRCard>

      {/* Assign Onboarding Item Dialog */}
      {access.hr && (
        <HRDialog
          open={assignOpen}
          onClose={() => setAssignOpen(false)}
          title="Assign onboarding item"
          description="Assign a checklist task, verification, induction, or policy acknowledgement."
        >
          <HRForm
            fields={[
              select("employee_id", "Employee", peopleOptions(people)),
              select("owner_id", "Task owner", peopleOptions(staff)),
              { name: "title", label: "Task title", required: true, fullWidth: true },
              select("kind", "Type", [
                "Task",
                "Verification",
                "Induction",
                "Policy acknowledgement",
              ]),
              dateField("due_on", "Due date"),
            ]}
            values={employeeFilter !== "All" ? { employee_id: Number(employeeFilter) } : undefined}
            label="Assign task"
            onCancel={() => setAssignOpen(false)}
            onSave={async (body) => {
              await send("/employees/" + body.employee_id + "/onboarding", {
                ...body,
                owner_id: Number(body.owner_id),
              });
              setAssignOpen(false);
              changed("Onboarding item assigned.");
            }}
          />
        </HRDialog>
      )}

      {/* Complete / Reopen Confirmation Dialog */}
      <HRDialog
        open={Boolean(activeTask)}
        onClose={() => setActiveTask(null)}
        title={activeTask?.completed_at ? "Reopen onboarding item" : "Complete onboarding item"}
        description={
          activeTask
            ? `${String(activeTask.title)} · ${String(activeTask.employeeName || "")}`
            : ""
        }
      >
        {activeTask && (
          <HRForm
            fields={[
              {
                name: "remarks",
                label: "Remarks",
                type: "textarea",
                placeholder: "Add verification notes or handoff comments (optional)",
              },
            ]}
            values={{ remarks: String(activeTask.remarks || "") }}
            label={activeTask.completed_at ? "Confirm reopen" : "Mark complete"}
            onCancel={() => setActiveTask(null)}
            onSave={async (body) => {
              await send(
                "/onboarding/" + activeTask.id,
                { ...body, completed: !activeTask.completed_at },
                "PATCH",
              );
              setActiveTask(null);
              changed(
                activeTask.completed_at
                  ? "Onboarding item reopened."
                  : "Onboarding item completed.",
              );
            }}
          />
        )}
      </HRDialog>
    </div>
  );
}
