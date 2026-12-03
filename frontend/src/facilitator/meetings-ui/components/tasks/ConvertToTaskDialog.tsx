/* eslint-disable react-hooks/set-state-in-effect -- copied Facilitator code, linted in its own repo */
// Copied from the Facilitator repo (packages/meetings-ui/src/components/tasks/ConvertToTaskDialog.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useEffect, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Loader2 } from 'lucide-react-fac';
import { toast } from 'sonner';
import { PRIORITIES, PRIORITY_LABELS, type ActionItemDto, type Priority } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/facilitator/ui/components/dialog';
import { Input } from '@/facilitator/ui/components/input';
import { Textarea } from '@/facilitator/ui/components/textarea';
import { Field } from '@/facilitator/ui/blocks/field';
import { useFacilitator } from '../../provider';
import { useActiveUsers, useTaskInvalidation } from '../../hooks';
import { errorMessage } from '../../lib/format';

const fieldClass = 'h-9 w-full rounded-md border bg-transparent px-3 text-sm';

/** "Convert to task": prefilled from the action item; links meeting + primary contact/company. */
export function ConvertToTaskDialog({ meetingId, item, onClose }: { meetingId: string; item: ActionItemDto | null; onClose: () => void }) {
  const { client, navigate, paths } = useFacilitator();
  const users = useActiveUsers(!!item);
  const invalidate = useTaskInvalidation();
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [assigneeId, setAssigneeId] = useState('');
  const [dueDate, setDueDate] = useState('');
  const [priority, setPriority] = useState<Priority>('MEDIUM');

  useEffect(() => {
    if (!item) return;
    setTitle(item.title);
    setDescription(item.description ?? '');
    setAssigneeId(item.assignee?.id ?? '');
    setDueDate(item.dueDate ?? '');
    setPriority(item.priority);
  }, [item]);

  const convert = useMutation({
    mutationFn: () =>
      client.minutes.convert(meetingId, item!.id, {
        title: title.trim(),
        description: description.trim() || null,
        assigneeId: assigneeId || null,
        dueDate: dueDate || null,
        priority,
      }),
    onSuccess: (task: any) => {
      invalidate(meetingId);
      onClose();
      const taskId = task.crmTaskId || task.id;
      const msg = task.alreadyExisted ? 'CRM Task already linked' : 'CRM Task created';
      toast.success(msg, { action: { label: 'Open in CRM', onClick: () => navigate(paths.task(taskId)) } });
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <Dialog open={!!item} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Convert to CRM Task</DialogTitle>
          <DialogDescription>Create a task in the CRM task management system. The task stays linked to this meeting and customer.</DialogDescription>
        </DialogHeader>
        <form
          id="convert-task"
          className="grid gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (title.trim()) convert.mutate();
          }}
        >
          <Field id="ct-title" label="Title">
            <Input id="ct-title" value={title} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field id="ct-assignee" label="Assignee">
              <select id="ct-assignee" className={fieldClass} value={assigneeId} onChange={(e) => setAssigneeId(e.target.value)}>
                <option value="">Unassigned</option>
                {(users.data ?? []).map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field id="ct-due" label="Due date">
              <Input id="ct-due" type="date" value={dueDate} onChange={(e) => setDueDate(e.target.value)} />
            </Field>
            <Field id="ct-priority" label="Priority">
              <select id="ct-priority" className={fieldClass} value={priority} onChange={(e) => setPriority(e.target.value as Priority)}>
                {PRIORITIES.map((p) => (
                  <option key={p} value={p}>
                    {PRIORITY_LABELS[p]}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <Field id="ct-desc" label="Details">
            <Textarea id="ct-desc" rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
          </Field>
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="convert-task" disabled={!title.trim() || convert.isPending}>
            {convert.isPending && <Loader2 className="animate-spin" />}
            Create task
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
