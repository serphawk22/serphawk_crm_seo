"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { UsersRound } from "lucide-react";
import { button, Message, primary, surface } from "@/components/recruitment/shared";
import { Administration, ChangeQueue, Employees, Onboarding } from "@/components/hrms/Employees";
import { Overview, Payroll, Performance, Separation } from "@/components/hrms/Lifecycle";
import { Timeoff } from "@/components/hrms/Timeoff";
import { type Person, type Profile, type Staff, type Unit, QueryState, useHR } from "@/components/hrms/shared";

function Workspace() {
  const [revision, refresh] = useState(0);
  const search = useSearchParams();
  const access = useHR<Profile>("/me");
  const profile = access.data;
  const staff = useHR<Staff[]>(profile?.hr ? "/staff" : null, revision);
  const people = useHR<Person[]>(profile ? "/employees?limit=100" : null, revision);
  const units = useHR<Unit[]>(profile ? "/organization" : null, revision);
  if (access.error || access.loading || !profile) return <QueryState state={access} />;
  const tabs = [["overview", "Dashboard"]];
  if (profile.hr || profile.employee_id) tabs.push(["employees", "Employees"], ["onboarding", "Onboarding"], ["time", "Attendance and leave"],
    ["performance", "Performance"], ["changes", "Changes"], ["exit", "Separation"]);
  else if (profile.role === "Task assignee") tabs.push(["onboarding", "Onboarding"], ["exit", "Clearance"]);
  if (profile.employee_id || profile.payroll) tabs.push(["payroll", "Payroll"]);
  if (profile.hr) tabs.push(["admin", "Administration"]);
  const view = tabs.find(([key]) => key === search.get("view"))?.[0] || "overview";
  const props = { access: profile, people: people.data || [], staff: staff.data || [], units: units.data || [],
    revision, changed: () => refresh(value => value + 1) };
  return <main className="mx-auto w-full max-w-screen-2xl space-y-5 p-4 sm:p-6">
    <header className={surface + " flex items-center gap-3"}>
      <div className="rounded-lg bg-primary/10 p-3 text-primary"><UsersRound aria-hidden="true" size={23} /></div>
      <div><h1 className="text-2xl font-semibold">Employee HRMS</h1>
        <p className="text-sm text-muted-foreground">{profile.role}{profile.manages_team && " · Team manager"}</p></div>
    </header>
    <nav aria-label="HRMS sections" className="flex flex-wrap gap-2">
      {tabs.map(([key, label]) => <Link key={key} className={view === key ? primary : button}
        href={"/hrms?view=" + key} aria-current={view === key ? "page" : undefined}>{label}</Link>)}
    </nav>
    {[staff, people, units].flatMap((resource, index) => resource.error ? [<Message error={resource.error} key={index} />] : [])}
    {view === "overview" && <Overview {...props} />}
    {view === "employees" && <Employees {...props} />}
    {view === "onboarding" && <Onboarding {...props} />}
    {view === "time" && <Timeoff {...props} />}
    {view === "performance" && <Performance {...props} />}
    {view === "changes" && <ChangeQueue {...props} />}
    {view === "payroll" && <Payroll {...props} />}
    {view === "exit" && <Separation {...props} />}
    {view === "admin" && <Administration {...props} />}
  </main>;
}

export default function HRMSPage() {
  return <Suspense fallback={<Message>Loading Employee HRMS…</Message>}><Workspace /></Suspense>;
}
