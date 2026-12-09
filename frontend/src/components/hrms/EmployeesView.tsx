"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Briefcase,
  Building2,
  Calendar,
  ClipboardCheck,
  Download,
  FileCheck2,
  FileText,
  History,
  Mail,
  Phone,
  Plus,
  Search,
  ShieldCheck,
  Trash2,
  Upload,
  UserCheck,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import {
  DataTable,
  EmptyState,
  HRCard,
  HRDialog,
  HRForm,
  LoadingSkeleton,
  Notice,
  Run,
  StatTile,
  StatusBadge,
  btnDanger,
  btnGhost,
  btnPrimary,
  btnSecondary,
  cardCls,
  dateField,
  display,
  download,
  filterSelectCls,
  inputCls,
  label,
  numericId,
  peopleOptions,
  personInitials,
  reason,
  select,
  send,
  subCardCls,
  useAction,
  useHR,
  type Input,
  type MemberProps,
  type Person,
  type Profile,
  type Row,
  type Staff,
} from "./shared";

const unitsByField: Record<string, string> = {
  department_id: "Department",
  designation_id: "Designation",
  location_id: "Location",
  employment_type_id: "Employment type",
  legal_entity_id: "Legal entity",
  cost_centre_id: "Cost centre",
};

const statuses = ["Pre-joining", "Active", "Probation", "Notice Period", "On Leave", "Suspended"];

const personFields: Input[] = [
  { name: "name", label: "Full name", required: true, autoComplete: "name" },
  { name: "email", label: "Work email", type: "email", autoComplete: "email" },
  { name: "phone", label: "Phone", autoComplete: "tel" },
  { name: "emergency_contact", label: "Emergency contact" },
];

export function Employees({ access, people, staff, units, revision, changed }: MemberProps) {
  const searchParams = useSearchParams();
  const initialParamId = numericId(searchParams.get("employee_id"));
  const [selected, setSelected] = useState<number | undefined>(() => initialParamId ?? undefined);
  const [profileTab, setProfileTab] = useState<"overview" | "documents" | "history" | "audit">("overview");
  const [searchQuery, setSearchQuery] = useState("");
  const [deptFilter, setDeptFilter] = useState("All");
  const [statusFilter, setStatusFilter] = useState("All");
  const [addOpen, setAddOpen] = useState(false);
  const [handoffsOpen, setHandoffsOpen] = useState(false);
  const [convertingRow, setConvertingRow] = useState<Row | null>(null);
  const [changeOpen, setChangeOpen] = useState(false);

  const handoffs = useHR<Row[]>(access.hr ? "/handoffs" : null, revision);
  const profile = useHR<Person & { history: Row[]; activity: Row[] }>(
    selected ? "/employees/" + selected : null,
    revision,
  );
  const employee = profile.data;

  const unitLabel = (value: unknown) =>
    units.find((unit) => unit.id === Number(value))?.name;
  const managerName = (id: unknown) =>
    people.find((item) => item.id === Number(id))?.name;
  const staffName = (id: unknown) =>
    staff.find((item) => item.id === Number(id))?.name;

  const orgFields = Object.entries(unitsByField).map(([field, kind], index) =>
    select(field, kind, peopleOptions(units.filter((unit) => unit.kind === kind)), index < 4),
  );
  const systemFields: Input[] = [
    select(
      "manager_id",
      "Reporting manager",
      peopleOptions(people.filter((person) => person.status !== "Exited")),
      false,
    ),
    ...(access.role === "Admin"
      ? [select("account_id", "CRM login", peopleOptions(staff), false)]
      : []),
  ];
  const createFields: Input[] = [
    ...personFields,
    ...orgFields,
    ...systemFields,
    dateField("joined_on", "Joining date"),
    select("status", "Employment status", statuses),
    dateField("probation_ends_on", "Probation ends", false),
  ];

  const departments = useMemo(
    () => units.filter((u) => u.kind === "Department"),
    [units],
  );

  const filteredPeople = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const resolveUnit = (value: unknown) =>
      units.find((unit) => unit.id === Number(value))?.name;
    const resolveManager = (id: unknown) =>
      people.find((item) => item.id === Number(id))?.name;
    return people.filter((person) => {
      if (deptFilter !== "All" && String(person.department_id) !== deptFilter) return false;
      if (statusFilter !== "All" && person.status !== statusFilter) return false;
      if (!q) return true;
      const hay = [
        person.name,
        person.employee_code,
        person.email,
        resolveUnit(person.department_id),
        resolveUnit(person.designation_id),
        resolveManager(person.manager_id),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });
  }, [people, searchQuery, deptFilter, statusFilter, units]);

  const hasFilters = Boolean(searchQuery || deptFilter !== "All" || statusFilter !== "All");

  const activeCount = people.filter((p) => p.status === "Active").length;
  const probationOrNotice = people.filter((p) =>
    ["Probation", "Notice Period", "Pre-joining"].includes(p.status),
  ).length;
  const deptCount = new Set(people.map((p) => p.department_id).filter(Boolean)).size;

  const formatFieldDiff = (obj: unknown) => {
    if (!obj || typeof obj !== "object") return "—";
    return Object.entries(obj as Record<string, unknown>)
      .map(([k, v]) => {
        let resolved = display(v);
        if (k in unitsByField && v != null) resolved = unitLabel(v) || resolved;
        else if (k === "manager_id" && v != null) resolved = managerName(v) || resolved;
        else if (k === "account_id" && v != null) resolved = staffName(v) || resolved;
        return `${label(k.replace(/_id$/, ""))}: ${resolved}`;
      })
      .join(" · ");
  };

  /* ── Selected Employee Profile Workspace ── */
  if (selected) {
    const selectedManager = employee && people.find((item) => item.id === employee.manager_id);
    const canEditOrViewPrivate = Boolean(
      employee && (access.hr || employee.id === access.employee_id),
    );
    const profileTabs: Array<{ key: typeof profileTab; label: string; show: boolean }> = [
      { key: "overview", label: "Overview", show: true },
      { key: "documents", label: "Documents", show: canEditOrViewPrivate },
      { key: "history", label: "Employment history", show: access.hr },
      { key: "audit", label: "Audit log", show: access.hr },
    ];
    const activeProfileTab = profileTabs.find((t) => t.key === profileTab && t.show)?.key || "overview";

    return (
      <div className="space-y-4">
        {/* Top Breadcrumb & Quick Switcher */}
        <div className={`${cardCls} px-4 py-2.5 flex flex-wrap items-center justify-between gap-3`}>
          <div className="flex items-center gap-2">
            <button
              type="button"
              className={btnSecondary}
              onClick={() => {
                setSelected(undefined);
                setProfileTab("overview");
              }}
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Back to directory</span>
            </button>

            <div className="hidden sm:flex items-center gap-2">
              <label htmlFor="hrms-switch-employee" className="sr-only">
                Switch employee
              </label>
              <select
                id="hrms-switch-employee"
                value={selected}
                onChange={(e) => setSelected(Number(e.target.value))}
                className={filterSelectCls + " sm:max-w-[220px]"}
              >
                {people.map((person) => (
                  <option key={person.id} value={person.id}>
                    {person.name} ({person.employee_code})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {employee && (
            <div className="flex items-center gap-2 flex-wrap">
              <Link
                href={`/hrms?view=onboarding&employee_id=${employee.id}`}
                className={btnSecondary}
              >
                <ClipboardCheck className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Onboarding</span>
              </Link>
              {canEditOrViewPrivate && (
                <button
                  type="button"
                  className={btnPrimary}
                  onClick={() => setChangeOpen(true)}
                >
                  <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Request change</span>
                </button>
              )}
            </div>
          )}
        </div>

        {profile.error && <Notice kind="error">{profile.error}</Notice>}
        {profile.loading && <LoadingSkeleton cards={3} rows={4} />}

        {employee && (
          <>
            {/* Profile Hero */}
            <div className={`${cardCls} p-4 sm:p-5`}>
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="flex items-center gap-3.5 min-w-0">
                  <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-blue-600 to-indigo-600 text-sm font-bold text-white shadow-xs">
                    {personInitials(employee.name)}
                  </div>
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <h2 className="text-lg font-bold text-slate-900 dark:text-white tracking-tight truncate">
                        {employee.name}
                      </h2>
                      <StatusBadge status={employee.status} />
                      <span className="rounded-md border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-zinc-900 px-2 py-0.5 font-mono text-[11px] font-medium text-slate-600 dark:text-zinc-300">
                        {employee.employee_code}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-500 dark:text-zinc-400 flex flex-wrap items-center gap-x-2 gap-y-1">
                      <span>{unitLabel(employee.designation_id) || "No designation"}</span>
                      <span aria-hidden="true">·</span>
                      <span>{unitLabel(employee.department_id) || "No department"}</span>
                      <span aria-hidden="true">·</span>
                      <span>{unitLabel(employee.location_id) || "No location"}</span>
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600 dark:text-zinc-300">
                  <div className={`${subCardCls} px-3 py-1.5`}>
                    <span className="block text-[10px] font-semibold uppercase tracking-wider text-slate-400 dark:text-zinc-500">
                      Joined
                    </span>
                    <span className="font-semibold text-slate-900 dark:text-white">
                      {display(employee.joined_on)}
                    </span>
                  </div>
                  {employee.probation_ends_on && (
                    <div className={`${subCardCls} px-3 py-1.5`}>
                      <span className="block text-[10px] font-semibold uppercase tracking-wider text-slate-400 dark:text-zinc-500">
                        Probation ends
                      </span>
                      <span className="font-semibold text-slate-900 dark:text-white">
                        {display(employee.probation_ends_on)}
                      </span>
                    </div>
                  )}
                </div>
              </div>

              {/* Profile Sub-navigation */}
              <div
                role="tablist"
                aria-label="Employee profile sections"
                className="mt-4 flex items-center gap-1 overflow-x-auto border-t border-slate-100 dark:border-white/10 pt-3"
              >
                {profileTabs
                  .filter((t) => t.show)
                  .map((tab) => (
                    <button
                      key={tab.key}
                      type="button"
                      role="tab"
                      aria-selected={activeProfileTab === tab.key}
                      onClick={() => setProfileTab(tab.key)}
                      className={`rounded-lg px-3 py-1.5 text-xs font-semibold whitespace-nowrap transition-colors cursor-pointer ${
                        activeProfileTab === tab.key
                          ? "bg-indigo-600 text-white shadow-2xs"
                          : "text-slate-600 dark:text-zinc-400 hover:bg-slate-100 dark:hover:bg-zinc-800"
                      }`}
                    >
                      {tab.label}
                    </button>
                  ))}
              </div>
            </div>

            {/* Profile Tab Content */}
            {activeProfileTab === "overview" && (
              <div className="grid gap-4 lg:grid-cols-3">
                <HRCard
                  title="Employment & organization"
                  icon={Briefcase}
                  tone="indigo"
                  className={canEditOrViewPrivate ? "lg:col-span-2" : "lg:col-span-2"}
                >
                  <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 text-xs">
                    {[
                      ["Employment status", <StatusBadge key="st" status={employee.status} />],
                      ["Department", display(unitLabel(employee.department_id))],
                      ["Designation", display(unitLabel(employee.designation_id))],
                      ["Location", display(unitLabel(employee.location_id))],
                      ["Employment type", display(unitLabel(employee.employment_type_id))],
                      ["Legal entity", display(unitLabel(employee.legal_entity_id))],
                      ["Cost centre", display(unitLabel(employee.cost_centre_id))],
                      ["Joining date", display(employee.joined_on)],
                      ["Probation ends", display(employee.probation_ends_on)],
                    ].map(([title, value]) => (
                      <div key={String(title)} className={`${subCardCls} p-3`}>
                        <dt className="text-[11px] font-medium text-slate-500 dark:text-zinc-400">
                          {title}
                        </dt>
                        <dd className="mt-1 font-semibold text-slate-900 dark:text-white">
                          {value}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </HRCard>

                <div className="space-y-4">
                  <HRCard title="Reporting & access" icon={ShieldCheck} tone="violet">
                    <dl className="space-y-3 text-xs">
                      <div className={`${subCardCls} p-3`}>
                        <dt className="text-[11px] font-medium text-slate-500 dark:text-zinc-400">
                          Reporting manager
                        </dt>
                        <dd className="mt-1 font-semibold text-slate-900 dark:text-white">
                          {selectedManager ? (
                            <button
                              type="button"
                              onClick={() => setSelected(selectedManager.id)}
                              className="inline-flex items-center gap-1 text-indigo-600 dark:text-indigo-400 hover:underline cursor-pointer"
                            >
                              <span>{selectedManager.name}</span>
                              <ArrowRight className="h-3 w-3" />
                            </button>
                          ) : (
                            "—"
                          )}
                        </dd>
                      </div>
                      {canEditOrViewPrivate && (
                        <div className={`${subCardCls} p-3`}>
                          <dt className="text-[11px] font-medium text-slate-500 dark:text-zinc-400">
                            Linked CRM account
                          </dt>
                          <dd className="mt-1 font-semibold text-slate-900 dark:text-white">
                            {employee.account_id
                              ? staffName(employee.account_id) || `Account #${employee.account_id}`
                              : "Not linked"}
                          </dd>
                        </div>
                      )}
                    </dl>
                  </HRCard>

                  {canEditOrViewPrivate && (
                    <HRCard title="Contact details" icon={Mail} tone="blue">
                      <dl className="space-y-2.5 text-xs">
                        <div className="flex items-start gap-2.5">
                          <Mail className="mt-0.5 h-3.5 w-3.5 text-slate-400 shrink-0" />
                          <div className="min-w-0">
                            <dt className="text-[11px] text-slate-500 dark:text-zinc-400">Email</dt>
                            <dd className="font-medium text-slate-900 dark:text-white break-all">
                              {display(employee.email)}
                            </dd>
                          </div>
                        </div>
                        <div className="flex items-start gap-2.5">
                          <Phone className="mt-0.5 h-3.5 w-3.5 text-slate-400 shrink-0" />
                          <div className="min-w-0">
                            <dt className="text-[11px] text-slate-500 dark:text-zinc-400">Phone</dt>
                            <dd className="font-medium text-slate-900 dark:text-white">
                              {display(employee.phone)}
                            </dd>
                          </div>
                        </div>
                        <div className="flex items-start gap-2.5">
                          <Calendar className="mt-0.5 h-3.5 w-3.5 text-slate-400 shrink-0" />
                          <div className="min-w-0">
                            <dt className="text-[11px] text-slate-500 dark:text-zinc-400">
                              Emergency contact
                            </dt>
                            <dd className="font-medium text-slate-900 dark:text-white">
                              {display(employee.emergency_contact)}
                            </dd>
                          </div>
                        </div>
                      </dl>
                    </HRCard>
                  )}
                </div>
              </div>
            )}

            {activeProfileTab === "documents" && canEditOrViewPrivate && (
              <Documents
                employee={employee}
                access={access}
                revision={revision}
                changed={changed}
              />
            )}

            {activeProfileTab === "history" && access.hr && (
              <HRCard
                title="Effective-dated employment history"
                subtitle="Applied promotions, transfers, reporting updates, and profile changes"
                icon={History}
                tone="indigo"
              >
                <DataTable
                  rows={employee.history}
                  columns={[
                    { key: "kind", header: "Change type", render: (row) => <span className="font-semibold">{String(row.kind)}</span> },
                    { key: "effective_on", header: "Effective on", render: (row) => display(row.effective_on) },
                    { key: "previous", header: "Previous", render: (row) => <span className="text-slate-500 dark:text-zinc-400">{formatFieldDiff(row.previous)}</span> },
                    { key: "proposed", header: "Updated to", render: (row) => <span className="font-medium text-slate-900 dark:text-white">{formatFieldDiff(row.proposed)}</span> },
                  ]}
                  empty={
                    <EmptyState
                      icon={History}
                      title="No applied employment history"
                      description="Approved and applied employee change requests will appear here."
                    />
                  }
                />
              </HRCard>
            )}

            {activeProfileTab === "audit" && access.hr && (
              <HRCard
                title="HR audit trail"
                subtitle="Immutable activity log for this employee record"
                icon={ShieldCheck}
                tone="slate"
              >
                <DataTable
                  rows={employee.activity}
                  columns={[
                    {
                      key: "created_at",
                      header: "Timestamp",
                      render: (row) =>
                        row.created_at ? new Date(String(row.created_at)).toLocaleString() : "—",
                    },
                    {
                      key: "action",
                      header: "Action",
                      render: (row) => (
                        <span className="font-semibold text-slate-900 dark:text-white">
                          {label(String(row.action))}
                        </span>
                      ),
                    },
                    {
                      key: "actor_id",
                      header: "Performed by",
                      render: (row) => staffName(row.actor_id) || `User #${row.actor_id}`,
                    },
                  ]}
                  empty={
                    <EmptyState
                      icon={ShieldCheck}
                      title="No audit events yet"
                      description="Actions taken on this profile will be logged here."
                    />
                  }
                />
              </HRCard>
            )}

            {canEditOrViewPrivate && (
              <ChangeModal
                open={changeOpen}
                onClose={() => setChangeOpen(false)}
                employee={employee}
                access={access}
                staff={staff}
                fields={
                  access.hr
                    ? [
                        ...personFields,
                        ...orgFields,
                        ...systemFields,
                        select("status", "Employment status", statuses, false),
                        dateField("probation_ends_on", "Probation ends", false),
                      ]
                    : personFields
                }
                changed={changed}
              />
            )}
          </>
        )}
      </div>
    );
  }

  /* ── Directory View ── */
  return (
    <div className="space-y-4">
      {/* Directory Summary Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatTile label="Visible employees" value={people.length} icon={Users} tone="indigo" />
        <StatTile label="Active" value={activeCount} icon={UserCheck} tone="emerald" />
        <StatTile label="Probation & notice" value={probationOrNotice} icon={Calendar} tone="amber" />
        <StatTile label="Departments" value={deptCount} icon={Building2} tone="blue" />
      </div>

      <HRCard
        title={access.hr ? "Employee directory" : "My profile and team"}
        subtitle={
          access.hr
            ? "Select any employee to inspect grouped details, documents, and lifecycle actions."
            : "Your employee record and direct reports."
        }
        icon={Users}
        tone="indigo"
        badge={
          <span className="rounded-full bg-slate-100 dark:bg-zinc-800 px-2 py-0.5 text-[11px] font-semibold text-slate-600 dark:text-zinc-300">
            {filteredPeople.length} shown
          </span>
        }
        right={
          <div className="flex items-center gap-2 flex-wrap">
            {!access.hr && access.employee_id && (
              <button
                type="button"
                className={btnSecondary}
                onClick={() => setSelected(access.employee_id || undefined)}
              >
                <UserCheck className="h-3.5 w-3.5" aria-hidden="true" />
                <span>My profile</span>
              </button>
            )}
            {access.hr && (
              <>
                <button
                  type="button"
                  className={btnSecondary}
                  onClick={() => setHandoffsOpen(true)}
                >
                  <UserPlus className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Joining handoffs</span>
                  {!!handoffs.data?.length && (
                    <span className="rounded-full bg-indigo-600 px-1.5 py-0.2 text-[10px] font-bold text-white">
                      {handoffs.data.length}
                    </span>
                  )}
                </button>
                <button
                  type="button"
                  className={btnPrimary}
                  onClick={() => setAddOpen(true)}
                >
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Add employee</span>
                </button>
              </>
            )}
          </div>
        }
      >
        {/* Search & Filters Toolbar */}
        <div className="mb-4 flex flex-wrap items-center gap-2.5">
          <div className="relative w-full sm:w-72">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              id="hrms-employee-search"
              name="employee_search"
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search name, code, role, or manager…"
              className={inputCls + " pl-8"}
            />
          </div>

          <label htmlFor="hrms-dept-filter" className="sr-only">
            Filter by department
          </label>
          <select
            id="hrms-dept-filter"
            value={deptFilter}
            onChange={(e) => setDeptFilter(e.target.value)}
            className={filterSelectCls}
          >
            <option value="All">All departments</option>
            {departments.map((dept) => (
              <option key={dept.id} value={String(dept.id)}>
                {dept.name}
              </option>
            ))}
          </select>

          <label htmlFor="hrms-status-filter" className="sr-only">
            Filter by status
          </label>
          <select
            id="hrms-status-filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className={filterSelectCls}
          >
            <option value="All">All statuses</option>
            {[...statuses, "Exited"].map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>

          {hasFilters && (
            <button
              type="button"
              onClick={() => {
                setSearchQuery("");
                setDeptFilter("All");
                setStatusFilter("All");
              }}
              className={btnGhost + " text-rose-600 dark:text-rose-400"}
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Reset</span>
            </button>
          )}
        </div>

        <DataTable
          rows={filteredPeople}
          onRowClick={(row) => setSelected(row.id)}
          columns={[
            {
              key: "name",
              header: "Employee",
              render: (row) => (
                <div className="flex items-center gap-2.5 min-w-0">
                  <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-indigo-500/10 text-xs font-bold text-indigo-700 dark:text-indigo-300">
                    {personInitials(row.name)}
                  </div>
                  <div className="min-w-0">
                    <p className="font-semibold text-slate-900 dark:text-white truncate">
                      {row.name}
                    </p>
                    <p className="font-mono text-[11px] text-slate-500 dark:text-zinc-400 truncate">
                      {row.employee_code}
                    </p>
                  </div>
                </div>
              ),
            },
            {
              key: "role",
              header: "Designation & department",
              render: (row) => (
                <div>
                  <p className="font-medium text-slate-900 dark:text-zinc-100">
                    {unitLabel(row.designation_id) || "—"}
                  </p>
                  <p className="text-[11px] text-slate-500 dark:text-zinc-400">
                    {unitLabel(row.department_id) || "—"}
                  </p>
                </div>
              ),
            },
            {
              key: "manager",
              header: "Manager",
              render: (row) => (
                <span className="text-slate-700 dark:text-zinc-300">
                  {managerName(row.manager_id) || "—"}
                </span>
              ),
            },
            {
              key: "status",
              header: "Status",
              render: (row) => <StatusBadge status={row.status} />,
            },
            {
              key: "joined_on",
              header: "Joined",
              render: (row) => (
                <span className="tabular-nums text-slate-600 dark:text-zinc-300">
                  {display(row.joined_on)}
                </span>
              ),
            },
          ]}
          actions={(row) => (
            <button
              type="button"
              className={btnSecondary}
              onClick={() => setSelected(row.id)}
            >
              <span>Open profile</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
          empty={
            <EmptyState
              icon={Users}
              title={hasFilters ? "No matching employees" : "No employee records yet"}
              description={
                hasFilters
                  ? "Try clearing or adjusting your search and filters."
                  : access.hr
                    ? "Create an employee record or convert a joining handoff from Recruitment."
                    : "Ask your HR administrator to link your employee profile."
              }
              action={
                hasFilters ? (
                  <button
                    type="button"
                    className={btnSecondary}
                    onClick={() => {
                      setSearchQuery("");
                      setDeptFilter("All");
                      setStatusFilter("All");
                    }}
                  >
                    Clear filters
                  </button>
                ) : access.hr ? (
                  <button type="button" className={btnPrimary} onClick={() => setAddOpen(true)}>
                    <Plus className="h-3.5 w-3.5" /> Add employee
                  </button>
                ) : undefined
              }
            />
          }
        />
      </HRCard>

      {/* Add Employee Modal */}
      {access.hr && (
        <HRDialog
          open={addOpen}
          onClose={() => setAddOpen(false)}
          title="Add employee"
          description="Create a new employee master record and assign organizational units."
        >
          <HRForm
            fields={createFields}
            values={{ status: "Active" }}
            label="Create employee"
            onCancel={() => setAddOpen(false)}
            onSave={async (body) => {
              const values = Object.fromEntries(
                Object.keys(unitsByField).map((key) => [key, numericId(body[key])]),
              );
              const row = await send<Person>("/employees", {
                ...body,
                ...values,
                manager_id: numericId(body.manager_id),
                account_id: numericId(body.account_id),
              });
              setAddOpen(false);
              setSelected(row.id);
              changed(`Employee ${row.name} created.`);
            }}
          />
        </HRDialog>
      )}

      {/* Joining Handoffs Modal */}
      {access.hr && (
        <HRDialog
          open={handoffsOpen}
          onClose={() => {
            setHandoffsOpen(false);
            setConvertingRow(null);
          }}
          title="Joining handoffs from Recruitment"
          description="Convert accepted, joined recruitment offers into HRMS employee records."
        >
          <div className="space-y-4">
            {handoffs.error && <Notice kind="error">{handoffs.error}</Notice>}
            {handoffs.loading && <LoadingSkeleton rows={3} />}
            {!handoffs.loading && !handoffs.error && (
              <DataTable
                rows={handoffs.data}
                columns={[
                  { key: "candidate_name", header: "Candidate", render: (row) => <span className="font-semibold">{display(row.candidate_name)}</span> },
                  { key: "job_title", header: "Role", render: (row) => display(row.job_title) },
                  { key: "joined_on", header: "Joined", render: (row) => display(row.joined_on) },
                ]}
                actions={(row) => (
                  <button
                    type="button"
                    className={btnPrimary}
                    onClick={() => setConvertingRow(row)}
                  >
                    Convert
                  </button>
                )}
                empty={
                  <EmptyState
                    icon={UserPlus}
                    title="No pending handoffs"
                    description="Confirmed joiners from the Recruitment module will appear here for one-click conversion."
                  />
                }
              />
            )}

            {convertingRow && (
              <div className={`${subCardCls} p-4 space-y-3`}>
                <div className="flex items-center justify-between">
                  <p className="text-xs font-bold text-slate-900 dark:text-white">
                    Convert {String(convertingRow.candidate_name)}
                  </p>
                  <button
                    type="button"
                    className={btnGhost}
                    onClick={() => setConvertingRow(null)}
                  >
                    Cancel
                  </button>
                </div>
                <HRForm
                  fields={systemFields}
                  label="Create linked employee"
                  onSave={async (values) => {
                    const result = await send<Person>(
                      "/handoffs/" + convertingRow.id + "/convert",
                      {
                        manager_id: numericId(values.manager_id),
                        account_id: numericId(values.account_id),
                      },
                    );
                    setConvertingRow(null);
                    setHandoffsOpen(false);
                    setSelected(result.id);
                    changed(`Converted ${result.name} to employee record.`);
                  }}
                />
              </div>
            )}
          </div>
        </HRDialog>
      )}
    </div>
  );
}

function ChangeModal({
  open,
  onClose,
  employee,
  access,
  staff,
  fields,
  changed,
}: {
  open: boolean;
  onClose: () => void;
  employee: Person;
  access: Profile;
  staff: Staff[];
  fields: Input[];
  changed: (msg?: string) => void;
}) {
  const [item, setItem] = useState(fields[0].name);
  const field = fields.find((f) => f.name === item) || fields[0];
  return (
    <HRDialog
      open={open}
      onClose={onClose}
      title="Request profile or employment change"
      description={`Submit an effective-dated update for ${employee.name}.`}
    >
      <div className="space-y-4">
        <div>
          <label
            htmlFor="hrms-change-field"
            className="mb-1 block text-xs font-semibold text-slate-700 dark:text-zinc-300"
          >
            Field to update
          </label>
          <select
            id="hrms-change-field"
            className={inputCls}
            value={item}
            onChange={(e) => setItem(e.target.value)}
          >
            {fields.map((f) => (
              <option key={f.name} value={f.name}>
                {f.label}
              </option>
            ))}
          </select>
        </div>

        <HRForm
          key={item}
          fields={[
            { ...field, name: "value", required: true },
            dateField("effective_on", "Effective date"),
            reason,
            ...(access.hr
              ? [
                  select("kind", "Change type", [
                    "Profile update",
                    "Promotion",
                    "Transfer",
                    "Reporting change",
                    "Employment change",
                  ]),
                  {
                    name: "approvers",
                    label: "Approval levels",
                    type: "multi",
                    options: peopleOptions(staff.filter((user) => user.id !== access.user_id)),
                    help: "Select eligible approvers in list order.",
                  } as Input,
                ]
              : []),
          ]}
          label="Submit change request"
          onCancel={onClose}
          onSave={async (body) => {
            const value = item.endsWith("_id") ? numericId(body.value) : body.value;
            await send("/employees/" + employee.id + "/changes", {
              kind: body.kind || "Profile update",
              reason: body.reason,
              effective_on: body.effective_on,
              changes: { [item]: value },
              approvers: body.approvers || [],
            });
            onClose();
            changed("Change request submitted.");
          }}
        />
      </div>
    </HRDialog>
  );
}

function Documents({
  employee,
  access,
  revision,
  changed,
}: {
  employee: Person;
  access: Profile;
  revision: number;
  changed: (msg?: string) => void;
}) {
  const docs = useHR<Row[]>("/employees/" + employee.id + "/documents", revision);
  const { run, problem, busy, clearProblem } = useAction();
  const [uploadOpen, setUploadOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Row | null>(null);
  const [fileError, setFileError] = useState("");

  return (
    <HRCard
      title="Employee documents"
      subtitle="Private HR files with verification status and expiry tracking"
      icon={FileText}
      tone="blue"
      right={
        <button type="button" className={btnPrimary} onClick={() => setUploadOpen(true)}>
          <Upload className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Upload document</span>
        </button>
      }
    >
      {docs.error && <Notice kind="error">{docs.error}</Notice>}
      {docs.loading && <LoadingSkeleton rows={3} />}

      {!docs.loading && !docs.error && (
        <DataTable
          rows={docs.data}
          columns={[
            {
              key: "filename",
              header: "File",
              render: (row) => (
                <span className="font-semibold text-slate-900 dark:text-white break-all">
                  {String(row.filename)}
                </span>
              ),
            },
            {
              key: "category",
              header: "Category",
              render: (row) => (
                <span className="rounded-md border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-zinc-900 px-2 py-0.5 text-[11px] font-medium">
                  {String(row.category)}
                </span>
              ),
            },
            {
              key: "verification",
              header: "Verification",
              render: (row) => <StatusBadge status={String(row.verification)} />,
            },
            {
              key: "expires_on",
              header: "Expiry date",
              render: (row) => display(row.expires_on),
            },
          ]}
          actions={(row) => (
            <div className="flex flex-wrap items-center justify-end gap-1.5">
              <Run
                title="Download"
                action={() => download("/documents/" + row.id + "/download", String(row.filename))}
              />
              {(access.hr || access.payroll) && row.verification !== "Verified" && (
                <Run
                  title="Verify"
                  variant="primary"
                  confirmTitle="Verify document"
                  confirmDescription={`Mark "${String(row.filename)}" as verified?`}
                  action={() => send("/documents/" + row.id + "/verify", {})}
                  changed={() => changed("Document verified.")}
                />
              )}
              {access.role === "Admin" && (
                <button
                  type="button"
                  className={btnDanger}
                  onClick={() => setDeleteTarget(row)}
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Delete</span>
                </button>
              )}
            </div>
          )}
          empty={
            <EmptyState
              icon={FileCheck2}
              title="No documents uploaded"
              description="Upload identity, address, education, bank details, or signed policies."
              action={
                <button type="button" className={btnPrimary} onClick={() => setUploadOpen(true)}>
                  <Upload className="h-3.5 w-3.5" /> Upload document
                </button>
              }
            />
          }
        />
      )}

      {/* Upload Dialog */}
      <HRDialog
        open={uploadOpen}
        onClose={() => {
          setUploadOpen(false);
          setFileError("");
          clearProblem();
        }}
        title="Upload employee document"
        description={`Files are stored privately for ${employee.name}. Accepted formats: PDF, DOC, DOCX, JPG, PNG.`}
      >
        <form
          noValidate
          className="space-y-4"
          onSubmit={async (event) => {
            event.preventDefault();
            clearProblem();
            const form = event.currentTarget;
            const data = new FormData(form);
            const file = data.get("file");
            if (!(file instanceof File) || !file.size) {
              setFileError("Select a file to upload.");
              return;
            }
            setFileError("");
            if (!data.get("expires_on")) data.delete("expires_on");
            const ok = await run(async () => {
              await send("/employees/" + employee.id + "/documents", data);
              form.reset();
            });
            if (ok) {
              setUploadOpen(false);
              changed("Document uploaded.");
            }
          }}
        >
          <div>
            <label
              htmlFor="hrms-doc-file"
              className="mb-1 block text-xs font-semibold text-slate-700 dark:text-zinc-300"
            >
              File <span className="text-rose-500">*</span>
            </label>
            <input
              id="hrms-doc-file"
              className={inputCls}
              name="file"
              type="file"
              accept=".pdf,.doc,.docx,.jpg,.jpeg,.png"
              onChange={() => setFileError("")}
              required
            />
            {fileError && (
              <p role="alert" className="mt-1 text-[11px] font-medium text-rose-600 dark:text-rose-400">
                {fileError}
              </p>
            )}
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label
                htmlFor="hrms-doc-category"
                className="mb-1 block text-xs font-semibold text-slate-700 dark:text-zinc-300"
              >
                Category
              </label>
              <select id="hrms-doc-category" name="category" className={inputCls}>
                {[
                  "Identity",
                  "Address",
                  "Education",
                  "Experience",
                  "Bank details",
                  "Signed policy",
                  "Supporting",
                ].map((value) => (
                  <option key={value}>{value}</option>
                ))}
              </select>
            </div>
            <div>
              <label
                htmlFor="hrms-doc-expiry"
                className="mb-1 block text-xs font-semibold text-slate-700 dark:text-zinc-300"
              >
                Expiry date (optional)
              </label>
              <input id="hrms-doc-expiry" className={inputCls} type="date" name="expires_on" />
            </div>
          </div>

          {problem && <Notice kind="error">{problem}</Notice>}

          <div className="flex justify-end gap-2 border-t border-slate-100 dark:border-white/10 pt-3">
            <button
              type="button"
              className={btnSecondary}
              onClick={() => setUploadOpen(false)}
              disabled={busy}
            >
              Cancel
            </button>
            <button type="submit" className={btnPrimary} disabled={busy}>
              <Download className="h-3.5 w-3.5 rotate-180" aria-hidden="true" />
              <span>{busy ? "Uploading…" : "Upload"}</span>
            </button>
          </div>
        </form>
      </HRDialog>

      {/* Admin Delete Confirmation Dialog */}
      <HRDialog
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        title="Permanently delete document"
        description={
          deleteTarget
            ? `Enter the approved deletion reason to permanently remove "${String(deleteTarget.filename)}".`
            : ""
        }
      >
        {deleteTarget && (
          <HRForm
            fields={[{ name: "text", label: "Approved deletion reason", required: true }]}
            label="Permanently delete document"
            onCancel={() => setDeleteTarget(null)}
            onSave={async (body) => {
              await send("/documents/" + deleteTarget.id + "/delete", body);
              setDeleteTarget(null);
              changed("Document deleted.");
            }}
          />
        )}
      </HRDialog>
    </HRCard>
  );
}
