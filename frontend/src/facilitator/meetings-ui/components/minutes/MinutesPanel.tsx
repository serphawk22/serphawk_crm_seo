// Copied from the Facilitator repo (packages/meetings-ui/src/components/minutes/MinutesPanel.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowDown, ArrowUp, ListChecks, Loader2, Pencil, Plus, Sparkles, Trash2 } from 'lucide-react-fac';
import { toast } from 'sonner';
import { PRIORITIES, PRIORITY_LABELS, type ActionItemDto, type MeetingDto, type MinutesDto, type MinutesItemDto, type MinutesItemType, type Priority } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/facilitator/ui/components/card';
import { Checkbox } from '@/facilitator/ui/components/checkbox';
import { Input } from '@/facilitator/ui/components/input';
import { Textarea } from '@/facilitator/ui/components/textarea';
import { ErrorState, TableSkeleton } from '@/facilitator/ui/blocks/states';
import { cn } from '@/facilitator/ui/lib/utils';
import { useFacilitator } from '../../provider';
import { meetingKeys, useActiveUsers, useMeetingCache, useMinutes, useOrgSettings, useTaskInvalidation } from '../../hooks';
import { errorMessage } from '../../lib/format';
import { ConvertToTaskDialog } from '../tasks/ConvertToTaskDialog';
import { selectClass, TaskStatusBadge } from '../tasks/task-badges';

/** Discussion points, decisions, action items and outcome (Ticket 6). */
export function MinutesPanel({ meeting }: { meeting: MeetingDto }) {
  const minutes = useMinutes(meeting.id);
  if (minutes.isPending) return <TableSkeleton rows={4} />;
  if (minutes.isError) return <ErrorState error={minutes.error} onRetry={() => minutes.refetch()} />;
  const d = minutes.data;
  return (
    <div className="grid gap-6">
      <div className="grid gap-6 lg:grid-cols-2">
        <ItemsCard meetingId={meeting.id} type="DISCUSSION_POINT" title="Discussion points" items={d.discussionPoints} canEdit={d.canEdit} />
        <ItemsCard meetingId={meeting.id} type="DECISION" title="Decisions" items={d.decisions} canEdit={d.canEdit} />
      </div>
      <ActionItemsCard meeting={meeting} minutes={d} />
      {meeting.status === 'COMPLETED' && <OutcomeCard meeting={meeting} canEdit={meeting.can.update} />}
    </div>
  );
}

// ───────────── Discussion points & decisions ─────────────

function ItemsCard({ meetingId, type, title, items, canEdit }: { meetingId: string; type: MinutesItemType; title: string; items: MinutesItemDto[]; canEdit: boolean }) {
  const { client } = useFacilitator();
  const qc = useQueryClient();
  const [text, setText] = useState('');
  const refresh = () => qc.invalidateQueries({ queryKey: meetingKeys.minutes(meetingId) });
  const add = useMutation({
    mutationFn: () => client.minutes.addItem(meetingId, { type, text: text.trim() }),
    onSuccess: () => {
      setText('');
      void refresh();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const move = useMutation({
    mutationFn: (ids: string[]) => client.minutes.reorderItems(meetingId, type, ids),
    onSuccess: () => void refresh(),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const singular = type === 'DECISION' ? 'decision' : 'discussion point';

  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        {items.length === 0 ? (
          <p className="text-sm text-muted-foreground">No {singular}s yet.</p>
        ) : (
          <ol className="grid gap-1" aria-label={title}>
            {items.map((item, i) => (
              <ItemRow
                key={item.id}
                meetingId={meetingId}
                item={item}
                canEdit={canEdit}
                onMove={(dir) => {
                  const ids = items.map((x) => x.id);
                  const j = i + dir;
                  [ids[i], ids[j]] = [ids[j]!, ids[i]!];
                  move.mutate(ids);
                }}
                first={i === 0}
                last={i === items.length - 1}
              />
            ))}
          </ol>
        )}
        {canEdit && (
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (text.trim()) add.mutate();
            }}
          >
            <Input aria-label={`New ${singular}`} placeholder={`Add a ${singular}`} value={text} onChange={(e) => setText(e.target.value)} />
            <Button type="submit" variant="outline" size="icon" aria-label={`Add ${singular}`} disabled={!text.trim() || add.isPending}>
              {add.isPending ? <Loader2 className="animate-spin" /> : <Plus />}
            </Button>
          </form>
        )}
      </CardContent>
    </Card>
  );
}

function ItemRow({ meetingId, item, canEdit, onMove, first, last }: { meetingId: string; item: MinutesItemDto; canEdit: boolean; onMove: (dir: -1 | 1) => void; first: boolean; last: boolean }) {
  const { client } = useFacilitator();
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(item.text);
  const refresh = () => qc.invalidateQueries({ queryKey: meetingKeys.minutes(meetingId) });
  const save = useMutation({
    mutationFn: () => client.minutes.updateItem(meetingId, item.id, text.trim()),
    onSuccess: () => {
      setEditing(false);
      void refresh();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: () => client.minutes.removeItem(meetingId, item.id),
    onSuccess: () => void refresh(),
    onError: (e) => toast.error(errorMessage(e)),
  });

  if (editing) {
    return (
      <li>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim()) save.mutate();
          }}
        >
          <Input autoFocus aria-label="Edit item" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Escape' && setEditing(false)} />
          <Button type="submit" size="sm" disabled={save.isPending}>
            Save
          </Button>
        </form>
      </li>
    );
  }
  return (
    <li className="group flex items-start gap-2 rounded-md px-2 py-1.5 hover:bg-muted/50">
      <span className="mt-2 size-1.5 shrink-0 rounded-full bg-muted-foreground/60" />
      <p className="flex-1 text-sm whitespace-pre-wrap">
        {item.text}
        {item.source === 'AI' && <Sparkles className="ml-1 inline size-3 text-violet-500" aria-label="From AI summary" />}
      </p>
      {canEdit && (
        <span className="flex shrink-0 opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100">
          <Button variant="ghost" size="icon" className="size-7" aria-label="Move up" disabled={first} onClick={() => onMove(-1)}>
            <ArrowUp className="size-3.5" />
          </Button>
          <Button variant="ghost" size="icon" className="size-7" aria-label="Move down" disabled={last} onClick={() => onMove(1)}>
            <ArrowDown className="size-3.5" />
          </Button>
          <Button variant="ghost" size="icon" className="size-7" aria-label={`Edit "${item.text}"`} onClick={() => setEditing(true)}>
            <Pencil className="size-3.5" />
          </Button>
          <Button variant="ghost" size="icon" className="size-7" aria-label={`Delete "${item.text}"`} onClick={() => remove.mutate()}>
            <Trash2 className="size-3.5" />
          </Button>
        </span>
      )}
    </li>
  );
}

// ───────────── Action items ─────────────

function ActionItemsCard({ meeting, minutes }: { meeting: MeetingDto; minutes: MinutesDto }) {
  const { client } = useFacilitator();
  const invalidate = useTaskInvalidation();
  const [title, setTitle] = useState('');
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [converting, setConverting] = useState<ActionItemDto | null>(null);
  const items = minutes.actionItems;
  const convertible = items.filter((i) => !i.task);
  const canConvert = minutes.canEdit && minutes.canCreateTasks;

  const add = useMutation({
    mutationFn: () => client.minutes.addAction(meeting.id, { title: title.trim() }),
    onSuccess: () => {
      setTitle('');
      invalidate(meeting.id);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  const bulk = useMutation({
    mutationFn: () => client.minutes.bulkConvert(meeting.id, { actionItemIds: [...selected] }),
    onSuccess: (res) => {
      setSelected(new Set());
      invalidate(meeting.id);
      toast.success(`${res.created.length} task${res.created.length === 1 ? '' : 's'} created${res.skipped.length ? ` · ${res.skipped.length} already tasks` : ''}`);
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2">
          <ListChecks className="size-4" /> Action items
          {items.length > 0 && <span className="text-sm font-normal text-muted-foreground">· {items.filter((i) => i.status === 'DONE').length}/{items.length} done</span>}
        </CardTitle>
        {canConvert && selected.size > 0 && (
          <Button size="sm" onClick={() => bulk.mutate()} disabled={bulk.isPending}>
            {bulk.isPending && <Loader2 className="animate-spin" />}
            Convert {selected.size} to task{selected.size === 1 ? '' : 's'}
          </Button>
        )}
      </CardHeader>
      <CardContent className="grid gap-3">
        {items.length === 0 ? (
          <p className="text-sm text-muted-foreground">No action items yet. Add follow-ups as they come up.</p>
        ) : (
          <div className="overflow-x-auto rounded-lg border">
            <table className="w-full text-sm" aria-label="Action items">
              <thead className="bg-muted/40 text-left text-xs text-muted-foreground">
                <tr>
                  {canConvert && (
                    <th className="w-8 px-2 py-2">
                      <Checkbox
                        aria-label="Select all action items"
                        checked={convertible.length > 0 && selected.size === convertible.length}
                        onCheckedChange={(v) => setSelected(v ? new Set(convertible.map((i) => i.id)) : new Set())}
                      />
                    </th>
                  )}
                  <th className="w-8 px-2 py-2">Done</th>
                  <th className="px-2 py-2">Item</th>
                  <th className="px-2 py-2">Owner</th>
                  <th className="px-2 py-2">Due</th>
                  <th className="px-2 py-2">Priority</th>
                  <th className="px-2 py-2 text-right">Task</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {items.map((item) => (
                  <ActionItemRow
                    key={item.id}
                    meetingId={meeting.id}
                    item={item}
                    canEdit={minutes.canEdit}
                    canConvert={canConvert}
                    selected={selected.has(item.id)}
                    onSelect={(v) => setSelected((s) => {
                      const next = new Set(s);
                      if (v) next.add(item.id);
                      else next.delete(item.id);
                      return next;
                    })}
                    onConvert={() => setConverting(item)}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
        {minutes.canEdit && (
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (title.trim()) add.mutate();
            }}
          >
            <Input aria-label="New action item" placeholder="Add an action item, e.g. “Send revised pricing”" value={title} onChange={(e) => setTitle(e.target.value)} />
            <Button type="submit" variant="outline" disabled={!title.trim() || add.isPending}>
              {add.isPending ? <Loader2 className="animate-spin" /> : <Plus />} Add
            </Button>
          </form>
        )}
      </CardContent>
      <ConvertToTaskDialog meetingId={meeting.id} item={converting} onClose={() => setConverting(null)} />
    </Card>
  );
}

function ActionItemRow({
  meetingId,
  item,
  canEdit,
  canConvert,
  selected,
  onSelect,
  onConvert,
}: {
  meetingId: string;
  item: ActionItemDto;
  canEdit: boolean;
  canConvert: boolean;
  selected: boolean;
  onSelect: (v: boolean) => void;
  onConvert: () => void;
}) {
  const { client, Link, paths } = useFacilitator();
  const users = useActiveUsers(canEdit);
  const invalidate = useTaskInvalidation();
  const [title, setTitle] = useState(item.title);
  const update = useMutation({
    mutationFn: (patch: Parameters<typeof client.minutes.updateAction>[2]) => client.minutes.updateAction(meetingId, item.id, patch),
    onSuccess: () => invalidate(meetingId),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: () => client.minutes.removeAction(meetingId, item.id),
    onSuccess: () => invalidate(meetingId),
    onError: (e) => toast.error(errorMessage(e)),
  });
  const done = item.status === 'DONE';

  return (
    <tr className={cn(done && 'text-muted-foreground')}>
      {canConvert && (
        <td className="px-2 py-1.5">
          {!item.task && <Checkbox aria-label={`Select ${item.title}`} checked={selected} onCheckedChange={(v) => onSelect(!!v)} />}
        </td>
      )}
      <td className="px-2 py-1.5">
        <Checkbox
          aria-label={`Mark ${item.title} ${done ? 'open' : 'done'}`}
          checked={done}
          disabled={!canEdit || update.isPending}
          onCheckedChange={(v) => update.mutate({ status: v ? 'DONE' : 'OPEN' })}
        />
      </td>
      <td className="min-w-48 px-2 py-1.5">
        {canEdit ? (
          <Input
            aria-label="Action item title"
            className={cn('h-8 border-transparent bg-transparent px-1 shadow-none hover:border-input focus-visible:border-input', done && 'line-through')}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            onBlur={() => title.trim() && title.trim() !== item.title && update.mutate({ title: title.trim() })}
            onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
          />
        ) : (
          <span className={cn(done && 'line-through')}>{item.title}</span>
        )}
        {item.source === 'AI' && <Sparkles className="ml-1 inline size-3 text-violet-500" aria-label="From AI summary" />}
      </td>
      <td className="px-2 py-1.5">
        {canEdit ? (
          <select
            aria-label="Owner"
            className={cn(selectClass, 'max-w-40')}
            value={item.assignee?.id ?? ''}
            onChange={(e) => update.mutate({ assigneeUserId: e.target.value || null })}
          >
            <option value="">{item.assigneeName ? `${item.assigneeName} (external)` : 'Unassigned'}</option>
            {(users.data ?? []).map((u) => (
              <option key={u.id} value={u.id}>
                {u.name}
              </option>
            ))}
          </select>
        ) : (
          (item.assignee?.name ?? item.assigneeName ?? '—')
        )}
      </td>
      <td className="px-2 py-1.5">
        {canEdit ? (
          <input
            type="date"
            aria-label="Due date"
            className={selectClass}
            value={item.dueDate ?? ''}
            onChange={(e) => update.mutate({ dueDate: e.target.value || null })}
          />
        ) : (
          (item.dueDate ?? '—')
        )}
      </td>
      <td className="px-2 py-1.5">
        {canEdit ? (
          <select aria-label="Priority" className={selectClass} value={item.priority} onChange={(e) => update.mutate({ priority: e.target.value as Priority })}>
            {PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {PRIORITY_LABELS[p]}
              </option>
            ))}
          </select>
        ) : (
          PRIORITY_LABELS[item.priority]
        )}
      </td>
      <td className="px-2 py-1.5 text-right whitespace-nowrap">
        {item.task?.id ? (
          <span title="View CRM Task">
            <Link to={paths.task(item.task.id)} className="inline-flex items-center gap-1">
              <TaskStatusBadge status={item.task.status} />
            </Link>
          </span>
        ) : item.task?.syncStatus === 'PENDING' ? (
          <span className="text-xs text-amber-600 bg-amber-50 dark:bg-amber-950/40 px-2 py-0.5 rounded border border-amber-200 dark:border-amber-800">Syncing...</span>
        ) : item.task?.syncStatus === 'FAILED' ? (
          <span className="text-xs text-rose-600 bg-rose-50 dark:bg-rose-950/40 px-2 py-0.5 rounded border border-rose-200 dark:border-rose-800" title={item.task.syncError || 'Sync failed'}>Sync Failed</span>
        ) : canConvert ? (
          <Button size="sm" variant="ghost" onClick={onConvert}>
            Convert to task
          </Button>
        ) : null}
        {canEdit && (
          <Button variant="ghost" size="icon" className="size-7" aria-label={`Delete ${item.title}`} onClick={() => remove.mutate()}>
            <Trash2 className="size-3.5" />
          </Button>
        )}
      </td>
    </tr>
  );
}

// ───────────── Outcome ─────────────

function OutcomeCard({ meeting, canEdit }: { meeting: MeetingDto; canEdit: boolean }) {
  const { client } = useFacilitator();
  const settings = useOrgSettings();
  const cache = useMeetingCache();
  const [outcome, setOutcome] = useState(meeting.outcome ?? '');
  const [notes, setNotes] = useState(meeting.outcomeNotes ?? '');
  const dirty = outcome !== (meeting.outcome ?? '') || notes !== (meeting.outcomeNotes ?? '');
  const save = useMutation({
    mutationFn: () => client.meetings.updateOutcome(meeting.id, { outcome: outcome || null, outcomeNotes: notes.trim() || null, version: meeting.version }),
    onSuccess: (m) => {
      cache.put(m);
      toast.success('Outcome saved');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Card>
      <CardHeader>
        <CardTitle>Outcome</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3 sm:grid-cols-3">
        <label className="grid gap-1.5 text-sm">
          <span className="font-medium">Result</span>
          <select className="h-9 rounded-md border bg-transparent px-3 text-sm" value={outcome} disabled={!canEdit} onChange={(e) => setOutcome(e.target.value)}>
            <option value="">Not recorded</option>
            {settings.data?.outcomeOptions.map((o) => (
              <option key={o.key} value={o.key}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label className="grid gap-1.5 text-sm sm:col-span-2">
          <span className="font-medium">Notes</span>
          <Textarea rows={2} value={notes} disabled={!canEdit} onChange={(e) => setNotes(e.target.value)} placeholder="What happened, next steps…" />
        </label>
        {canEdit && (
          <div className="sm:col-span-3">
            <Button size="sm" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>
              {save.isPending && <Loader2 className="animate-spin" />}
              Save outcome
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
