"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useState } from "react";
import {
  Award,
  ClipboardCheck,
  Clock,
  GitPullRequest,
  LayoutDashboard,
  LogOut,
  RefreshCw,
  Settings2,
  Users,
  UsersRound,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import BrandMark from "@/components/BrandMark";
import { ToastStack, useToasts } from "@/components/Toasts";
import { useTenantConfig } from "@/context/TenantConfigContext";
import { Administration, ChangeQueue, Employees, Onboarding } from "@/components/hrms/Employees";
import { Overview, Payroll, Performance, Separation } from "@/components/hrms/Lifecycle";
import { Timeoff } from "@/components/hrms/Timeoff";
import {
  btnSecondary,
  LoadingSkeleton,
  Notice,
  type Person,
  type Profile,
  type Staff,
  type Unit,
  useHR,
} from "@/components/hrms/shared";

type TabDef = {
  key: string;
  label: string;
  subtitle: string;
  icon: LucideIcon;
};

const TAB_META: Record<string, Omit<TabDef, "key">> = {
  overview: {
    label: "Dashboard",
    subtitle: "Urgent HR items, workforce metrics, and upcoming reminders.",
    icon: LayoutDashboard,
  },
  employees: {
    label: "Employees",
    subtitle: "Employee directory, reporting hierarchy, documents, and profiles.",
    icon: Users,
  },
  onboarding: {
    label: "Onboarding",
    subtitle: "New-hire checklist progress, task owners, and due dates.",
    icon: ClipboardCheck,
  },
  time: {
    label: "Attendance & leave",
    subtitle: "Web clock-in, attendance corrections, leave requests, balances, and holidays.",
    icon: Clock,
  },
  performance: {
    label: "Performance",
    subtitle: "Review cycles, measurable goals, self/manager assessments, and moderation.",
    icon: Award,
  },
  changes: {
    label: "Changes",
    subtitle: "Profile updates, transfers, promotions, and effective-dated approvals.",
    icon: GitPullRequest,
  },
  exit: {
    label: "Separation",
    subtitle: "Notice tracking, clearance checklists, and exit completion.",
    icon: LogOut,
  },
  payroll: {
    label: "Payroll",
    subtitle: "Salary structures, payroll runs, approvals, and payslips.",
    icon: Wallet,
  },
  admin: {
    label: "Administration",
    subtitle: "Organization structure and HRMS role permissions.",
    icon: Settings2,
  },
};

function Workspace() {
  const [revision, setRevision] = useState(0);
  const search = useSearchParams();
  const router = useRouter();
  const { brandName, settings } = useTenantConfig();
  const { toasts, dismiss, success } = useToasts();

  const access = useHR<Profile>("/me", revision);
  const profile = access.data;
  const staff = useHR<Staff[]>(profile?.hr ? "/staff" : null, revision);
  const people = useHR<Person[]>(profile ? "/employees?limit=100" : null, revision);
  const units = useHR<Unit[]>(profile ? "/organization" : null, revision);

  const changed = useCallback(
    (toastMessage?: string) => {
      setRevision((value) => value + 1);
      if (toastMessage) success("Saved", toastMessage);
    },
    [success],
  );

  if (access.loading && !profile) {
    return (
      <div className="mx-auto max-w-[1550px] space-y-4 pb-12">
        <LoadingSkeleton cards={4} rows={5} />
      </div>
    );
  }

  if (access.error || !profile) {
    return (
      <div className="mx-auto max-w-[1550px] space-y-4 pb-12">
        <Notice kind="error" title="Unable to load Employee HRMS">
          {access.error || "Check your workspace permissions or sign in again."}
        </Notice>
      </div>
    );
  }

  const tabs: TabDef[] = [{ key: "overview", ...TAB_META.overview }];
  if (profile.hr || profile.employee_id) {
    tabs.push(
      { key: "employees", ...TAB_META.employees },
      { key: "onboarding", ...TAB_META.onboarding },
      { key: "time", ...TAB_META.time },
      { key: "performance", ...TAB_META.performance },
      { key: "changes", ...TAB_META.changes },
      { key: "exit", ...TAB_META.exit },
    );
  } else if (profile.role === "Task assignee") {
    tabs.push(
      { key: "onboarding", ...TAB_META.onboarding },
      { key: "exit", ...TAB_META.exit, label: "Clearance" },
    );
  }
  if (profile.employee_id || profile.payroll) {
    tabs.push({ key: "payroll", ...TAB_META.payroll });
  }
  if (profile.hr) {
    tabs.push({ key: "admin", ...TAB_META.admin });
  }

  const requestedView = search.get("view");
  const activeTab = tabs.find((tab) => tab.key === requestedView) || tabs[0];
  const view = activeTab.key;

  const props = {
    access: profile,
    people: people.data || [],
    staff: staff.data || [],
    units: units.data || [],
    revision,
    changed,
  };

  const brandAccent = settings?.primary_color || undefined;

  return (
    <div className="mx-auto max-w-[1550px] space-y-4 pb-12">
      <ToastStack toasts={toasts} dismiss={dismiss} />

      {/* CRM-Native Header */}
      <header className="rounded-2xl border border-slate-200/90 dark:border-white/10 bg-white dark:bg-[#111111]/95 px-4 py-3 sm:px-5 sm:py-3.5 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-blue-600 to-indigo-600 text-white shadow-xs"
              style={brandAccent ? { background: brandAccent } : undefined}
            >
              <UsersRound aria-hidden="true" className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <h1 className="text-lg sm:text-xl font-bold text-slate-900 dark:text-white tracking-tight">
                  Employee HRMS
                </h1>
                <span className="inline-flex items-center rounded-full border border-indigo-200/70 dark:border-indigo-800/60 bg-indigo-50 dark:bg-indigo-950/40 px-2 py-0.5 text-[11px] font-bold text-indigo-700 dark:text-indigo-300">
                  {profile.role}
                </span>
                {profile.manages_team && (
                  <span className="inline-flex items-center rounded-full border border-emerald-200/70 dark:border-emerald-800/60 bg-emerald-50 dark:bg-emerald-950/40 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
                    Team manager
                  </span>
                )}
                <span className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-slate-200/80 dark:border-white/10 bg-slate-50 dark:bg-zinc-900 px-2 py-0.5 text-[11px] font-medium text-slate-600 dark:text-zinc-300">
                  <BrandMark size={14} />
                  <span className="truncate max-w-[160px]">{brandName}</span>
                </span>
              </div>
              <p className="mt-0.5 text-xs text-slate-500 dark:text-zinc-400 truncate">
                {activeTab.subtitle}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {/* Compact Mobile Section Switcher */}
            <div className="sm:hidden">
              <label htmlFor="hrms-mobile-view" className="sr-only">
                Jump to HRMS section
              </label>
              <select
                id="hrms-mobile-view"
                value={view}
                onChange={(e) => router.push("/hrms?view=" + e.target.value)}
                className="rounded-xl border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-900 px-2.5 py-1.5 text-xs font-semibold text-slate-800 dark:text-zinc-100 focus-visible:outline-2 focus-visible:outline-indigo-500"
              >
                {tabs.map((tab) => (
                  <option key={tab.key} value={tab.key}>
                    {tab.label}
                  </option>
                ))}
              </select>
            </div>
            <button
              type="button"
              onClick={() => changed()}
              className={btnSecondary}
              title="Refresh HRMS data"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Refresh</span>
            </button>
          </div>
        </div>
      </header>

      {/* Section Navigation (Direct links preserved for all 9 views) */}
      <nav
        aria-label="HRMS sections"
        className="flex items-center gap-1 overflow-x-auto sm:overflow-visible sm:flex-wrap scrollbar-none rounded-xl border border-slate-200/90 dark:border-white/10 bg-white dark:bg-[#111111]/95 p-1.5 shadow-2xs"
      >
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const active = view === tab.key;
          return (
            <Link
              key={tab.key}
              href={"/hrms?view=" + tab.key}
              aria-current={active ? "page" : undefined}
              className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-semibold whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-500 ${
                active
                  ? "bg-indigo-600 text-white shadow-2xs"
                  : "text-slate-600 dark:text-zinc-400 hover:bg-slate-100 dark:hover:bg-zinc-800/80 hover:text-slate-900 dark:hover:text-white"
              }`}
            >
              <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
              <span>{tab.label}</span>
            </Link>
          );
        })}
      </nav>

      {[staff, people, units].map(
        (resource, index) =>
          resource.error && (
            <Notice kind="error" key={index}>
              {resource.error}
            </Notice>
          ),
      )}

      {view === "overview" && <Overview {...props} />}
      {view === "employees" && <Employees {...props} />}
      {view === "onboarding" && <Onboarding {...props} />}
      {view === "time" && <Timeoff {...props} />}
      {view === "performance" && <Performance {...props} />}
      {view === "changes" && <ChangeQueue {...props} />}
      {view === "payroll" && <Payroll {...props} />}
      {view === "exit" && <Separation {...props} />}
      {view === "admin" && <Administration {...props} />}
    </div>
  );
}

export default function HRMSPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-[1550px] space-y-4 pb-12">
          <LoadingSkeleton cards={4} rows={4} />
        </div>
      }
    >
      <Workspace />
    </Suspense>
  );
}
