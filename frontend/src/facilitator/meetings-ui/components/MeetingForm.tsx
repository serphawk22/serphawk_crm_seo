/* eslint-disable react-hooks/incompatible-library, react/no-unescaped-entities -- copied Facilitator code, linted in its own repo */
// Copied from the Facilitator repo (packages/meetings-ui/src/components/MeetingForm.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useMemo, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { z } from 'zod';
import { Bell, CheckCircle2, Globe, Loader2, MapPin, Phone, RefreshCw } from 'lucide-react-fac';
import { toast } from 'sonner';
import { ApiError } from '@/facilitator/sdk';
import {
  LOCATION_TYPE_LABELS,
  PLATFORM_LABELS,
  REMINDER_OFFSETS,
  listTimezones,
  utcToZonedParts,
  validateMeetingLink,
  zonedTimeToUtc,
  type LocationType,
  type MeetingDto,
  type MeetingWarning,
} from '@/facilitator/shared';
import { Alert, AlertDescription, AlertTitle } from '@/facilitator/ui/components/alert';
import { Button } from '@/facilitator/ui/components/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/facilitator/ui/components/card';
import { Input } from '@/facilitator/ui/components/input';
import { Textarea } from '@/facilitator/ui/components/textarea';
import { Field } from '@/facilitator/ui/blocks/field';
import { cn } from '@/facilitator/ui/lib/utils';
import { useFacilitator } from '../provider';
import { meetingKeys, useActiveUsers, useMeetingCache, useOrgSettings } from '../hooks';
import { durationLabel } from '../lib/format';
import { CompanyPicker, type PickedCompany } from './CompanyPicker';
import { PeoplePicker, fromParticipantDto, toParticipantInput, type FormParticipant } from './PeoplePicker';

const DURATIONS = [15, 30, 45, 60, 90, 120];
const LOCATION_ICONS: Record<LocationType, typeof Globe> = { ONLINE: Globe, IN_PERSON: MapPin, PHONE: Phone };
const selectClass = 'h-9 w-full rounded-md border bg-transparent px-3 text-sm disabled:opacity-50';

const FormSchema = z
  .object({
    title: z.string().trim().min(1, 'Title is required').max(200),
    meetingType: z.string(),
    date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, 'Pick a date'),
    time: z.string().regex(/^\d{2}:\d{2}$/, 'Pick a time'),
    durationMin: z.number({ message: 'Enter a duration' }).int().min(5, 'At least 5 minutes').max(1440, 'At most 24 hours'),
    timezone: z.string().min(1),
    ownerId: z.string().min(1),
    locationType: z.enum(['ONLINE', 'IN_PERSON', 'PHONE']),
    meetingUrl: z.string().max(2048),
    location: z.string().max(500),
    description: z.string().max(5000),
    reminderOffsets: z.array(z.number()),
  })
  .superRefine((v, ctx) => {
    if (v.locationType === 'ONLINE' && v.meetingUrl.trim()) {
      const r = validateMeetingLink(v.meetingUrl);
      if (!r.ok) ctx.addIssue({ code: 'custom', path: ['meetingUrl'], message: r.error });
    }
  });
type FormValues = z.infer<typeof FormSchema>;

function nextHalfHour(tz: string) {
  const d = new Date(Math.ceil(Date.now() / 1_800_000) * 1_800_000);
  return utcToZonedParts(d, tz);
}

export interface MeetingFormProps {
  /** Existing meeting ⇒ edit mode. */
  meeting?: MeetingDto;
  prefill?: {
    companies?: PickedCompany[];
    participants?: FormParticipant[];
    /** ISO instant, e.g. from a calendar slot. Shown in the user's timezone. */
    startAt?: string;
    durationMin?: number;
  };
  onSaved: (meeting: MeetingDto, warnings: MeetingWarning[]) => void;
  onCancel: () => void;
}

export function MeetingForm({ meeting, prefill, onSaved, onCancel }: MeetingFormProps) {
  const { client, currentUser } = useFacilitator();
  const settings = useOrgSettings();
  const canAssign = currentUser.role === 'ORG_ADMIN' || currentUser.role === 'MANAGER';
  const users = useActiveUsers(canAssign);
  const cache = useMeetingCache();
  const qc = useQueryClient();
  const isEdit = !!meeting;
  const scheduleLocked = isEdit && meeting.status !== 'SCHEDULED';

  const defaults = useMemo<FormValues>(() => {
    if (meeting) {
      const parts = utcToZonedParts(meeting.startAt, meeting.timezone);
      return {
        title: meeting.title,
        meetingType: meeting.meetingType ?? '',
        date: parts.date,
        time: parts.time,
        durationMin: meeting.durationMin,
        timezone: meeting.timezone,
        ownerId: meeting.owner.id,
        locationType: meeting.locationType,
        meetingUrl: meeting.meetingUrl ?? '',
        location: meeting.location ?? '',
        description: meeting.description ?? '',
        reminderOffsets: meeting.reminderOffsets,
      };
    }
    const tz = currentUser.timezone || 'UTC';
    const start = prefill?.startAt ? utcToZonedParts(prefill.startAt, tz) : nextHalfHour(tz);
    return {
      title: '',
      meetingType: '',
      date: start.date,
      time: start.time,
      durationMin: prefill?.durationMin ?? settings.data?.defaultDurationMin ?? 30,
      timezone: tz,
      ownerId: currentUser.id,
      locationType: (settings.data?.defaultLocationType as LocationType) ?? 'ONLINE',
      meetingUrl: '',
      location: '',
      description: '',
      reminderOffsets: settings.data?.defaultReminderOffsets ?? [15],
    };
  }, [meeting, currentUser, settings.data, prefill?.startAt, prefill?.durationMin]);

  const form = useForm<FormValues>({ resolver: zodResolver(FormSchema), values: defaults, resetOptions: { keepDirtyValues: true } });
  const [companies, setCompanies] = useState<PickedCompany[]>(meeting?.companies ?? prefill?.companies ?? []);
  const [people, setPeople] = useState<FormParticipant[]>(
    meeting ? meeting.participants.filter((p) => p.role !== 'ORGANIZER').map(fromParticipantDto) : (prefill?.participants ?? []),
  );
  const [conflict, setConflict] = useState(false);
  const [rootError, setRootError] = useState<string | null>(null);

  const locationType = form.watch('locationType');
  const meetingUrl = form.watch('meetingUrl');
  const ownerId = form.watch('ownerId');
  const durationMin = form.watch('durationMin');
  const timezone = form.watch('timezone');
  const reminderOffsets = form.watch('reminderOffsets');
  const link = meetingUrl.trim() ? validateMeetingLink(meetingUrl) : null;

  const ownerOptions = useMemo(() => {
    const all = users.data ?? [];
    const visible = currentUser.role === 'MANAGER' ? all.filter((u) => u.id === currentUser.id || (currentUser.teamId && u.teamId === currentUser.teamId)) : all;
    const list = visible.map((u) => ({ id: u.id, name: u.name }));
    if (meeting && !list.some((u) => u.id === meeting.owner.id)) list.unshift({ id: meeting.owner.id, name: meeting.owner.name });
    if (!list.some((u) => u.id === currentUser.id)) list.unshift({ id: currentUser.id, name: currentUser.name });
    return list;
  }, [users.data, currentUser, meeting]);

  const save = useMutation({
    mutationFn: async (v: FormValues) => {
      const shared = {
        title: v.title,
        description: v.description.trim() || null,
        meetingType: v.meetingType || null,
        companyIds: companies.map((c) => c.id),
      };
      if (scheduleLocked) return client.meetings.update(meeting!.id, { ...shared, version: meeting!.version });
      const schedule = {
        ...shared,
        startAt: zonedTimeToUtc(v.date, v.time, v.timezone).toISOString(),
        durationMin: v.durationMin,
        timezone: v.timezone,
        locationType: v.locationType,
        location: v.locationType === 'ONLINE' ? null : v.location.trim() || null,
        meetingUrl: v.locationType === 'ONLINE' ? v.meetingUrl.trim() || null : null,
        platform: null,
        ownerId: v.ownerId,
        participants: people.map(toParticipantInput),
        reminderOffsets: v.reminderOffsets as (15 | 30 | 60)[],
      };
      return isEdit
        ? client.meetings.update(meeting!.id, { ...schedule, version: meeting!.version })
        : client.meetings.create(schedule);
    },
    onSuccess: ({ meeting: saved, warnings }) => {
      cache.put(saved);
      for (const w of warnings) toast.warning(w.message);
      toast.success(isEdit ? 'Meeting updated' : 'Meeting scheduled');
      onSaved(saved, warnings);
    },
    onError: (e) => {
      setRootError(null);
      if (e instanceof ApiError && e.code === 'VERSION_CONFLICT') return setConflict(true);
      if (e instanceof ApiError && Array.isArray(e.details)) {
        let mapped = false;
        for (const d of e.details as { path?: string; message?: string }[]) {
          const field = d.path === 'startAt' ? 'date' : d.path;
          if (field && field in defaults) {
            form.setError(field as keyof FormValues, { message: d.message });
            mapped = true;
          }
        }
        if (mapped) return;
      }
      setRootError(e instanceof Error ? e.message : 'Could not save the meeting');
    },
  });

  const reloadLatest = async () => {
    if (!meeting) return;
    await qc.invalidateQueries({ queryKey: meetingKeys.detail(meeting.id) });
    setConflict(false);
  };

  const { errors } = form.formState;
  const durations = DURATIONS.includes(durationMin) ? DURATIONS : [...DURATIONS, durationMin].sort((a, b) => a - b);
  const allowed = settings.data?.allowedPlatforms;

  return (
    <form onSubmit={form.handleSubmit((v) => save.mutate(v))} noValidate className="grid gap-6">
      {conflict && (
        <Alert variant="destructive">
          <AlertTitle>Someone else changed this meeting</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center gap-3">
            Your changes weren't saved. Load the latest version, then re-apply your edits.
            <Button type="button" size="sm" variant="outline" onClick={reloadLatest}>
              <RefreshCw /> Load latest
            </Button>
          </AlertDescription>
        </Alert>
      )}
      {rootError && (
        <Alert variant="destructive">
          <AlertDescription>{rootError}</AlertDescription>
        </Alert>
      )}
      {scheduleLocked && (
        <Alert>
          <AlertDescription>
            This meeting is {meeting.status.toLowerCase()}. You can still edit its title, type, description and companies;
            {meeting.status === 'CANCELLED' ? ' reinstate it to reschedule.' : ' undo completion to reschedule.'}
          </AlertDescription>
        </Alert>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Details</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-3">
          <Field id="title" label="Title" error={errors.title?.message} className="sm:col-span-2">
            <Input id="title" autoFocus={!isEdit} placeholder="e.g. Discovery call with Northwind" {...form.register('title')} />
          </Field>
          <Field id="meetingType" label="Type">
            <select id="meetingType" className={selectClass} {...form.register('meetingType')}>
              <option value="">—</option>
              {settings.data?.meetingTypes.map((t) => (
                <option key={t.key} value={t.key}>
                  {t.label}
                </option>
              ))}
            </select>
          </Field>
          <Field id="description" label="Agenda / description" error={errors.description?.message} className="sm:col-span-3">
            <Textarea id="description" rows={3} placeholder="What do you want to cover?" {...form.register('description')} />
          </Field>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>When</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-4">
          <Field id="date" label="Date" error={errors.date?.message}>
            <Input id="date" type="date" disabled={scheduleLocked} {...form.register('date')} />
          </Field>
          <Field id="time" label="Start time" error={errors.time?.message}>
            <Input id="time" type="time" step={300} disabled={scheduleLocked} {...form.register('time')} />
          </Field>
          <Field id="durationMin" label="Duration" error={errors.durationMin?.message}>
            <select
              id="durationMin"
              className={selectClass}
              disabled={scheduleLocked}
              {...form.register('durationMin', { valueAsNumber: true })}
            >
              {durations.map((d) => (
                <option key={d} value={d}>
                  {durationLabel(d)}
                </option>
              ))}
            </select>
          </Field>
          <Field id="timezone" label="Timezone">
            <select id="timezone" className={selectClass} disabled={scheduleLocked} {...form.register('timezone')}>
              {listTimezones(timezone, currentUser.timezone).map((tz) => (
                <option key={tz} value={tz}>
                  {tz}
                </option>
              ))}
            </select>
          </Field>
          <div className="grid gap-2 sm:col-span-2">
            <span className="flex items-center gap-1.5 text-sm font-medium">
              <Bell className="size-4" /> Email reminders
            </span>
            <div role="group" aria-label="Email reminders" className="flex flex-wrap gap-2">
              {REMINDER_OFFSETS.map((o) => {
                const on = reminderOffsets.includes(o);
                return (
                  <button
                    key={o}
                    type="button"
                    aria-pressed={on}
                    disabled={scheduleLocked}
                    onClick={() =>
                      form.setValue('reminderOffsets', on ? reminderOffsets.filter((x) => x !== o) : [...reminderOffsets, o], { shouldDirty: true })
                    }
                    className={cn(
                      'rounded-md border px-3 py-1.5 text-sm transition-colors disabled:opacity-50',
                      on ? 'border-primary bg-primary/10 font-medium text-primary' : 'text-muted-foreground hover:text-foreground',
                    )}
                  >
                    {o === 60 ? '1 hour' : `${o} min`} before
                  </button>
                );
              })}
            </div>
            <p className="text-xs text-muted-foreground">
              {reminderOffsets.length ? "Sent to everyone invited who hasn't declined." : 'No reminder emails for this meeting.'}
            </p>
          </div>
          <Field id="ownerId" label="Assigned to" className="sm:col-span-2" hint={!canAssign ? 'Meetings you schedule are assigned to you.' : undefined}>
            <select id="ownerId" className={selectClass} disabled={scheduleLocked || !canAssign} {...form.register('ownerId')}>
              {ownerOptions.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.id === currentUser.id ? `${u.name} (you)` : u.name}
                </option>
              ))}
            </select>
          </Field>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Where</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4">
          <div role="radiogroup" aria-label="Location type" className="inline-flex w-fit rounded-lg border p-1">
            {(['ONLINE', 'IN_PERSON', 'PHONE'] as const).map((lt) => {
              const Icon = LOCATION_ICONS[lt];
              const active = locationType === lt;
              return (
                <button
                  key={lt}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  disabled={scheduleLocked}
                  onClick={() => form.setValue('locationType', lt, { shouldDirty: true })}
                  className={cn(
                    'inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm transition-colors disabled:opacity-50',
                    active ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground',
                  )}
                >
                  <Icon className="size-4" /> {LOCATION_TYPE_LABELS[lt]}
                </button>
              );
            })}
          </div>

          {locationType === 'ONLINE' ? (
            <Field
              id="meetingUrl"
              label="Meeting link"
              error={errors.meetingUrl?.message}
              hint={
                link?.ok ? (
                  <span className="inline-flex items-center gap-1 text-emerald-700">
                    <CheckCircle2 className="size-3.5" /> {PLATFORM_LABELS[link.platform]} link
                    {allowed && !allowed.includes(link.platform) && (
                      <span className="text-destructive"> — not enabled for your organization</span>
                    )}
                  </span>
                ) : (
                  'Paste a Google Meet, Zoom, Teams or other https link. You can add it later.'
                )
              }
            >
              <Input
                id="meetingUrl"
                inputMode="url"
                placeholder="https://meet.google.com/abc-defg-hij"
                disabled={scheduleLocked}
                aria-invalid={!!errors.meetingUrl}
                {...form.register('meetingUrl')}
              />
            </Field>
          ) : (
            <Field
              id="location"
              label={locationType === 'PHONE' ? 'Phone number / dial-in' : 'Address'}
              error={errors.location?.message}
            >
              <Input
                id="location"
                placeholder={locationType === 'PHONE' ? '+91 80 1234 5678' : 'Office, street, city'}
                disabled={scheduleLocked}
                {...form.register('location')}
              />
            </Field>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Who</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-5">
          <Field id="companies" label="Companies">
            <CompanyPicker value={companies} onChange={setCompanies} />
          </Field>
          <Field id="participants" label="Participants" hint="The person the meeting is assigned to is added as organizer automatically.">
            <PeoplePicker value={people} onChange={setPeople} excludeUserIds={[ownerId]} disabled={scheduleLocked} />
          </Field>
        </CardContent>
      </Card>

      <div className="sticky bottom-0 z-20 -mx-1 rounded-t-xl border-t bg-background/95 backdrop-blur">
        <div className="flex items-center justify-end gap-2 px-1 py-3">
          <Button type="button" variant="outline" onClick={onCancel}>
            Cancel
          </Button>
          <Button type="submit" disabled={save.isPending || conflict}>
            {save.isPending && <Loader2 className="animate-spin" />}
            {isEdit ? 'Save changes' : 'Schedule meeting'}
          </Button>
        </div>
      </div>
    </form>
  );
}
