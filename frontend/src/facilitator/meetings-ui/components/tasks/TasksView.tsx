// Copied from the Facilitator repo (packages/meetings-ui/src/components/tasks/TasksView.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { CalendarClock, Columns3, List, Loader2, Plus, Search } from 'lucide-react-fac';
import { toast } from 'sonner';
import { PRIORITIES, PRIORITY_LABELS, TASK_STATUSES, TASK_STATUS_LABELS, type TaskDto, type TaskListQuery, type TaskStatus } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Input } from '@/facilitator/ui/components/input';
import { Label } from '@/facilitator/ui/components/label';
import { Switch } from '@/facilitator/ui/components/switch';
import { EmptyState, ErrorState, TableSkeleton } from '@/facilitator/ui/blocks/states';
import { cn } from '@/facilitator/ui/lib/utils';
import { useFacilitator } from '../../provider';
import { useActiveUsers, useDebounced, useTaskInvalidation, useTasks } from '../../hooks';
import { errorMessage, initials } from '../../lib/format';
import { DueLabel, PriorityBadge, TaskStatusBadge } from './task-badges';

export interface TasksState {
  view: 'list' | 'board';
  mine: boolean;
  status: TaskStatus[];
  priority: string;
  due: '' | 'overdue' | 'today' | 'week' | 'none';
  assigneeId: string;
  q: string;
}

export const DEFAULT_TASKS_STATE: TasksState = { view: 'list', mine: true, status: [], priority: '', due: '', assigneeId: '', q: '' };
const OPEN_STATUSES: TaskStatus[] = ['TODO', 'IN_PROGRESS'];

/** Tasks page body (Ticket 8): filters, list or Kanban. The host owns state (URL) and the open task. */
export function TasksView({ state, onStateChange, onOpenTask }: { state: TasksState; onStateChange: (s: TasksState) => void; onOpenTask: (id: string) => void }) {
  const { currentUser, can } = useFacilitator();
  const [text, setText] = useState(state.q);
  const q = useDebounced(text.trim(), 300);
  const stateRef = useRef(state);
  useLayoutEffect(() => {
    stateRef.current = state;
  });
  useEffect(() => {
    if (q !== stateRef.current.q) onStateChange({ ...stateRef.current, q });
  }, [q, onStateChange]);
  const canPickAssignee = currentUser.role !== 'MEMBER';
  const users = useActiveUsers(canPickAssignee);

  const board = state.view === 'board';
  const query: TaskListQuery = {
    // The list hides finished tasks unless asked; the board shows every column.
    status: board ? undefined : (state.status.length ? state.status : OPEN_STATUSES).join(','),
    priority: state.priority || undefined,
    due: state.due || undefined,
    mine: state.mine ? 'true' : undefined,
    assigneeId: !state.mine && state.assigneeId ? state.assigneeId : undefined,
    q: state.q || undefined,
    sort: 'due',
    limit: board ? 200 : 50,
  };
  const tasks = useTasks(query);
  const items = tasks.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <div role="tablist" aria-label="View" className="inline-flex rounded-lg border bg-background p-1">
          {(
            [
              ['list', 'List', List],
              ['board', 'Board', Columns3],
            ] as const
          ).map(([key, label, Icon]) => (
            <button
              key={key}
              role="tab"
              aria-selected={state.view === key}
              onClick={() => onStateChange({ ...state, view: key })}
              className={cn(
                'inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm transition-colors',
                state.view === key ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground',
              )}
            >
              <Icon className="size-4" /> {label}
            </button>
          ))}
        </div>
        <div className="relative min-w-52 flex-1 sm:max-w-xs">
          <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted-foreground" />
          <Input aria-label="Search tasks" placeholder="Search tasks" className="pl-9" value={text} onChange={(e) => setText(e.target.value)} />
        </div>
        {!board && (
          <select
            aria-label="Status"
            className="h-9 rounded-md border bg-background px-3 text-sm"
            value={state.status.length ? state.status.join(',') : ''}
            onChange={(e) => onStateChange({ ...state, status: e.target.value ? (e.target.value.split(',') as TaskStatus[]) : [] })}
          >
            <option value="">Open</option>
            {TASK_STATUSES.map((s) => (
              <option key={s} value={s}>
                {TASK_STATUS_LABELS[s]}
              </option>
            ))}
            <option value={TASK_STATUSES.join(',')}>All statuses</option>
          </select>
        )}
        <select aria-label="Due" className="h-9 rounded-md border bg-background px-3 text-sm" value={state.due} onChange={(e) => onStateChange({ ...state, due: e.target.value as TasksState['due'] })}>
          <option value="">Any due date</option>
          <option value="overdue">Overdue</option>
          <option value="today">Due today</option>
          <option value="week">Next 7 days</option>
          <option value="none">No due date</option>
        </select>
        <select aria-label="Priority" className="h-9 rounded-md border bg-background px-3 text-sm" value={state.priority} onChange={(e) => onStateChange({ ...state, priority: e.target.value })}>
          <option value="">Any priority</option>
          {PRIORITIES.map((p) => (
            <option key={p} value={p}>
              {PRIORITY_LABELS[p]}
            </option>
          ))}
        </select>
        {canPickAssignee && !state.mine && (
          <select aria-label="Assignee" className="h-9 max-w-44 rounded-md border bg-background px-3 text-sm" value={state.assigneeId} onChange={(e) => onStateChange({ ...state, assigneeId: e.target.value })}>
            <option value="">Anyone</option>
            {(users.data ?? []).map((u) => (
              <option key={u.id} value={u.id}>
                {u.name}
              </option>
            ))}
          </select>
        )}
        <div className="flex items-center gap-2">
          <Switch id="tasks-mine" checked={state.mine} onCheckedChange={(mine) => onStateChange({ ...state, mine })} />
          <Label htmlFor="tasks-mine" className="text-sm font-normal">
            My tasks
          </Label>
        </div>
        {can('create', 'Task') && (
          <Button className="ms-auto" onClick={() => onOpenTask('new')}>
            <Plus /> New task
          </Button>
        )}
      </div>

      {tasks.isPending ? (
        <TableSkeleton rows={6} />
      ) : tasks.isError ? (
        <ErrorState error={tasks.error} onRetry={() => tasks.refetch()} />
      ) : board ? (
        <TaskBoard items={items} onOpen={onOpenTask} />
      ) : items.length === 0 ? (
        <EmptyState title={state.mine ? 'No open tasks for you' : 'No tasks match these filters'} description="Follow-ups from meetings show up here once they're converted to tasks." />
      ) : (
        <ul className={cn('divide-y overflow-hidden rounded-xl border bg-card', tasks.isPlaceholderData && 'opacity-60')} aria-label="Tasks">
          {items.map((t) => (
            <TaskRow key={t.id} task={t} onOpen={() => onOpenTask(t.id)} />
          ))}
        </ul>
      )}
      {!board && tasks.hasNextPage && (
        <div className="flex justify-center">
          <Button variant="outline" onClick={() => tasks.fetchNextPage()} disabled={tasks.isFetchingNextPage}>
            {tasks.isFetchingNextPage && <Loader2 className="animate-spin" />}
            Load more
          </Button>
        </div>
      )}
    </div>
  );
}

function useStatusChange() {
  const { client } = useFacilitator();
  const invalidate = useTaskInvalidation();
  return useMutation({
    mutationFn: ({ task, status }: { task: TaskDto; status: TaskStatus }) => client.tasks.update(task.id, { status, version: task.version }),
    onSuccess: (t) => invalidate(t.meeting?.id),
    onError: (e) => toast.error(errorMessage(e)),
  });
}

function TaskRow({ task: t, onOpen }: { task: TaskDto; onOpen: () => void }) {
  const change = useStatusChange();
  const done = t.status === 'DONE';
  return (
    <li className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-muted/40">
      <input
        type="checkbox"
        className="size-4 accent-primary"
        aria-label={`Mark ${t.title} ${done ? 'not done' : 'done'}`}
        checked={done}
        disabled={!t.can.update || change.isPending}
        onChange={(e) => change.mutate({ task: t, status: e.target.checked ? 'DONE' : 'TODO' })}
      />
      <button className="min-w-0 flex-1 text-left" onClick={onOpen}>
        <p className={cn('truncate font-medium hover:underline', done && 'text-muted-foreground line-through')}>{t.title}</p>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-muted-foreground">
          <DueLabel dueDate={t.dueDate} overdue={t.overdue} />
          {t.meeting && (
            <span className="inline-flex min-w-0 items-center gap-1">
              <CalendarClock className="size-3" />
              <span className="truncate">{t.meeting.title}</span>
            </span>
          )}
          {(t.company || t.contact) && <span className="truncate">{t.company?.name ?? t.contact?.name}</span>}
        </div>
      </button>
      <PriorityBadge priority={t.priority} className="hidden sm:inline-flex" />
      {t.status !== 'TODO' && !done && <TaskStatusBadge status={t.status} />}
      <span
        className="flex size-7 shrink-0 items-center justify-center rounded-full bg-muted text-[10px] font-medium"
        title={t.assignee?.name ?? 'Unassigned'}
        aria-label={t.assignee ? `Assigned to ${t.assignee.name}` : 'Unassigned'}
      >
        {t.assignee ? initials(t.assignee.name) : '—'}
      </span>
    </li>
  );
}

/** Kanban: drag a card to another column, or use its "Move to" menu (keyboard friendly). */
function TaskBoard({ items, onOpen }: { items: TaskDto[]; onOpen: (id: string) => void }) {
  const change = useStatusChange();
  const [dragging, setDragging] = useState<string | null>(null);
  const [over, setOver] = useState<TaskStatus | null>(null);
  const move = (id: string, status: TaskStatus) => {
    const task = items.find((t) => t.id === id);
    if (task && task.status !== status && task.can.update) change.mutate({ task, status });
  };

  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4" aria-label="Task board">
      {TASK_STATUSES.map((status) => {
        const col = items.filter((t) => t.status === status);
        return (
          <section
            key={status}
            aria-label={TASK_STATUS_LABELS[status]}
            onDragOver={(e) => {
              e.preventDefault();
              setOver(status);
            }}
            onDragLeave={() => setOver((o) => (o === status ? null : o))}
            onDrop={(e) => {
              e.preventDefault();
              setOver(null);
              const id = e.dataTransfer.getData('text/plain');
              if (id) move(id, status);
            }}
            className={cn('flex min-h-48 flex-col gap-2 rounded-xl border bg-muted/30 p-3 transition-colors', over === status && 'border-primary bg-primary/5')}
          >
            <h3 className="flex items-center justify-between px-1 text-sm font-semibold">
              {TASK_STATUS_LABELS[status]}
              <span className="text-xs font-normal text-muted-foreground tabular-nums">{col.length}</span>
            </h3>
            {col.map((t) => (
              <article
                key={t.id}
                draggable={t.can.update}
                onDragStart={(e) => {
                  e.dataTransfer.setData('text/plain', t.id);
                  setDragging(t.id);
                }}
                onDragEnd={() => setDragging(null)}
                className={cn('grid gap-1.5 rounded-lg border bg-card p-3 shadow-xs', dragging === t.id && 'opacity-50', t.can.update && 'cursor-grab')}
              >
                <button className="text-left text-sm font-medium hover:underline" onClick={() => onOpen(t.id)}>
                  {t.title}
                </button>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <DueLabel dueDate={t.dueDate} overdue={t.overdue} />
                  <PriorityBadge priority={t.priority} />
                </div>
                {t.meeting && <p className="truncate text-xs text-muted-foreground">{t.meeting.title}</p>}
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-xs text-muted-foreground">{t.assignee?.name ?? 'Unassigned'}</span>
                  {t.can.update && (
                    <select
                      aria-label={`Move ${t.title}`}
                      className="h-7 rounded border bg-transparent px-1 text-xs"
                      value={t.status}
                      onChange={(e) => move(t.id, e.target.value as TaskStatus)}
                    >
                      {TASK_STATUSES.map((s) => (
                        <option key={s} value={s}>
                          {TASK_STATUS_LABELS[s]}
                        </option>
                      ))}
                    </select>
                  )}
                </div>
              </article>
            ))}
          </section>
        );
      })}
    </div>
  );
}
