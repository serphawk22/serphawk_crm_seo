"use client";

import Link from "next/link";
import { useState } from "react";
import { type Access, type Candidate, type Input, type Job, type Payload, type Staff, type Profile,
  button, canRecruit, control, download, Fields, Form, formQuery, grid, isLead, Message, primary, queryString,
  send, sources, stages, surface, useAction, useResource } from "./shared";

const recruiters = (staff: Staff[]) => staff.filter(person => ["Admin", "HR Manager", "Recruiter"].includes(person.role));
const option = (person: Staff) => ({ value: person.id, label: person.name });

const jobStatuses: Record<string, string[]> = {
  Draft: ["Pending Approval", "Open", "Closed"],
  "Pending Approval": ["Open", "Draft", "Closed"],
  Open: ["On Hold", "Closed"],
  "On Hold": ["Open", "Closed"],
  Filled: ["Closed"],
};

export function Jobs({ access, staff }: { access: Access; staff: Staff[] }) {
  const [revision, refresh] = useState(0);
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<Job | "new" | null>(null);
  const [decision, setDecision] = useState<Job | null>(null);
  const jobs = useResource<Job[]>("/jobs?offset=" + offset, revision);
  const fields: Input[] = [
    { name: "code", label: "Job ID", required: true }, { name: "title", label: "Designation", required: true },
    { name: "department", label: "Department", required: true, disabled: !!access.department },
    { name: "recruiter_id", label: "Recruiter", type: "select", options: recruiters(staff).map(option), required: true },
    { name: "manager_id", label: "Hiring manager", type: "select", options: staff.filter(person => ["Admin", "HR Manager", "Hiring Manager"].includes(person.role)).map(option), required: true },
    { name: "vacancies", label: "Vacancies", type: "number", min: 1, required: true },
    { name: "location", label: "Location" }, { name: "employment_type", label: "Employment type" },
    { name: "qualification", label: "Qualification" }, { name: "skills", label: "Required skills", type: "tags" },
    { name: "min_experience", label: "Minimum experience (years)", type: "number", min: 0 },
    { name: "max_experience", label: "Maximum experience (years)", type: "number", min: 0 },
    { name: "salary_budget", label: "Salary or CTC budget", disabled: !access.permissions.compensation },
    { name: "priority", label: "Priority", type: "select", options: ["Low", "Normal", "High", "Urgent"], required: true },
    { name: "target_date", label: "Target date", type: "date" },
    { name: "interview_rounds", label: "Interview rounds", type: "tags", help: "Leave blank to use department rounds." },
    { name: "description", label: "Description", type: "textarea" }, { name: "responsibilities", label: "Responsibilities", type: "textarea" },
  ];
  return <section className="space-y-4">
    <div className="flex items-center justify-between gap-3">
      <h2 className="text-xl font-semibold">Requisitions</h2>
      {isLead(access) && <button className={primary} onClick={() => setEditing("new")}>New requisition</button>}
    </div>
    {editing && <div className={surface}>
      <div className="mb-4 flex justify-between gap-3"><h3 className="font-semibold">{editing === "new" ? "New requisition" : "Edit " + editing.code}</h3>
        <button className={button} onClick={() => setEditing(null)}>Cancel</button></div>
      <Form key={editing === "new" ? editing : editing.id} fields={fields}
        values={editing === "new" ? { vacancies: 1, priority: "Normal", department: access.department } : editing}
        label="Save requisition" onSave={async body => {
          const payload = { ...body, department: access.department || body.department, recruiter_id: Number(body.recruiter_id), manager_id: Number(body.manager_id) };
          await send(editing === "new" ? "/jobs" : "/jobs/" + editing.id, payload, editing === "new" ? "POST" : "PATCH");
          setEditing(null); refresh(value => value + 1);
        }} />
    </div>}
    {jobs.error && <Message error={jobs.error} />}
    {jobs.loading && <Message>Loading requisitions…</Message>}
    {!jobs.loading && !jobs.error && !jobs.data?.length && <Message>No requisitions on this page.</Message>}
    <div className="grid gap-3 lg:grid-cols-2">{jobs.data?.map(job => <article key={job.id} className={surface}>
      <div className="flex items-start justify-between gap-3"><div>
        <p className="text-xs font-medium text-muted-foreground">{job.code} · {job.department}</p>
        <h3 className="mt-1 text-lg font-semibold">{job.title}</h3>
      </div><span className="rounded-full bg-muted px-2 py-1 text-xs">{job.status}</span></div>
      <p className="my-3 text-sm">{job.description}</p>
      <details className="my-2 text-sm"><summary className="cursor-pointer font-medium">Requisition details</summary>
        <dl className={grid + " mt-3"}>{[
          ["Location", job.location], ["Employment type", job.employment_type], ["Qualification", job.qualification],
          ["Required skills", job.skills?.join(", ")], ["Minimum years", job.min_experience], ["Maximum years", job.max_experience],
          ["Salary budget", job.salary_budget], ["Priority", job.priority], ["Target date", job.target_date],
          ["Hiring manager", staff.find(person => person.id === job.manager_id)?.name], ["Responsibilities", job.responsibilities],
        ].filter(([, value]) => value != null && value !== "").map(([label, value]) =>
          <div key={String(label)}><dt className="text-xs text-muted-foreground">{String(label)}</dt><dd className="whitespace-pre-wrap break-words">{String(value)}</dd></div>)}</dl>
      </details>
      {job.status === "Pending Approval" && <p className="pb-2 text-sm">Approval level {job.approval_step + 1} of {job.approval_queue.length || 1}</p>}
      <p className="text-sm text-muted-foreground">{job.vacancies} {job.vacancies === 1 ? "vacancy" : "vacancies"} · {staff.find(person => person.id === job.recruiter_id)?.name || "Assigned recruiter"}</p>
      <div className="my-3 flex flex-wrap gap-2">{Object.entries(job.funnel || {}).map(([stage, count]) =>
        <span key={stage} className="rounded-md bg-muted px-2 py-1 text-xs">{stage} {count}</span>)}</div>
      <div className="flex flex-wrap gap-2">
        <Link className={button} href={"/recruitment?view=pipeline&job_id=" + job.id}>View applications</Link>
        {isLead(access) && ["Draft", "Open", "On Hold"].includes(job.status) && <button className={button} onClick={() => setEditing(job)}>Edit</button>}
        {jobStatuses[job.status] && (isLead(access) || ((job.approval_queue[job.approval_step] || job.manager_id) === access.user_id && job.status === "Pending Approval")) &&
          <button className={button} onClick={() => setDecision(decision?.id === job.id ? null : job)}>Change status</button>}
      </div>
      {decision?.id === job.id && <div className="mt-4"><Form fields={[
        { name: "status", label: "Status", type: "select", required: true,
          options: jobStatuses[job.status].filter(status => {
            if (access.settings.job_approval && job.status === "Draft" && status === "Open") return false;
            if (job.status !== "Pending Approval") return true;
            if (status === "Closed") return isLead(access);
            return access.role === "Admin" || (job.approval_queue[job.approval_step] || job.manager_id) === access.user_id;
          }).map(status => ({ value: status, label: job.status === "Pending Approval" && status === "Open" ? "Approve this level" : status })) },
        { name: "reason", label: "Decision reason", type: "textarea" },
      ]} label="Save decision" onSave={async body => {
        await send("/jobs/" + job.id + "/decision", body);
        setDecision(null); refresh(value => value + 1);
      }} /></div>}
    </article>)}</div>
    <Pager offset={offset} size={jobs.data?.length || 0} onChange={setOffset} />
  </section>;
}

export function Pager({ offset, size, onChange }: { offset: number; size: number; onChange: (offset: number) => void }) {
  if (offset === 0 && size < 50) return null;
  return <div className="flex gap-2"><button className={button} disabled={!offset} onClick={() => onChange(offset - 50)}>Previous</button>
    <button className={button} disabled={size < 50} onClick={() => onChange(offset + 50)}>Next</button></div>;
}

export function candidateFields(access: Access, staff: Staff[]): Input[] {
  const fields: Input[] = [
    { name: "name", label: "Full name", required: true }, { name: "email", label: "Email", type: "email" },
    { name: "phone", label: "Phone" }, { name: "location", label: "Location" },
    { name: "source", label: "Source", type: "select", options: sources, required: true },
    { name: "first_source_date", label: "First sourced", type: "date" },
    { name: "current_company", label: "Current company" }, { name: "designation", label: "Designation" },
    { name: "experience", label: "Experience (years)", type: "number", min: 0 },
    { name: "education", label: "Education or qualification" }, { name: "skills", label: "Skills", type: "tags" },
    { name: "notice_period", label: "Notice period (days)", type: "number", min: 0 },
    { name: "availability", label: "Availability" },
    { name: "referral_details", label: "Referral or agency details", type: "textarea" },
    { name: "consent_notes", label: "Consent and source notes", type: "textarea" },
  ];
  if (isLead(access)) fields.push({ name: "recruiter_id", label: "Recruiter", type: "select", options: recruiters(staff).map(option) });
  if (access.permissions.compensation) fields.push(
    { name: "current_ctc", label: "Current CTC", type: "number", min: 0 },
    { name: "expected_ctc", label: "Expected CTC", type: "number", min: 0 }, { name: "currency", label: "CTC currency", required: true },
  );
  if (access.permissions.duplicates) fields.push({ name: "duplicate_reason", label: "Reason for keeping a duplicate", help: "Leave blank unless an existing match has been reviewed." });
  return fields;
}

export function CandidateForm({ access, staff, candidate, suggestions, onSaved }: {
  access: Access; staff: Staff[]; candidate?: Candidate; suggestions?: Payload; onSaved: (candidate: Candidate) => void;
}) {
  const [duplicateLinks, setDuplicateLinks] = useState<{ id: number; name: string }[]>([]);
  return <Form fields={candidateFields(access, staff)}
    values={{ source: "Other", currency: "INR", recruiter_id: access.user_id, ...candidate, ...suggestions }}
    label={candidate ? "Save profile" : "Create candidate"} onSave={async body => {
      setDuplicateLinks([]);
      if (body.recruiter_id) body.recruiter_id = Number(body.recruiter_id);
      else delete body.recruiter_id;
      try {
        const saved = await send<Candidate>(candidate ? "/candidates/" + candidate.id : "/candidates", body, candidate ? "PATCH" : "POST");
        onSaved(saved);
      } catch (error) {
        if (error && typeof error === "object" && "detail" in error && error.detail && typeof error.detail === "object" && "matches" in error.detail) {
          setDuplicateLinks(error.detail.matches as { id: number; name: string }[]);
        }
        throw error;
      }
    }}>
    {duplicateLinks.length > 0 && <div className="flex flex-wrap gap-2" aria-label="Matching candidate profiles">
      {duplicateLinks.map(match => <Link className={button} key={match.id} href={"/recruitment/candidates/" + match.id}>{match.name}</Link>)}
    </div>}
  </Form>;
}

const searchFields: Input[] = [
  { name: "q", label: "Name, contact, job or resume keywords" },
  { name: "source", label: "Source", type: "select", options: sources },
  { name: "status", label: "Application stage", type: "select", options: stages },
  { name: "skill", label: "Skill" }, { name: "location", label: "Location" },
  { name: "department", label: "Department" }, { name: "company", label: "Current company" },
  { name: "designation", label: "Designation" }, { name: "education", label: "Qualification" },
  { name: "availability", label: "Availability" }, { name: "min_experience", label: "Minimum experience (years)", type: "number", min: 0 },
  { name: "max_experience", label: "Maximum experience (years)", type: "number", min: 0 },
  { name: "max_notice", label: "Maximum notice (days)", type: "number", min: 0 },
  { name: "start", label: "Created from", type: "date" }, { name: "end", label: "Created through", type: "date" },
];

export function Candidates({ access, staff }: { access: Access; staff: Staff[] }) {
  const [panel, setPanel] = useState<"new" | "import" | null>(null);
  const [revision, refresh] = useState(0);
  const [filters, setFilters] = useState(new URLSearchParams());
  const [offset, setOffset] = useState(0);
  const query = new URLSearchParams(filters);
  query.set("offset", String(offset));
  const candidates = useResource<Candidate[]>("/candidates" + queryString(query), revision);
  const jobs = useResource<Job[]>("/jobs?limit=100");
  const filterFields: Input[] = [...searchFields,
    { name: "job_id", label: "Previous requisition", type: "select", options: jobs.data?.map(job => ({ value: job.id, label: job.title })) },
    { name: "recruiter_id", label: "Recruiter", type: "select", options: recruiters(staff).map(option) },
  ];
  if (access.permissions.compensation) filterFields.push({ name: "max_expected_ctc", label: "Maximum expected CTC", type: "number", min: 0 });
  return <section className="space-y-4">
    <div className="flex flex-wrap justify-between gap-3"><h2 className="text-xl font-semibold">Candidates</h2>
      {canRecruit(access) && <div className="flex gap-2">
        <button className={button} onClick={() => setPanel(panel === "import" ? null : "import")}>Import spreadsheet</button>
        <button className={primary} onClick={() => setPanel(panel === "new" ? null : "new")}>New candidate</button>
      </div>}</div>
    {panel === "new" && <NewCandidate access={access} staff={staff} saved={() => { refresh(value => value + 1); setPanel(null); }} />}
    {panel === "import" && <CandidateImport changed={() => refresh(value => value + 1)} />}
    <form className={surface + " space-y-3"} key={filters.toString()} onSubmit={event => {
      event.preventDefault(); setFilters(formQuery(event.currentTarget)); setOffset(0);
    }}>
      <Fields fields={filterFields.slice(0, 3)} values={Object.fromEntries(filters)} />
      <details open={filterFields.slice(3).some(field => filters.has(field.name))}>
        <summary className="cursor-pointer text-sm font-medium">More search filters</summary>
        <div className="mt-3"><Fields fields={filterFields.slice(3)} values={Object.fromEntries(filters)} /></div>
      </details>
      <div className="flex gap-2"><button className={primary}>Search</button>
        {filters.size > 0 && <button type="button" className={button} onClick={() => { setFilters(new URLSearchParams()); setOffset(0); }}>Clear filters</button>}</div>
    </form>
    {candidates.error && <Message error={candidates.error} />}
    {candidates.loading && <Message>Searching candidates…</Message>}
    {!candidates.loading && !candidates.error && !candidates.data?.length && <Message>No candidates match these filters.</Message>}
    <div className="grid gap-3 lg:grid-cols-2">{candidates.data?.map(candidate => <article key={candidate.id} className={surface}>
      <Link className="font-semibold text-primary hover:underline" href={"/recruitment/candidates/" + candidate.id}>{candidate.name}</Link>
      <p className="text-sm text-muted-foreground">{[candidate.designation, candidate.current_company, candidate.location, candidate.source].filter(Boolean).join(" · ")}</p>
      {!!candidate.skills?.length && <p className="mt-2 text-sm">{candidate.skills.slice(0, 8).join(", ")}</p>}
      {candidate.snippet && <p className="mt-2 rounded bg-muted p-2 text-sm">{candidate.snippet}</p>}
    </article>)}</div>
    <Pager offset={offset} size={candidates.data?.length || 0} onChange={setOffset} />
  </section>;
}

function NewCandidate({ access, staff, saved }: { access: Access; staff: Staff[]; saved: () => void }) {
  const [resume, setResume] = useState<File>();
  const [suggestions, setSuggestions] = useState<{ suggestions: Payload; warning: string }>();
  const [created, setCreated] = useState<Candidate>();
  const action = useAction();
  async function attach(candidate: Candidate, file: File) {
    const data = new FormData();
    data.set("file", file);
    data.set("kind", "Resume");
    await send("/candidates/" + candidate.id + "/documents", data);
    saved();
  }
  return <article className={surface + " space-y-4"}>
    <h3 className="font-semibold">Register candidate</h3>
    {!created && access.permissions.documents && <div className="flex flex-wrap items-end gap-2">
      <label className="text-sm">Resume
        <input className={control} type="file" accept=".pdf,.doc,.docx" onChange={event => {
          setResume(event.target.files?.[0]); setSuggestions(undefined);
        }} />
      </label>
      <button type="button" className={button} disabled={!resume || action.busy} onClick={() => {
        if (!resume) return;
        const data = new FormData(); data.set("file", resume);
        void action.run(async () => setSuggestions(await send("/resumes/preview", data)));
      }}>Extract resume details</button>
    </div>}
    {suggestions && <Message>{suggestions.warning || "Review the suggested values before saving."}</Message>}
    {action.problem && <Message error={action.problem} />}
    {created ? <div className="flex flex-wrap items-center gap-2">
      <Link href={"/recruitment/candidates/" + created.id} className="font-medium text-primary">{created.name} saved</Link>
      {resume && <button className={button} disabled={action.busy} onClick={() => void action.run(() => attach(created, resume))}>Retry attachment</button>}
      <button className={button} onClick={saved}>Done</button>
    </div> : <CandidateForm key={suggestions ? "extracted" : "manual"} access={access} staff={staff} suggestions={suggestions?.suggestions} onSaved={candidate => {
      if (resume) { setCreated(candidate); void action.run(() => attach(candidate, resume)); }
      else saved();
    }} />}
  </article>;
}

type ImportRow = { row: number; name: string; status: string; message?: string | { message: string; matches: { id: number; name: string }[] } };
type ImportResult = { rows: ImportRow[]; imported: number };

function CandidateImport({ changed }: { changed: () => void }) {
  const [file, setFile] = useState<File>();
  const [result, setResult] = useState<ImportResult>();
  const [checked, setChecked] = useState<number[]>([]);
  const action = useAction();
  function upload(commit: boolean) {
    if (!file) return;
    const data = new FormData();
    data.set("file", file); data.set("commit", String(commit)); data.set("selected", checked.join(","));
    void action.run(async () => {
      const result = await send<ImportResult>("/candidate-import", data);
      setResult(result);
      setChecked(commit ? [] : result.rows.filter(row => row.status === "Ready").map(row => row.row));
      if (commit) changed();
    });
  }
  return <article className={surface + " space-y-3"}>
    <h3 className="font-semibold">Import candidates</h3>
    <p className="text-sm text-muted-foreground">Use the template for CSV or XLSX files. Separate skills with semicolons and format phones as text. Review possible duplicates before importing.</p>
    <div className="flex flex-wrap items-center gap-2">
      <input aria-label="Candidate spreadsheet" type="file" accept=".csv,.xlsx" className={control + " max-w-sm"} onChange={event => {
        setFile(event.target.files?.[0]); setResult(undefined); setChecked([]);
      }} />
      <button type="button" className={button} disabled={action.busy} onClick={() => void action.run(() => download("/candidate-import/template", "candidate-import.csv"))}>Download template</button>
      <button type="button" className={primary} disabled={!file || action.busy} onClick={() => upload(false)}>Preview rows</button>
    </div>
    {action.problem && <Message error={action.problem} />}
    {result && <div className="space-y-2">
      <p className="text-sm">{result.imported ? result.imported + " candidates imported" : result.rows.length + " rows reviewed"}</p>
      <div className="max-h-72 overflow-auto"><table className="w-full text-left text-sm">
        <thead><tr><th>Import</th><th>Row</th><th>Candidate</th><th>Result</th></tr></thead>
        <tbody>{result.rows.map(row => <tr className="border-t border-border" key={row.row}>
          <td>{row.status === "Ready" && <input type="checkbox" aria-label={"Import row " + row.row} checked={checked.includes(row.row)}
            onChange={event => setChecked(values => event.target.checked ? [...values, row.row] : values.filter(value => value !== row.row))} />}</td>
          <td>{row.row}</td><td>{row.name}</td><td className="py-2">{row.status}
            {typeof row.message === "string" ? <p>{row.message}</p> : row.message && <p>{row.message.message} {row.message.matches.map(match =>
              <Link key={match.id} className="mr-2 text-primary underline" href={"/recruitment/candidates/" + match.id}>{match.name}</Link>)}</p>}</td>
        </tr>)}</tbody>
      </table></div>
      {checked.length > 0 && <button className={primary} disabled={action.busy} onClick={() => upload(true)}>Import {checked.length} selected</button>}
    </div>}
  </article>;
}

export function ProfileFields({ profile }: { profile: Profile }) {
  const entries: Array<[string, unknown]> = [
    ["Email", profile.email], ["Phone", profile.phone], ["Location", profile.location], ["Source", profile.source],
    ["First sourced", profile.first_source_date], ["Company", profile.current_company], ["Designation", profile.designation],
    ["Education", profile.education], ["Years of experience", profile.experience], ["Skills", profile.skills?.join(", ")],
    ["Notice period (days)", profile.notice_period], ["Availability", profile.availability],
    ["Current CTC", profile.current_ctc == null ? null : profile.currency + " " + profile.current_ctc],
    ["Expected CTC", profile.expected_ctc == null ? null : profile.currency + " " + profile.expected_ctc],
    ["Referral or agency details", profile.referral_details], ["Consent notes", profile.consent_notes],
  ];
  return <dl className={grid}>{entries.filter(([, value]) => value != null && value !== "").map(([label, value]) =>
    <div key={label}><dt className="text-xs text-muted-foreground">{label}</dt><dd className="whitespace-pre-wrap break-words text-sm font-medium">{String(value)}</dd></div>)}</dl>;
}
