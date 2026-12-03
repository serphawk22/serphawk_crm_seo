// Copied from the Facilitator repo (packages/meetings-ui/src/components/JoinMeetingButton.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { ExternalLink, Video } from 'lucide-react-fac';
import type { MeetingListItemDto } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/facilitator/ui/components/tooltip';
import { useNow, useOrgSettings } from '../hooks';

type JoinState = 'hidden' | 'early' | 'open';

/** Join is available from `joinWindowMinutes` before start until the meeting ends (Ticket 4). */
export function joinState(
  m: Pick<MeetingListItemDto, 'status' | 'locationType' | 'meetingUrl' | 'startAt' | 'endAt'>,
  now: number,
  windowMin: number,
): JoinState {
  if (m.status !== 'SCHEDULED' || m.locationType !== 'ONLINE' || !m.meetingUrl) return 'hidden';
  const opens = new Date(m.startAt).getTime() - windowMin * 60_000;
  const ends = new Date(m.endAt).getTime();
  if (now > ends) return 'hidden';
  return now >= opens ? 'open' : 'early';
}

export function JoinMeetingButton({
  meeting,
  size = 'default',
  showWhenEarly = true,
}: {
  meeting: Pick<MeetingListItemDto, 'status' | 'locationType' | 'meetingUrl' | 'startAt' | 'endAt'>;
  size?: 'sm' | 'default';
  showWhenEarly?: boolean;
}) {
  const now = useNow();
  const settings = useOrgSettings();
  const windowMin = settings.data?.joinWindowMinutes ?? 15;
  const state = joinState(meeting, now, windowMin);
  if (state === 'hidden' || (state === 'early' && !showWhenEarly)) return null;

  if (state === 'early') {
    return (
      <Tooltip>
        <TooltipTrigger asChild>
          <span tabIndex={0}>
            <Button size={size} variant="outline" disabled>
              <Video /> Join
            </Button>
          </span>
        </TooltipTrigger>
        <TooltipContent>Opens {windowMin} minutes before the start</TooltipContent>
      </Tooltip>
    );
  }
  return (
    <Button size={size} asChild onClick={(e) => e.stopPropagation()}>
      <a href={meeting.meetingUrl!} target="_blank" rel="noopener noreferrer">
        <Video /> Join meeting <ExternalLink className="opacity-70" />
      </a>
    </Button>
  );
}
