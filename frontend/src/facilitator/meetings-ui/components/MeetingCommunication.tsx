/* eslint-disable react-hooks/purity -- copied Facilitator code, linted in its own repo */
// Copied from the Facilitator repo (packages/meetings-ui/src/components/MeetingCommunication.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useMutation, useQuery } from '@tanstack/react-query';
import { CalendarPlus, Check, Loader2, Mail, X } from 'lucide-react-fac';
import { toast } from 'sonner';
import type { MeetingDto, NotificationLogDto, NotificationType, ParticipantDto } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/facilitator/ui/components/card';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/facilitator/ui/components/tooltip';
import { TableSkeleton } from '@/facilitator/ui/blocks/states';
import { cn } from '@/facilitator/ui/lib/utils';
import { useFacilitator } from '../provider';
import { meetingKeys, useMeetingCache } from '../hooks';
import { errorMessage, formatDateTime } from '../lib/format';

/** "Will you attend?" for internal participants of an upcoming meeting. */
export function MyRsvpBanner({ meeting: m }: { meeting: MeetingDto }) {
  const { client, currentUser } = useFacilitator();
  const cache = useMeetingCache();
  const me = m.participants.find((p) => p.userId === currentUser.id && p.role !== 'ORGANIZER');
  const respond = useMutation({
    mutationFn: (response: 'ACCEPTED' | 'DECLINED') => client.meetings.rsvp(m.id, response),
    onSuccess: (saved, response) => {
      cache.put(saved);
      toast.success(response === 'ACCEPTED' ? "You're going" : 'You declined');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (!me || m.status !== 'SCHEDULED' || new Date(m.endAt).getTime() < Date.now()) return null;

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-muted/40 px-4 py-3" aria-label="Your response">
      <p className="text-sm">
        {me.inviteStatus === 'PENDING' ? (
          <>
            <span className="font-medium">{m.owner.name}</span> invited you. Will you attend?
          </>
        ) : (
          <>
            You {me.inviteStatus === 'ACCEPTED' ? 'accepted' : 'declined'} this invitation
            {me.respondedAt && <span className="text-muted-foreground"> · {formatDateTime(me.respondedAt, currentUser.timezone || 'UTC')}</span>}
          </>
        )}
      </p>
      <div className="flex gap-2">
        <Button
          size="sm"
          variant={me.inviteStatus === 'ACCEPTED' ? 'default' : 'outline'}
          disabled={respond.isPending || me.inviteStatus === 'ACCEPTED'}
          onClick={() => respond.mutate('ACCEPTED')}
        >
          <Check /> Accept
        </Button>
        <Button
          size="sm"
          variant={me.inviteStatus === 'DECLINED' ? 'default' : 'outline'}
          disabled={respond.isPending || me.inviteStatus === 'DECLINED'}
          onClick={() => respond.mutate('DECLINED')}
        >
          <X /> Decline
        </Button>
      </div>
    </div>
  );
}

export function AddToCalendarButton({ meeting: m }: { meeting: MeetingDto }) {
  const { client } = useFacilitator();
  const download = useMutation({
    mutationFn: () => client.meetings.downloadIcs(m.id),
    onSuccess: ({ blob, filename }) => {
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename ?? 'meeting.ics';
      a.click();
      URL.revokeObjectURL(url);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (m.status === 'COMPLETED') return null;
  return (
    <Button variant="outline" onClick={() => download.mutate()} disabled={download.isPending}>
      {download.isPending ? <Loader2 className="animate-spin" /> : <CalendarPlus />}
      Add to calendar
    </Button>
  );
}

/** Invite state under a participant: invited when, or waiting to be sent; plus "Resend". */
export function ParticipantInviteMeta({ meeting: m, participant: p }: { meeting: MeetingDto; participant: ParticipantDto }) {
  const { client, currentUser } = useFacilitator();
  const canResend = m.can.update && m.status === 'SCHEDULED' && new Date(m.endAt).getTime() > Date.now() && !!p.email;
  const resend = useMutation({
    mutationFn: () => client.meetings.resendInvite(m.id, p.id),
    onSuccess: () => toast.success(`Invitation re-sent to ${p.name}`),
    onError: (e) => toast.error(errorMessage(e)),
  });
  if (p.role === 'ORGANIZER') return null;
  const tz = currentUser.timezone || 'UTC';
  return (
    <span className="inline-flex items-center gap-1">
      <span className="text-xs text-muted-foreground">
        {p.respondedAt
          ? `Replied ${formatDateTime(p.respondedAt, tz)}`
          : p.invitedAt
            ? `Invited ${formatDateTime(p.invitedAt, tz)}`
            : p.sendInvite && p.email
              ? 'Invite sending…'
              : null}
      </span>
      {canResend && (
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              variant="ghost"
              size="icon"
              className="size-7"
              aria-label={`Resend invitation to ${p.name}`}
              disabled={resend.isPending}
              onClick={() => resend.mutate()}
            >
              {resend.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <Mail className="size-3.5" />}
            </Button>
          </TooltipTrigger>
          <TooltipContent>Resend invitation</TooltipContent>
        </Tooltip>
      )}
    </span>
  );
}

const TYPE_LABEL: Record<NotificationType, string> = {
  INVITE: 'Invitation',
  UPDATE: 'Update',
  CANCELLATION: 'Cancellation',
  CONFIRMATION: 'Confirmation',
  REMINDER: 'Reminder',
  RSVP_RESPONSE: 'RSVP notice',
  OUTCOME_DIGEST: 'Digest',
  TASK_ASSIGNED: 'Task',
  EXPORT_READY: 'Export',
  MINUTES_READY: 'Minutes ready',
};

const STATUS_STYLE: Record<NotificationLogDto['status'], string> = {
  SENT: 'text-emerald-700',
  QUEUED: 'text-amber-700',
  FAILED: 'text-rose-700',
  SKIPPED: 'text-muted-foreground',
};

/** Who was emailed what for this meeting (editors only). */
export function DeliveryLogCard({ meeting: m }: { meeting: MeetingDto }) {
  const { client, currentUser } = useFacilitator();
  const log = useQuery({
    queryKey: [...meetingKeys.detail(m.id), 'notifications'],
    queryFn: () => client.meetings.notifications(m.id),
    enabled: m.can.update,
    refetchInterval: 15_000,
  });
  if (!m.can.update) return null;
  const tz = currentUser.timezone || 'UTC';
  return (
    <Card>
      <CardHeader>
        <CardTitle>Emails</CardTitle>
      </CardHeader>
      <CardContent>
        {log.isPending ? (
          <TableSkeleton rows={2} />
        ) : !log.data?.length ? (
          <p className="text-sm text-muted-foreground">No emails sent for this meeting yet.</p>
        ) : (
          <ul className="grid gap-2.5 text-sm">
            {log.data.slice(0, 12).map((n) => (
              <li key={n.id} className="grid gap-0.5">
                <p className="flex items-center justify-between gap-2">
                  <span className="font-medium">{TYPE_LABEL[n.type]}</span>
                  <span className={cn('text-xs font-medium capitalize', STATUS_STYLE[n.status])} title={n.error ?? undefined}>
                    {n.status.toLowerCase()}
                  </span>
                </p>
                <p className="truncate text-xs text-muted-foreground">
                  {n.recipientEmail} · {formatDateTime(n.sentAt ?? n.createdAt, tz)}
                </p>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
