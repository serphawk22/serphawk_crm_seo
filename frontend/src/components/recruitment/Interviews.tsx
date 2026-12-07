"use client";

import Link from "next/link";
import { useState } from "react";
import { type Access, type Feedback, type Input, type Interview, type Job, type Staff, button, canRecruit,
  DateText, download, Form, grid, localDateTime, Message, send, surface, useAction, useResource, zonedIso } from "./shared";

const finalStatuses = ["Completed", "Cancelled", "No-show"];

export function InterviewForm({ access, staff, job, applicationId, interview, saved }: {
  access: Access; staff: Staff[]; job?: Job; applicationId: number; interview?: Interview; saved: () => void;
}) {
  const timezone = interview?.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  const configured = job?.interview_rounds?.length ? job.interview_rounds
    : (job && access.settings.department_rounds[job.department]) || access.settings.interview_rounds;
  const rounds = [...new Set([...(interview ? [interview.round_name] : []), ...configured])];
  const fields: Input[] = [
    { name: "round_name", label: "Interview round", type: "select", options: rounds, required: true },
    { name: "timezone", label: "IANA time zone", required: true, help: "For example Asia/Kolkata or America/Mexico_City." },
    { name: "starts_at", label: "Starts", type: "datetime-local", required: true },
    { name: "ends_at", label: "Ends", type: "datetime-local", required: true },
    { name: "mode", label: "Mode", type: "select", options: ["Online", "Offline", "Phone"], required: true },
    { name: "destination", label: "Meeting link, venue or phone", required: true },
    { name: "panel_ids", label: "Interview panel", type: "multi", options: staff.map(person => ({ value: person.id, label: person.name })), required: true,
      help: "Select one or more interviewers." },
    { name: "instructions", label: "Interview instructions", type: "textarea" },
    { name: "notes", label: "Internal scheduling notes", type: "textarea" },
  ];
  if (interview) fields.push({ name: "reason", label: "Rescheduling reason", required: true, type: "textarea" });
  return <Form fields={fields} values={{
    mode: "Online", ...interview, timezone,
    starts_at: interview ? localDateTime(interview.starts_at, timezone) : "",
    ends_at: interview ? localDateTime(interview.ends_at, timezone) : "",
  }} label={interview ? "Save reschedule" : "Schedule interview"} onSave={async body => {
    const zone = String(body.timezone);
    const dates = { starts_at: zonedIso(String(body.starts_at), zone), ends_at: zonedIso(String(body.ends_at), zone) };
    await send(interview ? "/interviews/" + interview.id : "/applications/" + applicationId + "/interviews",
      { ...body, ...dates }, interview ? "PATCH" : "POST");
    saved();
  }} />;
}

function Evaluation({ item, access, initial }: { item: Interview; access: Access; initial?: Feedback }) {
  const [revision, refresh] = useState(0);
  const feedback = useResource<Feedback[]>("/interviews/" + item.id + "/feedback", revision);
  const yourFeedback = feedback.data?.find(record => record.interviewer_id === access.user_id) || initial;
  const fields: Input[] = [
    { name: "recommendation", label: "Recommendation", type: "select", options: ["Proceed to Next Round", "Reject", "Hold", "Pending Feedback"], required: true },
    { name: "overall", label: "Overall rating (1–5)", type: "number", min: 1, max: 5 },
    ...item.rubric.map((label, index): Input => ({ name: "rating" + index, label: label + " (1–5)", type: "number", min: 1, max: 5 })),
    { name: "strengths", label: "Strengths", type: "textarea" }, { name: "concerns", label: "Concerns", type: "textarea" },
    { name: "comments", label: "Comments", type: "textarea" },
  ];
  return <div className="space-y-3 border-t border-border pt-3">
    {feedback.error && <Message error={feedback.error} />}
    {feedback.loading && <Message>Loading feedback…</Message>}
    {feedback.data?.map(record => <div className="rounded bg-muted p-3 text-sm" key={record.id}>
      <p className="font-semibold">{record.recommendation} {record.evaluation.overall && " · " + record.evaluation.overall + "/5"}</p>
      <p>{Object.entries(record.evaluation.ratings).map(([key, value]) => key + " " + value + "/5").join(" · ")}</p>
      {[record.evaluation.strengths, record.evaluation.concerns, record.evaluation.comments].filter(Boolean).map((value, index) =>
        <p key={index} className="whitespace-pre-wrap">{value}</p>)}
    </div>)}
    {!feedback.loading && !feedback.error && item.panel_ids.includes(access.user_id) && item.status === "Completed" &&
      <Form key={revision} fields={fields} label="Save evaluation" values={{
        ...yourFeedback?.evaluation, recommendation: yourFeedback?.recommendation || "Pending Feedback",
        ...Object.fromEntries(item.rubric.map((label, index) => ["rating" + index, yourFeedback?.evaluation.ratings[label] ?? null])),
      }} onSave={async body => {
        const ratings = Object.fromEntries(item.rubric.flatMap((label, index) =>
          typeof body["rating" + index] === "number" ? [[label, body["rating" + index]]] : []));
        await send("/interviews/" + item.id + "/feedback", { ...body, ratings }, "PUT");
        refresh(value => value + 1);
      }} />}
  </div>;
}

export function InterviewCard({ item, access, staff, job, changed }: {
  item: Interview; access: Access; staff: Staff[]; job?: Job; changed: () => void;
}) {
  const [panel, setPanel] = useState<"reschedule" | "status" | "feedback" | null>(null);
  const action = useAction();
  const eligible = canRecruit(access) && !finalStatuses.includes(item.status);
  return <article className={surface + " space-y-3"}>
    <div className="flex flex-wrap justify-between gap-2"><div>
      <h4 className="font-semibold">{item.round_name}</h4>
      {!!item.candidate_name && <p className="text-sm">{item.candidate_name}</p>}
      <p className="text-sm text-muted-foreground"><DateText value={item.starts_at} zone={item.timezone} /> – <DateText value={item.ends_at} zone={item.timezone} /> ({item.timezone})</p>
    </div><span className="text-sm font-medium">{item.status}</span></div>
    <p className="break-words text-sm">{item.mode} · {item.destination}</p>
    {item.instructions && <p className="whitespace-pre-wrap text-sm">{item.instructions}</p>}
    {item.notes && <p className="whitespace-pre-wrap text-sm text-muted-foreground">{item.notes}</p>}
    <div className="flex flex-wrap gap-2">
      {item.status !== "Cancelled" && <button className={button} disabled={action.busy} onClick={() =>
        void action.run(() => download("/interviews/" + item.id + "/calendar.ics", "interview.ics"))}>Download calendar invite</button>}
      {eligible && job && <button className={button} onClick={() => setPanel(panel === "reschedule" ? null : "reschedule")}>Reschedule</button>}
      {eligible && <button className={button} onClick={() => setPanel(panel === "status" ? null : "status")}>Record outcome</button>}
      {(access.permissions.confidential_feedback || item.panel_ids.includes(access.user_id)) &&
        <button className={button} onClick={() => setPanel(panel === "feedback" ? null : "feedback")}>Feedback</button>}
    </div>
    {action.problem && <Message error={action.problem} />}
    {panel === "reschedule" && <InterviewForm applicationId={item.application_id} access={access} staff={staff} job={job}
      interview={item} saved={() => { setPanel(null); changed(); }} />}
    {panel === "status" && <Form fields={[
      { name: "status", label: "Interview outcome", type: "select", required: true, options: finalStatuses },
      { name: "reason", label: "Reason", type: "textarea" },
    ]} label="Save outcome" onSave={async body => {
      await send("/interviews/" + item.id + "/decision", body);
      setPanel(null); changed();
    }} />}
    {panel === "feedback" && <Evaluation access={access} item={item} />}
  </article>;
}

function weekStart(value: Date) {
  const start = new Date(value);
  start.setDate(start.getDate() - (start.getDay() + 6) % 7);
  start.setHours(0, 0, 0, 0);
  return start;
}

export function Calendar({ access, staff }: { access: Access; staff: Staff[] }) {
  const [week, setWeek] = useState(() => weekStart(new Date()));
  const [revision, refresh] = useState(0);
  const [selectedDay, setSelectedDay] = useState<number>();
  const days = Array.from({ length: 7 }, (_, index) => {
    const date = new Date(week); date.setDate(week.getDate() + index); return date;
  });
  const next = new Date(week); next.setDate(next.getDate() + 7);
  const query = new URLSearchParams({ start: week.toISOString(), end: new Date(next.getTime() - 1).toISOString() });
  const interviews = useResource<Interview[]>("/interviews?" + query, revision);
  const dayOf = (item: Interview) => new Date(item.starts_at).toDateString();
  const visible = selectedDay === undefined ? interviews.data : interviews.data?.filter(item => dayOf(item) === days[selectedDay].toDateString());
  function move(amount: number) {
    const date = new Date(week); date.setDate(date.getDate() + amount); setWeek(date); setSelectedDay(undefined);
  }
  return <section className="space-y-4">
    <div className="flex flex-wrap justify-between gap-2"><h2 className="text-xl font-semibold">Interview calendar</h2>
      <div className="flex gap-2"><button className={button} onClick={() => move(-7)}>Previous week</button>
        <button className={button} onClick={() => { setWeek(weekStart(new Date())); setSelectedDay(undefined); }}>This week</button>
        <button className={button} onClick={() => move(7)}>Next week</button></div>
    </div>
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-7">
      {days.map((day, index) => <button key={day.toDateString()} type="button" aria-pressed={selectedDay === index}
        className={surface + (selectedDay === index ? " border-primary text-primary" : "")}
        onClick={() => setSelectedDay(selectedDay === index ? undefined : index)}>
        <span className="block text-sm font-medium">{day.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}</span>
        <span className="text-xs text-muted-foreground">{interviews.data?.filter(item => dayOf(item) === day.toDateString()).length || 0} interviews</span>
      </button>)}</div>
    {interviews.error && <Message error={interviews.error} />}
    {interviews.loading && <Message>Loading interviews…</Message>}
    {!interviews.loading && !interviews.error && !visible?.length && <Message>No interviews scheduled for this period.</Message>}
    <div className={grid}>{visible?.map(item => <div key={item.id} className="space-y-2">
      <InterviewCard item={item} access={access} staff={staff} changed={() => refresh(value => value + 1)} />
      {access.role !== "Interviewer" && item.candidate_name && <Link href={"/recruitment?view=pipeline&application_id=" + item.application_id}
        className="text-sm font-medium text-primary">Open application</Link>}
    </div>)}</div>
  </section>;
}
