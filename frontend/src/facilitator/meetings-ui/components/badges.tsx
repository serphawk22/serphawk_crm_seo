// Copied from the Facilitator repo (packages/meetings-ui/src/components/badges.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { CheckCircle2, CircleSlash, Clock, Globe, MapPin, Phone, Video } from 'lucide-react-fac';
import {
  MEETING_STATUS_LABELS,
  PLATFORM_LABELS,
  type InviteStatus,
  type LocationType,
  type MeetingPlatform,
  type MeetingStatus,
} from '@/facilitator/shared';
import { cn } from '@/facilitator/ui/lib/utils';

const STATUS_STYLE: Record<MeetingStatus, string> = {
  SCHEDULED: 'bg-sky-50 text-sky-700 ring-sky-600/20 dark:bg-sky-500/10 dark:text-sky-300',
  COMPLETED: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20 dark:bg-emerald-500/10 dark:text-emerald-300',
  CANCELLED: 'bg-neutral-100 text-neutral-600 ring-neutral-500/20 dark:bg-neutral-500/10',
};
const STATUS_ICON = { SCHEDULED: Clock, COMPLETED: CheckCircle2, CANCELLED: CircleSlash };

export function MeetingStatusBadge({ status, className }: { status: MeetingStatus; className?: string }) {
  const Icon = STATUS_ICON[status];
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset',
        STATUS_STYLE[status],
        className,
      )}
    >
      <Icon className="size-3" aria-hidden />
      {MEETING_STATUS_LABELS[status]}
    </span>
  );
}

const INVITE_STYLE: Record<InviteStatus, string> = {
  PENDING: 'bg-amber-50 text-amber-700 ring-amber-600/20',
  ACCEPTED: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20',
  DECLINED: 'bg-rose-50 text-rose-700 ring-rose-600/20',
};

export function InviteStatusBadge({ status }: { status: InviteStatus }) {
  return (
    <span className={cn('rounded-full px-2 py-0.5 text-xs font-medium capitalize ring-1 ring-inset', INVITE_STYLE[status])}>
      {status.toLowerCase()}
    </span>
  );
}

/** Platform/location as icon + label, e.g. "Zoom", "In person · Bengaluru". */
export function WhereLabel({
  locationType,
  platform,
  location,
  className,
}: {
  locationType: LocationType;
  platform: MeetingPlatform | null;
  location: string | null;
  className?: string;
}) {
  const Icon = locationType === 'ONLINE' ? (platform && platform !== 'CUSTOM' ? Video : Globe) : locationType === 'PHONE' ? Phone : MapPin;
  const label =
    locationType === 'ONLINE'
      ? platform
        ? PLATFORM_LABELS[platform]
        : 'Online — link pending'
      : locationType === 'PHONE'
        ? location || 'Phone call'
        : location || 'In person';
  return (
    <span className={cn('inline-flex min-w-0 items-center gap-1.5', className)}>
      <Icon className="size-3.5 shrink-0" aria-hidden />
      <span className="truncate">{label}</span>
    </span>
  );
}
