// Copied from the Facilitator repo (packages/meetings-ui/src/calendar/event-calendar-icons.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
// From the FullCalendar shadcn registry (breezy-event-calendar), imports adapted for this monorepo.
import { XIcon, ChevronDownIcon, ChevronLeftIcon, ChevronRightIcon } from 'lucide-react-fac'
import { cn } from '@/facilitator/ui/lib/utils'

export function EventCalendarPrevIcon() {
  return (
    <ChevronLeftIcon className="[[dir=rtl]_&]:rotate-180" />
  )
}

export function EventCalendarNextIcon() {
  return (
    <ChevronRightIcon className="[[dir=rtl]_&]:rotate-180" />
  )
}

const hoverIconClassName = 'text-muted-foreground group-hover:text-foreground group-focus-visible:text-foreground'

export function EventCalendarCloseIcon() {
  return (
    <XIcon className={cn('size-5', hoverIconClassName)} />
  )
}

export function EventCalendarExpanderIcon(props: { isExpanded: boolean }) {
  return (
    <ChevronDownIcon
      className={cn(
        'size-4 m-px',
        hoverIconClassName,
        !props.isExpanded && '-rotate-90 [[dir=rtl]_&]:rotate-90',
      )}
    />
  )
}
