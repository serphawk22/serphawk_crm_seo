"use client";

import { useState } from "react";
import { type Input, control, Form, Message, primary, useAction } from "@/components/recruitment/shared";
import { Card, Expand, QueryState, Records, Run, type Person, type Profile, type Row, type Staff, type Unit,
  dateField, display, download, numericId, peopleOptions, reason, request, select, send, useHR } from "./shared";

const kinds = ["Department", "Designation", "Location", "Employment type", "Legal entity", "Cost centre"];
const unitsByField: Record<string, string> = {
  department_id: "Department", designation_id: "Designation", location_id: "Location", employment_type_id: "Employment type",
  legal_entity_id: "Legal entity", cost_centre_id: "Cost centre",
};
const statuses = ["Pre-joining", "Active", "Probation", "Notice Period", "On Leave", "Suspended"];
const personFields: Input[] = [
  { name: "name", label: "Name", required: true }, { name: "email", label: "Email", type: "email" },
  { name: "phone", label: "Phone" }, { name: "emergency_contact", label: "Emergency contact" },
];

export type MemberProps = { access: Profile; people: Person[]; staff: Staff[]; units: Unit[]; revision: number; changed: () => void };

export function Employees({ access, people, staff, units, revision, changed }: MemberProps) {
  const [selected, setSelected] = useState<number>();
  const handoffs = useHR<Row[]>(access.hr ? "/handoffs" : null, revision);
  const profile = useHR<Person & { history: Row[]; activity: Row[] }>(selected ? "/employees/" + selected : null, revision);
  const employee = profile.data;
  const selectedManager = employee && people.find(item => item.id === employee.manager_id);
  const orgFields = Object.entries(unitsByField).map(([field, kind], index) =>
    select(field, kind, peopleOptions(units.filter(unit => unit.kind === kind)), index < 4));
  const systemFields: Input[] = [
    select("manager_id", "Reporting manager", peopleOptions(people.filter(person => person.status !== "Exited")), false),
    ...(access.role === "Admin" ? [select("account_id", "CRM login", peopleOptions(staff), false)] : []),
  ];
  const fields: Input[] = [...personFields, ...orgFields, ...systemFields, dateField("joined_on", "Joining date"),
    select("status", "Employment status", statuses), dateField("probation_ends_on", "Probation ends", false)];
  const unitLabel = (value: unknown) => units.find(unit => unit.id === value)?.name;
  return <>
    {access.hr && <Card title="Employee administration">
      <Expand title="Add an employee"><Form fields={fields} values={{ status: "Active" }} label="Create employee" onSave={async body => {
        const values = Object.fromEntries(Object.keys(unitsByField).map(key => [key, numericId(body[key])]));
        const row = await send<Person>("/employees", { ...body, ...values, manager_id: numericId(body.manager_id), account_id: numericId(body.account_id) });
        setSelected(row.id); changed();
      }} /></Expand>
      <Expand title="Joining handoffs from Recruitment">
        <QueryState state={handoffs} />
        <Records rows={handoffs.data} columns={["candidate_name", "job_title", "joined_on"]} actions={row =>
          <Expand title="Convert"><Form fields={systemFields} label="Create linked employee" onSave={async values => {
            const result = await send<Person>("/handoffs/" + row.id + "/convert", {
              manager_id: numericId(values.manager_id), account_id: numericId(values.account_id),
            });
            setSelected(result.id); changed();
          }} /></Expand>} />
      </Expand>
    </Card>}
    <Card title={access.hr ? "Employee directory" : "My profile and team"}>
      <Records rows={people.map(row => ({ ...row, department: unitLabel(row.department_id), designation: unitLabel(row.designation_id) }))}
        columns={["employee_code", "name", "department", "designation", "status", "joined_on"]} actions={row =>
          <button className="text-sm font-medium text-primary hover:underline" onClick={() => setSelected(row.id)}>Open profile</button>} />
    </Card>
    <QueryState state={profile} />
    {employee && <>
      <Card title={employee.name + " · " + employee.employee_code}>
        <dl className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
          {[["Status", employee.status], ["Reporting manager", selectedManager?.name], ["Department", unitLabel(employee.department_id)],
            ["Designation", unitLabel(employee.designation_id)], ["Location", unitLabel(employee.location_id)],
            ["Employment type", unitLabel(employee.employment_type_id)], ["Legal entity", unitLabel(employee.legal_entity_id)],
            ["Cost centre", unitLabel(employee.cost_centre_id)], ["Email", employee.email], ["Phone", employee.phone],
            ["Emergency contact", employee.emergency_contact], ["Probation ends", employee.probation_ends_on]].map(([name, value]) =>
            <div key={String(name)}><dt className="text-muted-foreground">{String(name)}</dt><dd>{display(value)}</dd></div>)}
        </dl>
        {(access.hr || employee.id === access.employee_id) &&
          <ChangeForm employee={employee} access={access} staff={staff} fields={access.hr ? [...personFields, ...orgFields, ...systemFields,
            select("status", "Employment status", statuses, false), dateField("probation_ends_on", "Probation ends", false)] : personFields} changed={changed} />}
        {access.hr && <Expand title="Employment history"><Records rows={employee.history} columns={["kind", "effective_on", "previous", "proposed"]} /></Expand>}
        {access.hr && <Expand title="Audit history"><Records rows={employee.activity} columns={["created_at", "action", "actor_id"]} /></Expand>}
      </Card>
      {(access.hr || employee.id === access.employee_id) &&
        <Documents employee={employee} access={access} revision={revision} changed={changed} />}
    </>}
  </>;
}

function ChangeForm({ employee, access, staff, fields, changed }: {
  employee: Person; access: Profile; staff: Staff[]; fields: Input[]; changed: () => void;
}) {
  const [item, setItem] = useState(fields[0].name);
  const field = fields.find(field => field.name === item) || fields[0];
  return <Expand title="Request profile or employment change">
    <label className="text-sm">Field to update<select className={control} value={item} onChange={e => setItem(e.target.value)}>
      {fields.map(field => <option key={field.name} value={field.name}>{field.label}</option>)}</select></label>
    <div className="mt-3"><Form key={item} fields={[
      { ...field, name: "value" }, dateField("effective_on", "Effective date"), reason,
      ...(access.hr ? [select("kind", "Change type", ["Profile update", "Promotion", "Transfer", "Reporting change", "Employment change"]),
        { name: "approvers", label: "Approval levels", type: "multi", options: peopleOptions(staff.filter(user => user.id !== access.user_id)),
          help: "Select eligible approvers in list order." } as Input] : []),
    ]} label="Request change" onSave={async body => {
      const value = item.endsWith("_id") ? numericId(body.value) : body.value;
      await send("/employees/" + employee.id + "/changes", { kind: body.kind || "Profile update", reason: body.reason,
        effective_on: body.effective_on, changes: { [item]: value }, approvers: body.approvers || [] });
      changed();
    }} /></div>
  </Expand>;
}

function Documents({ employee, access, revision, changed }: { employee: Person; access: Profile; revision: number; changed: () => void }) {
  const docs = useHR<Row[]>("/employees/" + employee.id + "/documents", revision);
  const { run, problem, busy } = useAction(changed);
  return <Card title="Employee documents">
    <form className="flex flex-wrap items-end gap-2" onSubmit={event => {
      event.preventDefault();
      const form = event.currentTarget;
      const data = new FormData(form);
      if (!data.get("expires_on")) data.delete("expires_on");
      void run(async () => { await send("/employees/" + employee.id + "/documents", data); form.reset(); });
    }}>
      <label className="text-sm">File<input className={control} name="file" type="file" accept=".pdf,.doc,.docx,.jpg,.jpeg,.png" required /></label>
      <label className="text-sm">Category<select name="category" className={control}>
        {["Identity", "Address", "Education", "Experience", "Bank details", "Signed policy", "Supporting"].map(value => <option key={value}>{value}</option>)}
      </select></label>
      <label className="text-sm">Expiry date<input className={control} type="date" name="expires_on" /></label>
      <button className={primary} disabled={busy}>Upload</button>
    </form>
    {problem && <Message error={problem} />}
    <QueryState state={docs} />
    <Records rows={docs.data} columns={["filename", "category", "verification", "expires_on"]} actions={row => <div className="flex flex-wrap gap-2">
      <Run title="Download" action={() => download("/documents/" + row.id + "/download", String(row.filename))} />
      {access.hr && row.verification !== "Verified" && <Run title="Verify" action={() => send("/documents/" + row.id + "/verify", {})} changed={changed} />}
      {access.role === "Admin" && <Expand title="Remove document"><Form fields={[{ name: "text", label: "Approved deletion reason", required: true }]}
        label="Permanently delete document" onSave={async body => { await send("/documents/" + row.id + "/delete", body); changed(); }} /></Expand>}
    </div>} />
  </Card>;
}

export function Administration({ access, staff, units, people, changed }: MemberProps) {
  return <>
    <Card title="Organization">
      <Form fields={[select("kind", "Type", kinds), { name: "name", label: "Name", required: true }]}
        label="Add organizational unit" onSave={async body => { await send("/organization", body); changed(); }} />
      <Records rows={units} columns={["kind", "name"]} actions={row =>
        <Expand title="Rename"><Form values={{ name: String(row.name) }} fields={[{ name: "name", label: "Name", required: true }]}
          label="Save name" onSave={async body => { await send("/organization/" + row.id, { ...body, kind: row.kind }, "PATCH"); changed(); }} /></Expand>} />
    </Card>
    {access.role === "Admin" && <Card title="HRMS permissions">
      <Form fields={[select("user_id", "Staff account", peopleOptions(staff)), select("role", "HRMS role", ["HR Manager", "Payroll"])]}
        label="Grant HRMS role" onSave={async body => { await send("/staff/" + body.user_id, { role: body.role }, "PUT"); changed(); }} />
      <Records rows={staff.filter(item => ["HR Manager", "Payroll"].includes(item.role))} columns={["name", "role"]}
        actions={row => <Run title="Revoke HRMS role" action={() => request("/staff/" + row.id, { method: "DELETE" })} changed={changed} />} />
      <p className="text-sm text-muted-foreground">{people.filter(row => row.account_id).length} employee profiles have linked accounts.</p>
    </Card>}
  </>;
}

export function Onboarding({ access, staff, people, revision, changed }: MemberProps) {
  const tasks = useHR<Row[]>("/onboarding", revision);
  return <Card title="Onboarding checklist">
    {access.hr && <Expand title="Assign an onboarding item"><Form fields={[
      select("employee_id", "Employee", peopleOptions(people)), select("owner_id", "Task owner", peopleOptions(staff)),
      { name: "title", label: "Task", required: true }, select("kind", "Type", ["Task", "Verification", "Induction", "Policy acknowledgement"]),
      dateField("due_on", "Due date"),
    ]} label="Assign task" onSave={async body => { await send("/employees/" + body.employee_id + "/onboarding", { ...body, owner_id: Number(body.owner_id) }); changed(); }} /></Expand>}
    <QueryState state={tasks} />
    <Records rows={tasks.data?.map(row => ({ ...row, employee: people.find(employee => employee.id === row.employee_id)?.name,
      owner: staff.find(member => member.id === row.owner_id)?.name || row.owner_id, status: row.completed_at ? "Complete" : "Pending" }))}
      columns={["employee", "title", "kind", "owner", "due_on", "status", "remarks"]} actions={row => (access.hr || row.owner_id === access.user_id) &&
        <Expand title={row.completed_at ? "Reopen" : "Complete"}><Form fields={[{ name: "remarks", label: "Remarks" }]} label="Save task" onSave={async body => {
          await send("/onboarding/" + row.id, { ...body, completed: !row.completed_at }, "PATCH"); changed();
        }} /></Expand>} />
  </Card>;
}

export function ChangeQueue({ access, revision, changed }: MemberProps) {
  const queue = useHR<Row[]>("/changes", revision);
  return <Card title="Employee change approvals">
    <QueryState state={queue} />
    <Records rows={queue.data} columns={["employee_id", "kind", "effective_on", "previous", "proposed", "status", "reason"]} actions={row => {
      const current = Array.isArray(row.approvers) ? row.approvers[Number(row.approval_step)] : null;
      if (row.status === "Approved" && access.hr) return <Run title="Apply effective change" changed={changed} action={() => send("/changes/" + row.id + "/apply", {})} />;
      if (row.status !== "Pending" || current !== access.user_id) return null;
      return <Expand title="Review"><Form fields={[select("decision", "Decision", ["Approve", "Reject"]), { name: "remarks", label: "Remarks" }]}
        label="Save decision" onSave={async body => { await send("/changes/" + row.id + "/decision", body); changed(); }} /></Expand>;
    }} />
  </Card>;
}
