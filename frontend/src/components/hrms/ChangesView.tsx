"use client";

import { useMemo, useState } from "react";
import { CheckCircle2, Clock, GitPullRequest, PlayCircle, XCircle } from "lucide-react";
import {
  DataTable,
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
  display,
  label,
  select,
  send,
  subCardCls,
  useHR,
  type MemberProps,
  type Row,
} from "./shared";

type EnrichedChange = Row & { canDecide: boolean; canApply: boolean; nextStepOwner: string };

export function ChangeQueue({ access, people, staff, units, revision, changed }: MemberProps) {
  const queue = useHR<Row[]>("/changes", revision);
  const [filter, setFilter] = useState<string>("All");
  const [reviewRow, setReviewRow] = useState<Row | null>(null);

  const empName = (id: unknown) => {
    const p = people.find((item) => item.id === Number(id));
    return p ? `${p.name} (${p.employee_code})` : `Employee #${id}`;
  };
  const staffName = (id: unknown) =>
    staff.find((s) => s.id === Number(id))?.name ||
    (Number(id) === access.user_id ? "You" : `User #${id}`);

  const formatDiff = (obj: unknown) => {
    if (!obj || typeof obj !== "object") return "—";
    return Object.entries(obj as Record<string, unknown>)
      .map(([k, v]) => {
        let resolved = display(v);
        if (k.endsWith("_id") && k !== "manager_id" && k !== "account_id" && v != null) {
          resolved = units.find((u) => u.id === Number(v))?.name || resolved;
        } else if (k === "manager_id" && v != null) {
          resolved = people.find((p) => p.id === Number(v))?.name || resolved;
        } else if (k === "account_id" && v != null) {
          resolved = staffName(v);
        }
        return `${label(k.replace(/_id$/, ""))}: ${resolved}`;
      })
      .join(" · ");
  };

  const enriched = useMemo<EnrichedChange[]>(() => {
    const resolveStaff = (id: unknown) =>
      staff.find((s) => s.id === Number(id))?.name ||
      (Number(id) === access.user_id ? "You" : `User #${id}`);
    return (queue.data || []).map((row) => {
      const approvers = Array.isArray(row.approvers) ? (row.approvers as number[]) : [];
      const step = Number(row.approval_step || 0);
      const currentApprover = approvers[step] ?? null;
      const canDecide = row.status === "Pending" && currentApprover === access.user_id;
      const canApply = row.status === "Approved" && access.hr;
      const nextStepOwner =
        row.status === "Pending"
          ? currentApprover
            ? `${resolveStaff(currentApprover)} (Step ${step + 1}/${approvers.length})`
            : "Approver"
          : row.status === "Approved"
            ? "HR (Ready to apply)"
            : "Closed";
      return { ...row, canDecide, canApply, nextStepOwner };
    });
  }, [queue.data, access.user_id, access.hr, staff]);

  const filtered = useMemo(() => {
    if (filter === "All") return enriched;
    if (filter === "Needs decision") return enriched.filter((r) => r.canDecide);
    if (filter === "Ready to apply") return enriched.filter((r) => r.canApply);
    return enriched.filter((r) => r.status === filter);
  }, [enriched, filter]);

  const pendingCount = enriched.filter((r) => r.status === "Pending").length;
  const myDecisionCount = enriched.filter((r) => r.canDecide).length;
  const readyApplyCount = enriched.filter((r) => r.status === "Approved").length;
  const appliedCount = enriched.filter((r) => r.status === "Applied").length;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatTile label="Pending approval" value={pendingCount} icon={Clock} tone="amber" />
        <StatTile
          label="Needs your decision"
          value={myDecisionCount}
          icon={GitPullRequest}
          tone={myDecisionCount > 0 ? "indigo" : "slate"}
          onClick={() => setFilter(filter === "Needs decision" ? "All" : "Needs decision")}
        />
        <StatTile
          label="Approved to apply"
          value={readyApplyCount}
          icon={PlayCircle}
          tone="blue"
          onClick={() => setFilter(filter === "Approved" ? "All" : "Approved")}
        />
        <StatTile
          label="Applied"
          value={appliedCount}
          icon={CheckCircle2}
          tone="emerald"
          onClick={() => setFilter(filter === "Applied" ? "All" : "Applied")}
        />
      </div>

      <HRCard
        title="Employee change approvals"
        subtitle="Review profile updates, promotions, transfers, and apply effective-dated changes"
        icon={GitPullRequest}
        tone="indigo"
      >
        <div className="mb-4 flex flex-wrap items-center gap-1.5">
          {[
            "All",
            "Needs decision",
            "Ready to apply",
            "Pending",
            "Approved",
            "Applied",
            "Rejected",
          ].map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setFilter(st)}
              className={`rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                filter === st
                  ? "bg-indigo-600 text-white shadow-2xs"
                  : "bg-slate-100 dark:bg-zinc-800 text-slate-600 dark:text-zinc-300 hover:bg-slate-200 dark:hover:bg-zinc-700"
              }`}
            >
              {st}
            </button>
          ))}
        </div>

        {queue.error && <Notice kind="error">{queue.error}</Notice>}
        {queue.loading && <LoadingSkeleton rows={3} />}

        {!queue.loading && !queue.error && (
          <DataTable
            rows={filtered}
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
                      {String(row.kind)} · Effective {display(row.effective_on)}
                    </p>
                  </div>
                ),
              },
              {
                key: "diff",
                header: "Change summary",
                render: (row) => (
                  <div className="space-y-0.5 text-xs">
                    <p className="text-slate-500 dark:text-zinc-400">
                      From: {formatDiff(row.previous)}
                    </p>
                    <p className="font-semibold text-slate-900 dark:text-white">
                      To: {formatDiff(row.proposed)}
                    </p>
                  </div>
                ),
              },
              {
                key: "owner",
                header: "Next step owner",
                render: (row) => (
                  <span className={row.canDecide ? "font-semibold text-indigo-600 dark:text-indigo-400" : ""}>
                    {row.nextStepOwner}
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
              if (row.canApply) {
                return (
                  <Run
                    title="Apply change"
                    variant="primary"
                    confirmTitle="Apply effective-dated change"
                    confirmDescription={`Apply this approved ${String(row.kind).toLowerCase()} to ${empName(row.employee_id)}?`}
                    changed={() => changed("Employee change applied.")}
                    action={() => send("/changes/" + row.id + "/apply", {})}
                  />
                );
              }
              if (row.canDecide) {
                return (
                  <button
                    type="button"
                    className={btnPrimary}
                    onClick={() => setReviewRow(row)}
                  >
                    Review
                  </button>
                );
              }
              return null;
            }}
            empty={
              <EmptyState
                icon={XCircle}
                title="No change requests in this view"
                description="Profile and employment change requests submitted from an employee profile will appear here."
              />
            }
          />
        )}
      </HRCard>

      <HRDialog
        open={Boolean(reviewRow)}
        onClose={() => setReviewRow(null)}
        title="Review employee change request"
        description={reviewRow ? `${empName(reviewRow.employee_id)} · ${String(reviewRow.kind)}` : ""}
      >
        {reviewRow && (
          <div className="space-y-4">
            <div className={`${subCardCls} p-3 space-y-1 text-xs`}>
              <p className="text-slate-500 dark:text-zinc-400">
                Previous: {formatDiff(reviewRow.previous)}
              </p>
              <p className="font-semibold text-slate-900 dark:text-white">
                Proposed: {formatDiff(reviewRow.proposed)}
              </p>
              <p className="text-slate-600 dark:text-zinc-300">
                Effective on: {display(reviewRow.effective_on)} · Reason: {display(reviewRow.reason)}
              </p>
            </div>
            <HRForm
              fields={[
                select("decision", "Decision", ["Approve", "Reject"]),
                {
                  name: "remarks",
                  label: "Remarks",
                  type: "textarea",
                  help: "Required when rejecting a request.",
                },
              ]}
              label="Save decision"
              onCancel={() => setReviewRow(null)}
              validate={(body) => {
                if (body.decision === "Reject" && !String(body.remarks || "").trim()) {
                  return { remarks: "Enter a rejection reason." };
                }
                return null;
              }}
              onSave={async (body) => {
                await send("/changes/" + reviewRow.id + "/decision", body);
                setReviewRow(null);
                changed("Change decision saved.");
              }}
            />
          </div>
        )}
      </HRDialog>
    </div>
  );
}
