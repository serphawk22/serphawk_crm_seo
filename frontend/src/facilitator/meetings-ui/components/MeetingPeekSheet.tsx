// Copied from the Facilitator repo (packages/meetings-ui/src/components/MeetingPeekSheet.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { Building2, CalendarClock, ExternalLink, Pencil, User, Users } from 'lucide-react-fac';
import type { CalendarEventDto } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from '@/facilitator/ui/components/sheet';
import { Skeleton } from '@/facilitator/ui/components/skeleton';
import { useFacilitator } from '../provider';
import { useMeeting } from '../hooks';
import { durationLabel, formatDate, formatRange, zoneLabel } from '../lib/format';
import { InviteStatusBadge, MeetingStatusBadge, WhereLabel } from './badges';
import { JoinMeetingButton } from './JoinMeetingButton';

/** Quick look at a meeting from the calendar, without leaving it. */
export function MeetingPeekSheet({ event, onOpenChange }: { event: CalendarEventDto | null; onOpenChange: (open: boolean) => void }) {
  return (
    <Sheet open={!!event} onOpenChange={onOpenChange}>
      <SheetContent className="w-full gap-0 sm:max-w-md">{event && <PeekBody event={event} />}</SheetContent>
    </Sheet>
  );
}

function PeekBody({ event }: { event: CalendarEventDto }) {
  const { currentUser, navigate, paths } = useFacilitator();
  const detail = useMeeting(event.id);
  const tz = currentUser.timezone || event.timezone;
  const m = detail.data;

  return (
    <>
      <SheetHeader className="border-b">
        <div className="flex items-center gap-2">
          <MeetingStatusBadge status={m?.status ?? event.status} />
        </div>
        <SheetTitle className="text-lg leading-snug">{m?.title ?? event.title}</SheetTitle>
        <SheetDescription className="sr-only">Meeting summary</SheetDescription>
      </SheetHeader>

      <div className="grid flex-1 content-start gap-4 overflow-y-auto p-4 text-sm">
        <Row icon={CalendarClock}>
          <p className="font-medium">{formatDate(event.startAt, tz, { dateStyle: 'full' })}</p>
          <p className="text-muted-foreground">
            {formatRange(event.startAt, event.endAt, tz)} {zoneLabel(event.startAt, tz)} · {durationLabel(event.durationMin)}
          </p>
          {event.timezone !== tz && (
            <p className="text-xs text-muted-foreground">
              Organizer time: {formatRange(event.startAt, event.endAt, event.timezone)} {zoneLabel(event.startAt, event.timezone)}
            </p>
          )}
        </Row>
        <Row>
          <WhereLabel locationType={event.locationType} platform={event.platform} location={event.location} />
        </Row>
        <Row icon={User}>
          <span className="text-muted-foreground">Owner</span> {event.owner.name}
        </Row>
        {event.companies.length > 0 && (
          <Row icon={Building2}>
            <span>{event.companies.join(', ')}</span>
          </Row>
        )}
        <Row icon={Users}>
          {!m ? (
            detail.isError ? (
              <span className="text-muted-foreground">{event.participantCount} participants</span>
            ) : (
              <div className="grid gap-2">
                <Skeleton className="h-4 w-40" />
                <Skeleton className="h-4 w-32" />
              </div>
            )
          ) : (
            <ul className="grid gap-1.5">
              {m.participants.slice(0, 8).map((p) => (
                <li key={p.id} className="flex items-center justify-between gap-2">
                  <span className="truncate">
                    {p.name}
                    {p.role === 'ORGANIZER' && <span className="text-muted-foreground"> · organizer</span>}
                  </span>
                  {p.role !== 'ORGANIZER' && <InviteStatusBadge status={p.inviteStatus} />}
                </li>
              ))}
              {m.participants.length > 8 && <li className="text-muted-foreground">+{m.participants.length - 8} more</li>}
            </ul>
          )}
        </Row>
        {m?.cancelReason && (
          <p className="rounded-md bg-muted px-3 py-2 text-muted-foreground">Cancelled: {m.cancelReason}</p>
        )}
      </div>

      <SheetFooter className="flex-row flex-wrap gap-2 border-t">
        <JoinMeetingButton meeting={event} />
        {event.canEdit && (
          <Button variant="outline" onClick={() => navigate(paths.editMeeting(event.id))}>
            <Pencil /> Edit
          </Button>
        )}
        <Button variant="outline" onClick={() => navigate(paths.meeting(event.id))}>
          <ExternalLink /> Open meeting
        </Button>
      </SheetFooter>
    </>
  );
}

function Row({ icon: Icon, children }: { icon?: typeof User; children: React.ReactNode }) {
  return (
    <div className="flex gap-3">
      <div className="w-4 shrink-0 pt-0.5 text-muted-foreground">{Icon && <Icon className="size-4" />}</div>
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
