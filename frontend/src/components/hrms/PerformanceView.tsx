"use client";

import { useMemo, useState } from "react";
import { Award, CheckCircle2, Clock, Plus, Target, Trash2 } from "lucide-react";
import Drawer from "@/components/Drawer";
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
  send,
  subCardCls,
  useAction,
  useHR,
  type Input,
  type MemberProps,
  type Row,
} from "./shared";

type GoalDraft = { title: string; target: string; progress: number };

const STAGES = ["Goals", "Self submitted", "Manager submitted", "Moderated", "Acknowledged"];

export function Performance({ access, people, revision, changed }: MemberProps) {
  const cycles = useHR<(Row & { name: string; competencies: string[] })[]>(
    "/performance/cycles",
    revision,
  );
  const reviews = useHR<Row[]>("/performance/reviews", revision);

  const [cycleFilter, setCycleFilter] = useState("All");
  const [statusFilter, setStatusFilter] = useState("All");
  const [cycleOpen, setCycleOpen] = useState(false);
  const [goalsOpen, setGoalsOpen] = useState(false);
  const [goalEmployeeId, setGoalEmployeeId] = useState<string>(
    access.employee_id ? String(access.employee_id) : "",
  );
  const [goalCycleId, setGoalCycleId] = useState<string>("");
  const [goalRows, setGoalRows] = useState<GoalDraft[]>([
    { title: "", target: "", progress: 0 },
  ]);
  const [goalError, setGoalError] = useState("");
  const { run: runGoals, busy: savingGoals, problem: goalsProblem } = useAction();

  const [openReviewId, setOpenReviewId] = useState<number | null>(null);

  const empName = (id: unknown) =>
    people.find((p) => p.id === Number(id))?.name || `Employee #${id}`;
  const cycleObj = (id: unknown) =>
    cycles.data?.find((c) => c.id === Number(id));

  const nextActionFor = (row: Row) => {
    const own = row.employee_id === access.employee_id;
    if (row.status === "Goals") {
      return own
        ? { action: "Self assessment", owner: "You (Employee)", canAct: true }
        : { action: null, owner: empName(row.employee_id), canAct: false };
    }
    if (row.status === "Self submitted") {
      return !own
        ? { action: "Manager assessment", owner: "You (Reviewer)", canAct: true }
        : { action: null, owner: "Reporting manager / HR", canAct: false };
    }
    if (row.status === "Manager submitted") {
      return access.hr && !own
        ? { action: "Moderate", owner: "You (HR)", canAct: true }
        : { action: null, owner: "HR moderation", canAct: false };
    }
    if (row.status === "Moderated") {
      return own
        ? { action: "Acknowledge", owner: "You (Employee)", canAct: true }
        : { action: null, owner: empName(row.employee_id), canAct: false };
    }
    return { action: null, owner: "Completed", canAct: false };
  };

  const filtered = useMemo(() => {
    return (reviews.data || []).filter((r) => {
      if (cycleFilter !== "All" && String(r.cycle_id) !== cycleFilter) return false;
      if (statusFilter !== "All" && r.status !== statusFilter) return false;
      return true;
    });
  }, [reviews.data, cycleFilter, statusFilter]);

  const activeReview = useMemo(
    () => (reviews.data || []).find((r) => r.id === openReviewId) || null,
    [reviews.data, openReviewId],
  );

  const myActionCount = (reviews.data || []).filter((r) => nextActionFor(r).canAct).length;
  const acknowledgedCount = (reviews.data || []).filter((r) => r.status === "Acknowledged").length;

  const openGoalEditor = (row?: Row) => {
    if (row) {
      setGoalEmployeeId(String(row.employee_id));
      setGoalCycleId(String(row.cycle_id));
      const existing = Array.isArray(row.goals)
        ? row.goals.map((g: { title?: string; target?: string; progress?: number }) => ({
            title: String(g.title || ""),
            target: String(g.target || ""),
            progress: Number(g.progress || 0),
          }))
        : [{ title: "", target: "", progress: 0 }];
      setGoalRows(existing.length ? existing : [{ title: "", target: "", progress: 0 }]);
    } else {
      setGoalEmployeeId(access.employee_id ? String(access.employee_id) : people[0]?.id ? String(people[0].id) : "");
      setGoalCycleId(cycles.data?.[0]?.id ? String(cycles.data[0].id) : "");
      setGoalRows([{ title: "", target: "", progress: 0 }]);
    }
    setGoalError("");
    setGoalsOpen(true);
  };

  const renderAssessment = (title: string, data: unknown) => {
    if (!data || typeof data !== "object" || !Object.keys(data).length) return null;
    const obj = data as Record<string, unknown>;
    const comp = obj.competencies as Record<string, number> | undefined;
    return (
      <div className={`${subCardCls} p-3.5 space-y-2 text-xs`}>
        <div className="flex items-center justify-between">
          <h4 className="font-bold text-slate-900 dark:text-white">{title}</h4>
          {obj.rating != null && (
            <span className="rounded-full bg-indigo-500/15 px-2 py-0.5 font-bold text-indigo-700 dark:text-indigo-300">
              Overall: {String(obj.rating)} / 5
            </span>
          )}
        </div>
        {comp && Object.keys(comp).length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(comp).map(([k, v]) => (
              <span
                key={k}
                className="rounded-md border border-slate-200 dark:border-white/10 bg-white dark:bg-zinc-900 px-2 py-0.5 text-[11px]"
              >
                {k}: <strong>{v}/5</strong>
              </span>
            ))}
          </div>
        )}
        {["achievements", "improvement", "development_plan", "comments"].map((k) =>
          obj[k] ? (
            <p key={k} className="text-slate-600 dark:text-zinc-300">
              <span className="font-semibold text-slate-800 dark:text-zinc-200">
                {k.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase())}:{" "}
              </span>
              {String(obj[k])}
            </p>
          ) : null,
        )}
      </div>
    );
  };

  return (
    <div className="space-y-4">
      {/* Summary Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatTile label="Review cycles" value={cycles.data?.length || 0} icon={Award} tone="indigo" />
        <StatTile label="Visible reviews" value={reviews.data?.length || 0} icon={Target} tone="blue" />
        <StatTile
          label="Needs your action"
          value={myActionCount}
          icon={Clock}
          tone={myActionCount > 0 ? "amber" : "emerald"}
        />
        <StatTile label="Acknowledged" value={acknowledgedCount} icon={CheckCircle2} tone="emerald" />
      </div>

      <HRCard
        title="Performance and development"
        subtitle="Set measurable goals, submit self & manager assessments, moderate, and acknowledge"
        icon={Award}
        tone="indigo"
        right={
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className={btnPrimary} onClick={() => openGoalEditor()}>
              <Target className="h-3.5 w-3.5" />
              <span>Set or update goals</span>
            </button>
            {access.hr && (
              <button type="button" className={btnSecondary} onClick={() => setCycleOpen(true)}>
                <Plus className="h-3.5 w-3.5" />
                <span>Create cycle</span>
              </button>
            )}
          </div>
        }
      >
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <label htmlFor="hrms-perf-cycle" className="sr-only">
            Filter by cycle
          </label>
          <select
            id="hrms-perf-cycle"
            value={cycleFilter}
            onChange={(e) => setCycleFilter(e.target.value)}
            className={filterSelectCls}
          >
            <option value="All">All review cycles</option>
            {(cycles.data || []).map((c) => (
              <option key={c.id} value={String(c.id)}>
                {c.name} ({display(c.starts_on)} – {display(c.ends_on)})
              </option>
            ))}
          </select>

          <div className="flex flex-wrap items-center gap-1">
            {["All", ...STAGES].map((st) => (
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
        </div>

        {reviews.error && <Notice kind="error">{reviews.error}</Notice>}
        {reviews.loading && <LoadingSkeleton rows={3} />}

        {!reviews.loading && !reviews.error && (
          <DataTable
            rows={filtered}
            onRowClick={(row) => setOpenReviewId(row.id)}
            columns={[
              {
                key: "employee",
                header: "Employee",
                render: (row) => (
                  <span className="font-semibold text-slate-900 dark:text-white">
                    {empName(row.employee_id)}
                  </span>
                ),
              },
              {
                key: "cycle",
                header: "Cycle",
                render: (row) => cycleObj(row.cycle_id)?.name || `Cycle #${row.cycle_id}`,
              },
              {
                key: "goals",
                header: "Goals",
                render: (row) => {
                  const list = Array.isArray(row.goals) ? row.goals : [];
                  return <span>{list.length} goal{list.length === 1 ? "" : "s"}</span>;
                },
              },
              {
                key: "owner",
                header: "Next step owner",
                render: (row) => {
                  const next = nextActionFor(row);
                  return (
                    <span className={next.canAct ? "font-semibold text-indigo-600 dark:text-indigo-400" : ""}>
                      {next.owner}
                    </span>
                  );
                },
              },
              {
                key: "status",
                header: "Stage",
                render: (row) => <StatusBadge status={String(row.status)} />,
              },
            ]}
            actions={(row) => {
              const next = nextActionFor(row);
              return (
                <button
                  type="button"
                  className={next.canAct ? btnPrimary : btnSecondary}
                  onClick={() => setOpenReviewId(row.id)}
                >
                  {next.canAct && next.action ? next.action : "Open review"}
                </button>
              );
            }}
            empty={
              <EmptyState
                icon={Award}
                title="No performance reviews yet"
                description={
                  cycles.data?.length
                    ? "Set goals for an employee in an active cycle to start a review."
                    : access.hr
                      ? "Create a review cycle first, then set measurable goals."
                      : "Reviews will appear once HR creates a cycle and goals are set."
                }
                action={
                  cycles.data?.length ? (
                    <button type="button" className={btnPrimary} onClick={() => openGoalEditor()}>
                      <Target className="h-3.5 w-3.5" /> Set goals
                    </button>
                  ) : access.hr ? (
                    <button type="button" className={btnPrimary} onClick={() => setCycleOpen(true)}>
                      <Plus className="h-3.5 w-3.5" /> Create review cycle
                    </button>
                  ) : undefined
                }
              />
            }
          />
        )}
      </HRCard>

      {/* Create Review Cycle Dialog */}
      {access.hr && (
        <HRDialog
          open={cycleOpen}
          onClose={() => setCycleOpen(false)}
          title="Create review cycle"
          description="Define the review period and competencies rated in this cycle."
        >
          <HRForm
            fields={[
              { name: "name", label: "Cycle name", required: true, fullWidth: true },
              dateField("starts_on", "From"),
              dateField("ends_on", "Through"),
              {
                name: "competencies",
                label: "Competencies (comma-separated)",
                type: "tags",
                required: true,
                placeholder: "Execution, Ownership, Collaboration",
              },
            ]}
            label="Create cycle"
            onCancel={() => setCycleOpen(false)}
            validate={(body) => {
              if (body.starts_on && body.ends_on && String(body.ends_on) < String(body.starts_on)) {
                return { ends_on: "End date must be on or after start date." };
              }
              return null;
            }}
            onSave={async (body) => {
              await send("/performance/cycles", body);
              setCycleOpen(false);
              changed("Performance review cycle created.");
            }}
          />
        </HRDialog>
      )}

      {/* Set or Update Goals Dialog (Structured Builder) */}
      <HRDialog
        open={goalsOpen}
        onClose={() => setGoalsOpen(false)}
        title="Set or update goals"
        description="Define measurable goals and current completion percentage."
      >
        <form
          noValidate
          className="space-y-4"
          onSubmit={async (e) => {
            e.preventDefault();
            if (!goalEmployeeId || !goalCycleId) {
              setGoalError("Select both an employee and a review cycle.");
              return;
            }
            const clean = goalRows
              .map((g) => ({
                title: g.title.trim(),
                target: g.target.trim(),
                progress: Number(g.progress || 0),
              }))
              .filter((g) => g.title || g.target);
            if (!clean.length || clean.some((g) => !g.title || !g.target || g.progress < 0 || g.progress > 100)) {
              setGoalError("Each goal needs a title, measurable target, and 0–100 progress.");
              return;
            }
            setGoalError("");
            const ok = await runGoals(async () => {
              await send(
                "/performance/goals",
                {
                  employee_id: Number(goalEmployeeId),
                  cycle_id: Number(goalCycleId),
                  goals: clean,
                },
                "PUT",
              );
            });
            if (ok) {
              setGoalsOpen(false);
              changed("Performance goals saved.");
            }
          }}
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="hrms-goal-emp" className="mb-1 block text-xs font-semibold text-slate-700 dark:text-zinc-300">
                Employee <span className="text-rose-500">*</span>
              </label>
              <select
                id="hrms-goal-emp"
                className={inputCls}
                value={goalEmployeeId}
                onChange={(e) => setGoalEmployeeId(e.target.value)}
              >
                <option value="">Select employee</option>
                {people.map((p) => (
                  <option key={p.id} value={String(p.id)}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="hrms-goal-cycle" className="mb-1 block text-xs font-semibold text-slate-700 dark:text-zinc-300">
                Review cycle <span className="text-rose-500">*</span>
              </label>
              <select
                id="hrms-goal-cycle"
                className={inputCls}
                value={goalCycleId}
                onChange={(e) => setGoalCycleId(e.target.value)}
              >
                <option value="">Select cycle</option>
                {(cycles.data || []).map((c) => (
                  <option key={c.id} value={String(c.id)}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-700 dark:text-zinc-300">
                Measurable goals
              </span>
              <button
                type="button"
                className={btnSecondary}
                onClick={() => setGoalRows((rows) => [...rows, { title: "", target: "", progress: 0 }])}
              >
                <Plus className="h-3.5 w-3.5" /> Add goal
              </button>
            </div>

            {goalRows.map((row, index) => (
              <div key={index} className={`${subCardCls} p-3 space-y-2`}>
                <div className="grid gap-2 sm:grid-cols-[1fr_1fr_90px_auto] items-end">
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-slate-600 dark:text-zinc-400">
                      Goal title
                    </label>
                    <input
                      type="text"
                      className={inputCls}
                      value={row.title}
                      placeholder="Ship Q1 onboarding"
                      onChange={(e) =>
                        setGoalRows((prev) =>
                          prev.map((g, i) => (i === index ? { ...g, title: e.target.value } : g)),
                        )
                      }
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-slate-600 dark:text-zinc-400">
                      Measurable target
                    </label>
                    <input
                      type="text"
                      className={inputCls}
                      value={row.target}
                      placeholder="100% completion under 7 days"
                      onChange={(e) =>
                        setGoalRows((prev) =>
                          prev.map((g, i) => (i === index ? { ...g, target: e.target.value } : g)),
                        )
                      }
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-medium text-slate-600 dark:text-zinc-400">
                      Progress %
                    </label>
                    <input
                      type="number"
                      min={0}
                      max={100}
                      className={inputCls}
                      value={row.progress}
                      onChange={(e) =>
                        setGoalRows((prev) =>
                          prev.map((g, i) => (i === index ? { ...g, progress: Number(e.target.value) } : g)),
                        )
                      }
                    />
                  </div>
                  {goalRows.length > 1 && (
                    <button
                      type="button"
                      className={btnGhost + " text-rose-600"}
                      aria-label="Remove goal"
                      onClick={() => setGoalRows((prev) => prev.filter((_, i) => i !== index))}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>

          {(goalError || goalsProblem) && <Notice kind="error">{goalError || goalsProblem}</Notice>}

          <div className="flex justify-end gap-2 border-t border-slate-100 dark:border-white/10 pt-3">
            <button type="button" className={btnSecondary} onClick={() => setGoalsOpen(false)}>
              Cancel
            </button>
            <button type="submit" className={btnPrimary} disabled={savingGoals}>
              {savingGoals ? "Saving…" : "Save goals"}
            </button>
          </div>
        </form>
      </HRDialog>

      {/* Review Detail & Action Drawer */}
      <Drawer
        open={Boolean(activeReview)}
        onClose={() => setOpenReviewId(null)}
        title={activeReview ? `${empName(activeReview.employee_id)} · Performance Review` : "Performance Review"}
        subtitle={activeReview ? cycleObj(activeReview.cycle_id)?.name : undefined}
      >
        {activeReview && (
          <div className="space-y-5">
            {/* Workflow Stepper */}
            <div className="flex flex-wrap items-center gap-1.5">
              {STAGES.map((stage, idx) => {
                const currentIdx = STAGES.indexOf(String(activeReview.status));
                const done = idx <= currentIdx;
                return (
                  <span
                    key={stage}
                    className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${
                      idx === currentIdx
                        ? "bg-indigo-600 text-white"
                        : done
                          ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                          : "bg-slate-100 dark:bg-zinc-800 text-slate-500 dark:text-zinc-400"
                    }`}
                  >
                    {idx + 1}. {stage}
                  </span>
                );
              })}
            </div>

            {/* Goals */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-zinc-400">
                  Goals
                </h3>
                {activeReview.status === "Goals" && (
                  <button
                    type="button"
                    className={btnSecondary}
                    onClick={() => {
                      const target = activeReview;
                      setOpenReviewId(null);
                      openGoalEditor(target);
                    }}
                  >
                    Edit goals
                  </button>
                )}
              </div>
              {Array.isArray(activeReview.goals) &&
                activeReview.goals.map(
                  (item: { title?: string; target?: string; progress?: number }, index: number) => (
                    <div key={index} className={`${subCardCls} p-3 space-y-1.5 text-xs`}>
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-slate-900 dark:text-white">
                          {item.title}
                        </span>
                        <span className="font-bold text-indigo-600 dark:text-indigo-400 tabular-nums">
                          {item.progress || 0}%
                        </span>
                      </div>
                      <p className="text-slate-500 dark:text-zinc-400">{item.target}</p>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-zinc-800">
                        <div
                          className="h-full rounded-full bg-indigo-500"
                          style={{ width: `${Math.min(100, Math.max(0, Number(item.progress || 0)))}%` }}
                        />
                      </div>
                    </div>
                  ),
                )}
            </div>

            {renderAssessment("Self assessment", activeReview.self_assessment)}
            {renderAssessment("Manager assessment", activeReview.manager_assessment)}

            {activeReview.acknowledgement ? (
              <div className={`${subCardCls} p-3 text-xs`}>
                <p className="font-semibold text-slate-900 dark:text-white">Acknowledgement</p>
                <p className="mt-1 text-slate-600 dark:text-zinc-300">
                  {String(activeReview.acknowledgement)}
                </p>
              </div>
            ) : null}

            {/* Action Form for Eligible Next Step */}
            {(() => {
              const next = nextActionFor(activeReview);
              if (!next.canAct || !next.action) {
                return (
                  <Notice kind="info">
                    Current stage owner: <strong>{next.owner}</strong>
                  </Notice>
                );
              }
              const competencies = cycleObj(activeReview.cycle_id)?.competencies || [];
              const ratingFields: Input[] = [
                {
                  name: "rating",
                  label: "Overall rating (1–5)",
                  type: "number",
                  min: 1,
                  max: 5,
                  required: true,
                },
                ...competencies.map(
                  (item, index): Input => ({
                    name: "competency_" + index,
                    label: `${item} (1–5)`,
                    type: "number",
                    min: 1,
                    max: 5,
                    required: true,
                  }),
                ),
                { name: "achievements", label: "Achievements", type: "textarea" },
                { name: "improvement", label: "Improvement areas", type: "textarea" },
                { name: "development_plan", label: "Development plan", type: "textarea" },
              ];
              return (
                <div className="border-t border-slate-200 dark:border-white/10 pt-4">
                  <h3 className="mb-3 text-sm font-bold text-slate-900 dark:text-white">
                    {next.action}
                  </h3>
                  <HRForm
                    fields={[
                      ...(next.action.endsWith("assessment") ? ratingFields : []),
                      { name: "comments", label: "Comments", type: "textarea" },
                    ]}
                    label={`Submit ${next.action.toLowerCase()}`}
                    onSave={async (body) => {
                      const scores = next.action!.endsWith("assessment")
                        ? Object.fromEntries(
                            competencies.map((item, index) => [
                              item,
                              Number(body["competency_" + index]),
                            ]),
                          )
                        : {};
                      await send("/performance/reviews/" + activeReview.id + "/decision", {
                        ...body,
                        action: next.action,
                        competencies: scores,
                      });
                      setOpenReviewId(null);
                      changed(`Review updated (${next.action}).`);
                    }}
                  />
                </div>
              );
            })()}
          </div>
        )}
      </Drawer>
    </div>
  );
}
