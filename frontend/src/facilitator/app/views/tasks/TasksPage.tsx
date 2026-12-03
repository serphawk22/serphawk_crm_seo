'use client';

// Copied from the Facilitator repo (apps/next/src/views/tasks/TasksPage.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'next/navigation';
import { useSetSearchParams } from '@/facilitator/app/hooks/useSetSearchParams';
import { DEFAULT_TASKS_STATE, TaskDialog, TasksView, type TasksState } from '@/facilitator/meetings-ui';
import { TASK_STATUSES, type TaskStatus } from '@/facilitator/shared';
import { ModuleDisabledState } from '@/facilitator/ui/blocks/states';
import { PageHeader } from '@/facilitator/ui/blocks/field';
import { useAuth } from '@/facilitator/crm/AuthProvider';

const DUE = ['overdue', 'today', 'week', 'none'] as const;

function parse(p: URLSearchParams): TasksState {
  const due = p.get('due') as TasksState['due'] | null;
  return {
    view: p.get('view') === 'board' ? 'board' : 'list',
    mine: p.get('mine') !== '0',
    status: (p.get('status') ?? '').split(',').filter((s): s is TaskStatus => (TASK_STATUSES as readonly string[]).includes(s)),
    priority: p.get('priority') ?? '',
    due: due && (DUE as readonly string[]).includes(due) ? due : '',
    assigneeId: p.get('assignee') ?? '',
    q: p.get('q') ?? '',
  };
}

function serialize(s: TasksState, task: string | null): URLSearchParams {
  const p = new URLSearchParams();
  if (s.view !== DEFAULT_TASKS_STATE.view) p.set('view', s.view);
  if (!s.mine) p.set('mine', '0');
  if (s.status.length) p.set('status', s.status.join(','));
  if (s.priority) p.set('priority', s.priority);
  if (s.due) p.set('due', s.due);
  if (s.assigneeId) p.set('assignee', s.assigneeId);
  if (s.q) p.set('q', s.q);
  if (task) p.set('task', task);
  return p;
}

export function TasksPage() {
  const { me } = useAuth();
  const params = useSearchParams();
  const setParams = useSetSearchParams();
  const state = useMemo(() => parse(params), [params]);
  const openTask = params.get('task');
  const onStateChange = useCallback((next: TasksState) => setParams(serialize(next, openTask), { replace: true }), [setParams, openTask]);
  const setOpen = (id: string | null) => setParams(serialize(state, id), { replace: !id });

  if (!me?.modules.meetings) return <ModuleDisabledState />;
  return (
    <>
      <PageHeader title="Tasks" description="Follow-ups from your meetings: assign, schedule, and track them to done." />
      <TasksView state={state} onStateChange={onStateChange} onOpenTask={(id) => setOpen(id)} />
      <TaskDialog taskId={openTask} onClose={() => setOpen(null)} />
    </>
  );
}
