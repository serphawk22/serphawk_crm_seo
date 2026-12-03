/* eslint-disable react/no-unescaped-entities -- copied Facilitator code, linted in its own repo */
'use client';

// Copied from the Facilitator repo (apps/next/src/views/admin/SettingsPage.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useState } from 'react';
import { Controller, useFieldArray, useForm, useWatch, type Control, type UseFormRegister } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { z } from 'zod';
import { Loader2, Plus, Trash2 } from 'lucide-react-fac';
import { toast } from 'sonner';
import {
  LabeledOptionSchema,
  MEETING_PLATFORMS,
  NOTIFICATION_TYPES,
  NOTIFICATION_TYPE_INFO,
  OrgSettingsSchema,
  PLATFORM_LABELS,
  REMINDER_OFFSETS,
  type NotificationType,
  type OrgSettings,
} from '@/facilitator/shared';
import { useAuth } from '@/facilitator/crm/AuthProvider';
import { qk, useOrgSettings } from '@/facilitator/app/hooks/queries';
import { api, errorMessage } from '@/facilitator/crm/api';
import { Button } from '@/facilitator/ui/components/button';
import { Input } from '@/facilitator/ui/components/input';
import { Switch } from '@/facilitator/ui/components/switch';
import { Checkbox } from '@/facilitator/ui/components/checkbox';
import { Label } from '@/facilitator/ui/components/label';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/facilitator/ui/components/tabs';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/facilitator/ui/components/card';
import { ErrorState, TableSkeleton } from '@/facilitator/app/components/states';
import { Field, PageHeader } from '@/facilitator/app/components/field';

const FormSchema = OrgSettingsSchema.pick({
  defaultDurationMin: true,
  defaultReminderOffsets: true,
  joinWindowMinutes: true,
  aiEnabled: true,
  recordingEnabled: true,
  recordingRetentionDays: true,
  aiAutoSummarize: true,
  aiAutoApplyMinutes: true,
  syncCrmTasks: true,
  allowedPlatforms: true,
  disabledNotifications: true,
})
  .extend({
    defaultLocationType: z.enum(['ONLINE', 'IN_PERSON', 'PHONE']),
    meetingTypes: z.array(LabeledOptionSchema).max(30),
    outcomeOptions: z.array(LabeledOptionSchema).max(30),
  })
  .superRefine((v, ctx) => {
    for (const list of ['meetingTypes', 'outcomeOptions'] as const) {
      const keys = v[list].map((o) => o.key);
      keys.forEach((k, i) => keys.indexOf(k) !== i && ctx.addIssue({ code: 'custom', path: [list, i, 'label'], message: 'Duplicate name' }));
    }
  });
type FormValues = z.infer<typeof FormSchema>;

function toForm(s: OrgSettings): FormValues {
  return {
    defaultDurationMin: s.defaultDurationMin,
    defaultReminderOffsets: s.defaultReminderOffsets,
    defaultLocationType: s.defaultLocationType,
    joinWindowMinutes: s.joinWindowMinutes,
    aiEnabled: s.aiEnabled,
    recordingEnabled: s.recordingEnabled,
    recordingRetentionDays: s.recordingRetentionDays,
    aiAutoSummarize: s.aiAutoSummarize ?? true,
    aiAutoApplyMinutes: s.aiAutoApplyMinutes ?? true,
    syncCrmTasks: (s as any).syncCrmTasks ?? true,
    allowedPlatforms: s.allowedPlatforms,
    disabledNotifications: s.disabledNotifications ?? [],
    meetingTypes: s.meetingTypes,
    outcomeOptions: s.outcomeOptions,
  };
}

const keyOf = (label: string) =>
  label
    .trim()
    .toUpperCase()
    .replace(/[^A-Z0-9]+/g, '_')
    .replace(/^_|_$/g, '')
    .slice(0, 40) || 'OPTION';

function ToggleRow({ id, label, description, checked, onChange, disabled }: { id: string; label: string; description: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-6">
      <div className="space-y-0.5">
        <Label htmlFor={id}>{label}</Label>
        <p className="text-sm text-muted-foreground">{description}</p>
      </div>
      <Switch id={id} checked={checked} disabled={disabled} onCheckedChange={onChange} />
    </div>
  );
}

export function SettingsPage() {
  const settings = useOrgSettings();
  if (settings.isPending) return <TableSkeleton rows={6} />;
  if (settings.isError) return <ErrorState error={settings.error} onRetry={() => settings.refetch()} />;
  return <SettingsForm settings={settings.data} />;
}

/** Mounted only once data exists, so every input is controlled from the first render. */
function SettingsForm({ settings }: { settings: OrgSettings }) {
  const qc = useQueryClient();
  const { reload } = useAuth();
  const form = useForm<FormValues>({ resolver: zodResolver(FormSchema), defaultValues: toForm(settings) });

  const save = useMutation({
    mutationFn: async (v: FormValues) => {
      return api.org.updateSettings({
        defaultDurationMin: v.defaultDurationMin,
        defaultReminderOffsets: v.defaultReminderOffsets,
        defaultLocationType: v.defaultLocationType,
        joinWindowMinutes: v.joinWindowMinutes,
        aiEnabled: v.aiEnabled,
        recordingEnabled: v.recordingEnabled,
        recordingRetentionDays: v.recordingRetentionDays,
        aiAutoSummarize: v.aiAutoSummarize,
        aiAutoApplyMinutes: v.aiAutoApplyMinutes,
        syncCrmTasks: v.syncCrmTasks,
        allowedPlatforms: v.allowedPlatforms,
        disabledNotifications: v.disabledNotifications,
        meetingTypes: v.meetingTypes,
        outcomeOptions: v.outcomeOptions,
      });
    },
    onSuccess: async (data, values) => {
      qc.setQueryData(qk.settings, data);
      form.reset(values);
      await reload();
      toast.success('Settings saved');
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const { errors, isDirty } = form.formState;
  const { register, control } = form;
  const aiEnabled = useWatch({ control, name: 'aiEnabled' });
  const aiAutoSummarize = useWatch({ control, name: 'aiAutoSummarize' });

  return (
    <form onSubmit={form.handleSubmit((v) => save.mutate(v))} noValidate>
      <PageHeader
        title="Settings"
        description="Organization-wide configuration for the meetings module."
        actions={
          <Button type="submit" disabled={save.isPending || !isDirty}>
            {save.isPending && <Loader2 className="animate-spin" />}
            Save changes
          </Button>
        }
      />
      <Tabs defaultValue="meetings">
        <TabsList className="mb-4 flex-wrap">
          <TabsTrigger value="meetings">Meetings</TabsTrigger>
          <TabsTrigger value="notifications">Notifications</TabsTrigger>
          <TabsTrigger value="ai">AI &amp; recording</TabsTrigger>
        </TabsList>

        <TabsContent value="meetings" className="grid gap-6">
          <Card>
            <CardHeader>
              <CardTitle>Defaults</CardTitle>
              <CardDescription>Prefilled when someone schedules a meeting.</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-3">
              <Field id="defaultDurationMin" label="Duration (minutes)" error={errors.defaultDurationMin?.message}>
                <Input id="defaultDurationMin" type="number" min={5} max={1440} {...register('defaultDurationMin', { valueAsNumber: true })} />
              </Field>
              <Field id="defaultLocationType" label="Meeting type">
                <select id="defaultLocationType" className="h-9 rounded-md border bg-transparent px-3 text-sm" {...register('defaultLocationType')}>
                  <option value="ONLINE">Online</option>
                  <option value="IN_PERSON">In person</option>
                  <option value="PHONE">Phone call</option>
                </select>
              </Field>
              <Field id="joinWindowMinutes" label="Join opens (minutes before)" error={errors.joinWindowMinutes?.message}>
                <Input id="joinWindowMinutes" type="number" min={0} max={120} {...register('joinWindowMinutes', { valueAsNumber: true })} />
              </Field>
              <div className="grid gap-2 sm:col-span-3">
                <Label>Default reminders</Label>
                <Controller
                  control={control}
                  name="defaultReminderOffsets"
                  render={({ field }) => (
                    <div className="flex flex-wrap gap-4">
                      {REMINDER_OFFSETS.map((o) => (
                        <label key={o} className="flex items-center gap-2 text-sm">
                          <Checkbox
                            checked={field.value.includes(o)}
                            onCheckedChange={(v) => field.onChange(v ? [...field.value, o] : field.value.filter((x) => x !== o))}
                          />
                          {o === 60 ? '1 hour' : `${o} minutes`} before
                        </label>
                      ))}
                    </div>
                  )}
                />
              </div>
              <div className="grid gap-2 sm:col-span-3">
                <Label>Allowed meeting platforms</Label>
                <Controller
                  control={control}
                  name="allowedPlatforms"
                  render={({ field }) => (
                    <div className="flex flex-wrap gap-4">
                      {MEETING_PLATFORMS.map((p) => (
                        <label key={p} className="flex items-center gap-2 text-sm">
                          <Checkbox
                            checked={field.value.includes(p)}
                            onCheckedChange={(v) => field.onChange(v ? [...field.value, p] : field.value.filter((x) => x !== p))}
                          />
                          {PLATFORM_LABELS[p]}
                        </label>
                      ))}
                    </div>
                  )}
                />
                {errors.allowedPlatforms && <p className="text-sm text-destructive">Allow at least one platform.</p>}
              </div>
            </CardContent>
          </Card>
          <OptionsEditor title="Meeting types" description="Shown in the meeting form and on reports." name="meetingTypes" control={control} register={register} errors={errors.meetingTypes} />
          <OptionsEditor title="Outcome options" description="What a completed meeting led to. Colors show in the timeline." name="outcomeOptions" control={control} register={register} errors={errors.outcomeOptions} withColor />
        </TabsContent>

        <TabsContent value="notifications" className="grid gap-6">
          <Card>
            <CardHeader>
              <CardTitle>Emails for this organization</CardTitle>
              <CardDescription>Turn an email type off for everyone. People can also turn types off for themselves on their profile.</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-1">
              <Controller
                control={control}
                name="disabledNotifications"
                render={({ field }) => (
                  <>
                    {NOTIFICATION_TYPES.map((t: NotificationType) => (
                      <div key={t} className="border-b py-3 last:border-0">
                        <ToggleRow
                          id={`org-notif-${t}`}
                          label={NOTIFICATION_TYPE_INFO[t].label}
                          description={NOTIFICATION_TYPE_INFO[t].description}
                          checked={!field.value.includes(t)}
                          onChange={(on) => field.onChange(on ? field.value.filter((x) => x !== t) : [...field.value, t])}
                        />
                      </div>
                    ))}
                  </>
                )}
              />
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="ai" className="grid gap-6">
          <Card>
            <CardHeader>
              <CardTitle>AI &amp; recordings</CardTitle>
              <CardDescription>AI drafts are always reviewed by a person before anything is saved.</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-5">
              <Controller control={control} name="aiEnabled" render={({ field }) => <ToggleRow id="aiEnabled" label="AI summaries" description="Summaries, decisions and action items from notes and transcripts." checked={field.value} onChange={field.onChange} />} />
              <Controller
                control={control}
                name="recordingEnabled"
                render={({ field }) => <ToggleRow id="recordingEnabled" label="Recording uploads" description="Upload audio/video for transcription (requires consent each time)." checked={field.value} onChange={field.onChange} disabled={!aiEnabled} />}
              />
              <Controller
                control={control}
                name="aiAutoSummarize"
                render={({ field }) => (
                  <ToggleRow
                    id="aiAutoSummarize"
                    label="Summarize meetings automatically"
                    description="As soon as a recording is transcribed, or 30 minutes after a meeting that has notes but no recording."
                    checked={field.value}
                    onChange={field.onChange}
                    disabled={!aiEnabled}
                  />
                )}
              />
              <Controller
                control={control}
                name="aiAutoApplyMinutes"
                render={({ field }) => (
                  <ToggleRow
                    id="aiAutoApplyMinutes"
                    label="Fill in notes and minutes automatically"
                    description="Automatic summaries go straight into the minutes (and into the notes if they're empty), marked AI and editable. The owner gets an email to review. Tasks are still only created on confirmation."
                    checked={field.value}
                    onChange={field.onChange}
                    disabled={!aiEnabled || !aiAutoSummarize}
                  />
                )}
              />
              <Controller
                control={control}
                name="syncCrmTasks"
                render={({ field }) => (
                  <ToggleRow
                    id="syncCrmTasks"
                    label="Sync Facilitator tasks to CRM Task Sheet"
                    description="When enabled, any tasks created in the Facilitator (manually or confirmed from AI summaries) automatically appear in the main CRM Task Sheet."
                    checked={field.value}
                    onChange={field.onChange}
                  />
                )}
              />
              <Field id="recordingRetentionDays" label="Delete recordings after (days)" hint="Audio is deleted; transcripts and summaries are kept." error={errors.recordingRetentionDays?.message} className="max-w-xs">
                <Input id="recordingRetentionDays" type="number" min={1} max={3650} {...register('recordingRetentionDays', { valueAsNumber: true })} />
              </Field>
            </CardContent>
          </Card>
        </TabsContent>

      </Tabs>
    </form>
  );
}

function OptionsEditor({
  title,
  description,
  name,
  control,
  register,
  errors,
  withColor,
}: {
  title: string;
  description: string;
  name: 'meetingTypes' | 'outcomeOptions';
  control: Control<FormValues>;
  register: UseFormRegister<FormValues>;
  errors?: { label?: { message?: string } }[] | { message?: string };
  withColor?: boolean;
}) {
  const { fields, append, remove, update } = useFieldArray({ control, name });
  const [label, setLabel] = useState('');
  const rowErrors = Array.isArray(errors) ? errors : [];
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-2">
        {fields.map((f, i) => (
          <div key={f.id} className="flex items-center gap-2">
            {withColor && <input type="color" aria-label={`${f.label} color`} className="size-9 shrink-0 cursor-pointer rounded border bg-transparent" {...register(`${name}.${i}.color` as const)} />}
            <Input
              aria-label={`${title} name ${i + 1}`}
              {...register(`${name}.${i}.label` as const, {
                // Keys are stored on meetings; keep existing keys stable, derive keys for new rows.
                onBlur: (e) => !f.key && update(i, { ...f, label: e.target.value, key: keyOf(e.target.value) }),
              })}
            />
            <code className="hidden shrink-0 text-xs text-muted-foreground sm:block">{f.key}</code>
            <Button type="button" variant="ghost" size="icon" aria-label={`Remove ${f.label}`} onClick={() => remove(i)}>
              <Trash2 className="size-4" />
            </Button>
            {rowErrors[i]?.label?.message && <span className="text-xs text-destructive">{rowErrors[i]?.label?.message}</span>}
          </div>
        ))}
        <div className="flex gap-2">
          <Input aria-label={`New ${title.toLowerCase()}`} placeholder="Add an option" value={label} onChange={(e) => setLabel(e.target.value)} />
          <Button
            type="button"
            variant="outline"
            disabled={!label.trim()}
            onClick={() => {
              append({ key: keyOf(label), label: label.trim(), ...(withColor ? { color: '#64748b' } : {}) });
              setLabel('');
            }}
          >
            <Plus /> Add
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">Removing an option keeps it on past meetings; it just can't be picked anymore.</p>
      </CardContent>
    </Card>
  );
}
