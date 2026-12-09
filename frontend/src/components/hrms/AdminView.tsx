"use client";

import { useMemo, useState } from "react";
import { Building2, Pencil, Plus, ShieldCheck, Users } from "lucide-react";
import {
  DataTable,
  EmptyState,
  HRCard,
  HRDialog,
  HRForm,
  Run,
  StatTile,
  StatusBadge,
  btnPrimary,
  btnSecondary,
  peopleOptions,
  request,
  select,
  send,
  subCardCls,
  type MemberProps,
  type Unit,
} from "./shared";

const kinds = [
  "Department",
  "Designation",
  "Location",
  "Employment type",
  "Legal entity",
  "Cost centre",
];

export function Administration({ access, staff, units, people, changed }: MemberProps) {
  const [kindFilter, setKindFilter] = useState("All");
  const [addUnitOpen, setAddUnitOpen] = useState(false);
  const [renameTarget, setRenameTarget] = useState<Unit | null>(null);
  const [grantOpen, setGrantOpen] = useState(false);

  const filteredUnits = useMemo(() => {
    if (kindFilter === "All") return units;
    return units.filter((u) => u.kind === kindFilter);
  }, [units, kindFilter]);

  const roleHolders = staff.filter((item) => ["HR Manager", "Payroll"].includes(item.role));
  const linkedAccountsCount = people.filter((row) => row.account_id).length;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatTile label="Org units" value={units.length} icon={Building2} tone="indigo" />
        <StatTile label="Unit types" value={kinds.length} icon={Building2} tone="blue" />
        <StatTile label="Linked CRM logins" value={`${linkedAccountsCount}/${people.length}`} icon={Users} tone="emerald" />
        <StatTile label="HRMS role holders" value={roleHolders.length} icon={ShieldCheck} tone="violet" />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        {/* Organization Master */}
        <HRCard
          title="Organization master"
          subtitle="Departments, designations, locations, employment types, legal entities, and cost centres"
          icon={Building2}
          tone="indigo"
          className={access.role === "Admin" ? "lg:col-span-2" : "lg:col-span-3"}
          right={
            <button type="button" className={btnPrimary} onClick={() => setAddUnitOpen(true)}>
              <Plus className="h-3.5 w-3.5" />
              <span>Add unit</span>
            </button>
          }
        >
          <div className="mb-4 flex flex-wrap items-center gap-1.5">
            {["All", ...kinds].map((k) => {
              const count = k === "All" ? units.length : units.filter((u) => u.kind === k).length;
              return (
                <button
                  key={k}
                  type="button"
                  onClick={() => setKindFilter(k)}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                    kindFilter === k
                      ? "bg-indigo-600 text-white shadow-2xs"
                      : "bg-slate-100 dark:bg-zinc-800 text-slate-600 dark:text-zinc-300 hover:bg-slate-200 dark:hover:bg-zinc-700"
                  }`}
                >
                  <span>{k}</span>
                  <span className="text-[10px] opacity-80 tabular-nums">{count}</span>
                </button>
              );
            })}
          </div>

          <DataTable
            rows={filteredUnits}
            columns={[
              {
                key: "kind",
                header: "Type",
                render: (row) => (
                  <span className="rounded-md border border-slate-200 dark:border-white/10 bg-slate-50 dark:bg-zinc-900 px-2 py-0.5 text-[11px] font-medium">
                    {row.kind}
                  </span>
                ),
              },
              {
                key: "name",
                header: "Name",
                render: (row) => (
                  <span className="font-semibold text-slate-900 dark:text-white">{row.name}</span>
                ),
              },
            ]}
            actions={(row) => (
              <button
                type="button"
                className={btnSecondary}
                onClick={() => setRenameTarget(row)}
              >
                <Pencil className="h-3 w-3" />
                <span>Rename</span>
              </button>
            )}
            empty={
              <EmptyState
                icon={Building2}
                title="No organizational units"
                description="Add departments, designations, locations, or employment types for employee records."
              />
            }
          />
        </HRCard>

        {/* HRMS Role Permissions */}
        {access.role === "Admin" && (
          <HRCard
            title="HRMS permissions"
            subtitle="Delegate HR Manager or Payroll access to internal CRM staff"
            icon={ShieldCheck}
            tone="violet"
            right={
              <button type="button" className={btnPrimary} onClick={() => setGrantOpen(true)}>
                <Plus className="h-3.5 w-3.5" />
                <span>Grant role</span>
              </button>
            }
          >
            <div className="space-y-4">
              <div className="grid gap-2 text-xs">
                <div className={`${subCardCls} p-3`}>
                  <p className="font-bold text-slate-900 dark:text-white">HR Manager</p>
                  <p className="mt-0.5 text-[11px] text-slate-500 dark:text-zinc-400">
                    Full employee directory, onboarding, leave, performance, changes, separation, and organization setup.
                  </p>
                </div>
                <div className={`${subCardCls} p-3`}>
                  <p className="font-bold text-slate-900 dark:text-white">Payroll</p>
                  <p className="mt-0.5 text-[11px] text-slate-500 dark:text-zinc-400">
                    Salary structures, payroll run calculation & approvals, bank details documents, and payslips.
                  </p>
                </div>
              </div>

              <DataTable
                rows={roleHolders}
                columns={[
                  {
                    key: "name",
                    header: "Staff member",
                    render: (row) => (
                      <span className="font-semibold text-slate-900 dark:text-white">
                        {row.name}
                      </span>
                    ),
                  },
                  {
                    key: "role",
                    header: "HRMS role",
                    render: (row) => <StatusBadge status={row.role} />,
                  },
                ]}
                actions={(row) => (
                  <Run
                    title="Revoke"
                    variant="danger"
                    confirmTitle="Revoke HRMS role"
                    confirmDescription={`Remove ${row.role} access from ${row.name}?`}
                    action={() => request("/staff/" + row.id, { method: "DELETE" })}
                    changed={() => changed(`Revoked HRMS role from ${row.name}.`)}
                  />
                )}
                empty={
                  <EmptyState
                    icon={ShieldCheck}
                    title="No delegated HRMS roles"
                    description="Company Admins always have full HRMS and Payroll access."
                  />
                }
              />

              <p className="text-[11px] text-slate-500 dark:text-zinc-400">
                {linkedAccountsCount} of {people.length} employee profile
                {people.length === 1 ? "" : "s"} currently have linked CRM logins.
              </p>
            </div>
          </HRCard>
        )}
      </div>

      {/* Add Unit Dialog */}
      <HRDialog
        open={addUnitOpen}
        onClose={() => setAddUnitOpen(false)}
        title="Add organizational unit"
        description="Create a new department, designation, location, employment type, legal entity, or cost centre."
      >
        <HRForm
          fields={[
            select("kind", "Type", kinds),
            { name: "name", label: "Name", required: true },
          ]}
          label="Add organizational unit"
          onCancel={() => setAddUnitOpen(false)}
          onSave={async (body) => {
            await send("/organization", body);
            setAddUnitOpen(false);
            changed("Organizational unit added.");
          }}
        />
      </HRDialog>

      {/* Rename Unit Dialog */}
      <HRDialog
        open={Boolean(renameTarget)}
        onClose={() => setRenameTarget(null)}
        title="Rename organizational unit"
        description={renameTarget ? `${renameTarget.kind} · ${renameTarget.name}` : ""}
      >
        {renameTarget && (
          <HRForm
            values={{ name: String(renameTarget.name) }}
            fields={[{ name: "name", label: "Name", required: true, fullWidth: true }]}
            label="Save name"
            onCancel={() => setRenameTarget(null)}
            onSave={async (body) => {
              await send(
                "/organization/" + renameTarget.id,
                { ...body, kind: renameTarget.kind },
                "PATCH",
              );
              setRenameTarget(null);
              changed("Organizational unit renamed.");
            }}
          />
        )}
      </HRDialog>

      {/* Grant Role Dialog */}
      {access.role === "Admin" && (
        <HRDialog
          open={grantOpen}
          onClose={() => setGrantOpen(false)}
          title="Grant HRMS role"
          description="Assign HR Manager or Payroll permissions to an active internal CRM user."
        >
          <HRForm
            fields={[
              select("user_id", "Staff account", peopleOptions(staff)),
              select("role", "HRMS role", ["HR Manager", "Payroll"]),
            ]}
            label="Grant HRMS role"
            onCancel={() => setGrantOpen(false)}
            onSave={async (body) => {
              await send("/staff/" + body.user_id, { role: body.role }, "PUT");
              setGrantOpen(false);
              changed("HRMS role granted.");
            }}
          />
        </HRDialog>
      )}
    </div>
  );
}
