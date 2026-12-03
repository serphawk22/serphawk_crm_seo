/* eslint-disable react/no-unescaped-entities -- copied Facilitator code, linted in its own repo */
'use client';

// Copied from the Facilitator repo (apps/next/src/views/HomePages.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useEffect } from 'react';
import Link from 'next/link';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { z } from 'zod';
import { CalendarPlus, Loader2 } from 'lucide-react-fac';
import { toast } from 'sonner';
import { NOTIFICATION_TYPE_INFO, ROLE_LABELS, TimezoneSchema, type NotificationPrefDto } from '@/facilitator/shared';
import { Switch } from '@/facilitator/ui/components/switch';
import { useAuth } from '@/facilitator/crm/AuthProvider';
import { api, errorMessage } from '@/facilitator/crm/api';
import { timezones } from '@/facilitator/app/lib/format';
import { Button } from '@/facilitator/ui/components/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/facilitator/ui/components/card';
import { Input } from '@/facilitator/ui/components/input';
import { ModuleDisabledState } from '@/facilitator/app/components/states';
import { MeetingsDashboard } from '@/facilitator/meetings-ui';
import { Field, PageHeader } from '@/facilitator/app/components/field';

export function DashboardPage() {
  const { me, can } = useAuth();
  const firstName = me?.user.name.split(' ')[0] ?? '';
  return (
    <>
      <PageHeader
        title={`Welcome, ${firstName}`}
        description={`${me?.user.organization.name} · ${me ? ROLE_LABELS[me.user.role] : ''}`}
        actions={
          me?.modules.meetings && can('create', 'Meeting') ? (
            <Button asChild>
              <Link href="/facilitator/meetings/new">
                <CalendarPlus /> Schedule meeting
              </Link>
            </Button>
          ) : undefined
        }
      />
      {!me?.modules.meetings ? <ModuleDisabledState /> : <MeetingsDashboard />}
    </>
  );
}

const ProfileSchema = z.object({ name: z.string().trim().min(1).max(120), timezone: TimezoneSchema });

export function ProfilePage() {
  const { me, reload, mode, crmName } = useAuth();
  const fromCrm = mode === 'crm';
  const form = useForm<z.infer<typeof ProfileSchema>>({
    resolver: zodResolver(ProfileSchema),
    defaultValues: { name: me?.user.name ?? '', timezone: me?.user.timezone ?? 'UTC' },
  });
  useEffect(() => {
    if (me) form.reset({ name: me.user.name, timezone: me.user.timezone });
  }, [me, form]);

  const save = useMutation({
    mutationFn: (v: z.infer<typeof ProfileSchema>) => api.users.update(me!.user.id, v),
    onSuccess: async () => {
      await reload();
      toast.success('Profile saved');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  return (
    <>
      <PageHeader
        title="Profile"
        description={
          fromCrm
            ? `Your name, email and timezone come from ${crmName ?? 'the CRM'}. Change them there.`
            : 'Your name and timezone are used across meetings and emails.'
        }
      />
      <Card className="max-w-xl">
        <CardContent className="pt-6">
          <form onSubmit={form.handleSubmit((v) => save.mutate(v))} className="grid gap-4" noValidate>
            <Field id="email" label="Email">
              <Input id="email" value={me?.user.email ?? ''} disabled />
            </Field>
            <Field id="name" label="Name" error={form.formState.errors.name?.message}>
              <Input id="name" disabled={fromCrm} {...form.register('name')} />
            </Field>
            <Field id="timezone" label="Timezone" error={form.formState.errors.timezone?.message}>
              <select id="timezone" disabled={fromCrm} className="h-9 rounded-md border bg-transparent px-3 text-sm disabled:opacity-60" {...form.register('timezone')}>
                {timezones(me?.user.timezone).map((tz) => (
                  <option key={tz} value={tz}>
                    {tz}
                  </option>
                ))}
              </select>
            </Field>
            {!fromCrm && (
              <div>
                <Button type="submit" disabled={save.isPending}>
                  {save.isPending && <Loader2 className="animate-spin" />}
                  Save changes
                </Button>
              </div>
            )}
          </form>
        </CardContent>
      </Card>
      {me?.modules.meetings && <NotificationPrefsCard />}
    </>
  );
}

/** Per-user email preferences (P3-04). */
function NotificationPrefsCard() {
  const qc = useQueryClient();
  const prefs = useQuery({ queryKey: ['me', 'notification-prefs'], queryFn: api.me.notificationPrefs });
  const save = useMutation({
    mutationFn: (p: NotificationPrefDto) => api.me.updateNotificationPrefs({ prefs: [p] }),
    onSuccess: (data) => {
      qc.setQueryData(['me', 'notification-prefs'], data);
      toast.success('Email preferences saved');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });
  return (
    <Card className="mt-6 max-w-xl">
      <CardHeader>
        <CardTitle>Email notifications</CardTitle>
        <CardDescription>Choose which emails you get. Meeting details are always available in the app.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-1">
        {prefs.isPending ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : (
          prefs.data
            ?.map((p) => {
              const info = NOTIFICATION_TYPE_INFO[p.type];
              const id = `pref-${p.type}`;
              return (
                <div key={p.type} className="flex items-center justify-between gap-4 border-b py-3 last:border-0">
                  <label htmlFor={id} className="grid gap-0.5">
                    <span className="text-sm font-medium">{info.label}</span>
                    <span className="text-xs text-muted-foreground">{info.description}</span>
                  </label>
                  <Switch id={id} checked={p.email} disabled={save.isPending} onCheckedChange={(email) => save.mutate({ type: p.type, email })} />
                </div>
              );
            })
        )}
      </CardContent>
    </Card>
  );
}

export function NotFoundPage() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-3 text-center">
      <p className="text-5xl font-semibold text-muted-foreground">404</p>
      <p className="text-muted-foreground">This page doesn't exist.</p>
      <Button asChild variant="outline">
        <Link href="/facilitator/dashboard">Go to dashboard</Link>
      </Button>
    </div>
  );
}
