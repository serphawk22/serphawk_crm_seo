// Copied from the Facilitator repo (packages/meetings-ui/src/components/MeetingDetail.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import {
  ArrowLeft,
  Building2,
  Check,
  Clock,
  Copy,
  KeyRound,
  Link2,
  Loader2,
  UserPlus,
  X,
} from 'lucide-react-fac';
import { toast } from 'sonner';
import { PLATFORM_LABELS, type MeetingDto, type ParticipantDto } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/facilitator/ui/components/card';
import { ErrorState, TableSkeleton } from '@/facilitator/ui/blocks/states';
import { useFacilitator } from '../provider';
import { meetingKeys, useMeeting, useMeetingCache, useOrgSettings } from '../hooks';
import {
  durationLabel,
  errorMessage,
  formatDate,
  formatDateTime,
  formatRange,
  initials,
  zoneLabel,
} from '../lib/format';
import { InviteStatusBadge, MeetingStatusBadge, WhereLabel } from './badges';
import { JoinMeetingButton } from './JoinMeetingButton';
import { MeetingActions } from './MeetingActions';
import { PeoplePicker, toParticipantInput, type FormParticipant } from './PeoplePicker';
import {
  AddToCalendarButton,
  DeliveryLogCard,
  MyRsvpBanner,
  ParticipantInviteMeta,
} from './MeetingCommunication';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/facilitator/ui/components/tabs';
import { NotesEditor } from './minutes/NotesEditor';
import { MinutesPanel } from './minutes/MinutesPanel';
import { AiPanel } from './ai/AiPanel';
import { RecordingBar, RecordMeetingButton } from './ai/MeetingRecorder';

export type MeetingTab = 'overview' | 'notes' | 'ai';

export function MeetingDetail({
  meetingId,
  onBack,
  tab,
  onTabChange,
}: {
  meetingId: string;
  onBack?: () => void;
  /** Controlled tab (e.g. from the URL); defaults to internal state. */
  tab?: MeetingTab;
  onTabChange?: (tab: MeetingTab) => void;
}) {
  // Polls so RSVPs arriving by email show up without a reload.
  const meeting = useMeeting(meetingId, { live: true });
  if (meeting.isPending) return <TableSkeleton rows={6} />;
  if (meeting.isError)
    return <ErrorState error={meeting.error} onRetry={() => meeting.refetch()} />;
  return (
    <MeetingDetailView meeting={meeting.data} onBack={onBack} tab={tab} onTabChange={onTabChange} />
  );
}

function MeetingDetailView({
  meeting: m,
  onBack,
  tab,
  onTabChange,
}: {
  meeting: MeetingDto;
  onBack?: () => void;
  tab?: MeetingTab;
  onTabChange?: (tab: MeetingTab) => void;
}) {
  const [localTab, setLocalTab] = useState<MeetingTab>('overview');
  const activeTab = tab ?? localTab;
  const { currentUser, Link, paths, can } = useFacilitator();
  const settings = useOrgSettings();
  const viewerTz = currentUser.timezone || m.timezone;
  const typeLabel = settings.data?.meetingTypes.find((t) => t.key === m.meetingType)?.label;
  const outcome = settings.data?.outcomeOptions.find((o) => o.key === m.outcome);

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 space-y-2">
          {onBack && (
            <button
              onClick={onBack}
              className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
            >
              <ArrowLeft className="size-4" /> Meetings
            </button>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight">{m.title}</h1>
            <MeetingStatusBadge status={m.status} />
            {typeLabel && (
              <span className="rounded bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                {typeLabel}
              </span>
            )}
          </div>
          <p className="text-sm text-muted-foreground">
            {formatDate(m.startAt, viewerTz, { dateStyle: 'full' })} ·{' '}
            {formatRange(m.startAt, m.endAt, viewerTz)} {zoneLabel(m.startAt, viewerTz)}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <JoinMeetingButton meeting={m} />
          <RecordMeetingButton meeting={m} />
          <AddToCalendarButton meeting={m} />
          <MeetingActions meeting={m} />
        </div>
      </div>

      <RecordingBar meeting={m} />

      <MyRsvpBanner meeting={m} />

      {m.status === 'CANCELLED' && m.cancelReason && (
        <div className="rounded-lg border border-dashed px-4 py-3 text-sm">
          <span className="font-medium">Cancelled</span>
          {m.cancelledAt && (
            <span className="text-muted-foreground">
              {' '}
              on {formatDateTime(m.cancelledAt, viewerTz)}
            </span>
          )}
          : {m.cancelReason}
        </div>
      )}

      <Tabs
        value={activeTab}
        onValueChange={(v) => {
          setLocalTab(v as MeetingTab);
          onTabChange?.(v as MeetingTab);
        }}
      >
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="notes">Notes &amp; minutes</TabsTrigger>
          <TabsTrigger value="ai">AI summary</TabsTrigger>
        </TabsList>
        <TabsContent value="ai" className="mt-4">
          <AiPanel
            meeting={m}
            onSaved={() => {
              setLocalTab('notes');
              onTabChange?.('notes');
            }}
          />
        </TabsContent>
        <TabsContent value="notes" className="mt-4 grid gap-6">
          <NotesEditor meetingId={m.id} />
          <MinutesPanel meeting={m} />
        </TabsContent>
        <TabsContent value="overview" className="mt-4">
          <div className="grid gap-6 lg:grid-cols-3">
            <div className="grid gap-6 lg:col-span-2">
              <Card>
                <CardHeader>
                  <CardTitle>When &amp; where</CardTitle>
                </CardHeader>
                <CardContent className="grid gap-4 sm:grid-cols-2">
                  <InfoRow icon={<Clock className="size-4" />} label="Time">
                    <p>
                      {formatRange(m.startAt, m.endAt, viewerTz)} ({durationLabel(m.durationMin)})
                    </p>
                    {m.timezone !== viewerTz && (
                      <p className="text-xs text-muted-foreground">
                        {formatRange(m.startAt, m.endAt, m.timezone)} in {m.timezone}
                      </p>
                    )}
                  </InfoRow>
                  <InfoRow
                    icon={<Link2 className="size-4" />}
                    label={m.locationType === 'ONLINE' ? 'Meeting link' : 'Location'}
                  >
                    {m.locationType === 'ONLINE' && m.meetingUrl ? (
                      <div className="flex min-w-0 items-center gap-2">
                        <a
                          href={m.meetingUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="truncate text-primary underline-offset-4 hover:underline"
                        >
                          {m.platform ? PLATFORM_LABELS[m.platform] : 'Link'} ·{' '}
                          {m.platformMeetingId ?? new URL(m.meetingUrl).host}
                        </a>
                        <CopyButton value={m.meetingUrl} label="Copy meeting link" />
                      </div>
                    ) : (
                      <WhereLabel
                        locationType={m.locationType}
                        platform={m.platform}
                        location={m.location}
                      />
                    )}
                  </InfoRow>
                  {m.passcode && (
                    <InfoRow icon={<KeyRound className="size-4" />} label="Passcode">
                      <div className="flex items-center gap-2">
                        <code className="rounded bg-muted px-1.5 py-0.5 text-sm">{m.passcode}</code>
                        <CopyButton value={m.passcode} label="Copy passcode" />
                      </div>
                    </InfoRow>
                  )}
                  <InfoRow icon={<Building2 className="size-4" />} label="Companies">
                    {m.companies.length ? (
                      <div className="flex flex-wrap gap-x-3 gap-y-1">
                        {m.companies.map((c) => {
                          const href = paths.company(c.id);
                          return href ? (
                            <Link key={c.id} to={href} className="text-primary underline-offset-4 hover:underline">
                              {c.name}
                            </Link>
                          ) : (
                            <span key={c.id}>{c.name}</span>
                          );
                        })}
                      </div>
                    ) : (
                      <span className="text-muted-foreground">None</span>
                    )}
                  </InfoRow>
                </CardContent>
              </Card>

              {(m.description || m.status === 'COMPLETED') && (
                <Card>
                  <CardHeader>
                    <CardTitle>
                      {m.status === 'COMPLETED' ? 'Agenda & outcome' : 'Agenda'}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="grid gap-4 text-sm">
                    {m.description && <p className="whitespace-pre-wrap">{m.description}</p>}
                    {m.status === 'COMPLETED' && (
                      <div className="rounded-lg bg-muted/50 p-3">
                        <p className="font-medium">
                          Outcome:{' '}
                          {outcome ? (
                            <span style={outcome.color ? { color: outcome.color } : undefined}>
                              {outcome.label}
                            </span>
                          ) : (
                            <span className="text-muted-foreground">not recorded</span>
                          )}
                        </p>
                        {m.outcomeNotes && (
                          <p className="mt-1 whitespace-pre-wrap text-muted-foreground">
                            {m.outcomeNotes}
                          </p>
                        )}
                      </div>
                    )}
                  </CardContent>
                </Card>
              )}

              <ParticipantsCard meeting={m} />
            </div>

            <div className="grid content-start gap-6">
              <Card>
                <CardHeader>
                  <CardTitle>Details</CardTitle>
                </CardHeader>
                <CardContent className="grid gap-3 text-sm">
                  <Meta label="Assigned to" value={m.owner.name} />
                  <Meta label="Created by" value={m.createdBy?.name ?? '—'} />
                  <Meta label="Created" value={formatDateTime(m.createdAt, viewerTz)} />
                  {m.completedAt && (
                    <Meta label="Completed" value={formatDateTime(m.completedAt, viewerTz)} />
                  )}
                  <Meta
                    label="Reminders"
                    value={
                      m.reminderOffsets.length
                        ? m.reminderOffsets.map((o) => (o === 60 ? '1 h' : `${o} min`)).join(', ') +
                          ' before'
                        : 'None'
                    }
                  />
                </CardContent>
              </Card>
              <DeliveryLogCard meeting={m} />
              {can('read', 'ActivityLog') && <ActivityCard meetingId={m.id} />}
            </div>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}

function ParticipantsCard({ meeting: m }: { meeting: MeetingDto }) {
  const { client, Link, paths } = useFacilitator();
  const cache = useMeetingCache();
  const [adding, setAdding] = useState<FormParticipant[]>([]);
  const editable = m.can.update && m.status === 'SCHEDULED';
  const accepted = m.participants.filter((p) => p.inviteStatus === 'ACCEPTED').length;

  const add = useMutation({
    mutationFn: async (list: FormParticipant[]) => {
      let latest = m;
      for (const p of list)
        latest = await client.meetings.addParticipant(m.id, toParticipantInput(p));
      return latest;
    },
    onSuccess: (latest) => {
      cache.put(latest);
      setAdding([]);
      toast.success('Participants added');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: (p: ParticipantDto) => client.meetings.removeParticipant(m.id, p.id),
    onSuccess: (latest, p) => {
      cache.put(latest);
      toast.success(`${p.name} removed`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <CardTitle>
          Participants{' '}
          <span className="font-normal text-muted-foreground">· {m.participants.length}</span>
        </CardTitle>
        <span className="text-xs text-muted-foreground">{accepted} accepted</span>
      </CardHeader>
      <CardContent className="grid gap-4">
        <ul className="divide-y rounded-lg border">
          {m.participants.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center gap-3 px-3 py-2.5">
              <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-medium">
                {initials(p.name)}
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">
                  {p.contactId && paths.contact(p.contactId) ? (
                    <Link
                      to={paths.contact(p.contactId) ?? ''}
                      className="underline-offset-4 hover:underline"
                    >
                      {p.name}
                    </Link>
                  ) : (
                    p.name
                  )}
                  {p.kind === 'INTERNAL' && (
                    <span className="ml-2 text-xs font-normal text-muted-foreground">Team</span>
                  )}
                </p>
                <p className="truncate text-xs text-muted-foreground">
                  {[p.email ?? 'No email', p.company?.name].filter(Boolean).join(' · ')}
                </p>
              </div>
              <span className="text-xs text-muted-foreground capitalize">
                {p.role.toLowerCase()}
              </span>
              <ParticipantInviteMeta meeting={m} participant={p} />
              {p.role === 'ORGANIZER' ? null : p.sendInvite ? (
                <InviteStatusBadge status={p.inviteStatus} />
              ) : (
                <span className="text-xs text-muted-foreground">Not invited</span>
              )}
              {editable && p.role !== 'ORGANIZER' && (
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Remove ${p.name}`}
                  disabled={remove.isPending}
                  onClick={() => remove.mutate(p)}
                >
                  <X />
                </Button>
              )}
            </li>
          ))}
        </ul>
        {editable && (
          <div className="grid gap-2">
            <p className="flex items-center gap-1.5 text-sm font-medium">
              <UserPlus className="size-4" /> Add participants
            </p>
            <PeoplePicker
              value={adding}
              onChange={setAdding}
              excludeUserIds={m.participants.flatMap((p) => (p.userId ? [p.userId] : []))}
            />
            {adding.length > 0 && (
              <div className="flex justify-end gap-2">
                <Button variant="outline" size="sm" onClick={() => setAdding([])}>
                  Clear
                </Button>
                <Button size="sm" onClick={() => add.mutate(adding)} disabled={add.isPending}>
                  {add.isPending && <Loader2 className="animate-spin" />}
                  Add {adding.length}
                </Button>
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

const ACTION_LABELS: Record<string, string> = {
  'meeting.created': 'created the meeting',
  'meeting.updated': 'updated the meeting',
  'meeting.completed': 'marked it completed',
  'meeting.cancelled': 'cancelled the meeting',
  'meeting.reinstated': 'reinstated the meeting',
  'meeting.participant_added': 'added a participant',
  'meeting.participant_removed': 'removed a participant',
  'meeting.rsvp': 'recorded an RSVP',
  'meeting.invite_resent': 'resent an invitation',
  'meeting.notes_updated': 'edited the notes',
  'meeting.minutes_item_added': 'added to the minutes',
  'meeting.minutes_item_updated': 'edited the minutes',
  'meeting.minutes_item_removed': 'removed a minutes item',
  'meeting.action_item_added': 'added an action item',
  'meeting.action_item_updated': 'updated an action item',
  'meeting.action_item_removed': 'removed an action item',
  'meeting.task_created': 'created a task',
  'meeting.outcome_updated': 'updated the outcome',
  'meeting.ai_summary_requested': 'requested an AI summary',
  'meeting.ai_summary_generated': 'generated an AI summary',
  'meeting.ai_summary_saved': 'saved the AI summary into the minutes',
  'meeting.transcript_added': 'added a transcript',
  'meeting.recording_uploaded': 'uploaded a recording',
  'meeting.recording_transcribed': 'transcribed a recording',
};

function ActivityCard({ meetingId }: { meetingId: string }) {
  const { client, currentUser } = useFacilitator();
  const activity = useQuery({
    queryKey: meetingKeys.activity(meetingId),
    queryFn: () => client.activity.list({ entityType: 'Meeting', entityId: meetingId, limit: 20 }),
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Activity</CardTitle>
      </CardHeader>
      <CardContent>
        {activity.isPending ? (
          <TableSkeleton rows={3} />
        ) : !activity.data?.items.length ? (
          <p className="text-sm text-muted-foreground">No activity you can see yet.</p>
        ) : (
          <ol className="grid gap-3 text-sm">
            {activity.data.items.map((a) => (
              <li key={a.id} className="grid gap-0.5">
                <p>
                  <span className="font-medium">{a.actorName ?? 'System'}</span>{' '}
                  {ACTION_LABELS[a.action] ?? a.action}
                </p>
                {a.changes && a.action !== 'meeting.created' && (
                  <p className="truncate text-xs text-muted-foreground">
                    Changed: {Object.keys(a.changes).map(humanize).join(', ')}
                  </p>
                )}
                <p className="text-xs text-muted-foreground">
                  {formatDateTime(a.createdAt, currentUser.timezone || 'UTC')}
                </p>
              </li>
            ))}
          </ol>
        )}
      </CardContent>
    </Card>
  );
}

const FIELD_LABELS: Record<string, string> = {
  startAt: 'time',
  endAt: 'end time',
  durationMin: 'duration',
  meetingUrl: 'link',
  locationType: 'location type',
  ownerId: 'owner',
  meetingType: 'type',
  cancelReason: 'cancel reason',
  outcomeNotes: 'outcome notes',
};

function humanize(field: string) {
  return FIELD_LABELS[field] ?? field;
}

function InfoRow({
  icon,
  label,
  children,
}: {
  icon: React.ReactNode;
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-w-0 gap-3">
      <span className="mt-0.5 text-muted-foreground">{icon}</span>
      <div className="min-w-0 text-sm">
        <p className="text-xs text-muted-foreground">{label}</p>
        {children}
      </div>
    </div>
  );
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-4">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right">{value}</span>
    </div>
  );
}

function CopyButton({ value, label }: { value: string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      className="size-7"
      aria-label={label}
      onClick={async () => {
        await navigator.clipboard.writeText(value);
        setDone(true);
        setTimeout(() => setDone(false), 1500);
      }}
    >
      {done ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
    </Button>
  );
}
