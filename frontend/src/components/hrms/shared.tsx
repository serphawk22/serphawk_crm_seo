"use client";

import { useEffect, useId, useState, type ReactNode } from "react";
import Link from "next/link";
import {
  AlertCircle,
  AlertTriangle,
  Calendar,
  CheckCircle2,
  Info,
  Loader2,
  type LucideIcon,
} from "lucide-react";
import { API_BASE_URL } from "@/config";
import ResponsiveDialog from "@/components/ResponsiveDialog";

export type Row = Record<string, unknown> & { id: number };
export type Person = Row & {
  name: string;
  employee_code: string;
  status: string;
  manager_id?: number | null;
  account_id?: number | null;
  department_id?: number | null;
  designation_id?: number | null;
  location_id?: number | null;
  employment_type_id?: number | null;
  legal_entity_id?: number | null;
  cost_centre_id?: number | null;
  joined_on?: string;
  probation_ends_on?: string | null;
  email?: string;
  phone?: string;
  emergency_contact?: string;
};
export type Profile = {
  user_id: number;
  employee_id: number | null;
  role: string;
  hr: boolean;
  payroll: boolean;
  manages_team: boolean;
};
export type Staff = { id: number; name: string; role: string };
export type Unit = { id: number; name: string; kind: string };
export type MemberProps = {
  access: Profile;
  people: Person[];
  staff: Staff[];
  units: Unit[];
  revision: number;
  changed: (toastMessage?: string) => void;
};
export type Option = { value: string | number; label: string };
export type Payload = Record<
  string,
  string | number | boolean | string[] | number[] | Record<string, number> | null
>;

export type Input = {
  name: string;
  label: string;
  type?:
    | "text"
    | "email"
    | "number"
    | "date"
    | "time"
    | "datetime-local"
    | "textarea"
    | "tags"
    | "select"
    | "multi"
    | "check";
  options?: Array<string | { value: string | number; label: string }>;
  required?: boolean;
  min?: number;
  max?: number;
  disabled?: boolean;
  help?: string;
  placeholder?: string;
  autoComplete?: string;
  fullWidth?: boolean;
};

export const peopleOptions = (people: Array<{ id: number; name: string }>): Option[] =>
  people.map((person) => ({ value: person.id, label: person.name }));

export const display = (value: unknown): string =>
  Array.isArray(value)
    ? value
        .map((item) => (typeof item === "object" ? JSON.stringify(item) : String(item)))
        .join(", ")
    : value && typeof value === "object"
      ? Object.entries(value)
          .map(([key, item]) => key.replaceAll("_", " ") + ": " + display(item))
          .join(" · ")
      : value == null || value === ""
        ? "—"
        : String(value);

export const label = (key: string) =>
  key.replaceAll("_", " ").replace(/^./, (letter) => letter.toUpperCase());

export const numericId = (value: unknown) => (value ? Number(value) : null);

export function formatMinutes(minutes: unknown): string {
  const num = Number(minutes || 0);
  if (!Number.isFinite(num) || num === 0) return "0m";
  const hrs = Math.floor(num / 60);
  const mins = num % 60;
  if (!hrs) return `${mins}m`;
  if (!mins) return `${hrs}h`;
  return `${hrs}h ${mins}m`;
}

export function personInitials(name: string | undefined): string {
  if (!name) return "?";
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() || "")
    .join("");
}

async function response(path: string, options?: RequestInit) {
  const result = await fetch(API_BASE_URL + "/hrms" + path, {
    cache: "no-store",
    ...options,
  });
  if (!result.ok) {
    const info = await result.json().catch(() => null);
    const text =
      typeof info?.detail === "string"
        ? info.detail
        : info?.detail?.map?.((item: { msg: string }) => item.msg).join(". ");
    throw new Error(text || "HRMS request failed");
  }
  return result;
}

export async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const result = await response(path, options);
  return result.status === 204 ? (undefined as T) : result.json();
}

export function send<T>(path: string, body: unknown, method = "POST") {
  return request<T>(
    path,
    body instanceof FormData
      ? { method, body }
      : {
          method,
          body: JSON.stringify(body),
          headers: { "Content-Type": "application/json" },
        },
  );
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

/** Avoids AbortController.abort() noise in layout.tsx's global fetch wrapper on StrictMode remounts. */
export function useHR<T>(path: string | null, revision = 0) {
  const [result, setResult] = useState<{
    path: string;
    revision: number;
    data?: T;
    error?: string;
  }>();
  useEffect(() => {
    if (!path) return;
    let alive = true;
    request<T>(path)
      .then((data) => {
        if (alive) setResult({ path, revision, data });
      })
      .catch((error: Error) => {
        if (alive) setResult({ path, revision, error: error.message });
      });
    return () => {
      alive = false;
    };
  }, [path, revision]);
  const current = result?.path === path ? result : undefined;
  return {
    data: current?.data,
    error: current?.revision === revision ? current?.error : undefined,
    loading: !!path && current?.revision !== revision,
  };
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
  return { run, problem, busy, clearProblem: () => setProblem("") };
}

export const select = (
  name: string,
  title: string,
  options: Input["options"],
  required = true,
): Input => ({ name, label: title, type: "select", options, required });

export const dateField = (name: string, title: string, required = true): Input => ({
  name,
  label: title,
  type: "date",
  required,
});

export const reason: Input = {
  name: "reason",
  label: "Reason",
  type: "textarea",
  required: true,
};

/* ═══════════════════════════════════════════════════════════════
   CRM-NATIVE VISUAL TOKENS (Scoped to HRMS, Light + Dark Safe)
   ═══════════════════════════════════════════════════════════════ */

export const cardCls =
  "rounded-2xl border border-slate-200/90 dark:border-white/10 bg-white dark:bg-[#111111]/95 shadow-2xs";

export const subCardCls =
  "rounded-xl border border-slate-200/80 dark:border-white/10 bg-slate-50/70 dark:bg-zinc-900/70";

const controlBaseCls =
  "min-h-[38px] rounded-lg border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-900 px-3 py-1.5 text-sm sm:text-xs text-slate-900 dark:text-zinc-100 placeholder:text-slate-400 dark:placeholder:text-zinc-500 outline-none transition-colors focus-visible:border-indigo-500 focus-visible:ring-2 focus-visible:ring-indigo-500/25 disabled:opacity-50 disabled:cursor-not-allowed";

export const inputCls = "w-full " + controlBaseCls;

export const filterSelectCls = "w-full sm:w-auto " + controlBaseCls;

export const inputErrorCls =
  "border-rose-400 dark:border-rose-500/80 focus-visible:border-rose-500 focus-visible:ring-rose-500/25";

export const btnPrimary =
  "inline-flex items-center justify-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition-all hover:bg-indigo-700 active:scale-[0.99] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-500 disabled:opacity-50 disabled:pointer-events-none cursor-pointer whitespace-nowrap";

export const btnSecondary =
  "inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-200 dark:border-white/10 bg-slate-100/90 dark:bg-zinc-800/90 px-3 py-2 text-xs font-semibold text-slate-700 dark:text-zinc-200 shadow-2xs transition-colors hover:bg-slate-200/80 dark:hover:bg-zinc-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-500 disabled:opacity-50 disabled:pointer-events-none cursor-pointer whitespace-nowrap";

export const btnGhost =
  "inline-flex items-center justify-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-slate-600 dark:text-zinc-300 transition-colors hover:bg-slate-100 dark:hover:bg-zinc-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-500 disabled:opacity-50 cursor-pointer whitespace-nowrap";

export const btnDanger =
  "inline-flex items-center justify-center gap-1.5 rounded-xl border border-rose-200 dark:border-rose-800/60 bg-rose-50 dark:bg-rose-950/40 px-3 py-2 text-xs font-semibold text-rose-700 dark:text-rose-300 transition-colors hover:bg-rose-100 dark:hover:bg-rose-950/70 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-rose-500 disabled:opacity-50 cursor-pointer whitespace-nowrap";

export type Tone = "indigo" | "blue" | "emerald" | "amber" | "rose" | "violet" | "slate" | "teal";

const TONE_MAP: Record<Tone, { bg: string; text: string; border: string; bar: string }> = {
  indigo: {
    bg: "bg-indigo-500/10 dark:bg-indigo-500/15",
    text: "text-indigo-600 dark:text-indigo-400",
    border: "border-indigo-200/70 dark:border-indigo-800/50",
    bar: "bg-indigo-500",
  },
  blue: {
    bg: "bg-blue-500/10 dark:bg-blue-500/15",
    text: "text-blue-600 dark:text-blue-400",
    border: "border-blue-200/70 dark:border-blue-800/50",
    bar: "bg-blue-500",
  },
  emerald: {
    bg: "bg-emerald-500/10 dark:bg-emerald-500/15",
    text: "text-emerald-600 dark:text-emerald-400",
    border: "border-emerald-200/70 dark:border-emerald-800/50",
    bar: "bg-emerald-500",
  },
  amber: {
    bg: "bg-amber-500/10 dark:bg-amber-500/15",
    text: "text-amber-600 dark:text-amber-400",
    border: "border-amber-200/70 dark:border-amber-800/50",
    bar: "bg-amber-500",
  },
  rose: {
    bg: "bg-rose-500/10 dark:bg-rose-500/15",
    text: "text-rose-600 dark:text-rose-400",
    border: "border-rose-200/70 dark:border-rose-800/50",
    bar: "bg-rose-500",
  },
  violet: {
    bg: "bg-violet-500/10 dark:bg-violet-500/15",
    text: "text-violet-600 dark:text-violet-400",
    border: "border-violet-200/70 dark:border-violet-800/50",
    bar: "bg-violet-500",
  },
  teal: {
    bg: "bg-teal-500/10 dark:bg-teal-500/15",
    text: "text-teal-600 dark:text-teal-400",
    border: "border-teal-200/70 dark:border-teal-800/50",
    bar: "bg-teal-500",
  },
  slate: {
    bg: "bg-slate-500/10 dark:bg-zinc-500/15",
    text: "text-slate-600 dark:text-zinc-300",
    border: "border-slate-200/80 dark:border-zinc-700",
    bar: "bg-slate-500",
  },
};

const STATUS_BADGE: Record<string, string> = {
  Active: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25",
  Approved: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25",
  Complete: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25",
  Completed: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25",
  Verified: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25",
  Acknowledged: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25",
  Applied: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25",
  Yes: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25",
  Paid: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/25",

  "Pre-joining": "bg-sky-500/10 text-sky-700 dark:text-sky-300 border-sky-500/25",
  Reviewed: "bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/25",
  Moderated: "bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/25",
  Clearance: "bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/25",
  Induction: "bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/25",

  Probation: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/25",
  Pending: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/25",
  "Pending HR": "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/25",
  "Pending manager": "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/25",
  Goals: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/25",
  "Self submitted": "bg-blue-500/10 text-blue-700 dark:text-blue-300 border-blue-500/25",
  "Manager submitted": "bg-violet-500/10 text-violet-700 dark:text-violet-300 border-violet-500/25",
  Draft: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/25",

  "Notice Period": "bg-orange-500/10 text-orange-700 dark:text-orange-300 border-orange-500/25",
  "On Leave": "bg-orange-500/10 text-orange-700 dark:text-orange-300 border-orange-500/25",
  Incomplete: "bg-orange-500/10 text-orange-700 dark:text-orange-300 border-orange-500/25",

  Overdue: "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/25",
  Rejected: "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/25",
  Cancelled: "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/25",
  Suspended: "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/25",
  Exited: "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/25",
  No: "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/25",

  Withdrawn: "bg-slate-500/10 text-slate-600 dark:text-zinc-300 border-slate-400/25",
  Unpaid: "bg-slate-500/10 text-slate-600 dark:text-zinc-300 border-slate-400/25",
};

export function StatusBadge({
  status,
  className = "",
}: {
  status: string | boolean | null | undefined;
  className?: string;
}) {
  const text =
    typeof status === "boolean"
      ? status
        ? "Yes"
        : "No"
      : status == null || status === ""
        ? "—"
        : String(status);
  const cls =
    STATUS_BADGE[text] ||
    "bg-slate-500/10 text-slate-700 dark:text-zinc-300 border-slate-300/60 dark:border-zinc-700";
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-semibold whitespace-nowrap ${cls} ${className}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current opacity-80" aria-hidden="true" />
      <span>{text}</span>
    </span>
  );
}

export function StatTile({
  label: title,
  value,
  sub,
  icon: Icon,
  tone = "indigo",
  href,
  onClick,
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  icon?: LucideIcon;
  tone?: Tone;
  href?: string;
  onClick?: () => void;
}) {
  const t = TONE_MAP[tone];
  const interactive = Boolean(href || onClick);
  const content = (
    <div
      className={`${cardCls} h-full p-3.5 transition-all ${
        interactive
          ? "cursor-pointer hover:-translate-y-0.5 hover:border-indigo-400/60 dark:hover:border-indigo-500/50 hover:shadow-sm"
          : ""
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-zinc-400 leading-tight">
          {title}
        </p>
        {Icon && (
          <div className={`shrink-0 rounded-lg p-1.5 border ${t.bg} ${t.border}`}>
            <Icon className={`h-3.5 w-3.5 ${t.text}`} aria-hidden="true" />
          </div>
        )}
      </div>
      <div className="mt-1.5 text-xl font-bold tracking-tight text-slate-900 dark:text-white tabular-nums">
        {value}
      </div>
      {sub != null && sub !== "" && (
        <p className="mt-1 text-[11px] font-medium text-slate-500 dark:text-zinc-400 leading-snug">
          {sub}
        </p>
      )}
    </div>
  );
  if (href) {
    return (
      <Link href={href} className="block h-full focus-visible:outline-2 focus-visible:outline-indigo-500 rounded-2xl">
        {content}
      </Link>
    );
  }
  if (onClick) {
    return (
      <button type="button" onClick={onClick} className="block w-full h-full text-left focus-visible:outline-2 focus-visible:outline-indigo-500 rounded-2xl">
        {content}
      </button>
    );
  }
  return content;
}

export function HRCard({
  title,
  subtitle,
  icon: Icon,
  tone = "indigo",
  badge,
  right,
  children,
  className = "",
  bodyClassName = "p-4 sm:p-5",
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  icon?: LucideIcon;
  tone?: Tone;
  badge?: ReactNode;
  right?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  const t = TONE_MAP[tone];
  return (
    <section className={`${cardCls} overflow-hidden ${className}`}>
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 dark:border-white/10 bg-slate-50/60 dark:bg-zinc-950/40 px-4 py-3 sm:px-5">
        <div className="flex items-center gap-2.5 min-w-0">
          {Icon && (
            <div className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border ${t.bg} ${t.border}`}>
              <Icon className={`h-4 w-4 ${t.text}`} aria-hidden="true" />
            </div>
          )}
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-sm font-bold text-slate-900 dark:text-white tracking-tight truncate">
                {title}
              </h2>
              {badge}
            </div>
            {subtitle && (
              <p className="text-xs text-slate-500 dark:text-zinc-400 mt-0.5 truncate">
                {subtitle}
              </p>
            )}
          </div>
        </div>
        {right && <div className="flex items-center gap-2 flex-wrap">{right}</div>}
      </header>
      <div className={bodyClassName}>{children}</div>
    </section>
  );
}

/** Legacy-compatible wrapper kept for clean migration across views. */
export function Card({ title, children }: { title: string; children: ReactNode }) {
  return <HRCard title={title}>{children}</HRCard>;
}

export function Notice({
  kind = "info",
  title,
  children,
}: {
  kind?: "error" | "warning" | "info" | "success";
  title?: string;
  children: ReactNode;
}) {
  const styles = {
    error: {
      wrap: "border-rose-200 dark:border-rose-900/60 bg-rose-50/90 dark:bg-rose-950/40 text-rose-900 dark:text-rose-200",
      Icon: AlertCircle,
      iconCls: "text-rose-600 dark:text-rose-400",
      role: "alert" as const,
    },
    warning: {
      wrap: "border-amber-200 dark:border-amber-800/60 bg-amber-50/90 dark:bg-amber-950/40 text-amber-900 dark:text-amber-200",
      Icon: AlertTriangle,
      iconCls: "text-amber-600 dark:text-amber-400",
      role: "status" as const,
    },
    info: {
      wrap: "border-indigo-200/80 dark:border-indigo-800/60 bg-indigo-50/80 dark:bg-indigo-950/40 text-indigo-900 dark:text-indigo-200",
      Icon: Info,
      iconCls: "text-indigo-600 dark:text-indigo-400",
      role: "status" as const,
    },
    success: {
      wrap: "border-emerald-200/80 dark:border-emerald-800/60 bg-emerald-50/80 dark:bg-emerald-950/40 text-emerald-900 dark:text-emerald-200",
      Icon: CheckCircle2,
      iconCls: "text-emerald-600 dark:text-emerald-400",
      role: "status" as const,
    },
  }[kind];
  const Icon = styles.Icon;
  return (
    <div role={styles.role} className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-xs sm:text-sm ${styles.wrap}`}>
      <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${styles.iconCls}`} aria-hidden="true" />
      <div className="min-w-0 flex-1 space-y-0.5">
        {title && <p className="font-semibold">{title}</p>}
        <div className="leading-relaxed">{children}</div>
      </div>
    </div>
  );
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon: LucideIcon;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 dark:border-white/10 bg-slate-50/40 dark:bg-zinc-950/30 px-4 py-10 text-center">
      <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl border border-slate-200/80 dark:border-white/10 bg-white dark:bg-zinc-900 text-slate-400 dark:text-zinc-500 shadow-2xs">
        <Icon className="h-6 w-6" aria-hidden="true" />
      </div>
      <h3 className="text-sm font-semibold text-slate-900 dark:text-white">{title}</h3>
      {description && (
        <p className="mt-1 max-w-md text-xs text-slate-500 dark:text-zinc-400 leading-relaxed">
          {description}
        </p>
      )}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function LoadingSkeleton({ rows = 4, cards = 0 }: { rows?: number; cards?: number }) {
  return (
    <div className="space-y-4 animate-pulse" aria-busy="true" aria-label="Loading">
      {cards > 0 && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {Array.from({ length: cards }).map((_, i) => (
            <div key={i} className={`${cardCls} p-3.5 space-y-2`}>
              <div className="h-3 w-20 rounded bg-slate-200 dark:bg-zinc-800" />
              <div className="h-6 w-12 rounded bg-slate-200 dark:bg-zinc-800" />
            </div>
          ))}
        </div>
      )}
      {rows > 0 && (
        <div className={`${cardCls} p-4 space-y-3`}>
          {Array.from({ length: rows }).map((_, i) => (
            <div key={i} className="flex items-center justify-between gap-3 py-1">
              <div className="flex items-center gap-3 flex-1 min-w-0">
                <div className="h-8 w-8 rounded-xl bg-slate-200 dark:bg-zinc-800 shrink-0" />
                <div className="space-y-1.5 flex-1">
                  <div className="h-3.5 w-40 max-w-full rounded bg-slate-200 dark:bg-zinc-800" />
                  <div className="h-2.5 w-24 rounded bg-slate-100 dark:bg-zinc-800/70" />
                </div>
              </div>
              <div className="h-6 w-20 rounded-full bg-slate-200 dark:bg-zinc-800 shrink-0" />
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function QueryState({ state }: { state: { error?: string; loading: boolean } }) {
  if (state.error) return <Notice kind="error">{state.error}</Notice>;
  if (state.loading) return <LoadingSkeleton rows={3} />;
  return null;
}

export function HRDialog({
  open,
  onClose,
  title,
  description,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description: string;
  children: ReactNode;
}) {
  if (!open) return null;
  return (
    <ResponsiveDialog title={title} description={description} onClose={onClose}>
      <div className="max-h-[82vh] overflow-y-auto px-4 py-4 sm:px-5">{children}</div>
    </ResponsiveDialog>
  );
}

export function ConfirmDialog({
  open,
  onClose,
  title,
  description,
  confirmLabel = "Confirm",
  variant = "primary",
  onConfirm,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description: string;
  confirmLabel?: string;
  variant?: "primary" | "danger";
  onConfirm: () => Promise<unknown>;
}) {
  const { run, busy, problem } = useAction();
  return (
    <HRDialog open={open} onClose={onClose} title={title} description={description}>
      <div className="space-y-4">
        {problem && <Notice kind="error">{problem}</Notice>}
        <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
          <button type="button" className={btnSecondary} onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button
            type="button"
            className={variant === "danger" ? btnDanger : btnPrimary}
            disabled={busy}
            onClick={async () => {
              const ok = await run(onConfirm);
              if (ok) onClose();
            }}
          >
            {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            <span>{busy ? "Working…" : confirmLabel}</span>
          </button>
        </div>
      </div>
    </HRDialog>
  );
}

export function Run({
  title,
  action,
  changed,
  variant = "secondary",
  confirmTitle,
  confirmDescription,
}: {
  title: string;
  action: () => Promise<unknown>;
  changed?: () => void;
  variant?: "primary" | "secondary" | "danger" | "ghost";
  confirmTitle?: string;
  confirmDescription?: string;
}) {
  const { run, busy, problem } = useAction(changed);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const cls =
    variant === "primary"
      ? btnPrimary
      : variant === "danger"
        ? btnDanger
        : variant === "ghost"
          ? btnGhost
          : btnSecondary;
  return (
    <span className="inline-flex flex-col gap-1">
      <button
        type="button"
        className={cls}
        disabled={busy}
        onClick={() => (confirmTitle ? setConfirmOpen(true) : void run(action))}
      >
        {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
        <span>{title}</span>
      </button>
      {problem && <Notice kind="error">{problem}</Notice>}
      {confirmTitle && (
        <ConfirmDialog
          open={confirmOpen}
          onClose={() => setConfirmOpen(false)}
          title={confirmTitle}
          description={confirmDescription || "Please confirm this action."}
          confirmLabel={title}
          variant={variant === "danger" ? "danger" : "primary"}
          onConfirm={async () => {
            await action();
            changed?.();
          }}
        />
      )}
    </span>
  );
}

export function HRForm({
  fields,
  values = {},
  label: submitLabel,
  onSave,
  onCancel,
  validate,
  children,
}: {
  fields: Input[];
  values?: Payload;
  label: string;
  onSave: (body: Payload) => Promise<unknown>;
  onCancel?: () => void;
  validate?: (body: Payload) => Record<string, string> | string | null;
  children?: ReactNode;
}) {
  const baseId = useId();
  const { run, problem, busy, clearProblem } = useAction();
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  function extract(form: HTMLFormElement): Payload {
    const data = new FormData(form);
    const result: Payload = {};
    for (const field of fields) {
      if (field.disabled) continue;
      const value = String(data.get(field.name) ?? "").trim();
      if (field.type === "number") result[field.name] = value === "" ? null : Number(value);
      else if (field.type === "check") result[field.name] = data.has(field.name);
      else if (field.type === "tags")
        result[field.name] = value
          .split(",")
          .map((part) => part.trim())
          .filter(Boolean);
      else if (field.type === "multi") result[field.name] = data.getAll(field.name).map(Number);
      else result[field.name] = value || (field.type === "date" ? null : "");
    }
    return result;
  }

  function validateValues(body: Payload): { map: Record<string, string>; banner?: string } {
    const errs: Record<string, string> = {};
    for (const field of fields) {
      if (field.disabled) continue;
      const v = body[field.name];
      if (field.required) {
        const empty =
          v === null ||
          v === "" ||
          (Array.isArray(v) && v.length === 0) ||
          (field.type === "check" && v === false);
        if (empty) {
          errs[field.name] = `${field.label} is required.`;
          continue;
        }
      }
      if (field.type === "email" && typeof v === "string" && v && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v)) {
        errs[field.name] = "Enter a valid email address.";
      }
      if (field.type === "number" && typeof v === "number") {
        if (Number.isNaN(v)) errs[field.name] = "Enter a valid number.";
        else if (field.min !== undefined && v < field.min)
          errs[field.name] = `Must be at least ${field.min}.`;
        else if (field.max !== undefined && v > field.max)
          errs[field.name] = `Must be at most ${field.max}.`;
      }
    }
    if (validate) {
      const custom = validate(body);
      if (typeof custom === "string" && custom) return { map: errs, banner: custom };
      if (custom && typeof custom === "object") Object.assign(errs, custom);
    }
    return { map: errs };
  }

  return (
    <form
      noValidate
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        clearProblem();
        const body = extract(event.currentTarget);
        const { map, banner } = validateValues(body);
        if (Object.keys(map).length > 0 || banner) {
          setFieldErrors(map);
          if (banner) {
            void run(async () => {
              throw new Error(banner);
            });
          }
          return;
        }
        setFieldErrors({});
        void run(() => onSave(body));
      }}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {fields.map((field) => {
          const id = `${baseId}-${field.name}`;
          const errId = `${id}-err`;
          const err = fieldErrors[field.name];
          const value = values[field.name];
          const initial = Array.isArray(value) ? value.map(String) : String(value ?? "");
          const options = field.options?.map((option) =>
            typeof option === "string" ? { value: option, label: option } : option,
          );
          const spanFull =
            field.fullWidth ||
            field.type === "textarea" ||
            field.type === "multi" ||
            field.type === "tags";

          if (field.type === "check") {
            return (
              <div key={field.name} className="sm:col-span-2 flex items-start gap-2.5 pt-1">
                <input
                  id={id}
                  name={field.name}
                  type="checkbox"
                  defaultChecked={Boolean(value)}
                  disabled={field.disabled}
                  className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus-visible:ring-2 focus-visible:ring-indigo-500"
                />
                <label htmlFor={id} className="text-xs font-semibold text-slate-700 dark:text-zinc-200 cursor-pointer">
                  {field.label}
                  {field.help && (
                    <span className="block font-normal text-[11px] text-slate-500 dark:text-zinc-400">
                      {field.help}
                    </span>
                  )}
                </label>
              </div>
            );
          }

          return (
            <div key={field.name} className={spanFull ? "sm:col-span-2" : ""}>
              <label
                htmlFor={id}
                className="mb-1 flex items-center gap-1 text-xs font-semibold text-slate-700 dark:text-zinc-300"
              >
                <span>{field.label}</span>
                {field.required && <span className="text-rose-500" aria-hidden="true">*</span>}
              </label>

              {field.type === "select" || field.type === "multi" ? (
                <select
                  id={id}
                  name={field.name}
                  className={`${inputCls} ${err ? inputErrorCls : ""} ${field.type === "multi" ? "min-h-[96px] py-1.5" : ""}`}
                  defaultValue={
                    field.type === "multi"
                      ? Array.isArray(initial)
                        ? initial
                        : []
                      : initial
                  }
                  multiple={field.type === "multi"}
                  required={field.required}
                  disabled={field.disabled}
                  aria-invalid={Boolean(err)}
                  aria-describedby={err ? errId : undefined}
                  onChange={() => {
                    if (err) setFieldErrors((prev) => ({ ...prev, [field.name]: "" }));
                  }}
                >
                  {field.type !== "multi" && <option value="">Select {field.label.toLowerCase()}</option>}
                  {options?.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              ) : field.type === "textarea" ? (
                <textarea
                  id={id}
                  name={field.name}
                  className={`${inputCls} min-h-[84px] py-2 ${err ? inputErrorCls : ""}`}
                  defaultValue={String(initial)}
                  rows={3}
                  maxLength={5000}
                  placeholder={field.placeholder}
                  required={field.required}
                  disabled={field.disabled}
                  aria-invalid={Boolean(err)}
                  aria-describedby={err ? errId : undefined}
                  onChange={() => {
                    if (err) setFieldErrors((prev) => ({ ...prev, [field.name]: "" }));
                  }}
                />
              ) : (
                <input
                  id={id}
                  name={field.name}
                  type={field.type === "tags" ? "text" : field.type || "text"}
                  className={`${inputCls} ${err ? inputErrorCls : ""}`}
                  defaultValue={Array.isArray(initial) ? initial.join(", ") : initial}
                  step={field.type === "number" ? "any" : undefined}
                  min={field.min}
                  max={field.max}
                  placeholder={field.placeholder}
                  autoComplete={field.autoComplete}
                  required={field.required}
                  disabled={field.disabled}
                  aria-invalid={Boolean(err)}
                  aria-describedby={err ? errId : undefined}
                  onChange={() => {
                    if (err) setFieldErrors((prev) => ({ ...prev, [field.name]: "" }));
                  }}
                />
              )}

              {field.help && !err && (
                <p className="mt-1 text-[11px] text-slate-500 dark:text-zinc-400">{field.help}</p>
              )}
              {err && (
                <p id={errId} role="alert" className="mt-1 text-[11px] font-medium text-rose-600 dark:text-rose-400">
                  {err}
                </p>
              )}
            </div>
          );
        })}
      </div>

      {children}
      {problem && <Notice kind="error">{problem}</Notice>}

      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 dark:border-white/10 pt-3">
        {onCancel && (
          <button type="button" className={btnSecondary} onClick={onCancel} disabled={busy}>
            Cancel
          </button>
        )}
        <button type="submit" className={btnPrimary} disabled={busy}>
          {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          <span>{busy ? "Saving…" : submitLabel}</span>
        </button>
      </div>
    </form>
  );
}

export function localDay(day: Date) {
  const parts = [day.getFullYear(), day.getMonth() + 1, day.getDate()];
  return parts.map((value) => String(value).padStart(2, "0")).join("-");
}

export function thisMonth() {
  const now = new Date();
  return new URLSearchParams({
    start: localDay(new Date(now.getFullYear(), now.getMonth(), 1)),
    end: localDay(now),
  }).toString();
}

export function DateRange({
  selected,
  value,
}: {
  selected: (range: string) => void;
  value?: string;
}) {
  const startId = useId();
  const endId = useId();
  const params = new URLSearchParams(value || thisMonth());
  const [start, setStart] = useState(params.get("start") || localDay(new Date(new Date().getFullYear(), new Date().getMonth(), 1)));
  const [end, setEnd] = useState(params.get("end") || localDay(new Date()));
  const [err, setErr] = useState("");

  const applyPreset = (preset: "month" | "30d" | "90d" | "ytd") => {
    const now = new Date();
    const e = localDay(now);
    let s = e;
    if (preset === "month") s = localDay(new Date(now.getFullYear(), now.getMonth(), 1));
    else if (preset === "30d") {
      const d = new Date(now);
      d.setDate(d.getDate() - 30);
      s = localDay(d);
    } else if (preset === "90d") {
      const d = new Date(now);
      d.setDate(d.getDate() - 90);
      s = localDay(d);
    } else if (preset === "ytd") {
      s = localDay(new Date(now.getFullYear(), 0, 1));
    }
    setStart(s);
    setEnd(e);
    setErr("");
    selected(new URLSearchParams({ start: s, end: e }).toString());
  };

  return (
    <form
      noValidate
      className="flex flex-wrap items-end justify-between gap-2.5"
      onSubmit={(event) => {
        event.preventDefault();
        if (!start || !end) {
          setErr("Select both start and end dates.");
          return;
        }
        if (end < start) {
          setErr("End date must be on or after start date.");
          return;
        }
        setErr("");
        selected(new URLSearchParams({ start, end }).toString());
      }}
    >
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="inline-flex items-center gap-1 text-[11px] font-bold uppercase tracking-wider text-slate-400 dark:text-zinc-500 mr-1">
          <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
          Period
        </span>
        {(
          [
            ["month", "This month"],
            ["30d", "30 days"],
            ["90d", "90 days"],
            ["ytd", "Year to date"],
          ] as const
        ).map(([key, text]) => (
          <button
            key={key}
            type="button"
            onClick={() => applyPreset(key)}
            className="rounded-lg border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-zinc-900 px-2.5 py-1 text-[11px] font-semibold text-slate-600 dark:text-zinc-300 hover:bg-slate-100 dark:hover:bg-zinc-800 transition-colors cursor-pointer"
          >
            {text}
          </button>
        ))}
      </div>

      <div className="flex flex-wrap items-end gap-2">
        <div>
          <label htmlFor={startId} className="mb-0.5 block text-[11px] font-semibold text-slate-600 dark:text-zinc-400">
            From
          </label>
          <input
            id={startId}
            className={inputCls + " w-auto"}
            name="start"
            type="date"
            value={start}
            onChange={(e) => setStart(e.target.value)}
            required
          />
        </div>
        <div>
          <label htmlFor={endId} className="mb-0.5 block text-[11px] font-semibold text-slate-600 dark:text-zinc-400">
            Through
          </label>
          <input
            id={endId}
            className={inputCls + " w-auto"}
            name="end"
            type="date"
            value={end}
            onChange={(e) => setEnd(e.target.value)}
            required
          />
        </div>
        <button type="submit" className={btnSecondary}>
          Apply dates
        </button>
      </div>

      {err && (
        <p role="alert" className="w-full text-xs font-medium text-rose-600 dark:text-rose-400">
          {err}
        </p>
      )}
    </form>
  );
}

export type Column<T> = {
  key: string;
  header: string;
  render: (row: T) => ReactNode;
  mobileHide?: boolean;
  className?: string;
};

export function DataTable<T extends { id: number | string }>({
  rows,
  columns,
  actions,
  onRowClick,
  empty,
}: {
  rows?: T[];
  columns: Column<T>[];
  actions?: (row: T) => ReactNode;
  onRowClick?: (row: T) => void;
  empty?: ReactNode;
}) {
  if (!rows?.length) {
    return (
      <>
        {empty || (
          <EmptyState
            icon={Info}
            title="No records to display"
            description="Records matching your current view and filters will appear here."
          />
        )}
      </>
    );
  }

  return (
    <>
      {/* Mobile / Narrow Cards */}
      <div className="space-y-2.5 md:hidden">
        {rows.map((row) => (
          <div
            key={row.id}
            onClick={onRowClick ? () => onRowClick(row) : undefined}
            className={`rounded-xl border border-slate-200/90 dark:border-white/10 bg-white dark:bg-zinc-900/80 p-3.5 space-y-2.5 shadow-2xs ${
              onRowClick ? "cursor-pointer hover:border-indigo-400/60" : ""
            }`}
          >
            <div className="space-y-1.5">
              {columns
                .filter((col) => !col.mobileHide)
                .map((col, idx) => (
                  <div
                    key={col.key}
                    className={
                      idx === 0
                        ? "text-sm font-semibold text-slate-900 dark:text-white"
                        : "flex items-start justify-between gap-2 text-xs"
                    }
                  >
                    {idx > 0 && (
                      <span className="shrink-0 font-medium text-slate-500 dark:text-zinc-400">
                        {col.header}
                      </span>
                    )}
                    <div className={idx > 0 ? "text-right text-slate-800 dark:text-zinc-200 min-w-0" : ""}>
                      {col.render(row)}
                    </div>
                  </div>
                ))}
            </div>
            {actions && (
              <div
                className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 dark:border-white/10 pt-2.5"
                onClick={(e) => e.stopPropagation()}
              >
                {actions(row)}
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Desktop Table */}
      <div className="hidden md:block overflow-x-auto rounded-xl border border-slate-200/90 dark:border-white/10 bg-white dark:bg-zinc-950/60">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-slate-200/80 dark:border-white/10 bg-slate-50/90 dark:bg-zinc-900/90 text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-zinc-400">
            <tr>
              {columns.map((col) => (
                <th key={col.key} className={`whitespace-nowrap px-3.5 py-2.5 ${col.className || ""}`}>
                  {col.header}
                </th>
              ))}
              {actions && <th className="whitespace-nowrap px-3.5 py-2.5 text-right">Actions</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-white/5">
            {rows.map((row) => (
              <tr
                key={row.id}
                onClick={onRowClick ? () => onRowClick(row) : undefined}
                className={`transition-colors hover:bg-slate-50/90 dark:hover:bg-white/[0.03] ${
                  onRowClick ? "cursor-pointer" : ""
                }`}
              >
                {columns.map((col) => (
                  <td
                    key={col.key}
                    className={`px-3.5 py-2.5 align-middle text-slate-700 dark:text-zinc-200 ${col.className || ""}`}
                  >
                    {col.render(row)}
                  </td>
                ))}
                {actions && (
                  <td
                    className="px-3.5 py-2.5 align-middle text-right whitespace-nowrap"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <div className="inline-flex items-center justify-end gap-1.5 flex-wrap">
                      {actions(row)}
                    </div>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
