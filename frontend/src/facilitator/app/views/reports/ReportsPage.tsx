'use client';

// Copied from the Facilitator repo (apps/next/src/views/reports/ReportsPage.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'next/navigation';
import { useSetSearchParams } from '@/facilitator/app/hooks/useSetSearchParams';
import { DEFAULT_REPORTS_STATE, ReportsView, type RangePreset, type ReportsState } from '@/facilitator/meetings-ui';
import { ModuleDisabledState } from '@/facilitator/ui/blocks/states';
import { PageHeader } from '@/facilitator/ui/blocks/field';
import { useAuth } from '@/facilitator/crm/AuthProvider';

const PRESETS: RangePreset[] = ['week', 'month', 'last30', 'quarter', 'custom'];
const date = (v: string | null) => (v && /^\d{4}-\d{2}-\d{2}$/.test(v) ? v : '');

function parse(p: URLSearchParams): ReportsState {
  const preset = p.get('range') as RangePreset | null;
  return {
    preset: preset && PRESETS.includes(preset) ? preset : DEFAULT_REPORTS_STATE.preset,
    start: date(p.get('start')),
    end: date(p.get('end')),
    ownerId: p.get('owner') ?? '',
    teamId: p.get('team') ?? '',
    companyId: p.get('company') ?? '',
  };
}

function serialize(s: ReportsState) {
  const p = new URLSearchParams();
  if (s.preset !== DEFAULT_REPORTS_STATE.preset) p.set('range', s.preset);
  if (s.preset === 'custom') {
    if (s.start) p.set('start', s.start);
    if (s.end) p.set('end', s.end);
  }
  if (s.ownerId) p.set('owner', s.ownerId);
  if (s.teamId) p.set('team', s.teamId);
  if (s.companyId) p.set('company', s.companyId);
  return p;
}

export function ReportsPage() {
  const { me } = useAuth();
  const params = useSearchParams();
  const setParams = useSetSearchParams();
  const state = useMemo(() => parse(params), [params]);
  const onStateChange = useCallback((s: ReportsState) => setParams(serialize(s), { replace: true }), [setParams]);
  if (!me?.modules.meetings) return <ModuleDisabledState />;
  return (
    <>
      <PageHeader title="Reports" description="Meeting activity, outcomes and follow-ups for everything you can see." />
      <ReportsView state={state} onStateChange={onStateChange} />
    </>
  );
}
