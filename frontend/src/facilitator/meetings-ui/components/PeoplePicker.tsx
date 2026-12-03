// Copied from the Facilitator repo (packages/meetings-ui/src/components/PeoplePicker.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useState } from 'react';
import { Building2, Mail, User, X } from 'lucide-react-fac';
import { z } from 'zod';
import type { ParticipantDto, ParticipantInput } from '@/facilitator/shared';
import { Button } from '@/facilitator/ui/components/button';
import { Checkbox } from '@/facilitator/ui/components/checkbox';
import { Input } from '@/facilitator/ui/components/input';
import { useDirectorySearch } from '../hooks';
import { initials } from '../lib/format';
import { SearchCombobox, type ComboOption } from './SearchCombobox';

type Role = 'REQUIRED' | 'OPTIONAL';

export type FormParticipant =
  | { key: string; kind: 'USER'; userId: string; name: string; detail: string; role: Role }
  | { key: string; kind: 'CONTACT'; contactId: string; name: string; detail: string; role: Role }
  | { key: string; kind: 'GUEST'; email: string; name: string; detail: string; role: Role; saveAsContact: boolean };

const isEmail = (v: string) => z.email().safeParse(v.trim()).success;

export function toParticipantInput(p: FormParticipant): ParticipantInput {
  if (p.kind === 'USER') return { kind: 'USER', userId: p.userId, role: p.role };
  if (p.kind === 'CONTACT') return { kind: 'CONTACT', contactId: p.contactId, role: p.role };
  return { kind: 'GUEST', email: p.email, name: p.name.trim() || p.email, role: p.role, saveAsContact: p.saveAsContact };
}

/** Existing (non-organizer) participants → form rows. */
export function fromParticipantDto(p: ParticipantDto): FormParticipant {
  const role: Role = p.role === 'OPTIONAL' ? 'OPTIONAL' : 'REQUIRED';
  if (p.userId) return { key: `u:${p.userId}`, kind: 'USER', userId: p.userId, name: p.name, detail: p.email ?? '', role };
  if (p.contactId) {
    return { key: `c:${p.contactId}`, kind: 'CONTACT', contactId: p.contactId, name: p.name, detail: [p.email, p.company?.name].filter(Boolean).join(' · '), role };
  }
  return { key: `e:${p.email}`, kind: 'GUEST', email: p.email ?? '', name: p.name, detail: p.email ?? '', role, saveAsContact: false };
}

/**
 * Pick internal users, CRM contacts, or invite a guest by email.
 * `excludeUserIds` hides people who can't be added (e.g. the organizer).
 */
export function PeoplePicker({
  value,
  onChange,
  excludeUserIds = [],
  disabled,
  allowSaveAsContact = true,
}: {
  value: FormParticipant[];
  onChange: (v: FormParticipant[]) => void;
  excludeUserIds?: string[];
  disabled?: boolean;
  allowSaveAsContact?: boolean;
}) {
  const [text, setText] = useState('');
  const search = useDirectorySearch(text, ['users', 'contacts']);
  const taken = new Set(value.map((p) => p.key));
  const add = (p: FormParticipant) => {
    if (!taken.has(p.key)) onChange([...value, p]);
  };

  const options: ComboOption[] = [];
  for (const u of search.data?.users ?? []) {
    if (excludeUserIds.includes(u.id) || taken.has(`u:${u.id}`)) continue;
    options.push({
      id: `u:${u.id}`,
      group: 'Team',
      label: u.name,
      description: u.email,
      onSelect: () => add({ key: `u:${u.id}`, kind: 'USER', userId: u.id, name: u.name, detail: u.email, role: 'REQUIRED' }),
    });
  }
  for (const c of search.data?.contacts ?? []) {
    if (taken.has(`c:${c.id}`) || (c.email && taken.has(`e:${c.email}`))) continue;
    const detail = [c.email, c.company?.name].filter(Boolean).join(' · ');
    options.push({
      id: `c:${c.id}`,
      group: 'Contacts',
      label: c.name,
      description: detail || 'No email — will be linked but not invited',
      onSelect: () => add({ key: `c:${c.id}`, kind: 'CONTACT', contactId: c.id, name: c.name, detail, role: 'REQUIRED' }),
    });
  }
  const typed = text.trim().toLowerCase();
  const knownEmails = new Set([
    ...(search.data?.users ?? []).map((u) => u.email.toLowerCase()),
    ...(search.data?.contacts ?? []).map((c) => c.email?.toLowerCase()),
  ]);
  if (isEmail(typed) && !knownEmails.has(typed) && !taken.has(`e:${typed}`)) {
    options.push({
      id: `e:${typed}`,
      group: 'Guest',
      label: `Invite ${typed}`,
      description: 'Not in your CRM yet',
      onSelect: () =>
        add({ key: `e:${typed}`, kind: 'GUEST', email: typed, name: '', detail: typed, role: 'REQUIRED', saveAsContact: true }),
    });
  }

  const update = (key: string, patch: Partial<FormParticipant>) =>
    onChange(value.map((p) => (p.key === key ? ({ ...p, ...patch } as FormParticipant) : p)));

  return (
    <div className="grid gap-3">
      <SearchCombobox
        ariaLabel="Add participants"
        placeholder="Search teammates or contacts, or type an email"
        value={text}
        onValueChange={setText}
        options={options}
        loading={search.isFetching}
        emptyText="No matches — type a full email to invite a guest"
        disabled={disabled}
      />
      {value.length > 0 && (
        <ul className="divide-y rounded-lg border">
          {value.map((p) => (
            <li key={p.key} className="flex flex-wrap items-center gap-3 px-3 py-2">
              <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-medium">
                {p.kind === 'GUEST' && !p.name ? <Mail className="size-4" /> : initials(p.name || p.detail)}
              </span>
              <div className="min-w-0 flex-1">
                {p.kind === 'GUEST' ? (
                  <Input
                    aria-label={`Name for ${p.email}`}
                    placeholder="Guest name"
                    className="h-8"
                    value={p.name}
                    disabled={disabled}
                    onChange={(e) => update(p.key, { name: e.target.value })}
                  />
                ) : (
                  <p className="truncate text-sm font-medium">{p.name}</p>
                )}
                <p className="flex items-center gap-1 truncate text-xs text-muted-foreground">
                  {p.kind === 'USER' ? <User className="size-3" /> : p.kind === 'CONTACT' ? <Building2 className="size-3" /> : <Mail className="size-3" />}
                  {p.kind === 'USER' ? 'Teammate' : p.kind === 'CONTACT' ? 'Contact' : 'Guest'}
                  {p.detail && ` · ${p.detail}`}
                </p>
                {p.kind === 'GUEST' && allowSaveAsContact && (
                  <label className="mt-1 flex items-center gap-2 text-xs text-muted-foreground">
                    <Checkbox
                      checked={p.saveAsContact}
                      disabled={disabled}
                      onCheckedChange={(v) => update(p.key, { saveAsContact: v === true })}
                    />
                    Save as CRM contact
                  </label>
                )}
              </div>
              <select
                aria-label={`Role for ${p.name || p.detail}`}
                className="h-8 rounded-md border bg-transparent px-2 text-xs"
                value={p.role}
                disabled={disabled}
                onChange={(e) => update(p.key, { role: e.target.value as Role })}
              >
                <option value="REQUIRED">Required</option>
                <option value="OPTIONAL">Optional</option>
              </select>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label={`Remove ${p.name || p.detail}`}
                disabled={disabled}
                onClick={() => onChange(value.filter((x) => x.key !== p.key))}
              >
                <X />
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
