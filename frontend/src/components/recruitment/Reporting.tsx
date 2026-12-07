"use client";

import Link from "next/link";
import { useState } from "react";
import { type Access, type Activity, type Input, type Interview, type Job, type Staff, button, DateText, download,
  Fields, Form, formQuery, grid, Message, primary, queryString, recruitRoles, request, send, sources, stages, surface,
  useAction, useResource } from "./shared";

type DashboardData = {
  total_candidates: number; new_candidates: number; offers_released: number; offers_accepted: number;
  offer_acceptance_rate: number | null; stages: Record<string, number>;
  jobs: { id: number; title: string; vacancies: number; status: string; funnel: Record<string, number>; time_to_fill_days: number | null }[];
  sources: Record<string, Record<string, number>>; recruiters: Record<string, Record<string, number>>;
  stage_conversion: Record<string, number>; interview_outcomes: Record<string, number>; rejection_reasons: Record<string, number>;
  upcoming_interviews: Interview[];
};
type Reminder = { kind: string; application_id?: number; interview_id?: number; job_id?: number };

function Breakdown({ title, counts }: { title: string; counts: Record<string, number> }) {
  return <article className={surface}><h3 className="mb-3 font-semibold">{title}</h3>
    {Object.keys(counts).length ? <dl className="space-y-2 text-sm">{Object.entries(counts).map(([label, value]) =>
      <div className="flex justify-between gap-2" key={label}><dt>{label}</dt><dd className="font-medium">{value}</dd></div>)}</dl>
      : <Message>No matching activity.</Message>}
  </article>;
}

export function Reminders({ access }: { access: Access }) {
  const data = useResource<Reminder[]>("/reminders");
  if (data.error) return <Message error={data.error} />;
  return <article className={surface}><h3 className="mb-3 font-semibold">Recruitment reminders</h3>
    {data.loading && <Message>Loading reminders…</Message>}
    {!data.loading && !data.data?.length && <Message>No pending reminders.</Message>}
    <ul className="space-y-2 text-sm">{data.data?.map((item, index) => <li key={index}>
      {access.role === "Interviewer" || item.interview_id ? <Link className="text-primary hover:underline" href="/recruitment?view=calendar">{item.kind}</Link>
        : item.application_id ? <Link className="text-primary hover:underline" href={"/recruitment?view=pipeline&application_id=" + item.application_id}>{item.kind}</Link>
        : <Link className="text-primary hover:underline" href="/recruitment?view=jobs">{item.kind}{item.job_id ? " · Job " + item.job_id : ""}</Link>}
    </li>)}</ul>
  </article>;
}

export function Reports({ access, staff }: { access: Access; staff: Staff[] }) {
  const [filters, setFilters] = useState(new URLSearchParams());
  const jobs = useResource<Job[]>("/jobs?limit=100");
  const report = useResource<DashboardData>("/dashboard" + queryString(filters));
  const action = useAction();
  const data = report.data;
  const fields: Input[] = [
    { name: "start", label: "From", type: "date" }, { name: "end", label: "Through", type: "date" },
    { name: "department", label: "Department" }, { name: "source", label: "Source", type: "select", options: sources },
    { name: "job_id", label: "Requisition", type: "select", options: jobs.data?.map(job => ({ value: job.id, label: job.title })) },
    { name: "recruiter_id", label: "Recruiter", type: "select", options: staff.filter(member => member.role !== "Interviewer").map(member => ({ value: member.id, label: member.name })) },
    { name: "status", label: "Application stage", type: "select", options: stages },
  ];
  return <section className="space-y-4">
    <h2 className="text-xl font-semibold">Recruitment dashboard</h2>
    <form className={surface + " space-y-3"} key={filters.toString()} onSubmit={event => {
      event.preventDefault(); setFilters(formQuery(event.currentTarget));
    }}>
      <Fields fields={fields} values={Object.fromEntries(filters)} />
      <div className="flex flex-wrap gap-2"><button className={primary}>Apply filters</button>
        {filters.size > 0 && <button type="button" className={button} onClick={() => setFilters(new URLSearchParams())}>Clear filters</button>}
        {access.permissions.exports && ["recruitment", "candidates"].flatMap(kind => ["csv", "xlsx"].map(format =>
          <button key={kind + format} type="button" className={button} disabled={action.busy} onClick={() => {
            const query = new URLSearchParams(filters); query.set("report", kind); query.set("format", format);
            void action.run(() => download("/reports/export?" + query, kind + "." + format));
          }}>{kind === "candidates" ? "Candidates " : "Report "}{format.toUpperCase()}</button>))}
      </div>
      {action.problem && <Message error={action.problem} />}
    </form>
    {report.error && <Message error={report.error} />}
    {report.loading && <Message>Loading recruitment reports…</Message>}
    {data && <>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">{[
        ["Total candidates", data.total_candidates], ["New candidates", data.new_candidates], ["Offers released", data.offers_released],
        ["Offers accepted", data.offers_accepted], ["Acceptance rate", data.offer_acceptance_rate === null ? "—" : data.offer_acceptance_rate + "%"],
      ].map(([label, value]) => <div className={surface} key={label}><p className="text-sm text-muted-foreground">{label}</p>
        <p className="text-2xl font-semibold">{value}</p></div>)}</div>
      <div className={grid}>
        <Breakdown title="Application stages" counts={data.stages} />
        <Breakdown title="Applications reaching each stage" counts={data.stage_conversion} />
        <Breakdown title="Interview outcomes" counts={data.interview_outcomes} />
        <Breakdown title="Rejection reasons" counts={data.rejection_reasons} />
        {Object.entries(data.sources).map(([name, counts]) => <Breakdown key={name} title={"Source · " + name} counts={counts} />)}
        {Object.entries(data.recruiters).map(([id, counts]) => <Breakdown key={id} title={"Recruiter · " + (staff.find(member => member.id === Number(id))?.name || id)} counts={counts} />)}
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        <article className={surface}><h3 className="mb-3 font-semibold">Job funnel and vacancy progress</h3>
          {data.jobs.map(job => <div key={job.id} className="border-t border-border py-2 text-sm">
            <Link className="font-medium text-primary hover:underline" href={"/recruitment?view=pipeline&job_id=" + job.id}>{job.title}</Link>
            <p>{job.status} · {job.funnel.Joined || 0}/{job.vacancies} filled{job.time_to_fill_days != null && " · " + job.time_to_fill_days + " days to fill"}</p>
            <p className="text-muted-foreground">{Object.entries(job.funnel).map(([key, value]) => key + " " + value).join(" · ")}</p>
          </div>)}</article>
        <article className={surface}><h3 className="mb-3 font-semibold">Upcoming interviews</h3>
          {data.upcoming_interviews.length ? data.upcoming_interviews.map(item => <p className="border-t border-border py-2 text-sm" key={item.id}>
            <Link href="/recruitment?view=calendar" className="text-primary hover:underline">{item.round_name}</Link> · <DateText value={item.starts_at} zone={item.timezone} />
          </p>) : <Message>No upcoming interviews match these filters.</Message>}
        </article>
      </div>
    </>}
    <Reminders access={access} />
  </section>;
}

const permissions: Array<[string, string]> = [
  ["documents", "Private documents"], ["compensation", "Compensation fields"], ["confidential_feedback", "Confidential feedback"],
  ["exports", "Report exports"], ["duplicates", "Duplicate override"],
];
const grouped = [["department_rounds", "Interview rounds by department"], ["department_rubrics", "Evaluation forms by department"],
  ["role_rubrics", "Evaluation forms by job title"]];

function parseGroups(value: string) {
  return Object.fromEntries(value.split("\n").filter(line => line.trim()).map(line => {
    const divider = line.indexOf(":");
    const key = line.slice(0, divider).trim();
    const values = line.slice(divider + 1).split(",").map(part => part.trim()).filter(Boolean);
    if (divider < 1 || !key || !values.length) throw new Error("Use one name and comma-separated list per line, separated by a colon.");
    return [key, values];
  }));
}

export function AdminSettings({ access, staff, changed }: { access: Access; staff: Staff[]; changed: () => void }) {
  const [revision, refresh] = useState(0);
  const [purging, setPurging] = useState<number>();
  const [showAudit, setShowAudit] = useState(false);
  const retention = useResource<{ id: number; name: string; pending: boolean }[]>("/retention", revision);
  const audit = useResource<Activity[]>(showAudit ? "/audit" : null, revision);
  const revoke = useAction(changed);
  const settings = access.settings;
  const fields: Input[] = [
    { name: "job_approval", label: "Require requisition approval", type: "check" },
    { name: "offer_approval", label: "Require offer approval", type: "check" },
    ...[["additional_job_approvers", "Additional requisition approvers"], ["additional_offer_approvers", "Additional offer approvers"]].map(([name, label]): Input => ({
      name, label, type: "multi", help: "Levels follow the selected users in list order, after the primary approver.",
      options: staff.filter(member => member.role === "Admin" || (member.role === "HR Manager" && !member.department))
        .map(member => ({ value: member.id, label: member.name })),
    })),
    { name: "interview_rounds", label: "Default interview rounds", type: "tags" },
    { name: "rubric", label: "Default evaluation competencies", type: "tags" },
    { name: "stale_days", label: "Stale application after days", type: "number", min: 1, required: true },
    { name: "feedback_due_days", label: "Feedback due after days", type: "number", min: 0, required: true },
    { name: "approval_escalation_days", label: "Escalate approval after days", type: "number", min: 1, required: true },
    { name: "approval_escalation_user_id", label: "Escalate to", type: "select",
      options: staff.filter(member => member.role === "Admin" || member.role === "HR Manager").map(member => ({ value: member.id, label: member.name })) },
    { name: "retention_days", label: "Candidate retention days", type: "number", min: 1, help: "Leave unset until your company has an approved retention policy." },
    ...permissions.map(([name, label]): Input => ({ name, label: label + " roles", type: "tags", help: "Enter comma-separated recruitment role names." })),
    ...grouped.map(([name, label]): Input => ({ name, label, type: "textarea", help: "One line per group, for example Engineering: HR screening, Technical interview." })),
  ];
  const { department_rounds, department_rubrics, role_rubrics, permission_roles, ...common } = settings;
  const groupedSettings = { department_rounds, department_rubrics, role_rubrics };
  const defaults = {
    ...common, ...permission_roles,
    ...Object.fromEntries(grouped.map(([name]) => [name, Object.entries(groupedSettings[name as keyof typeof groupedSettings])
      .map(([label, values]) => label + ": " + values.join(", ")).join("\n")])),
  };
  return <section className="space-y-4">
    <h2 className="text-xl font-semibold">Recruitment settings</h2>
    <div className={surface + " space-y-4"}><h3 className="font-semibold">Recruitment team</h3>
      <Form fields={[
        { name: "user_id", label: "Company user", type: "select", required: true,
          options: staff.filter(member => member.role !== "Admin").map(member => ({ value: member.id, label: member.name })) },
        { name: "role", label: "Recruitment role", type: "select", options: recruitRoles, required: true },
        { name: "department", label: "HR Manager's department scope", help: "Leave blank to grant access across departments." },
      ]} label="Save membership" onSave={async body => {
        await send("/staff/" + body.user_id, { role: body.role, department: body.department }, "PUT"); changed();
      }} />
      {revoke.problem && <Message error={revoke.problem} />}
      <ul className="space-y-2">{staff.filter(member => recruitRoles.includes(member.role)).map(member =>
        <li className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-2 text-sm" key={member.id}>
          <span>{member.name} · {member.role} {member.department && " · " + member.department}</span>
          <button className={button} disabled={revoke.busy} onClick={() => void revoke.run(() => request("/staff/" + member.id, { method: "DELETE" }))}>Revoke recruitment access</button>
        </li>)}</ul>
    </div>
    <div className={surface + " space-y-4"}><h3 className="font-semibold">Workflow and confidentiality</h3>
      <Form fields={fields} values={defaults} label="Save settings" onSave={async body => {
        const permission_roles = Object.fromEntries(permissions.map(([name]) => [name, body[name] || []]));
        const groups = Object.fromEntries(grouped.map(([name]) => [name, parseGroups(String(body[name] || ""))]));
        await send("/settings", { ...body, ...groups, permission_roles,
          approval_escalation_user_id: body.approval_escalation_user_id ? Number(body.approval_escalation_user_id) : null }, "PUT");
        changed();
      }} />
    </div>
    <div className={surface + " space-y-3"}>
      <h3 className="font-semibold">Retention review</h3>
      {retention.error && <Message error={retention.error} />}
      {!retention.loading && !retention.data?.length && !retention.error && <Message>No candidate records are due for review.</Message>}
      {retention.data?.map(row => <div key={row.id} className="space-y-2 border-t border-border pt-2">
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
          <span>{row.name} {row.pending && " · Deletion pending"}</span>
          <button className={button} onClick={() => setPurging(purging === row.id ? undefined : row.id)}>{row.pending ? "Retry deletion" : "Review deletion"}</button>
        </div>
        {purging === row.id && <Form fields={[{ name: "text", label: "Approved deletion reason", required: true, type: "textarea" }]}
          label="Permanently delete candidate" onSave={async body => {
            await send("/candidates/" + row.id + "/purge", body);
            setPurging(undefined); refresh(value => value + 1);
          }}><Message>This removes the candidate’s files and closed recruitment history.</Message></Form>}
      </div>)}
    </div>
    <div className={surface + " space-y-3"}>
      <div className="flex justify-between gap-2"><h3 className="font-semibold">Audit history</h3>
        <button className={button} onClick={() => setShowAudit(!showAudit)}>{showAudit ? "Hide activity" : "Show recent activity"}</button></div>
      {audit.error && <Message error={audit.error} />}
      <ul className="space-y-2">{audit.data?.map(item => <li className="border-t border-border pt-2 text-sm" key={item.id}>
        {item.action.replaceAll("_", " ")} · {staff.find(member => member.id === item.actor_id)?.name || "User " + item.actor_id} · <DateText value={item.created_at} />
      </li>)}</ul>
    </div>
  </section>;
}
