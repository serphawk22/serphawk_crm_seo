"use client";

import Link from "next/link";
import { useState } from "react";
import { type Input, control, Form, Message } from "@/components/recruitment/shared";
import type { MemberProps } from "./Employees";
import { Card, DateRange, Expand, QueryState, Records, Run, type Row, dateField, display, download, label, numericId,
  peopleOptions, reason, select, send, thisMonth, useHR } from "./shared";

export function Performance({ access, people, revision, changed }: MemberProps) {
  const cycles = useHR<(Row & { name: string; competencies: string[] })[]>("/performance/cycles", revision);
  const reviews = useHR<Row[]>("/performance/reviews", revision);
  const [editing, setEditing] = useState<Row>();
  return <Card title="Performance and development">
    {access.hr && <Expand title="Create review cycle"><Form fields={[
      { name: "name", label: "Cycle name", required: true }, dateField("starts_on", "From"), dateField("ends_on", "Through"),
      { name: "competencies", label: "Competencies", type: "tags", required: true },
    ]} label="Create cycle" onSave={async body => { await send("/performance/cycles", body); changed(); }} /></Expand>}
    <Expand title="Set or update goals"><Form key={editing?.id || "create"} fields={[
      select("employee_id", "Employee", peopleOptions(people)), select("cycle_id", "Review cycle", peopleOptions(cycles.data || [])),
      { name: "goals", label: "Measurable goals", type: "textarea", required: true, help: "Each line uses Goal | Measurable target | Progress percentage." },
    ]} values={editing ? { employee_id: Number(editing.employee_id), cycle_id: Number(editing.cycle_id),
      goals: Array.isArray(editing.goals) ? editing.goals.map(goal => [goal.title, goal.target, goal.progress].join(" | ")).join("\n") : "" } :
      { employee_id: access.employee_id }} label="Save goals" onSave={async body => {
      const goals = String(body.goals).split("\n").filter(line => line.trim()).map(line => {
        const [title, target, progress] = line.split("|").map(item => item.trim());
        if (!title || !target) throw new Error("Enter a goal and a measurable target on every line");
        return { title, target, progress: Number(progress || 0) };
      });
      await send("/performance/goals", { employee_id: Number(body.employee_id), cycle_id: Number(body.cycle_id), goals }, "PUT");
      setEditing(undefined); changed();
    }} /></Expand>
    <QueryState state={reviews} />
    <Records rows={reviews.data?.map(row => ({ ...row, employee: people.find(person => person.id === row.employee_id)?.name,
      cycle: cycles.data?.find(cycle => cycle.id === row.cycle_id)?.name }))}
      columns={["employee", "cycle", "status"]} actions={row => {
        const own = row.employee_id === access.employee_id;
        const action = row.status === "Goals" && own ? "Self assessment" : row.status === "Self submitted" && !own ? "Manager assessment"
          : row.status === "Manager submitted" && access.hr && !own ? "Moderate" : row.status === "Moderated" && own ? "Acknowledge" : null;
        const competencies = cycles.data?.find(cycle => cycle.id === row.cycle_id)?.competencies || [];
        const ratingFields: Input[] = [
          { name: "rating", label: "Overall rating", type: "number", min: 1, max: 5, required: true },
          ...competencies.map((item, index): Input => ({ name: "competency_" + index, label: item, type: "number", min: 1, max: 5, required: true })),
          { name: "achievements", label: "Achievements", type: "textarea" }, { name: "improvement", label: "Improvement areas", type: "textarea" },
          { name: "development_plan", label: "Development plan", type: "textarea" },
        ];
        return <Expand title="Open review">
          <div className="mb-3 space-y-1 text-sm">
            {Array.isArray(row.goals) && row.goals.map((item, index) =>
              <p key={index}>{item.title} · {item.target} · {item.progress}%</p>)}
            {row.self_assessment != null && <p>{display(row.self_assessment)}</p>}
            {row.manager_assessment != null && <p>{display(row.manager_assessment)}</p>}
          </div>
          {row.status === "Goals" && <button className="mb-3 text-sm text-primary" onClick={() => setEditing(row)}>Edit goals in the goal form</button>}
          {action && <Form fields={[...(action.endsWith("assessment") ? ratingFields : []), { name: "comments", label: "Comments", type: "textarea" }]}
            label={action} onSave={async body => {
              const scores = action.endsWith("assessment") ? Object.fromEntries(competencies.map((item, index) =>
                [item, body["competency_" + index]])) : {};
              await send("/performance/reviews/" + row.id + "/decision", { ...body, action, competencies: scores }); changed();
            }} />}
        </Expand>;
      }} />
  </Card>;
}

function amounts(value: unknown) {
  return Object.fromEntries(String(value || "").split("\n").filter(line => line.trim()).map(line => {
    const [name, amount, extra] = line.split("=").map(part => part.trim());
    if (!name || !/^\d+(\.\d{1,2})?$/.test(amount || "") || extra !== undefined) {
      throw new Error("Enter one item per line as Name = amount");
    }
    return [name, amount];
  }));
}
const items = (name: string, title: string): Input =>
  ({ name, label: title, type: "textarea", help: "Enter one item per line as Name = amount." });

export function Payroll({ access, people, revision, changed }: MemberProps) {
  const [runId, setRunId] = useState<number | null>(null);
  const [salaryId, setSalaryId] = useState<number | null>(null);
  const payroll = useHR<Row[]>(access.payroll ? "/payroll" : null, revision);
  const staff = useHR<(Row & { name: string })[]>(access.payroll ? "/payroll/employees" : null, revision);
  const slips = useHR<Row[]>(access.employee_id ? "/payslips" : null, revision);
  const run = useHR<Row & { lines: Row[]; net_by_currency: Record<string, string> }>(runId ? "/payroll/" + runId : null, revision);
  const salary = useHR<Row[]>(salaryId ? "/employees/" + salaryId + "/salary" : null, revision);
  const options = peopleOptions(staff.data || people);
  const slipLink = (row: Row) => <Run title="Download PDF" action={() => download("/payslips/" + row.id + "/pdf", "payslip-" + row.id + ".pdf")} />;
  return <>
    {access.employee_id && <Card title="My payslips"><QueryState state={slips} />
      <Records rows={slips.data} columns={["run_id", "currency", "gross", "deductions", "net"]} actions={slipLink} /></Card>}
    {access.payroll && <>
      <Card title="Salary structures">
        <label className="text-sm">Employee<select className={control} value={salaryId || ""} onChange={event => setSalaryId(numericId(event.target.value))}>
          <option value="">Select employee</option>{options.map(item => <option key={item.value} value={item.value}>{item.label}</option>)}
        </select></label>
        {salaryId && <Expand title="Add effective-dated salary">
          <Form fields={[dateField("effective_on", "Effective date"), { name: "currency", label: "Currency code", required: true },
            items("earnings", "Earnings"), items("deductions", "Deductions"), items("contributions", "Employer contributions")]}
            label="Save salary structure" onSave={async body => {
              await send("/employees/" + salaryId + "/salary", { ...body, currency: String(body.currency).toUpperCase(),
                earnings: amounts(body.earnings), deductions: amounts(body.deductions), contributions: amounts(body.contributions) });
              changed();
            }} />
        </Expand>}
        <QueryState state={salary} /><Records rows={salary.data} columns={["effective_on", "components", "status"]}
          actions={row => row.status === "Pending" && row.requested_by !== access.user_id &&
            <Run title="Approve salary structure" changed={changed} action={() => send("/employees/" + salaryId + "/salary/" + row.id + "/approve", {})} />} />
      </Card>
      <Card title="Payroll periods">
        <Expand title="Create payroll run"><Form fields={[{ name: "name", label: "Period name", required: true },
          dateField("starts_on", "From"), dateField("ends_on", "Through")]} label="Create payroll run" onSave={async body => {
          const row = await send<Row>("/payroll", body); setRunId(row.id); changed();
        }} /></Expand>
        <QueryState state={payroll} />
        <Records rows={payroll.data} columns={["name", "starts_on", "ends_on", "status"]} actions={row =>
          <button className="text-sm text-primary" onClick={() => setRunId(row.id)}>Open payroll run</button>} />
      </Card>
      <QueryState state={run} />
      {run.data && <Card title={String(run.data.name)}>
        <p className="text-sm">{String(run.data.status)} · Net {display(run.data.net_by_currency)}</p>
        {run.data.status === "Draft" && <Expand title="Prepare employee payroll line"><Form fields={[
          select("employee_id", "Employee", options), items("adjustments", "Approved variable pay and reimbursements"),
          items("deductions", "Approved period deductions"), { name: "notes", label: "Supporting notes", type: "textarea" },
        ]} label="Calculate payroll line" onSave={async body => {
          await send("/payroll/" + runId + "/lines", { ...body, employee_id: Number(body.employee_id),
            adjustments: amounts(body.adjustments), deductions: amounts(body.deductions) }, "PUT"); changed();
        }} /></Expand>}
        <Records rows={run.data.lines} columns={["employee_id", "currency", "gross", "deductions", "net"]} actions={row =>
          <Expand title="Payroll inputs"><p className="break-words text-sm">{display(row.snapshot)}</p>{run.data?.status === "Approved" && slipLink(row)}</Expand>} />
        {["Draft", "Reviewed"].includes(String(run.data.status)) && <Form fields={[
          select("decision", "Decision", run.data.status === "Draft" ? ["Review", "Cancel Draft"] :
            run.data.reviewed_by === access.user_id ? ["Return to Draft"] : ["Approve", "Return to Draft"]),
          { name: "notes", label: "Review notes" },
        ]} label="Save payroll decision" onSave={async body => { await send("/payroll/" + runId + "/decision", body); changed(); }} />}
      </Card>}
    </>}
  </>;
}

export function Separation({ access, people, staff, revision, changed }: MemberProps) {
  const cases = useHR<Row[]>("/separations", revision);
  const clearance = useHR<Row[]>("/clearance", revision);
  return <>
    <Card title="Separation and notice">
      {(access.hr || access.employee_id) && <Expand title="Start separation"><Form values={{ employee_id: access.employee_id, kind: "Resignation" }} fields={[
        select("employee_id", "Employee", peopleOptions(access.hr ? people : people.filter(person => person.id === access.employee_id))),
        dateField("last_day", "Proposed last working day"), select("kind", "Type", access.hr ? ["Resignation", "Separation"] : ["Resignation"]), reason,
      ]} label="Submit separation" onSave={async body => { await send("/separations", { ...body, employee_id: Number(body.employee_id) }); changed(); }} /></Expand>}
      <QueryState state={cases} />
      <Records rows={cases.data?.map(row => ({ ...row, employee: people.find(person => person.id === row.employee_id)?.name }))}
        columns={["employee", "kind", "submitted_on", "last_day", "status", "reason", "exit_date", "rehire_eligible"]} actions={row => {
          if (row.employee_id === access.employee_id) return null;
          if (row.status === "Clearance" && access.hr) return <div className="space-y-2">
            <Expand title="Assign clearance task"><Form fields={[
              select("owner_id", "Task owner", peopleOptions(staff)),
              select("category", "Category", ["HR", "IT", "Finance", "Admin", "Handover", "Asset return", "Access revocation", "Documents"]),
              { name: "title", label: "Task", required: true }, dateField("due_on", "Due date"),
            ]} label="Assign clearance" onSave={async body => { await send("/separations/" + row.id + "/clearance", { ...body, owner_id: Number(body.owner_id) }); changed(); }} /></Expand>
            <Expand title="Record final exit"><Form values={{ exit_date: String(row.last_day) }} fields={[
              dateField("exit_date", "Exit date"), select("rehire_eligible", "Rehire eligible", ["Yes", "No"]),
              { name: "exit_interview", label: "Exit interview notes", type: "textarea" },
              { name: "final_settlement", label: "Final settlement inputs", type: "textarea" },
            ]} label="Complete separation" onSave={async body => {
              await send("/separations/" + row.id + "/decision", { ...body, action: "Complete", rehire_eligible: body.rehire_eligible === "Yes" }); changed();
            }} /></Expand>
          </div>;
          const canDecide = row.status === "Pending HR" ? access.hr : row.status === "Pending manager" && access.manages_team;
          return canDecide && <Expand title="Review separation"><Form fields={[
            select("action", "Decision", ["Approve", "Reject"]), { name: "notes", label: "Decision notes", type: "textarea" },
          ]} label="Save decision" onSave={async body => { await send("/separations/" + row.id + "/decision", body); changed(); }} /></Expand>;
        }} />
    </Card>
    <Card title="Clearance checklist">
      <QueryState state={clearance} />
      <Records rows={clearance.data} columns={["title", "category", "due_on", "completed", "notes"]} actions={row =>
        (access.hr || row.owner_id === access.user_id) && <Expand title={row.completed ? "Reopen" : "Complete clearance"}>
          <Form fields={[{ name: "notes", label: "Remarks", type: "textarea" }]} label="Save clearance" onSave={async body => {
            await send("/clearance/" + row.id, { ...body, completed: !row.completed }, "PATCH"); changed();
          }} />
        </Expand>} />
    </Card>
  </>;
}

export function Overview({ access, revision, units }: MemberProps) {
  const [range, setRange] = useState(thisMonth);
  const data = useHR<Record<string, unknown>>("/dashboard?" + range, revision);
  const reminders = useHR<{ kind: string; employee_id: number; due_on: string; view: string }[]>("/reminders", revision);
  const renameUnits = (row: unknown) => row && typeof row === "object" ?
    Object.fromEntries(Object.entries(row).map(([key, value]) => [units.find(unit => unit.id === Number(key))?.name || key, value])) : row;
  return <Card title="HR dashboard">
    <DateRange selected={setRange} />
    <QueryState state={data} />
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{Object.entries(data.data || {}).map(([name, value]) =>
      <div key={name} className="rounded-lg border border-border px-3 py-2">
        <p className="text-sm text-muted-foreground">{label(name)}</p>
        <p className="font-medium">{display(["department", "location", "designation"].includes(name) ? renameUnits(value) : value)}</p>
      </div>)}</div>
    {access.payroll && <Message>Payroll amounts are available in the payroll workspace.</Message>}
    <div className="space-y-2">
      <h3 className="font-medium">Upcoming reminders</h3>
      <QueryState state={reminders} />
      {!reminders.loading && !reminders.error && !reminders.data?.length && <Message>No reminders in this view.</Message>}
      {reminders.data?.map((item, index) => <p className="text-sm" key={item.kind + item.employee_id + index}>
        <Link className="text-primary hover:underline" href={"/hrms?view=" + item.view}>{item.kind}</Link> · {item.due_on}
      </p>)}
    </div>
  </Card>;
}
