'use client';

// Copied from the Facilitator repo (apps/next/src/views/meetings/MeetingPages.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useParams, useRouter, useSearchParams } from 'next/navigation';
import { useQuery } from '@tanstack/react-query';
import { CalendarPlus } from 'lucide-react-fac';
import { MeetingDetail, MeetingForm, MeetingList, useMeeting, type FormParticipant, type PickedCompany } from '@/facilitator/meetings-ui';
import { Button } from '@/facilitator/ui/components/button';
import { ErrorState, ForbiddenState, ModuleDisabledState, TableSkeleton } from '@/facilitator/ui/blocks/states';
import { PageHeader } from '@/facilitator/ui/blocks/field';
import { useAuth } from '@/facilitator/crm/AuthProvider';
import { api } from '@/facilitator/crm/api';
import { paths } from '@/facilitator/crm/FacilitatorBridge';
import { useSetSearchParams } from '@/facilitator/app/hooks/useSetSearchParams';

function useModuleGate() {
  const { me } = useAuth();
  return me?.modules.meetings ?? false;
}

export function MeetingsPage() {
  const enabled = useModuleGate();
  const { can } = useAuth();
  const router = useRouter();
  return (
    <>
      <PageHeader
        title="Meetings"
        description="Schedule and track customer meetings."
        actions={
          enabled && can('create', 'Meeting') ? (
            <Button onClick={() => router.push(paths.newMeeting())}>
              <CalendarPlus /> Schedule meeting
            </Button>
          ) : undefined
        }
      />
      {enabled ? <MeetingList /> : <ModuleDisabledState />}
    </>
  );
}

export function NewMeetingPage() {
  const enabled = useModuleGate();
  const { can } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const companyId = params.get('companyId');
  const contactId = params.get('contactId');
  // From a calendar slot: ISO start + minutes.
  const start = params.get('start');
  const duration = Number(params.get('duration')) || undefined;
  const startAt = start && !Number.isNaN(Date.parse(start)) ? new Date(start).toISOString() : undefined;

  // Prefill from a company/contact page ("Schedule meeting" there).
  const prefill = useQuery({
    queryKey: ['meeting-prefill', companyId, contactId],
    enabled: !!(companyId || contactId),
    queryFn: async () => {
      const companies: PickedCompany[] = [];
      const participants: FormParticipant[] = [];
      if (contactId) {
        const c = await api.contacts.get(contactId);
        participants.push({
          key: `c:${c.id}`,
          kind: 'CONTACT',
          contactId: c.id,
          name: c.fullName,
          detail: [c.email, c.company?.name].filter(Boolean).join(' · '),
          role: 'REQUIRED',
        });
        if (c.company) companies.push(c.company);
      }
      if (companyId && !companies.some((x) => x.id === companyId)) {
        const co = await api.companies.get(companyId);
        companies.push({ id: co.id, name: co.name });
      }
      return { companies, participants };
    },
  });

  if (!enabled) return <ModuleDisabledState />;
  if (!can('create', 'Meeting')) return <ForbiddenState />;
  if ((companyId || contactId) && prefill.isPending) return <TableSkeleton rows={6} />;

  return (
    <>
      <PageHeader title="Schedule a meeting" />
      <MeetingForm
        prefill={{ ...prefill.data, startAt, durationMin: duration }}
        onSaved={(m) => router.replace(paths.meeting(m.id))}
        onCancel={() => router.back()}
      />
    </>
  );
}

export function MeetingDetailPage() {
  const enabled = useModuleGate();
  const { id = '' } = useParams<{ id: string }>();
  const router = useRouter();
  const params = useSearchParams();
  const setParams = useSetSearchParams();
  const raw = params.get('tab');
  const tab = raw === 'notes' || raw === 'ai' ? raw : 'overview';
  if (!enabled) return <ModuleDisabledState />;
  return (
    <MeetingDetail
      key={id}
      meetingId={id}
      onBack={() => router.push(paths.meetings())}
      tab={tab}
      onTabChange={(t) => setParams(t === 'overview' ? {} : { tab: t }, { replace: true })}
    />
  );
}

export function EditMeetingPage() {
  const enabled = useModuleGate();
  const { id = '' } = useParams<{ id: string }>();
  const router = useRouter();
  const meeting = useMeeting(id);
  if (!enabled) return <ModuleDisabledState />;
  if (meeting.isPending) return <TableSkeleton rows={6} />;
  if (meeting.isError) return <ErrorState error={meeting.error} onRetry={() => meeting.refetch()} />;
  if (!meeting.data.can.update) return <ForbiddenState />;
  return (
    <>
      <PageHeader title="Edit meeting" description={meeting.data.title} />
      {/* Remount on version change so a "load latest" after a conflict starts clean. */}
      <MeetingForm
        key={meeting.data.version}
        meeting={meeting.data}
        onSaved={(m) => router.replace(paths.meeting(m.id))}
        onCancel={() => router.push(paths.meeting(id))}
      />
    </>
  );
}
