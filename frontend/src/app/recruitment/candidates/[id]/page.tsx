"use client";

import { useParams } from "next/navigation";
import { CandidateProfile } from "@/components/recruitment/Applications";
import { type Access, type Staff, Message, useResource } from "@/components/recruitment/shared";

export default function CandidatePage() {
  const params = useParams<{ id: string }>();
  const candidateId = Number(params.id);
  const access = useResource<Access>("/me");
  const staff = useResource<Staff[]>(access.data && access.data.role !== "Interviewer" ? "/staff" : null);
  return <main className="mx-auto w-full max-w-screen-2xl space-y-4 p-4 sm:p-6">
    {access.error ? <Message error={access.error} /> : !Number.isSafeInteger(candidateId) || candidateId < 1 ?
      <Message error="Invalid candidate address" /> : access.data ?
      <CandidateProfile candidateId={candidateId} access={access.data} staff={staff.data || []} /> :
      <Message>Loading candidate profile…</Message>}
  </main>;
}
