// Copied from the Facilitator repo (packages/meetings-ui/src/components/tasks/task-badges.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { ArrowDown, ArrowUp, ChevronsUp, Minus } from 'lucide-react-fac';
import { PRIORITY_LABELS, TASK_STATUS_LABELS, type Priority, type TaskStatus } from '@/facilitator/shared';
import { cn } from '@/facilitator/ui/lib/utils';

const PRIORITY_STYLE: Record<Priority, { cls: string; Icon: typeof ArrowUp }> = {
  LOW: { cls: 'text-muted-foreground', Icon: ArrowDown },
  MEDIUM: { cls: 'text-sky-700 dark:text-sky-300', Icon: Minus },
  HIGH: { cls: 'text-amber-700 dark:text-amber-300', Icon: ArrowUp },
  URGENT: { cls: 'text-rose-700 dark:text-rose-300', Icon: ChevronsUp },
};

export function PriorityBadge({ priority, className }: { priority: Priority; className?: string }) {
  const { cls, Icon } = PRIORITY_STYLE[priority];
  return (
    <span className={cn('inline-flex items-center gap-1 text-xs font-medium', cls, className)}>
      <Icon className="size-3.5" aria-hidden />
      {PRIORITY_LABELS[priority]}
    </span>
  );
}

const STATUS_STYLE: Record<TaskStatus, string> = {
  TODO: 'bg-neutral-100 text-neutral-700 ring-neutral-500/20 dark:bg-neutral-500/10 dark:text-neutral-300',
  IN_PROGRESS: 'bg-sky-50 text-sky-700 ring-sky-600/20 dark:bg-sky-500/10 dark:text-sky-300',
  DONE: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20 dark:bg-emerald-500/10 dark:text-emerald-300',
  CANCELLED: 'bg-neutral-50 text-neutral-500 ring-neutral-400/20 dark:bg-neutral-500/10',
};

export function TaskStatusBadge({ status, className }: { status: TaskStatus; className?: string }) {
  return (
    <span className={cn('inline-flex rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset', STATUS_STYLE[status], className)}>
      {TASK_STATUS_LABELS[status]}
    </span>
  );
}

/** "Due Nov 30" / "Overdue · Nov 20" — date-only values, no timezone shift. */
export function DueLabel({ dueDate, overdue, className }: { dueDate: string | null; overdue?: boolean; className?: string }) {
  if (!dueDate) return <span className={cn('text-xs text-muted-foreground', className)}>No due date</span>;
  const label = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', timeZone: 'UTC' }).format(new Date(`${dueDate}T00:00:00Z`));
  return (
    <span className={cn('text-xs', overdue ? 'font-medium text-rose-700 dark:text-rose-300' : 'text-muted-foreground', className)}>
      {overdue ? `Overdue · ${label}` : `Due ${label}`}
    </span>
  );
}

export const selectClass = 'h-8 rounded-md border bg-transparent px-2 text-sm disabled:opacity-50';
