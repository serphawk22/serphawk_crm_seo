"use client";

import { useState } from "react";
import { type Input, control, Form, Message } from "@/components/recruitment/shared";
import type { MemberProps } from "./Employees";
import { Card, DateRange, Expand, QueryState, Records, Run, type Row, dateField, display, numericId,
  peopleOptions, reason, select, send, thisMonth, useHR } from "./shared";

const note: Input = { name: "note", label: "Comment", required: true, type: "textarea" };

function LeaveCalendar({ rows, name }: { rows: Row[]; name: (id: unknown) => unknown }) {
  const [month, setMonth] = useState(() => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), 1);
  });
  const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  const move = (direction: number) => setMonth(new Date(month.getFullYear(), month.getMonth() + direction, 1));
  return <div className="space-y-2">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <button className="text-sm text-primary" onClick={() => move(-1)}>Previous month</button>
      <p className="font-medium">{month.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</p>
      <button className="text-sm text-primary" onClick={() => move(1)}>Next month</button>
    </div>
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-7">
      {Array.from({ length: days }, (_, index) => {
        const day = [month.getFullYear(), month.getMonth() + 1, index + 1].map(value => String(value).padStart(2, "0")).join("-");
        const approved = rows.filter(row => row.status === "Approved" && Array.isArray(row.working_dates) && row.working_dates.includes(day));
        return <div key={day} className="min-h-12 rounded border border-border p-2 text-xs">
          <time dateTime={day}>{new Date(month.getFullYear(), month.getMonth(), index + 1).toLocaleDateString(undefined, { weekday: "short", day: "numeric" })}</time>
          {approved.map(row => <p className="mt-1 break-words font-medium text-primary" key={row.id}>{String(name(row.employee_id))}</p>)}
        </div>;
      })}
    </div>
  </div>;
}


export function Timeoff(props: MemberProps) {
  const { access, people, units, revision, changed } = props;
  const [range, setRange] = useState(thisMonth);
  const [employee, setEmployee] = useState<number | null>(access.employee_id);
  const [balanceEmployee, setBalanceEmployee] = useState<number | null>(access.employee_id);
  const attendance = useHR<{ days: Row[]; totals: Record<string, number> }>(
    "/attendance?" + range + (employee ? "&employee_id=" + employee : ""), revision);
  const corrections = useHR<Row[]>("/attendance/corrections", revision);
  const schedules = useHR<Row[]>(access.hr ? "/schedules" : null, revision);
  const holidays = useHR<Row[]>("/holidays", revision);
  const leave = useHR<Row[]>("/leave/requests", revision);
  const policies = useHR<(Row & { name: string })[]>("/leave/types", revision);
  const balances = useHR<Row[]>(balanceEmployee ? "/employees/" + balanceEmployee + "/leave-balances" : null, revision);
  const ledger = useHR<Row[]>(balanceEmployee ? "/employees/" + balanceEmployee + "/leave-ledger" : null, revision);
  const supporting = useHR<Row[]>(access.employee_id ? "/employees/" + access.employee_id + "/documents" : null, revision);
  const name = (id: unknown) => people.find(item => item.id === id)?.name || id;
  return <>
    <Card title="Web attendance">
      {access.employee_id && <div className="flex flex-wrap gap-2">{["In", "Break start", "Break end", "Out"].map(kind =>
        <Run key={kind} title={kind === "In" ? "Check in" : kind === "Out" ? "Check out" : kind}
          action={() => send("/attendance/punch", { kind })} changed={changed} />)}</div>}
      <DateRange selected={setRange} />
      <label className="text-sm">Employee<select className={control} value={employee || ""} onChange={event => setEmployee(numericId(event.target.value))}>
        <option value="">Visible employees</option>{people.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
      </select></label>
      <QueryState state={attendance} />
      {!!attendance.data && <p className="text-sm">{display(attendance.data.totals)}</p>}
      <Records rows={attendance.data?.days.map(row => ({ ...row, employee: name(row.employee_id) }))}
        columns={["employee", "day", "work_minutes", "break_minutes", "late_minutes", "early_minutes", "overtime_minutes", "incomplete"]} />
    </Card>
    <Card title="Attendance corrections">
      {access.employee_id && <Expand title="Request an attendance correction"><Form fields={[
        dateField("day", "Attendance day"), { name: "punches", label: "Corrected punches", type: "textarea", required: true,
          help: "One ISO timestamp with offset per line. Enter check-in, optional break start/end pairs, then check-out. Example 2026-12-07T09:00:00+05:30." }, reason,
      ]} label="Submit correction" onSave={async body => {
        const punches = String(body.punches).split("\n").map(value => value.trim()).filter(Boolean);
        await send("/attendance/corrections", { day: body.day, reason: body.reason, punches }); changed();
      }} /></Expand>}
      <QueryState state={corrections} />
      <Records rows={corrections.data?.map(row => ({ ...row, employee: name(row.employee_id) }))}
        columns={["employee", "reason", "status", "review_note"]} actions={row => row.status === "Pending" &&
          row.employee_id !== access.employee_id && (access.hr || access.manages_team) &&
          <Expand title="Review punches">
            <p className="mb-3 break-words text-sm">{display(row.proposed)}</p>
            <Form fields={[select("decision", "Decision", ["Approve", "Reject"]), note]} label="Save correction decision" onSave={async body => {
              await send("/attendance/corrections/" + row.id + "/decision", body); changed();
            }} />
          </Expand>} />
    </Card>
    {access.hr && <Card title="Work schedules">
      <Expand title="Create work schedule"><Form values={{ weekdays: "0,1,2,3,4", timezone: Intl.DateTimeFormat().resolvedOptions().timeZone }}
        fields={[{ name: "name", label: "Schedule name", required: true },
          { name: "timezone", label: "IANA timezone", required: true }, { name: "starts", label: "Start time (HH:MM)", required: true },
          { name: "ends", label: "End time (HH:MM)", required: true }, { name: "weekdays", label: "Working days (0 Monday through 6 Sunday)", type: "tags", required: true },
          { name: "grace_minutes", label: "Late grace minutes", type: "number", min: 0 },
          select("employee_id", "Employee override", peopleOptions(people), false),
          select("department_id", "Department override", peopleOptions(units.filter(row => row.kind === "Department")), false),
          select("location_id", "Location override", peopleOptions(units.filter(row => row.kind === "Location")), false),
        ]} label="Save schedule" onSave={async body => {
          await send("/schedules", { ...body, weekdays: Array.isArray(body.weekdays) ? body.weekdays.map(Number) : [],
            grace_minutes: Number(body.grace_minutes), employee_id: numericId(body.employee_id),
            department_id: numericId(body.department_id), location_id: numericId(body.location_id) }); changed();
        }} /></Expand>
      <Records rows={schedules.data} columns={["name", "starts", "ends", "timezone", "weekdays", "grace_minutes"]} />
    </Card>}
    <Card title="Leave requests and team calendar">
      {access.employee_id && <Expand title="Request leave"><Form fields={[
        select("type_id", "Leave type", peopleOptions(policies.data || [])), dateField("starts_on", "From"), dateField("ends_on", "Through"),
        reason, select("document_id", "Supporting document", supporting.data?.filter(row => row.category === "Supporting").map(row => ({
          value: row.id, label: String(row.filename),
        })), false),
      ]} label="Submit leave request" onSave={async body => {
        await send("/leave/requests", { ...body, type_id: Number(body.type_id), document_id: numericId(body.document_id) }); changed();
      }} /></Expand>}
      <QueryState state={leave} />
      <Expand title="Approved leave calendar"><LeaveCalendar rows={leave.data || []} name={name} /></Expand>
      <Records rows={leave.data?.map(row => ({ ...row, employee: name(row.employee_id), leave_type: policies.data?.find(type => type.id === row.type_id)?.name }))}
        columns={["employee", "leave_type", "starts_on", "ends_on", "status", "reason"]} actions={row => {
          const own = row.employee_id === access.employee_id;
          const options = row.status === "Pending" ? (own ? ["Withdraw"] : access.hr || access.manages_team ? ["Approve", "Reject"] : [])
            : row.status === "Approved" && (access.hr || access.manages_team) ? ["Cancel"] : [];
          return options.length > 0 && <Expand title="Leave decision"><Form fields={[select("decision", "Decision", options), note]}
            label="Save leave decision" onSave={async body => { await send("/leave/requests/" + row.id + "/decision", body); changed(); }} /></Expand>;
        }} />
    </Card>
    <Card title="Leave balances and transactions">
      <label className="block text-sm">Employee<select className={control} value={balanceEmployee || ""} onChange={event => setBalanceEmployee(numericId(event.target.value))}>
        <option value="">Select an employee</option>{people.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
      </select></label>
      <QueryState state={balances} />
      <Records rows={balances.data?.map(row => ({ ...row, id: Number(row.type_id) }))} columns={["name", "remaining"]} />
      {access.hr && balanceEmployee && <Expand title="Record a leave transaction"><Form fields={[
        select("type_id", "Leave type", peopleOptions(policies.data || [])), { name: "reference", label: "Period or adjustment reference", required: true },
        select("kind", "Transaction", ["Grant", "Accrual", "Carry forward", "Encashment", "Adjustment"]),
        dateField("effective_on", "Effective date"), { name: "units", label: "Days", type: "number", required: true }, reason,
      ]} label="Post transaction" onSave={async body => {
        await send("/employees/" + balanceEmployee + "/leave-ledger", { ...body, type_id: Number(body.type_id) }); changed();
      }} /></Expand>}
      <Expand title="Transaction history"><QueryState state={ledger} /><Records rows={ledger.data} columns={["effective_on", "reference", "units", "reason"]} /></Expand>
    </Card>
    {access.hr && <Card title="Leave policies"><Expand title="Add or update a leave policy">
      <Form fields={[
        { name: "name", label: "Leave type name", required: true }, select("approval", "Approvals", ["Manager", "HR", "Manager then HR"]),
        { name: "eligibility", label: "Eligible employment types", type: "multi", options: peopleOptions(units.filter(row => row.kind === "Employment type")) },
        { name: "accrual_per_period", label: "Days per accrual", type: "number", min: 0 },
        { name: "carry_forward_limit", label: "Carry-forward limit", type: "number", min: 0 },
        { name: "leave_year_month", label: "Leave year starts in month", type: "number", min: 1, max: 12 },
        { name: "paid", label: "Paid leave", type: "check" }, { name: "requires_document", label: "Supporting document required", type: "check" },
        { name: "encashment", label: "Allow encashment", type: "check" },
      ]} label="Save leave policy" onSave={async body => {
        await send("/leave/types", { ...body, accrual_per_period: body.accrual_per_period ?? 0,
          carry_forward_limit: body.carry_forward_limit ?? 0, leave_year_month: body.leave_year_month ?? 1 }, "PUT"); changed();
      }} />
    </Expand><Records rows={policies.data} columns={["name", "paid", "approval", "accrual_per_period", "carry_forward_limit", "encashment"]} /></Card>}
    <Card title="Holiday calendar">
      {access.hr && <Expand title="Add or update a holiday"><Form fields={[dateField("day", "Holiday date"), { name: "title", label: "Holiday name", required: true }]}
        label="Save holiday" onSave={async body => { await send("/holidays", body, "PUT"); changed(); }} /></Expand>}
      <QueryState state={holidays} /><Records rows={holidays.data} columns={["day", "title"]} />
    </Card>
    {!people.length && <Message>Link an employee profile to use self-service.</Message>}
  </>;
}
