"use client";

import { API_BASE_URL } from "@/config";
import { type ReactNode, useEffect, useState } from "react";

export type Payload = Record<string, string | number | boolean | string[] | number[] | Record<string, number> | null>;
export type Staff = { id: number; name: string; role: string; department: string };
export type Settings = {
  job_approval: boolean; offer_approval: boolean; interview_rounds: string[]; rubric: string[];
  additional_job_approvers: number[]; additional_offer_approvers: number[];
  department_rounds: Record<string, string[]>; department_rubrics: Record<string, string[]>;
  role_rubrics: Record<string, string[]>; permission_roles: Record<string, string[]>;
  stale_days: number; feedback_due_days: number; approval_escalation_days: number;
  approval_escalation_user_id: number | null; retention_days: number | null;
};
export type Access = { role: string; user_id: number; department: string; permissions: Record<string, boolean>; settings: Settings };
export type Job = {
  id: number; code: string; title: string; department: string; status: string;
  recruiter_id: number; manager_id: number; vacancies: number; interview_rounds: string[];
  approval_queue: number[]; approval_step: number;
  funnel?: Record<string, number>; description: string; skills: string[];
} & Payload;
export type Candidate = {
  id: number; name: string; source: string; recruiter_id: number; snippet?: string;
  email?: string; phone?: string; skills?: string[];
} & Payload;
export type Application = {
  id: number; requisition_id: number; candidate_id: number; recruiter_id: number; stage: string;
  candidate_name?: string; job_title?: string; job?: Job; updated_at: string;
};
export type Interview = {
  id: number; application_id: number; round_name: string; starts_at: string; ends_at: string; timezone: string;
  mode: string; destination: string; instructions: string; notes?: string; status: string; rubric: string[];
  panel_ids: number[]; candidate_name?: string;
};
export type Feedback = {
  id: number; interview_id: number; interviewer_id: number; recommendation: string;
  evaluation: { ratings: Record<string, number>; overall?: number; strengths: string; concerns: string; comments: string };
};
export type Offer = { id: number; application_id: number; revision: number; status: string; designation: string; response: string;
  expires_on: string; expected_joining_date: string; proposed_ctc?: number; currency: string; approver_id?: number;
  approval_queue: number[]; approval_step: number } & Payload;
export type Document = {
  id: number; filename: string; kind: string; parse_status: string;
  suggestions: { fields?: Payload; warning?: string }; application_id?: number;
};
export type Activity = {
  id: number; action: string; actor_id: number; application_id?: number; reason: string; created_at: string;
  changes: { from?: string | number; to?: string | number; before?: Record<string, unknown>; after?: Record<string, unknown> };
};
export type Profile = Candidate & {
  applications: Application[]; documents: Document[]; interviews: Interview[]; offers: Offer[]; feedback: Feedback[]; timeline: Activity[];
};

export const stages = ["New", "Screening", "Shortlisted", "Interview Scheduled", "Interview in Progress", "Next Round",
  "On Hold", "Selected", "Rejected", "Offer Released", "Offer Accepted", "Offer Declined", "Joined"];
export const sources = ["Job portal", "LinkedIn", "Referral", "Website", "Agency", "Other"];
export const recruitRoles = ["HR Manager", "Recruiter", "Hiring Manager", "Interviewer"];
export const isLead = (access: Access) => ["Admin", "HR Manager"].includes(access.role);
export const canRecruit = (access: Access) => isLead(access) || access.role === "Recruiter";

export class RecruitmentError extends Error {
  constructor(message: string, public status: number, public detail: unknown) { super(message); }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(API_BASE_URL + "/recruitment" + path, { ...init, cache: "no-store" });
  if (!response.ok) {
    const error = await response.json().catch(() => null) as { detail?: unknown } | null;
    const detail = error?.detail;
    const message = typeof detail === "string" ? detail
      : Array.isArray(detail) ? detail.map(item => item.msg).join(". ")
      : detail && typeof detail === "object" && "message" in detail ? String(detail.message) : "Recruitment request failed";
    throw new RecruitmentError(message, response.status, detail);
  }
  return response.status === 204 ? undefined as T : response.json();
}

export function send<T>(path: string, body: unknown, method = "POST") {
  if (body instanceof FormData) return request<T>(path, { method, body });
  return request<T>(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

export async function download(path: string, fallback: string) {
  const response = await fetch(API_BASE_URL + "/recruitment" + path, { cache: "no-store" });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(error?.detail || "Download could not be prepared");
  }
  const url = URL.createObjectURL(await response.blob());
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = fallback;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function useResource<T>(path: string | null, revision = 0) {
  const [state, setState] = useState<{ key: string; revision: number; data?: T; error?: string }>();
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    request<T>(path, { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setState({ key: path, revision, data }); })
      .catch((error: Error) => { if (!controller.signal.aborted) setState({ key: path, revision, error: error.message }); });
    return () => controller.abort();
  }, [path, revision]);
  const current = state?.key === path && state.revision === revision ? state : undefined;
  return { data: current?.data, error: current?.error, loading: !!path && !current };
}

export function useAction(onChange?: () => void) {
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setProblem("");
    try {
      await action();
      onChange?.();
      return true;
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Action failed");
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { run, problem, busy };
}

export const surface = "rounded-xl border border-border bg-card p-4 shadow-sm";
export const control = "w-full rounded-md border border-border bg-background px-3 py-2 text-sm";
export const button = "inline-flex items-center justify-center rounded-md border border-border bg-background px-3 py-2 text-sm font-medium hover:bg-muted disabled:opacity-50";
export const primary = "inline-flex items-center justify-center rounded-md bg-primary px-3 py-2 text-sm font-medium text-primary-foreground hover:opacity-90 disabled:opacity-50";
export const grid = "grid gap-3 sm:grid-cols-2 lg:grid-cols-3";

export type Input = {
  name: string; label: string; type?: "text" | "email" | "number" | "date" | "datetime-local" | "textarea" | "tags" | "select" | "multi" | "check";
  options?: Array<string | { value: string | number; label: string }>; required?: boolean; min?: number; max?: number;
  disabled?: boolean; help?: string;
};

export function Fields({ fields, values = {} }: { fields: Input[]; values?: Payload }) {
  return <div className={grid}>{fields.map(field => {
    const value = values[field.name];
    const initial = Array.isArray(value) ? value.map(String) : String(value ?? "");
    const options = field.options?.map(option => typeof option === "string" ? { value: option, label: option } : option);
    return <label key={field.name} className={field.type === "textarea" ? "block sm:col-span-2" : "block"}>
      <span className="mb-1 block text-sm font-medium">{field.label}</span>
      {field.type === "select" || field.type === "multi" ?
        <select className={control} name={field.name} defaultValue={field.type === "multi" ? (Array.isArray(initial) ? initial : []) : initial}
          multiple={field.type === "multi"} required={field.required} disabled={field.disabled}>
          {field.type !== "multi" && <option value="">Select</option>}
          {options?.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select> : field.type === "textarea" ?
        <textarea className={control} name={field.name} defaultValue={String(initial)} rows={3} maxLength={5000} required={field.required} />
        : field.type === "check" ? <input name={field.name} type="checkbox" defaultChecked={Boolean(value)} className="h-4 w-4" />
        : <input className={control} name={field.name} type={field.type === "tags" ? "text" : field.type || "text"}
          defaultValue={Array.isArray(initial) ? initial.join(", ") : initial}
          step={field.type === "number" ? "any" : undefined} min={field.min} max={field.max}
          required={field.required} disabled={field.disabled} />}
      {field.help && <span className="mt-1 block text-xs text-muted-foreground">{field.help}</span>}
    </label>;
  })}</div>;
}

export function fieldValues(form: HTMLFormElement, fields: Input[]): Payload {
  const data = new FormData(form);
  const result: Payload = {};
  for (const field of fields) {
    if (field.disabled) continue;
    const value = String(data.get(field.name) ?? "").trim();
    if (field.type === "number") result[field.name] = value === "" ? null : Number(value);
    else if (field.type === "check") result[field.name] = data.has(field.name);
    else if (field.type === "tags") result[field.name] = value.split(",").map(part => part.trim()).filter(Boolean);
    else if (field.type === "multi") result[field.name] = data.getAll(field.name).map(Number);
    else result[field.name] = value || (field.type === "date" ? null : "");
  }
  return result;
}

export function Form({ fields, values, label, onSave, children }: {
  fields: Input[]; values?: Payload; label: string; onSave: (body: Payload) => Promise<unknown>; children?: ReactNode;
}) {
  const { run, problem, busy } = useAction();
  return <form className="space-y-3" onSubmit={event => {
    event.preventDefault();
    const values = fieldValues(event.currentTarget, fields);
    void run(() => onSave(values));
  }}>
    <Fields fields={fields} values={values} />
    {children}
    {problem && <Message error={problem} />}
    <button className={primary} disabled={busy}>{busy ? "Saving…" : label}</button>
  </form>;
}

export function Message({ error, children }: { error?: string; children?: ReactNode }) {
  return <p role={error ? "alert" : undefined} className={error ? "rounded-md bg-red-50 p-3 text-sm text-red-900 dark:bg-red-950 dark:text-red-100" : "text-sm text-muted-foreground"}>
    {error || children}
  </p>;
}

export function DateText({ value, zone }: { value: string; zone?: string }) {
  return <time dateTime={value}>{new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short", timeZone: zone })}</time>;
}

export function localDateTime(value: string, zone: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date(value));
  const part = (name: string) => parts.find(item => item.type === name)?.value;
  return part("year") + "-" + part("month") + "-" + part("day") + "T" + part("hour") + ":" + part("minute");
}

export function zonedIso(value: string, zone: string): string {
  const target = Date.parse(value + ":00Z");
  let date = target;
  for (let attempt = 0; attempt < 3; attempt++) {
    const shown = Date.parse(localDateTime(new Date(date).toISOString(), zone) + ":00Z");
    date += target - shown;
  }
  const iso = new Date(date).toISOString();
  if (localDateTime(iso, zone) !== value) throw new Error("That local time does not exist in the selected time zone");
  return iso;
}

export function queryString(fields: URLSearchParams) {
  const query = fields.toString();
  return query ? "?" + query : "";
}

export function formQuery(form: HTMLFormElement) {
  const query = new URLSearchParams();
  for (const [key, value] of new FormData(form)) {
    if (typeof value === "string" && value.trim()) query.set(key, value.trim());
  }
  return query;
}
