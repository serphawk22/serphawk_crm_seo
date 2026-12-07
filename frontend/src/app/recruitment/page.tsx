"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { BriefcaseBusiness } from "lucide-react";
import { Pipeline } from "@/components/recruitment/Applications";
import { Calendar } from "@/components/recruitment/Interviews";
import { Candidates, Jobs } from "@/components/recruitment/Records";
import { AdminSettings, Reminders, Reports } from "@/components/recruitment/Reporting";
import { type Access, type Staff, button, Message, primary, surface, useResource } from "@/components/recruitment/shared";

function RecruitmentWorkspace() {
  const search = useSearchParams();
  const [revision, refresh] = useState(0);
  const access = useResource<Access>("/me", revision);
  const staff = useResource<Staff[]>(access.data && access.data.role !== "Interviewer" ? "/staff" : null, revision);
  if (access.error) return <Message error={access.error} />;
  if (!access.data) return <Message>Loading Recruitment…</Message>;
  const viewer = access.data;
  const tabs = viewer.role === "Interviewer" ? [["calendar", "Interview calendar"], ["reminders", "Reminders"]]
    : [["dashboard", "Dashboard"], ["jobs", "Requisitions"], ["candidates", "Candidates"], ["pipeline", "Pipeline"], ["calendar", "Interview calendar"]];
  if (viewer.role === "Admin") tabs.push(["settings", "Settings"]);
  const requested = search.get("view");
  const view = tabs.some(([key]) => key === requested) ? requested : tabs[0][0];
  const people = staff.data || [];
  const changed = () => refresh(value => value + 1);
  return <main className="mx-auto w-full max-w-screen-2xl space-y-5 p-4 sm:p-6">
    <div className={surface + " flex items-center gap-3"}>
      <div className="rounded-lg bg-primary/10 p-3 text-primary"><BriefcaseBusiness size={22} aria-hidden="true" /></div>
      <div><h1 className="text-2xl font-semibold">Recruitment</h1>
        <p className="text-sm text-muted-foreground">{viewer.role}{viewer.department && " · " + viewer.department}</p></div>
    </div>
    <nav aria-label="Recruitment sections" className="flex flex-wrap gap-2">{tabs.map(([key, label]) =>
      <Link key={key} className={key === view ? primary : button} aria-current={key === view ? "page" : undefined}
        href={"/recruitment?view=" + key}>{label}</Link>)}</nav>
    {staff.error && <Message error={staff.error} />}
    {view === "jobs" && <Jobs access={viewer} staff={people} />}
    {view === "candidates" && <Candidates access={viewer} staff={people} />}
    {view === "pipeline" && <Pipeline key={search.toString()} jobId={search.get("job_id") || undefined} applicationId={search.get("application_id") || undefined} />}
    {view === "calendar" && <Calendar access={viewer} staff={people} />}
    {view === "dashboard" && <Reports access={viewer} staff={people} />}
    {view === "reminders" && <Reminders access={viewer} />}
    {view === "settings" && <AdminSettings access={viewer} staff={people} changed={changed} />}
  </main>;
}

export default function RecruitmentPage() {
  return <Suspense fallback={<Message>Loading Recruitment…</Message>}><RecruitmentWorkspace /></Suspense>;
}
