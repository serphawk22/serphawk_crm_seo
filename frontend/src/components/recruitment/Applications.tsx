"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { InterviewCard, InterviewForm } from "./Interviews";
import { CandidateForm, Pager, ProfileFields } from "./Records";
import { type Access, type Application, type Candidate, type Document, type Input, type Job, type Offer, type Profile,
  type Staff, button, canRecruit, control, DateText, download, Form, isLead, Message, primary, send, stages, surface,
  useAction, useResource } from "./shared";

const transitions: Record<string, string[]> = {
  New: ["Screening", "Shortlisted", "Rejected", "On Hold"],
  Screening: ["Shortlisted", "Rejected", "On Hold"],
  Shortlisted: ["Screening", "Selected", "Rejected", "On Hold"],
  "Interview Scheduled": ["Interview in Progress", "Rejected", "On Hold"],
  "Interview in Progress": ["Next Round", "Selected", "Rejected", "On Hold"],
  "Next Round": ["Selected", "Rejected", "On Hold"],
  "On Hold": ["Screening", "Shortlisted", "Selected", "Rejected"],
  Rejected: ["Screening"], Selected: ["Rejected", "On Hold"], "Offer Declined": ["Selected", "Rejected", "On Hold"],
};

export function Pipeline({ jobId, applicationId }: { jobId?: string; applicationId?: string }) {
  const [board, setBoard] = useState(false);
  const [offset, setOffset] = useState(0);
  const filters = new URLSearchParams({ offset: String(offset) });
  if (jobId) filters.set("job_id", jobId);
  if (applicationId) filters.set("application_id", applicationId);
  const apps = useResource<Application[]>("/applications?" + filters);
  const names = (item: Application) => <Link className="font-medium text-primary hover:underline"
    href={"/recruitment/candidates/" + item.candidate_id + "#application-" + item.id}>{item.candidate_name || "Candidate"}</Link>;
  return <section className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="text-xl font-semibold">Application pipeline</h2>
      <div className="flex flex-wrap gap-2">
        {(jobId || applicationId) && <Link href="/recruitment?view=pipeline" className={button}>All applications</Link>}
        <button className={board ? button : primary} onClick={() => setBoard(false)}>List</button>
        <button className={board ? primary : button} onClick={() => setBoard(true)}>Kanban</button>
      </div>
    </div>
    {apps.loading && <Message>Loading applications…</Message>}
    {apps.error && <Message error={apps.error} />}
    {!apps.error && !apps.loading && !apps.data?.length && <Message>No applications match this view. Open a candidate profile to link an application.</Message>}
    {board && !!apps.data?.length && <div className="flex gap-3 overflow-x-auto pb-3">
      {stages.map(stage => {
        const rows = apps.data?.filter(item => item.stage === stage) || [];
        return <div key={stage} className="min-w-52 space-y-2 rounded-lg bg-muted p-3">
          <h3 className="text-sm font-semibold">{stage} <span className="font-normal">{rows.length}</span></h3>
          {rows.map(item => <div className={surface} key={item.id}>{names(item)}
            <p className="text-sm text-muted-foreground">{item.job_title}</p></div>)}
        </div>;
      })}</div>}
    {!board && !!apps.data?.length && <div className={surface + " overflow-x-auto"}><table className="w-full min-w-[32rem] text-left text-sm">
      <thead><tr><th>Candidate</th><th>Requisition</th><th>Stage</th><th>Last update</th></tr></thead>
      <tbody>{apps.data?.map(item => <tr className="border-t border-border" key={item.id}>
        <td className="py-3">{names(item)}</td><td>{item.job_title}</td><td>{item.stage}</td><td><DateText value={item.updated_at} /></td>
      </tr>)}</tbody>
    </table></div>}
    <Pager offset={offset} size={apps.data?.length || 0} onChange={setOffset} />
  </section>;
}

function OfferEditor({ item, existing, staff, access, changed }: {
  item: Application; existing?: Offer; staff: Staff[]; access: Access; changed: () => void;
}) {
  const fields: Input[] = [
    { name: "designation", label: "Designation", required: true }, { name: "department", label: "Department", required: true },
    { name: "location", label: "Work location", required: true }, { name: "proposed_ctc", label: "Proposed CTC", type: "number", min: 0, required: true },
    { name: "currency", label: "Currency", required: true },
    { name: "components_text", label: "CTC components", type: "textarea", help: "Enter one amount per line, such as Base salary = 800000." },
    { name: "offer_date", label: "Offer date", type: "date", required: true },
    { name: "expires_on", label: "Expiry date", type: "date", required: true },
    { name: "expected_joining_date", label: "Expected joining", type: "date", required: true },
    { name: "approver_id", label: "Approver", type: "select", options: staff.filter(member =>
      ["Admin", "HR Manager", "Hiring Manager"].includes(member.role) && (isLead(access) || item.job?.manager_id === member.id))
      .map(member => ({ value: member.id, label: member.name })) },
  ];
  if (existing) fields.push({ name: "revision_reason", label: "Revision reason", required: true, type: "textarea" });
  return <Form fields={fields} values={{
    designation: item.job?.title || "", department: item.job?.department || "", location: item.job?.location || "",
    currency: "INR", approver_id: item.job?.manager_id || null, ...existing,
    components_text: Object.entries(existing?.components || {}).map(([name, amount]) => name + " = " + amount).join("\n"),
  }} label={existing ? "Save new revision" : "Save draft offer"} onSave={async body => {
    const components = Object.fromEntries(String(body.components_text || "").split("\n").filter(line => line.trim()).map(line => {
      const [name, amount] = line.split("=").map(part => part.trim());
      if (!name || !amount || !Number.isFinite(Number(amount)) || Number(amount) < 0) throw new Error("Enter each component as a name and non-negative amount.");
      return [name, Number(amount)];
    }));
    await send("/applications/" + item.id + "/offers", { ...body, components, approver_id: body.approver_id ? Number(body.approver_id) : null });
    changed();
  }} />;
}

function Offers({ item, offers, access, staff, changed }: { item: Application; offers: Offer[]; access: Access; staff: Staff[]; changed: () => void }) {
  const [adding, setAdding] = useState(false);
  const [decision, setDecision] = useState(false);
  const [joining, setJoining] = useState(false);
  const latest = offers[0];
  const recruiter = canRecruit(access);
  const canManage = recruiter && access.permissions.compensation;
  const activeApprover = latest && (latest.approval_queue[latest.approval_step] || latest.approver_id);
  const mayApprove = access.permissions.compensation && (access.role === "Admin" || activeApprover === access.user_id);
  const actions: Record<string, string[]> = {
    Draft: canManage ? (access.settings.offer_approval ? ["Pending Approval", "Withdrawn"] : ["Released", "Pending Approval", "Withdrawn"]) : [],
    "Pending Approval": [...(mayApprove ? ["Approved"] : []), ...(canManage ? ["Withdrawn"] : [])],
    Approved: canManage ? ["Released", "Withdrawn"] : [],
    Released: canManage ? ["Accepted", "Declined", "Withdrawn"] : [],
    Accepted: canManage && item.stage !== "Joined" ? ["Withdrawn"] : [],
  };
  return <div className="space-y-3">
    <div className="flex flex-wrap items-center gap-2"><h4 className="mr-auto font-semibold">Offers and joining</h4>
      {canManage && ["Selected", "Offer Released", "Offer Declined"].includes(item.stage) && <button className={button} onClick={() => setAdding(!adding)}>
        {latest ? "Revise offer" : "Create offer"}</button>}
      {latest && !!actions[latest.status]?.length && <button className={button} onClick={() => setDecision(!decision)}>Update offer</button>}
      {recruiter && item.stage === "Offer Accepted" && <button className={primary} onClick={() => setJoining(!joining)}>Confirm joining</button>}
    </div>
    {offers.length === 0 && <Message>No offers recorded.</Message>}
    {offers.map(offer => <div className="rounded-lg bg-muted px-3 py-2 text-sm" key={offer.id}>
      <p className="font-medium">Revision {offer.revision} · {offer.status} · {offer.designation}</p>
      {offer.status === "Pending Approval" && <p>Approval level {offer.approval_step + 1} of {offer.approval_queue.length || 1}</p>}
      <p>Expires {offer.expires_on} · Expected joining {offer.expected_joining_date}
        {offer.proposed_ctc != null && " · " + offer.currency + " " + offer.proposed_ctc.toLocaleString()}</p>
      {offer.response && <p className="whitespace-pre-wrap">{offer.response}</p>}
    </div>)}
    {adding && <OfferEditor item={item} existing={latest} staff={staff} access={access} changed={() => { setAdding(false); changed(); }} />}
    {decision && latest && !!actions[latest.status]?.length && <Form fields={[
      { name: "status", label: "Offer status", type: "select", options: actions[latest.status], required: true },
      { name: "reason", label: "Response or decision notes", type: "textarea" },
    ]} label="Save offer status" onSave={async body => {
      await send("/applications/" + item.id + "/offers/" + latest.id + "/decision", body);
      setDecision(false); changed();
    }} />}
    {joining && <Form fields={[
      { name: "joined_on", label: "Actual joining date", type: "date", required: true },
      { name: "notes", label: "Joining notes", type: "textarea" },
    ]} label="Record joining" onSave={async body => {
      await send("/applications/" + item.id + "/joining", body);
      setJoining(false); changed();
    }} />}
  </div>;
}

function ApplicationCard({ profile, item, access, staff, changed }: {
  profile: Profile; item: Application; access: Access; staff: Staff[]; changed: () => void;
}) {
  const [panel, setPanel] = useState("");
  const recruiter = canRecruit(access);
  const selectable = transitions[item.stage] || [];
  const canManage = recruiter || access.role === "Hiring Manager";
  const toggle = (name: string) => setPanel(panel === name ? "" : name);
  const save = async (suffix: string, body: unknown) => {
    await send("/applications/" + item.id + suffix, body);
    setPanel(""); changed();
  };
  const interviews = profile.interviews.filter(row => row.application_id === item.id);
  const required = item.job?.skills || [];
  const matched = required.filter(skill => profile.skills?.some(value => value.toLowerCase() === skill.toLowerCase()));
  return <article className={surface + " scroll-mt-16 space-y-4"} id={"application-" + item.id}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div><h3 className="font-semibold">{item.job?.title || "Requisition"}</h3>
        <p className="text-sm text-muted-foreground">{item.job?.code} · {item.job?.department}</p></div>
      <span className="rounded bg-muted px-2 py-1 text-sm">{item.stage}</span>
    </div>
    {!!required.length && <dl className="grid gap-2 rounded-md bg-muted p-3 text-sm sm:grid-cols-2">
      <div><dt className="font-medium">Required skills</dt><dd>{required.join(", ")}</dd></div>
      <div><dt className="font-medium">Verified skills in common</dt><dd>{matched.join(", ") || "None recorded"}</dd></div>
      <div><dt className="font-medium">Required experience (years)</dt><dd>{[item.job?.min_experience, item.job?.max_experience].filter(value => value != null).join("–") || "Unspecified"}</dd></div>
      <div><dt className="font-medium">Candidate experience (years)</dt><dd>{String(profile.experience ?? "Unspecified")}</dd></div>
    </dl>}
    <div className="flex flex-wrap gap-2">
      {canManage && selectable.length > 0 && <button className={button} onClick={() => toggle("stage")}>Change stage</button>}
      {canManage && <button className={button} onClick={() => toggle("note")}>Add screening note</button>}
      {isLead(access) && <button className={button} onClick={() => toggle("owner")}>Reassign recruiter</button>}
      {recruiter && ["Shortlisted", "Interview Scheduled", "Interview in Progress", "Next Round", "On Hold"].includes(item.stage) &&
        <button className={primary} onClick={() => toggle("schedule")}>Schedule interview</button>}
    </div>
    {panel === "stage" && <Form fields={[
      { name: "status", label: "Next stage", type: "select", options: selectable, required: true },
      { name: "reason", label: "Outcome reason", type: "textarea" },
    ]} label="Save stage" onSave={body => save("/stage", body)} />}
    {panel === "note" && <Form fields={[{ name: "text", label: "Screening notes", type: "textarea", required: true }]}
      label="Save note" onSave={body => save("/notes", body)} />}
    {panel === "owner" && <Form fields={[
      { name: "recruiter_id", label: "Recruiter", type: "select", required: true,
        options: staff.filter(member => ["Admin", "HR Manager", "Recruiter"].includes(member.role)).map(member => ({ value: member.id, label: member.name })) },
      { name: "reason", label: "Reassignment reason", type: "textarea", required: true },
    ]} label="Save reassignment" onSave={body => save("/owner", { ...body, recruiter_id: Number(body.recruiter_id) })} />}
    {panel === "schedule" && <InterviewForm access={access} staff={staff} job={item.job} applicationId={item.id}
      saved={() => { setPanel(""); changed(); }} />}
    {!!interviews.length && <div className="space-y-2"><h4 className="font-semibold">Interviews</h4>
      {interviews.map(interview => <InterviewCard key={interview.id} item={interview} staff={staff} job={item.job} access={access} changed={changed} />)}
    </div>}
    <Offers item={item} offers={profile.offers.filter(row => row.application_id === item.id)} access={access} staff={staff} changed={changed} />
  </article>;
}

function DocumentCard({ document: row, candidateId, editable, removable, review, changed }: {
  document: Document; candidateId: number; editable: boolean; removable: boolean; review: () => void; changed: () => void;
}) {
  const [removing, setRemoving] = useState(false);
  const action = useAction();
  const path = "/candidates/" + candidateId + "/documents/" + row.id;
  return <div className="space-y-2 border-t border-border py-3">
    <p className="break-words text-sm font-medium">{row.filename} · {row.kind} · {row.parse_status}
      {row.application_id && " · Application " + row.application_id}</p>
    {row.suggestions.warning && <Message>{row.suggestions.warning}</Message>}
    <div className="flex flex-wrap gap-2">
      <button disabled={action.busy} className={button} onClick={() => void action.run(() => download(path + "/download", row.filename))}>Download</button>
      {editable && row.kind === "Resume" && Object.keys(row.suggestions.fields || {}).length > 0 &&
        <button className={button} onClick={review}>Review suggested fields</button>}
      {editable && row.kind === "Resume" && row.parse_status !== "Reviewed" && <button className={button} disabled={action.busy}
        onClick={() => void action.run(async () => { await send(path + "/review", {}); changed(); })}>Mark reviewed</button>}
      {removable && <button className={button} onClick={() => setRemoving(!removing)}>Remove document</button>}
    </div>
    {removing && <Form fields={[{ name: "text", label: "Approved deletion reason", required: true }]} label="Permanently delete document"
      onSave={async body => { await send(path + "/delete", body); setRemoving(false); changed(); }} />}
    {action.problem && <Message error={action.problem} />}
  </div>;
}

export function CandidateProfile({ candidateId, access, staff }: { candidateId: number; access: Access; staff: Staff[] }) {
  const router = useRouter();
  const [purging, setPurging] = useState(false);
  const [revision, refresh] = useState(0);
  const [editing, setEditing] = useState(false);
  const [review, setReview] = useState<Document>();
  const [linking, setLinking] = useState(false);
  const changed = () => refresh(value => value + 1);
  const resource = useResource<Profile>("/candidates/" + candidateId, revision);
  const jobs = useResource<Job[]>(linking ? "/jobs?limit=100" : null);
  const upload = useAction(changed);
  if (resource.error) return <Message error={resource.error} />;
  const profile = resource.data;
  if (!profile) return <Message>Loading candidate profile…</Message>;
  const recruiter = canRecruit(access);
  const editable = isLead(access) || (recruiter && profile.recruiter_id === access.user_id);
  return <section className="space-y-4">
    <Link className="text-sm font-medium text-primary hover:underline" href="/recruitment?view=candidates">Back to candidates</Link>
    <div className={surface + " space-y-4"}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h1 className="text-2xl font-semibold">{profile.name}</h1>
          <p className="text-sm text-muted-foreground">Recruiter {staff.find(person => person.id === profile.recruiter_id)?.name || profile.recruiter_id}</p></div>
        {editable && <button className={button} onClick={() => { setEditing(!editing); setReview(undefined); }}>{editing ? "Close editor" : "Edit profile"}</button>}
      </div>
      {editing ? <CandidateForm candidate={profile as Candidate} staff={staff} access={access} key={review?.id || "profile"}
        suggestions={review?.suggestions.fields} onSaved={() => { setEditing(false); setReview(undefined); changed(); }} />
        : <ProfileFields profile={profile} />}
    </div>
    <div className={surface + " space-y-3"}>
      <div className="flex justify-between gap-2"><h2 className="font-semibold">Applications</h2>
        {recruiter && <button className={primary} onClick={() => setLinking(!linking)}>Link requisition</button>}</div>
      {linking && <Form fields={[{ name: "requisition_id", label: "Open requisition", type: "select", required: true,
        options: jobs.data?.filter(job => job.status === "Open" && !profile.applications.some(app => app.requisition_id === job.id))
          .map(job => ({ value: job.id, label: job.code + " · " + job.title })) }]} label="Create application" onSave={async body => {
        await send("/applications", { requisition_id: Number(body.requisition_id), candidate_id: candidateId });
        setLinking(false); changed();
      }} />}
      {!profile.applications.length && <Message>No applications are linked.</Message>}
    </div>
    {profile.applications.map(item => <ApplicationCard key={item.id} profile={profile} item={item} access={access} staff={staff} changed={changed} />)}
    {access.permissions.documents && <article className={surface + " space-y-3"}>
      <h2 className="font-semibold">Resume and documents</h2>
      {editable && <form className="flex flex-wrap items-end gap-2" onSubmit={event => {
        event.preventDefault();
        const form = event.currentTarget;
        const data = new FormData(form);
        if (!data.get("application_id")) data.delete("application_id");
        void upload.run(async () => { await send("/candidates/" + candidateId + "/documents", data); form.reset(); });
      }}>
        <label className="text-sm">Document<input className={control} name="file" type="file" required accept=".pdf,.doc,.docx,.jpg,.jpeg,.png" /></label>
        <label className="text-sm">Type<select className={control} name="kind"><option>Resume</option><option>Supporting</option><option>Pre-joining</option></select></label>
        <label className="text-sm">Application<select className={control} name="application_id"><option value="">Candidate file</option>
          {profile.applications.map(app => <option key={app.id} value={app.id}>{app.job?.title || app.id}</option>)}</select></label>
        <button className={primary} disabled={upload.busy}>Upload</button>
      </form>}
      {upload.problem && <Message error={upload.problem} />}
      {!profile.documents.length && <Message>No documents uploaded.</Message>}
      {profile.documents.map(row => <DocumentCard key={row.id} candidateId={candidateId} document={row} editable={editable}
        changed={changed} removable={access.role === "Admin"} review={() => { setReview(row); setEditing(true); window.scrollTo({ top: 0, behavior: "smooth" }); }} />)}
    </article>}
    {access.role === "Admin" && profile.applications.every(app => ["Rejected", "Offer Declined"].includes(app.stage)) &&
      <article className={surface + " space-y-3"}><h2 className="font-semibold">Candidate retention</h2>
        <button className={button} onClick={() => setPurging(!purging)}>{purging ? "Cancel deletion" : "Review deletion request"}</button>
        {purging && <Form fields={[{ name: "text", label: "Approved deletion reason", required: true, type: "textarea" }]}
          label="Permanently delete candidate" onSave={async body => {
            await send("/candidates/" + candidateId + "/purge", body); router.push("/recruitment?view=candidates");
          }}><Message>This removes the candidate’s files and closed recruitment history.</Message></Form>}
      </article>}
    <article className={surface + " space-y-3"}><h2 className="font-semibold">Activity and status history</h2>
      {!profile.timeline.length && <Message>No activity has been recorded.</Message>}
      <ol className="space-y-2">{profile.timeline.map(item => <li key={item.id} className="border-t border-border pt-2 text-sm">
        <p className="font-medium">{item.action.replaceAll("_", " ")} {item.changes.to && " → " + item.changes.to}
          {item.application_id && " · Application " + item.application_id}</p>
        <p className="text-xs text-muted-foreground">{staff.find(member => member.id === item.actor_id)?.name || "User " + item.actor_id} · <DateText value={item.created_at} /></p>
        {item.reason && <p className="whitespace-pre-wrap">{item.reason}</p>}
        {item.action === "interview_rescheduled" && item.changes.before?.starts_at != null && item.changes.after?.starts_at != null &&
          <p>Moved from <DateText value={String(item.changes.before.starts_at)} /> to <DateText value={String(item.changes.after.starts_at)} /></p>}
      </li>)}</ol>
    </article>
  </section>;
}
