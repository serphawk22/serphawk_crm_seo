"use client";

import { useEffect, useState, type ReactNode } from "react";
import { API_BASE_URL } from "@/config";
import { type Input, button, control, Message, surface, useAction } from "@/components/recruitment/shared";

export type Row = Record<string, unknown> & { id: number };
export type Person = Row & { name: string; employee_code: string; status: string; manager_id?: number; account_id?: number };
export type Profile = { user_id: number; employee_id: number | null; role: string; hr: boolean; payroll: boolean; manages_team: boolean };
export type Staff = { id: number; name: string; role: string };
export type Unit = { id: number; name: string; kind: string };
export type Option = { value: string | number; label: string };

export const peopleOptions = (people: Array<{ id: number; name: string }>): Option[] => people.map(person => ({ value: person.id, label: person.name }));
export const display = (value: unknown): string => Array.isArray(value) ? value.map(item => typeof item === "object" ? JSON.stringify(item) : String(item)).join(", ")
  : value && typeof value === "object" ? Object.entries(value).map(([key, item]) => key.replaceAll("_", " ") + " " + display(item)).join(" · ")
  : value == null || value === "" ? "—" : String(value);
export const label = (key: string) => key.replaceAll("_", " ").replace(/^./, letter => letter.toUpperCase());
export const numericId = (value: unknown) => value ? Number(value) : null;

async function response(path: string, options?: RequestInit) {
  const result = await fetch(API_BASE_URL + "/hrms" + path, { cache: "no-store", ...options });
  if (!result.ok) {
    const info = await result.json().catch(() => null);
    const text = typeof info?.detail === "string" ? info.detail : info?.detail?.map?.((item: { msg: string }) => item.msg).join(". ");
    throw new Error(text || "HRMS request failed");
  }
  return result;
}

export async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const result = await response(path, options);
  return result.status === 204 ? undefined as T : result.json();
}

export function send<T>(path: string, body: unknown, method = "POST") {
  return request<T>(path, body instanceof FormData ? { method, body } : {
    method, body: JSON.stringify(body), headers: { "Content-Type": "application/json" },
  });
}

export async function download(path: string, filename: string) {
  const result = await response(path);
  const url = URL.createObjectURL(await result.blob());
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function useHR<T>(path: string | null, revision = 0) {
  const [result, setResult] = useState<{ path: string; revision: number; data?: T; error?: string }>();
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    request<T>(path, { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setResult({ path, revision, data }); })
      .catch((error: Error) => { if (!controller.signal.aborted) setResult({ path, revision, error: error.message }); });
    return () => controller.abort();
  }, [path, revision]);
  const current = result?.path === path && result.revision === revision ? result : undefined;
  return { data: current?.data, error: current?.error, loading: !!path && !current };
}

export const select = (name: string, title: string, options: Input["options"], required = true): Input =>
  ({ name, label: title, type: "select", options, required });
export const dateField = (name: string, title: string, required = true): Input => ({ name, label: title, type: "date", required });
export const reason: Input = { name: "reason", label: "Reason", type: "textarea", required: true };



export function Card({ title, children }: { title: string; children: ReactNode }) {
  return <section className={surface + " space-y-3"}><h2 className="text-lg font-semibold">{title}</h2>{children}</section>;
}

export function Expand({ title, children }: { title: string; children: ReactNode }) {
  return <details className="rounded-lg border border-border p-3">
    <summary className="cursor-pointer text-sm font-medium">{title}</summary>
    <div className="mt-3">{children}</div>
  </details>;
}

export function Records({ rows, columns, actions }: { rows?: Row[]; columns: string[]; actions?: (row: Row) => ReactNode }) {
  if (!rows?.length) return <Message>No records to display.</Message>;
  return <div className="overflow-x-auto"><table className="w-full min-w-72 text-left text-sm">
    <thead><tr>{columns.map(col => <th key={col} className="px-2 py-2 font-medium">{label(col)}</th>)}
      {actions && <th className="px-2 py-2 font-medium">Actions</th>}</tr></thead>
    <tbody>{rows.map(row => <tr className="border-t border-border" key={row.id}>
      {columns.map(col => <td key={col} className="px-2 py-2 align-top">{display(row[col])}</td>)}
      {actions && <td className="min-w-36 px-2 py-2">{actions(row)}</td>}
    </tr>)}</tbody>
  </table></div>;
}

export function Run({ title, action, changed }: { title: string; action: () => Promise<unknown>; changed?: () => void }) {
  const { run, busy, problem } = useAction(changed);
  return <span className="inline-flex flex-col gap-1"><button type="button" className={button} disabled={busy} onClick={() => void run(action)}>{title}</button>
    {problem && <Message error={problem} />}</span>;
}

function localDay(day: Date) {
  const parts = [day.getFullYear(), day.getMonth() + 1, day.getDate()];
  return parts.map(value => String(value).padStart(2, "0")).join("-");
}

export function DateRange({ selected }: { selected: (range: string) => void }) {
  const now = new Date();
  return <form className="flex flex-wrap items-end gap-2" onSubmit={event => {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    selected(new URLSearchParams({ start: String(values.get("start")), end: String(values.get("end")) }).toString());
  }}>
    <label className="text-sm">From<input className={control} name="start" type="date" required defaultValue={localDay(new Date(now.getFullYear(), now.getMonth(), 1))} /></label>
    <label className="text-sm">Through<input className={control} name="end" type="date" required defaultValue={localDay(now)} /></label>
    <button className={button}>Apply dates</button>
  </form>;
}

export function thisMonth() {
  const now = new Date();
  return new URLSearchParams({ start: localDay(new Date(now.getFullYear(), now.getMonth(), 1)), end: localDay(now) }).toString();
}

export function QueryState({ state }: { state: { error?: string; loading: boolean } }) {
  return state.error ? <Message error={state.error} /> : state.loading ? <Message>Loading…</Message> : null;
}
