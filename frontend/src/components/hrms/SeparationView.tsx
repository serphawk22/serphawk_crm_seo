"use client";

import { useMemo, useState } from "react";
import {
  CheckCircle2,
  ClipboardCheck,
  Clock,
  LogOut,
  Plus,
  RotateCcw,
  ShieldAlert,
  UserCheck,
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
  btnPrimary,
  btnSecondary,
  dateField,
  display,
  peopleOptions,
  reason,
  select,
  send,
  useHR,
  type MemberProps,
  type Row,
} from "./shared";

type EnrichedClearance = Row & {
  isMine: boolean;
  canAct: boolean;
  ownerName: string;
  employeeName: string;
};

export function Separation({ access, people, staff, revision, changed }: MemberProps) {
  const canSeeSeparations = access.hr || Boolean(access.employee_id);
  const cases = useHR<Row[]>(canSeeSeparations ? "/separations" : null, revision);
  const clearance = useHR<Row[]>("/clearance", revision);

  const [clearanceFilter, setClearanceFilter] = useState<"All" | "Pending" | "Complete" | "Mine">("All");
  const [startOpen, setStartOpen] = useState(false);
  const [decideCase, setDecideCase] = useState<Row | null>(null);
  const [assignCase, setAssignCase] = useState<Row | null>(null);
  const [completeCase, setCompleteCase] = useState<Row | null>(null);
  const [activeClearance, setActiveClearance] = useState<Row | null>(null);

  const empName = (id: unknown) =>
    people.find((p) => p.id === Number(id))?.name || `Employee #${id}`;

  const nextOwnerForCase = (row: Row) => {
    if (row.status === "Pending manager") {
      return row.employee_id === access.employee_id
        ? "Reporting manager"
        : access.manages_team
          ? "You (Manager)"
          : "Reporting manager";
    }
    if (row.status === "Pending HR") {
      return access.hr && row.employee_id !== access.employee_id ? "You (HR)" : "HR";
    }
    if (row.status === "Clearance") {
      return access.hr ? "Clearance owners & HR" : "Clearance owners";
    }
    return "Closed";
  };

  const enrichedClearance = useMemo<EnrichedClearance[]>(() => {
    const resolveStaff = (id: unknown) =>
      staff.find((s) => s.id === Number(id))?.name ||
      (Number(id) === access.user_id ? "You" : `User #${id}`);
    const resolveCaseEmployee = (caseId: unknown) => {
      const c = cases.data?.find((item) => item.id === Number(caseId));
      if (!c) return `Case #${caseId}`;
      return people.find((p) => p.id === Number(c.employee_id))?.name || `Employee #${c.employee_id}`;
    };
    return (clearance.data || []).map((row) => ({
      ...row,
      isMine: row.owner_id === access.user_id,
      canAct: access.hr || row.owner_id === access.user_id,
      ownerName: resolveStaff(row.owner_id),
      employeeName: resolveCaseEmployee(row.case_id),
    }));
  }, [clearance.data, cases.data, people, staff, access.user_id, access.hr]);

  const filteredClearance = useMemo(() => {
    return enrichedClearance.filter((row) => {
      if (clearanceFilter === "Pending") return !row.completed;
      if (clearanceFilter === "Complete") return Boolean(row.completed);
      if (clearanceFilter === "Mine") return row.isMine;
      return true;
    });
  }, [enrichedClearance, clearanceFilter]);

  const openCasesCount = (cases.data || []).filter((c) => !["Rejected", "Complete"].includes(String(c.status))).length;
  const clearanceStageCount = (cases.data || []).filter((c) => c.status === "Clearance").length;
  const openClearanceCount = enrichedClearance.filter((c) => !c.completed).length;
  const myClearanceCount = enrichedClearance.filter((c) => c.isMine && !c.completed).length;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {canSeeSeparations && (
          <>
            <StatTile label="Open cases" value={openCasesCount} icon={LogOut} tone="amber" />
            <StatTile label="In clearance" value={clearanceStageCount} icon={ShieldAlert} tone="indigo" />
          </>
        )}
        <StatTile label="Open clearance items" value={openClearanceCount} icon={Clock} tone={openClearanceCount ? "amber" : "emerald"} />
        <StatTile label="Assigned to you" value={myClearanceCount} icon={UserCheck} tone={myClearanceCount ? "indigo" : "slate"} />
      </div>

      {canSeeSeparations && (
        <HRCard
          title="Separation and notice"
          subtitle="Manage resignations, approvals, clearance assignment, and final exit completion"
          icon={LogOut}
          tone="amber"
          right={
            <button type="button" className={btnPrimary} onClick={() => setStartOpen(true)}>
              <Plus className="h-3.5 w-3.5" />
              <span>Start separation</span>
            </button>
          }
        >
          {cases.error && <Notice kind="error">{cases.error}</Notice>}
          {cases.loading && <LoadingSkeleton rows={3} />}
          {!cases.loading && !cases.error && (
            <DataTable
              rows={cases.data}
              columns={[
                {
                  key: "employee",
                  header: "Employee",
                  render: (row) => (
                    <div>
                      <p className="font-semibold text-slate-900 dark:text-white">
                        {empName(row.employee_id)}
                      </p>
                      <p className="text-[11px] text-slate-500 dark:text-zinc-400">
                        {String(row.kind)} · Submitted {display(row.submitted_on)}
                      </p>
                    </div>
                  ),
                },
                {
                  key: "last_day",
                  header: "Last working day",
                  render: (row) => (
                    <span className="tabular-nums font-medium">{display(row.last_day)}</span>
                  ),
                },
                {
                  key: "owner",
                  header: "Next step owner",
                  render: (row) => nextOwnerForCase(row),
                },
                {
                  key: "status",
                  header: "Status",
                  render: (row) => <StatusBadge status={String(row.status)} />,
                },
                {
                  key: "exit",
                  header: "Exit & rehire",
                  render: (row) =>
                    row.exit_date ? (
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="tabular-nums">{display(row.exit_date)}</span>
                        {row.rehire_eligible != null && (
                          <StatusBadge status={Boolean(row.rehire_eligible)} />
                        )}
                      </div>
                    ) : (
                      "—"
                    ),
                },
                { key: "reason", header: "Reason", render: (row) => display(row.reason) },
              ]}
              actions={(row) => {
                if (row.employee_id === access.employee_id) return null;
                if (row.status === "Clearance" && access.hr) {
                  return (
                    <div className="flex flex-wrap items-center justify-end gap-1.5">
                      <button
                        type="button"
                        className={btnSecondary}
                        onClick={() => setAssignCase(row)}
                      >
                        <Plus className="h-3.5 w-3.5" /> Assign clearance
                      </button>
                      <button
                        type="button"
                        className={btnPrimary}
                        onClick={() => setCompleteCase(row)}
                      >
                        Record exit
                      </button>
                    </div>
                  );
                }
                const canDecide =
                  row.status === "Pending HR"
                    ? access.hr
                    : row.status === "Pending manager" && access.manages_team;
                return canDecide ? (
                  <button
                    type="button"
                    className={btnPrimary}
                    onClick={() => setDecideCase(row)}
                  >
                    Review
                  </button>
                ) : null;
              }}
              empty={
                <EmptyState
                  icon={LogOut}
                  title="No separation cases"
                  description="Resignations and HR-initiated separations will appear here."
                />
              }
            />
          )}
        </HRCard>
      )}

      {/* Clearance Checklist */}
      <HRCard
        title="Clearance checklist"
        subtitle="Department handovers, asset returns, and access revocation items"
        icon={ClipboardCheck}
        tone="indigo"
      >
        <div className="mb-4 flex flex-wrap items-center gap-1.5">
          {(
            [
              ["All", "All"],
              ["Pending", "Pending"],
              ["Complete", "Completed"],
              ["Mine", "Assigned to me"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setClearanceFilter(key)}
              className={`rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                clearanceFilter === key
                  ? "bg-indigo-600 text-white shadow-2xs"
                  : "bg-slate-100 dark:bg-zinc-800 text-slate-600 dark:text-zinc-300 hover:bg-slate-200 dark:hover:bg-zinc-700"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {clearance.error && <Notice kind="error">{clearance.error}</Notice>}
        {clearance.loading && <LoadingSkeleton rows={3} />}
        {!clearance.loading && !clearance.error && (
          <DataTable
            rows={filteredClearance}
            columns={[
              {
                key: "title",
                header: "Clearance item",
                render: (row) => (
                  <div>
                    <p className="font-semibold text-slate-900 dark:text-white">
                      {String(row.title)}
                    </p>
                    <p className="text-[11px] text-slate-500 dark:text-zinc-400">
                      {String(row.category)}
                      {canSeeSeparations ? ` · ${row.employeeName}` : ""}
                    </p>
                  </div>
                ),
              },
              {
                key: "owner",
                header: "Owner",
                render: (row) => (
                  <div className="flex items-center gap-1.5">
                    <span>{row.ownerName}</span>
                    {row.isMine && (
                      <span className="rounded-full bg-indigo-500/10 px-1.5 py-0.2 text-[10px] font-bold text-indigo-700 dark:text-indigo-300">
                        You
                      </span>
                    )}
                  </div>
                ),
              },
              { key: "due_on", header: "Due date", render: (row) => display(row.due_on) },
              {
                key: "status",
                header: "Status",
                render: (row) => (
                  <StatusBadge status={row.completed ? "Complete" : "Pending"} />
                ),
              },
              { key: "notes", header: "Remarks", render: (row) => display(row.notes) },
            ]}
            actions={(row) =>
              row.canAct ? (
                <button
                  type="button"
                  className={row.completed ? btnSecondary : btnPrimary}
                  onClick={() => setActiveClearance(row)}
                >
                  {row.completed ? (
                    <>
                      <RotateCcw className="h-3.5 w-3.5" /> Reopen
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="h-3.5 w-3.5" /> Complete
                    </>
                  )}
                </button>
              ) : null
            }
            empty={
              <EmptyState
                icon={ClipboardCheck}
                title="No clearance tasks"
                description="Clearance checklist items assigned to you or active separation cases will appear here."
              />
            }
          />
        )}
      </HRCard>

      {/* Start Separation Dialog */}
      {canSeeSeparations && (
        <HRDialog
          open={startOpen}
          onClose={() => setStartOpen(false)}
          title="Start separation"
          description="Submit a resignation or HR-initiated separation request."
        >
          <HRForm
            values={{ employee_id: access.employee_id, kind: "Resignation" }}
            fields={[
              select(
                "employee_id",
                "Employee",
                peopleOptions(
                  access.hr
                    ? people
                    : people.filter((person) => person.id === access.employee_id),
                ),
              ),
              dateField("last_day", "Proposed last working day"),
              select(
                "kind",
                "Type",
                access.hr ? ["Resignation", "Separation"] : ["Resignation"],
              ),
              reason,
            ]}
            label="Submit separation"
            onCancel={() => setStartOpen(false)}
            onSave={async (body) => {
              await send("/separations", {
                ...body,
                employee_id: Number(body.employee_id),
              });
              setStartOpen(false);
              changed("Separation request submitted.");
            }}
          />
        </HRDialog>
      )}

      {/* Review Separation Dialog */}
      <HRDialog
        open={Boolean(decideCase)}
        onClose={() => setDecideCase(null)}
        title="Review separation request"
        description={
          decideCase
            ? `${empName(decideCase.employee_id)} · Proposed last day ${display(decideCase.last_day)}`
            : ""
        }
      >
        {decideCase && (
          <HRForm
            fields={[
              select("action", "Decision", ["Approve", "Reject"]),
              {
                name: "notes",
                label: "Decision notes",
                type: "textarea",
                help: "Required when rejecting a separation.",
              },
            ]}
            label="Save decision"
            onCancel={() => setDecideCase(null)}
            validate={(body) => {
              if (body.action === "Reject" && !String(body.notes || "").trim()) {
                return { notes: "Enter a rejection reason." };
              }
              return null;
            }}
            onSave={async (body) => {
              await send("/separations/" + decideCase.id + "/decision", body);
              setDecideCase(null);
              changed("Separation decision saved.");
            }}
          />
        )}
      </HRDialog>

      {/* Assign Clearance Dialog */}
      <HRDialog
        open={Boolean(assignCase)}
        onClose={() => setAssignCase(null)}
        title="Assign clearance task"
        description={
          assignCase
            ? `Assign a clearance checklist item for ${empName(assignCase.employee_id)}. Include at least one "Access revocation" item before exit.`
            : ""
        }
      >
        {assignCase && (
          <HRForm
            fields={[
              select("owner_id", "Task owner", peopleOptions(staff)),
              select("category", "Category", [
                "HR",
                "IT",
                "Finance",
                "Admin",
                "Handover",
                "Asset return",
                "Access revocation",
                "Documents",
              ]),
              { name: "title", label: "Task title", required: true, fullWidth: true },
              dateField("due_on", "Due date"),
            ]}
            label="Assign clearance"
            onCancel={() => setAssignCase(null)}
            onSave={async (body) => {
              await send("/separations/" + assignCase.id + "/clearance", {
                ...body,
                owner_id: Number(body.owner_id),
              });
              setAssignCase(null);
              changed("Clearance item assigned.");
            }}
          />
        )}
      </HRDialog>

      {/* Record Final Exit Dialog */}
      <HRDialog
        open={Boolean(completeCase)}
        onClose={() => setCompleteCase(null)}
        title="Record final exit"
        description={
          completeCase
            ? `Complete separation for ${empName(completeCase.employee_id)}. All clearance items (including Access revocation) must be completed first.`
            : ""
        }
      >
        {completeCase && (
          <div className="space-y-4">
            <Notice kind="warning">
              Recording final exit marks the employee as <strong>Exited</strong> and revokes self-service HRMS access.
            </Notice>
            <HRForm
              values={{ exit_date: String(completeCase.last_day) }}
              fields={[
                dateField("exit_date", "Exit date"),
                select("rehire_eligible", "Rehire eligible", ["Yes", "No"]),
                { name: "exit_interview", label: "Exit interview notes", type: "textarea" },
                { name: "final_settlement", label: "Final settlement inputs", type: "textarea" },
              ]}
              label="Complete separation"
              onCancel={() => setCompleteCase(null)}
              onSave={async (body) => {
                await send("/separations/" + completeCase.id + "/decision", {
                  ...body,
                  action: "Complete",
                  rehire_eligible: body.rehire_eligible === "Yes",
                });
                setCompleteCase(null);
                changed("Separation completed and exit recorded.");
              }}
            />
          </div>
        )}
      </HRDialog>

      {/* Complete / Reopen Clearance Item */}
      <HRDialog
        open={Boolean(activeClearance)}
        onClose={() => setActiveClearance(null)}
        title={activeClearance?.completed ? "Reopen clearance item" : "Complete clearance item"}
        description={activeClearance ? String(activeClearance.title) : ""}
      >
        {activeClearance && (
          <HRForm
            values={{ notes: String(activeClearance.notes || "") }}
            fields={[{ name: "notes", label: "Remarks", type: "textarea" }]}
            label={activeClearance.completed ? "Reopen clearance" : "Complete clearance"}
            onCancel={() => setActiveClearance(null)}
            onSave={async (body) => {
              await send(
                "/clearance/" + activeClearance.id,
                { ...body, completed: !activeClearance.completed },
                "PATCH",
              );
              setActiveClearance(null);
              changed(
                activeClearance.completed
                  ? "Clearance item reopened."
                  : "Clearance item completed.",
              );
            }}
          />
        )}
      </HRDialog>
    </div>
  );
}
