/* eslint-disable react-hooks/set-state-in-effect -- copied Facilitator code, linted in its own repo */
// Copied from the Facilitator repo (packages/meetings-ui/src/components/tasks/TaskDialog.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Building2, CalendarClock, Loader2, Trash2, User } from 'lucide-react-fac';
import { toast } from 'sonner';
import { ApiError } from '@/facilitator/sdk';
import { PRIORITIES, PRIORITY_LABELS, TASK_STATUSES, TASK_STATUS_LABELS, type Priority, type TaskDto, type TaskStatus } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/facilitator/ui/components/dialog';
import { Input } from '@/facilitator/ui/components/input';
import { Textarea } from '@/facilitator/ui/components/textarea';
import { Skeleton } from '@/facilitator/ui/components/skeleton';
import { Field } from '@/facilitator/ui/blocks/field';
import { useFacilitator } from '../../provider';
import { taskKeys, useActiveUsers, useTaskInvalidation } from '../../hooks';
import { errorMessage, formatDateTime } from '../../lib/format';

const fieldClass = 'h-9 w-full rounded-md border bg-transparent px-3 text-sm disabled:opacity-60';

/**
 * Create a task (taskId = 'new') or view/edit one. Links back to its meeting and customer.
 * `prefill` seeds a new task (e.g. from a company page).
 */
export function TaskDialog({
  taskId,
  onClose,
  prefill,
}: {
  taskId: string | null;
  onClose: () => void;
  prefill?: { contactId?: string; companyId?: string; meetingId?: string };
}) {
  const { client } = useFacilitator();
  const isNew = taskId === 'new';
  const task = useQuery({ queryKey: taskKeys.detail(taskId ?? ''), queryFn: () => client.tasks.get(taskId!), enabled: !!taskId && !isNew });
  return (
    <Dialog open={!!taskId} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-lg">
        {isNew ? (
          <TaskForm onClose={onClose} prefill={prefill} />
        ) : task.isPending ? (
          <div className="grid gap-3">
            <DialogTitle className="sr-only">Loading task</DialogTitle>
            <Skeleton className="h-6 w-2/3" />
            <Skeleton className="h-24 w-full" />
          </div>
        ) : task.isError ? (
          <>
            <DialogHeader>
              <DialogTitle>Task not found</DialogTitle>
              <DialogDescription>{errorMessage(task.error)}</DialogDescription>
            </DialogHeader>
          </>
        ) : (
          <TaskForm key={task.data.version} task={task.data} onClose={onClose} />
        )}
      </DialogContent>
    </Dialog>
  );
}

function TaskForm({ task, onClose, prefill }: { task?: TaskDto; onClose: () => void; prefill?: { contactId?: string; companyId?: string; meetingId?: string } }) {
  const { client, currentUser, Link, paths, can } = useFacilitator();
  const users = useActiveUsers();
  const invalidate = useTaskInvalidation();
  const readOnly = task ? !task.can.update : !can('create', 'Task');
  const [title, setTitle] = useState(task?.title ?? '');
  const [description, setDescription] = useState(task?.description ?? '');
  const [assigneeId, setAssigneeId] = useState(task ? (task.assignee?.id ?? '') : currentUser.id);
  const [dueDate, setDueDate] = useState(task?.dueDate ?? '');
  const [priority, setPriority] = useState<Priority>(task?.priority ?? 'MEDIUM');
  const [status, setStatus] = useState<TaskStatus>(task?.status ?? 'TODO');
  const [conflict, setConflict] = useState(false);
  useEffect(() => setConflict(false), [task?.version]);

  const save = useMutation({
    mutationFn: () => {
      const common = { title: title.trim(), description: description.trim() || null, assigneeId: assigneeId || null, dueDate: dueDate || null, priority };
      return task ? client.tasks.update(task.id, { ...common, status, version: task.version }) : client.tasks.create({ ...common, ...prefill });
    },
    onSuccess: (t) => {
      invalidate(t.meeting?.id);
      toast.success(task ? 'Task saved' : 'Task created');
      onClose();
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === 'VERSION_CONFLICT') setConflict(true);
      else toast.error(errorMessage(e));
    },
  });
  const remove = useMutation({
    mutationFn: () => client.tasks.remove(task!.id),
    onSuccess: () => {
      invalidate(task?.meeting?.id);
      toast.success('Task deleted');
      onClose();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const tz = currentUser.timezone || 'UTC';
  return (
    <>
      <DialogHeader>
        <DialogTitle>{task ? (readOnly ? task.title : 'Edit task') : 'New task'}</DialogTitle>
        <DialogDescription className={task ? undefined : 'sr-only'}>
          {task ? `Created by ${task.createdBy?.name ?? 'someone'} · ${formatDateTime(task.createdAt, tz)}` : 'Create a follow-up task'}
        </DialogDescription>
      </DialogHeader>

      {task && (task.meeting || task.contact || task.company) && (
        <div className="grid gap-1.5 rounded-lg bg-muted/50 p-3 text-sm">
          {task.meeting && (
            <Link to={paths.meeting(task.meeting.id)} className="inline-flex items-center gap-2 text-primary underline-offset-4 hover:underline">
              <CalendarClock className="size-4" /> {task.meeting.title}
            </Link>
          )}
          {task.contact &&
            (paths.contact(task.contact.id) ? (
              <Link to={paths.contact(task.contact.id) ?? ''} className="inline-flex items-center gap-2 underline-offset-4 hover:underline">
                <User className="size-4 text-muted-foreground" /> {task.contact.name}
              </Link>
            ) : (
              <span className="inline-flex items-center gap-2">
                <User className="size-4 text-muted-foreground" /> {task.contact.name}
              </span>
            ))}
          {task.company &&
            (paths.company(task.company.id) ? (
              <Link to={paths.company(task.company.id) ?? ''} className="inline-flex items-center gap-2 underline-offset-4 hover:underline">
                <Building2 className="size-4 text-muted-foreground" /> {task.company.name}
              </Link>
            ) : (
              <span className="inline-flex items-center gap-2">
                <Building2 className="size-4 text-muted-foreground" /> {task.company.name}
              </span>
            ))}
        </div>
      )}

      {conflict && (
        <p className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900" role="alert">
          Someone else changed this task. Close and reopen it to see the latest version.
        </p>
      )}

      <form
        id="task-form"
        className="grid gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (title.trim()) save.mutate();
        }}
      >
        <Field id="task-title" label="Title">
          <Input id="task-title" autoFocus={!task} value={title} disabled={readOnly} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field id="task-assignee" label="Assignee">
            <select id="task-assignee" className={fieldClass} value={assigneeId} disabled={readOnly} onChange={(e) => setAssigneeId(e.target.value)}>
              <option value="">Unassigned</option>
              {(users.data ?? []).map((u) => (
                <option key={u.id} value={u.id}>
                  {u.id === currentUser.id ? `${u.name} (you)` : u.name}
                </option>
              ))}
            </select>
          </Field>
          <Field id="task-due" label="Due date">
            <Input id="task-due" type="date" value={dueDate} disabled={readOnly} onChange={(e) => setDueDate(e.target.value)} />
          </Field>
          <Field id="task-priority" label="Priority">
            <select id="task-priority" className={fieldClass} value={priority} disabled={readOnly} onChange={(e) => setPriority(e.target.value as Priority)}>
              {PRIORITIES.map((p) => (
                <option key={p} value={p}>
                  {PRIORITY_LABELS[p]}
                </option>
              ))}
            </select>
          </Field>
          {task && (
            <Field id="task-status" label="Status">
              <select id="task-status" className={fieldClass} value={status} disabled={readOnly} onChange={(e) => setStatus(e.target.value as TaskStatus)}>
                {TASK_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {TASK_STATUS_LABELS[s]}
                  </option>
                ))}
              </select>
            </Field>
          )}
        </div>
        <Field id="task-desc" label="Details">
          <Textarea id="task-desc" rows={3} value={description} disabled={readOnly} onChange={(e) => setDescription(e.target.value)} />
        </Field>
      </form>

      <DialogFooter className="sm:justify-between">
        <div>
          {task?.can.delete && (
            <Button variant="ghost" className="text-destructive" onClick={() => remove.mutate()} disabled={remove.isPending}>
              <Trash2 /> Delete
            </Button>
          )}
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={onClose}>
            {readOnly ? 'Close' : 'Cancel'}
          </Button>
          {!readOnly && (
            <Button type="submit" form="task-form" disabled={!title.trim() || save.isPending}>
              {save.isPending && <Loader2 className="animate-spin" />}
              {task ? 'Save' : 'Create task'}
            </Button>
          )}
        </div>
      </DialogFooter>
    </>
  );
}
