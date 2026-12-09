"use client";

import { useState } from "react";
import {
  ArrowLeft,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Plus,
  Receipt,
  Trash2,
  Wallet,
} from "lucide-react";
import Drawer from "@/components/Drawer";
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
  btnGhost,
  btnPrimary,
  btnSecondary,
  cardCls,
  dateField,
  display,
  download,
  filterSelectCls,
  inputCls,
  numericId,
  peopleOptions,
  select,
  send,
  subCardCls,
  useAction,
  useHR,
  type MemberProps,
  type Row,
} from "./shared";

type AmountRow = { name: string; amount: string };

function AmountListEditor({
  title,
  rows,
  onChange,
}: {
  title: string;
  rows: AmountRow[];
  onChange: (rows: AmountRow[]) => void;
}) {
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold text-slate-700 dark:text-zinc-300">{title}</span>
        <button
          type="button"
          className={btnSecondary}
          onClick={() => onChange([...rows, { name: "", amount: "" }])}
        >
          <Plus className="h-3 w-3" /> Add item
        </button>
      </div>
      {rows.map((row, idx) => (
        <div key={idx} className="grid grid-cols-[1fr_130px_auto] gap-2 items-center">
          <input
            type="text"
            className={inputCls}
            placeholder="Component name"
            value={row.name}
            onChange={(e) =>
              onChange(rows.map((r, i) => (i === idx ? { ...r, name: e.target.value } : r)))
            }
          />
          <input
            type="text"
            inputMode="decimal"
            className={inputCls}
            placeholder="0.00"
            value={row.amount}
            onChange={(e) =>
              onChange(rows.map((r, i) => (i === idx ? { ...r, amount: e.target.value } : r)))
            }
          />
          <button
            type="button"
            className={btnGhost + " text-rose-600"}
            aria-label={`Remove ${title} item`}
            onClick={() => onChange(rows.filter((_, i) => i !== idx))}
          >
            <Trash2 className="h-3.5 w-3.5" />
          </button>
        </div>
      ))}
    </div>
  );
}

function toAmountMap(rows: AmountRow[], label: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const row of rows) {
    const name = row.name.trim();
    const amount = row.amount.trim();
    if (!name && !amount) continue;
    if (!name || !/^\d+(\.\d{1,2})?$/.test(amount)) {
      throw new Error(`${label}: enter a name and valid non-negative amount (e.g. 5000.00).`);
    }
    out[name] = amount;
  }
  return out;
}

export function Payroll({ access, people, revision, changed }: MemberProps) {
  const [subTab, setSubTab] = useState<"runs" | "salaries">(
    access.payroll ? "runs" : "runs",
  );
  const [runId, setRunId] = useState<number | null>(null);
  const [salaryId, setSalaryId] = useState<number | null>(null);

  // Dialogs & Drawers
  const [createRunOpen, setCreateRunOpen] = useState(false);
  const [lineOpen, setLineOpen] = useState(false);
  const [lineEmpId, setLineEmpId] = useState("");
  const [lineNotes, setLineNotes] = useState("");
  const [lineAdj, setLineAdj] = useState<AmountRow[]>([]);
  const [lineDed, setLineDed] = useState<AmountRow[]>([]);
  const { run: submitLine, busy: lineBusy, problem: lineProblem } = useAction();

  const [salaryOpen, setSalaryOpen] = useState(false);
  const [salEffectiveOn, setSalEffectiveOn] = useState("");
  const [salCurrency, setSalCurrency] = useState("INR");
  const [salEarnings, setSalEarnings] = useState<AmountRow[]>([{ name: "Basic", amount: "" }]);
  const [salDeductions, setSalDeductions] = useState<AmountRow[]>([]);
  const [salContributions, setSalContributions] = useState<AmountRow[]>([]);
  const { run: submitSalary, busy: salBusy, problem: salProblem } = useAction();

  const [snapshotRow, setSnapshotRow] = useState<Row | null>(null);

  const payroll = useHR<Row[]>(access.payroll ? "/payroll" : null, revision);
  const staff = useHR<(Row & { name: string })[]>(
    access.payroll ? "/payroll/employees" : null,
    revision,
  );
  const slips = useHR<Row[]>(access.employee_id ? "/payslips" : null, revision);
  const run = useHR<Row & { lines: Row[]; net_by_currency: Record<string, string> }>(
    runId ? "/payroll/" + runId : null,
    revision,
  );
  const salary = useHR<Row[]>(
    salaryId ? "/employees/" + salaryId + "/salary" : null,
    revision,
  );

  const options = peopleOptions(staff.data || people);
  const empName = (id: unknown) =>
    (staff.data || people).find((p) => p.id === Number(id))?.name || `Employee #${id}`;

  const slipLink = (row: Row) => (
    <Run
      title="Download PDF"
      action={() => download("/payslips/" + row.id + "/pdf", "payslip-" + row.id + ".pdf")}
    />
  );

  const runNextOwner = (row: Row) => {
    if (row.status === "Draft") return "Payroll preparer (Add lines & submit for review)";
    if (row.status === "Reviewed") {
      return row.reviewed_by === access.user_id
        ? "Second payroll reviewer (Cannot self-approve)"
        : "You or another Payroll reviewer (Approve)";
    }
    if (row.status === "Approved") return "Finalized · Payslips available";
    return "Cancelled";
  };

  return (
    <div className="space-y-4">
      {/* Employee Self-Service Payslips */}
      {access.employee_id && (
        <HRCard
          title="My payslips"
          subtitle="Approved payslips available for PDF download"
          icon={Receipt}
          tone="emerald"
        >
          {slips.error && <Notice kind="error">{slips.error}</Notice>}
          {slips.loading && <LoadingSkeleton rows={2} />}
          {!slips.loading && !slips.error && (
            <DataTable
              rows={slips.data}
              columns={[
                { key: "run_id", header: "Payroll run", render: (row) => <span className="font-semibold">Run #{String(row.run_id)}</span> },
                { key: "currency", header: "Currency", render: (row) => String(row.currency) },
                { key: "gross", header: "Gross", render: (row) => <span className="tabular-nums">{display(row.gross)}</span> },
                { key: "deductions", header: "Deductions", render: (row) => <span className="tabular-nums">{display(row.deductions)}</span> },
                { key: "net", header: "Net pay", render: (row) => <span className="font-bold text-slate-900 dark:text-white tabular-nums">{display(row.net)}</span> },
              ]}
              actions={slipLink}
              empty={
                <EmptyState
                  icon={Receipt}
                  title="No payslips released yet"
                  description="Payslips appear here once a payroll run containing your line is approved."
                />
              }
            />
          )}
        </HRCard>
      )}

      {/* Payroll Operator Workspace */}
      {access.payroll && (
        <>
          <div
            role="tablist"
            aria-label="Payroll administration sections"
            className={`${cardCls} flex items-center gap-1 overflow-x-auto p-1.5`}
          >
            <button
              type="button"
              role="tab"
              aria-selected={subTab === "runs"}
              onClick={() => setSubTab("runs")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                subTab === "runs"
                  ? "bg-indigo-600 text-white shadow-2xs"
                  : "text-slate-600 dark:text-zinc-400 hover:bg-slate-100 dark:hover:bg-zinc-800"
              }`}
            >
              <FileSpreadsheet className="h-3.5 w-3.5" />
              <span>Payroll runs</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={subTab === "salaries"}
              onClick={() => setSubTab("salaries")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                subTab === "salaries"
                  ? "bg-indigo-600 text-white shadow-2xs"
                  : "text-slate-600 dark:text-zinc-400 hover:bg-slate-100 dark:hover:bg-zinc-800"
              }`}
            >
              <Wallet className="h-3.5 w-3.5" />
              <span>Salary structures</span>
            </button>
          </div>

          {subTab === "runs" && (
            <div className="space-y-4">
              {!runId ? (
                <HRCard
                  title="Payroll periods"
                  subtitle="Create draft runs, calculate employee lines, review, and approve with dual-control"
                  icon={FileSpreadsheet}
                  tone="indigo"
                  right={
                    <button type="button" className={btnPrimary} onClick={() => setCreateRunOpen(true)}>
                      <Plus className="h-3.5 w-3.5" />
                      <span>Create payroll run</span>
                    </button>
                  }
                >
                  {payroll.error && <Notice kind="error">{payroll.error}</Notice>}
                  {payroll.loading && <LoadingSkeleton rows={3} />}
                  {!payroll.loading && !payroll.error && (
                    <DataTable
                      rows={payroll.data}
                      onRowClick={(row) => setRunId(row.id)}
                      columns={[
                        { key: "name", header: "Period", render: (row) => <span className="font-semibold text-slate-900 dark:text-white">{String(row.name)}</span> },
                        { key: "dates", header: "Dates", render: (row) => <span className="tabular-nums">{display(row.starts_on)} → {display(row.ends_on)}</span> },
                        { key: "owner", header: "Next step owner", render: (row) => runNextOwner(row) },
                        { key: "status", header: "Status", render: (row) => <StatusBadge status={String(row.status)} /> },
                      ]}
                      actions={(row) => (
                        <button type="button" className={btnSecondary} onClick={() => setRunId(row.id)}>
                          Open run
                        </button>
                      )}
                      empty={
                        <EmptyState
                          icon={FileSpreadsheet}
                          title="No payroll runs yet"
                          description="Create a payroll period to calculate employee lines and issue payslips."
                          action={
                            <button type="button" className={btnPrimary} onClick={() => setCreateRunOpen(true)}>
                              <Plus className="h-3.5 w-3.5" /> Create payroll run
                            </button>
                          }
                        />
                      }
                    />
                  )}
                </HRCard>
              ) : (
                <div className="space-y-4">
                  <div className={`${cardCls} px-4 py-2.5 flex items-center justify-between gap-2`}>
                    <button type="button" className={btnSecondary} onClick={() => setRunId(null)}>
                      <ArrowLeft className="h-3.5 w-3.5" />
                      <span>Back to payroll runs</span>
                    </button>
                    {run.data && <StatusBadge status={String(run.data.status)} />}
                  </div>

                  {run.error && <Notice kind="error">{run.error}</Notice>}
                  {run.loading && <LoadingSkeleton cards={2} rows={4} />}

                  {run.data && (
                    <>
                      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                        <StatTile label="Period" value={String(run.data.name)} sub={`${display(run.data.starts_on)} – ${display(run.data.ends_on)}`} icon={FileSpreadsheet} tone="indigo" />
                        <StatTile label="Lines prepared" value={run.data.lines.length} icon={CheckCircle2} tone="blue" />
                        <StatTile label="Net total" value={display(run.data.net_by_currency)} icon={Wallet} tone="emerald" />
                        <StatTile label="Status" value={String(run.data.status)} sub={runNextOwner(run.data)} icon={Receipt} tone="amber" />
                      </div>

                      <HRCard
                        title={`${String(run.data.name)} · Employee lines`}
                        subtitle="Review calculated earnings, deductions, and snapshots"
                        icon={FileSpreadsheet}
                        tone="indigo"
                        right={
                          run.data.status === "Draft" && (
                            <button
                              type="button"
                              className={btnPrimary}
                              onClick={() => {
                                setLineEmpId("");
                                setLineNotes("");
                                setLineAdj([]);
                                setLineDed([]);
                                setLineOpen(true);
                              }}
                            >
                              <Plus className="h-3.5 w-3.5" />
                              <span>Prepare employee line</span>
                            </button>
                          )
                        }
                      >
                        <DataTable
                          rows={run.data.lines}
                          columns={[
                            { key: "emp", header: "Employee", render: (row) => <span className="font-semibold">{empName(row.employee_id)}</span> },
                            { key: "currency", header: "Currency", render: (row) => String(row.currency) },
                            { key: "gross", header: "Gross", render: (row) => <span className="tabular-nums">{display(row.gross)}</span> },
                            { key: "deductions", header: "Deductions", render: (row) => <span className="tabular-nums">{display(row.deductions)}</span> },
                            { key: "net", header: "Net", render: (row) => <span className="font-bold tabular-nums">{display(row.net)}</span> },
                          ]}
                          actions={(row) => (
                            <div className="flex flex-wrap items-center justify-end gap-1.5">
                              <button
                                type="button"
                                className={btnSecondary}
                                onClick={() => setSnapshotRow(row)}
                              >
                                View inputs
                              </button>
                              {run.data?.status === "Approved" && slipLink(row)}
                            </div>
                          )}
                          empty={
                            <EmptyState
                              icon={FileSpreadsheet}
                              title="No employee payroll lines yet"
                              description={
                                run.data.status === "Draft"
                                  ? "Prepare employee payroll lines before submitting this run for review."
                                  : "No lines recorded in this run."
                              }
                            />
                          }
                        />
                      </HRCard>

                      {["Draft", "Reviewed"].includes(String(run.data.status)) && (
                        <HRCard
                          title="Run workflow decision"
                          subtitle={
                            run.data.status === "Reviewed" && run.data.reviewed_by === access.user_id
                              ? "Dual-control rule: you reviewed this run, so another Payroll reviewer must give final approval."
                              : "Advance or return this payroll run."
                          }
                          icon={CheckCircle2}
                          tone="amber"
                        >
                          <HRForm
                            fields={[
                              select(
                                "decision",
                                "Decision",
                                run.data.status === "Draft"
                                  ? ["Review", "Cancel Draft"]
                                  : run.data.reviewed_by === access.user_id
                                    ? ["Return to Draft"]
                                    : ["Approve", "Return to Draft"],
                              ),
                              {
                                name: "notes",
                                label: "Review notes",
                                type: "textarea",
                                help: "Required when returning to draft or cancelling a draft.",
                              },
                            ]}
                            label="Save payroll decision"
                            validate={(body) => {
                              if (
                                ["Return to Draft", "Cancel Draft"].includes(String(body.decision)) &&
                                !String(body.notes || "").trim()
                              ) {
                                return { notes: "Enter notes for returning or cancelling a run." };
                              }
                              return null;
                            }}
                            onSave={async (body) => {
                              await send("/payroll/" + runId + "/decision", body);
                              changed("Payroll run updated.");
                            }}
                          />
                        </HRCard>
                      )}
                    </>
                  )}
                </div>
              )}
            </div>
          )}

          {subTab === "salaries" && (
            <HRCard
              title="Salary structures"
              subtitle="Effective-dated compensation components with two-person approval"
              icon={Wallet}
              tone="blue"
              right={
                <div className="flex flex-wrap items-center gap-2">
                  <label htmlFor="hrms-sal-emp" className="sr-only">
                    Select employee for salary structures
                  </label>
                  <select
                    id="hrms-sal-emp"
                    className={filterSelectCls}
                    value={salaryId || ""}
                    onChange={(event) => setSalaryId(numericId(event.target.value))}
                  >
                    <option value="">Select employee</option>
                    {options.map((item) => (
                      <option key={item.value} value={item.value}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                  {salaryId && (
                    <button
                      type="button"
                      className={btnPrimary}
                      onClick={() => {
                        setSalEffectiveOn("");
                        setSalCurrency("INR");
                        setSalEarnings([{ name: "Basic", amount: "" }]);
                        setSalDeductions([]);
                        setSalContributions([]);
                        setSalaryOpen(true);
                      }}
                    >
                      <Plus className="h-3.5 w-3.5" />
                      <span>Add salary structure</span>
                    </button>
                  )}
                </div>
              }
            >
              {!salaryId ? (
                <EmptyState
                  icon={Wallet}
                  title="Select an employee"
                  description="Choose an employee above to view or record effective-dated salary structures."
                />
              ) : (
                <>
                  {salary.error && <Notice kind="error">{salary.error}</Notice>}
                  {salary.loading && <LoadingSkeleton rows={3} />}
                  {!salary.loading && !salary.error && (
                    <DataTable
                      rows={salary.data}
                      columns={[
                        { key: "effective_on", header: "Effective date", render: (row) => <span className="font-semibold tabular-nums">{display(row.effective_on)}</span> },
                        { key: "components", header: "Components", render: (row) => <span className="text-xs">{display(row.components)}</span> },
                        {
                          key: "owner",
                          header: "Approval state",
                          render: (row) =>
                            row.status === "Approved"
                              ? "Approved"
                              : row.requested_by === access.user_id
                                ? "Awaiting second reviewer"
                                : "Needs your approval",
                        },
                        { key: "status", header: "Status", render: (row) => <StatusBadge status={String(row.status)} /> },
                      ]}
                      actions={(row) =>
                        row.status === "Pending" && row.requested_by !== access.user_id ? (
                          <Run
                            title="Approve structure"
                            variant="primary"
                            confirmTitle="Approve salary structure"
                            confirmDescription={`Approve salary structure effective ${display(row.effective_on)}?`}
                            changed={() => changed("Salary structure approved.")}
                            action={() =>
                              send("/employees/" + salaryId + "/salary/" + row.id + "/approve", {})
                            }
                          />
                        ) : null
                      }
                      empty={
                        <EmptyState
                          icon={Wallet}
                          title="No salary structures recorded"
                          description="Add an effective-dated salary structure for this employee before running payroll."
                        />
                      }
                    />
                  )}
                </>
              )}
            </HRCard>
          )}
        </>
      )}

      {/* Create Payroll Run Dialog */}
      {access.payroll && (
        <HRDialog
          open={createRunOpen}
          onClose={() => setCreateRunOpen(false)}
          title="Create payroll run"
          description="Define the pay period name and date boundaries."
        >
          <HRForm
            fields={[
              { name: "name", label: "Period name", required: true, fullWidth: true, placeholder: "December 2026" },
              dateField("starts_on", "From"),
              dateField("ends_on", "Through"),
            ]}
            label="Create payroll run"
            onCancel={() => setCreateRunOpen(false)}
            validate={(body) => {
              if (body.starts_on && body.ends_on && String(body.ends_on) < String(body.starts_on)) {
                return { ends_on: "End date must be on or after start date." };
              }
              return null;
            }}
            onSave={async (body) => {
              const row = await send<Row>("/payroll", body);
              setCreateRunOpen(false);
              setRunId(row.id);
              changed("Payroll run created.");
            }}
          />
        </HRDialog>
      )}

      {/* Prepare Employee Payroll Line Dialog */}
      {access.payroll && runId && (
        <HRDialog
          open={lineOpen}
          onClose={() => setLineOpen(false)}
          title="Prepare employee payroll line"
          description="Select an employee and add any period adjustments or deductions."
        >
          <form
            noValidate
            className="space-y-4"
            onSubmit={async (e) => {
              e.preventDefault();
              const ok = await submitLine(async () => {
                if (!lineEmpId) throw new Error("Select an employee.");
                await send(
                  "/payroll/" + runId + "/lines",
                  {
                    employee_id: Number(lineEmpId),
                    adjustments: toAmountMap(lineAdj, "Adjustments"),
                    deductions: toAmountMap(lineDed, "Period deductions"),
                    notes: lineNotes,
                  },
                  "PUT",
                );
              });
              if (ok) {
                setLineOpen(false);
                changed("Payroll line calculated.");
              }
            }}
          >
            <div>
              <label htmlFor="hrms-line-emp" className="mb-1 block text-xs font-semibold text-slate-700 dark:text-zinc-300">
                Employee <span className="text-rose-500">*</span>
              </label>
              <select
                id="hrms-line-emp"
                className={inputCls}
                value={lineEmpId}
                onChange={(e) => setLineEmpId(e.target.value)}
              >
                <option value="">Select employee</option>
                {options.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
            <AmountListEditor
              title="Approved variable pay & reimbursements"
              rows={lineAdj}
              onChange={setLineAdj}
            />
            <AmountListEditor
              title="Approved period deductions"
              rows={lineDed}
              onChange={setLineDed}
            />
            <div>
              <label htmlFor="hrms-line-notes" className="mb-1 block text-xs font-semibold text-slate-700 dark:text-zinc-300">
                Supporting notes
              </label>
              <textarea
                id="hrms-line-notes"
                className={inputCls + " min-h-[72px]"}
                value={lineNotes}
                onChange={(e) => setLineNotes(e.target.value)}
              />
            </div>
            {lineProblem && <Notice kind="error">{lineProblem}</Notice>}
            <div className="flex justify-end gap-2 border-t border-slate-100 dark:border-white/10 pt-3">
              <button type="button" className={btnSecondary} onClick={() => setLineOpen(false)}>
                Cancel
              </button>
              <button type="submit" className={btnPrimary} disabled={lineBusy}>
                {lineBusy ? "Calculating…" : "Calculate payroll line"}
              </button>
            </div>
          </form>
        </HRDialog>
      )}

      {/* Add Salary Structure Dialog */}
      {access.payroll && salaryId && (
        <HRDialog
          open={salaryOpen}
          onClose={() => setSalaryOpen(false)}
          title="Add effective-dated salary structure"
          description="Enter earnings, deductions, and employer contributions. Requires approval from a second reviewer."
        >
          <form
            noValidate
            className="space-y-4"
            onSubmit={async (e) => {
              e.preventDefault();
              const ok = await submitSalary(async () => {
                if (!salEffectiveOn) throw new Error("Select an effective date.");
                if (!/^[A-Za-z]{3}$/.test(salCurrency.trim())) {
                  throw new Error("Enter a 3-letter currency code (e.g. INR or USD).");
                }
                const earnings = toAmountMap(salEarnings, "Earnings");
                if (!Object.keys(earnings).length) {
                  throw new Error("Add at least one earning component.");
                }
                await send("/employees/" + salaryId + "/salary", {
                  effective_on: salEffectiveOn,
                  currency: salCurrency.trim().toUpperCase(),
                  earnings,
                  deductions: toAmountMap(salDeductions, "Deductions"),
                  contributions: toAmountMap(salContributions, "Employer contributions"),
                });
              });
              if (ok) {
                setSalaryOpen(false);
                changed("Salary structure recorded.");
              }
            }}
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="hrms-sal-date" className="mb-1 block text-xs font-semibold text-slate-700 dark:text-zinc-300">
                  Effective date <span className="text-rose-500">*</span>
                </label>
                <input
                  id="hrms-sal-date"
                  type="date"
                  className={inputCls}
                  value={salEffectiveOn}
                  onChange={(e) => setSalEffectiveOn(e.target.value)}
                />
              </div>
              <div>
                <label htmlFor="hrms-sal-cur" className="mb-1 block text-xs font-semibold text-slate-700 dark:text-zinc-300">
                  Currency code <span className="text-rose-500">*</span>
                </label>
                <input
                  id="hrms-sal-cur"
                  type="text"
                  maxLength={3}
                  className={inputCls + " uppercase"}
                  value={salCurrency}
                  onChange={(e) => setSalCurrency(e.target.value)}
                />
              </div>
            </div>
            <AmountListEditor title="Earnings" rows={salEarnings} onChange={setSalEarnings} />
            <AmountListEditor title="Deductions" rows={salDeductions} onChange={setSalDeductions} />
            <AmountListEditor
              title="Employer contributions"
              rows={salContributions}
              onChange={setSalContributions}
            />
            {salProblem && <Notice kind="error">{salProblem}</Notice>}
            <div className="flex justify-end gap-2 border-t border-slate-100 dark:border-white/10 pt-3">
              <button type="button" className={btnSecondary} onClick={() => setSalaryOpen(false)}>
                Cancel
              </button>
              <button type="submit" className={btnPrimary} disabled={salBusy}>
                {salBusy ? "Saving…" : "Save salary structure"}
              </button>
            </div>
          </form>
        </HRDialog>
      )}

      {/* Payroll Line Snapshot Drawer */}
      <Drawer
        open={Boolean(snapshotRow)}
        onClose={() => setSnapshotRow(null)}
        title={snapshotRow ? `${empName(snapshotRow.employee_id)} · Payroll Inputs` : "Payroll Inputs"}
        subtitle={snapshotRow ? `${String(snapshotRow.currency)} · Net ${display(snapshotRow.net)}` : undefined}
        footer={
          snapshotRow && run.data?.status === "Approved" ? (
            <div className="flex justify-end">
              <Run
                title="Download PDF"
                variant="primary"
                action={() =>
                  download("/payslips/" + snapshotRow.id + "/pdf", "payslip-" + snapshotRow.id + ".pdf")
                }
              />
            </div>
          ) : undefined
        }
      >
        {snapshotRow && (
          <div className="space-y-4 text-xs">
            <div className={`${subCardCls} p-3.5 space-y-1.5`}>
              <p className="font-bold text-slate-900 dark:text-white">Snapshot summary</p>
              <p className="break-words text-slate-600 dark:text-zinc-300">
                {display(snapshotRow.snapshot)}
              </p>
            </div>
            {run.data?.status === "Approved" && (
              <div className="flex items-center gap-2 text-emerald-700 dark:text-emerald-300">
                <Download className="h-4 w-4" />
                <span>Approved payslip PDF is ready for download.</span>
              </div>
            )}
          </div>
        )}
      </Drawer>
    </div>
  );
}
