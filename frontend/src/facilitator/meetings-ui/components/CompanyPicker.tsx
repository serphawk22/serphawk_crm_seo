// Copied from the Facilitator repo (packages/meetings-ui/src/components/CompanyPicker.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useState } from 'react';
import { Building2, X } from 'lucide-react-fac';
import { useDirectorySearch } from '../hooks';
import { SearchCombobox, type ComboOption } from './SearchCombobox';

export interface PickedCompany {
  id: string;
  name: string;
}

/** Multi-select company picker with removable chips (`max` = 1 for single select). */
export function CompanyPicker({
  value,
  onChange,
  max = 10,
  disabled,
  ariaLabel = 'Companies',
  placeholder = 'Search companies',
}: {
  value: PickedCompany[];
  onChange: (v: PickedCompany[]) => void;
  max?: number;
  disabled?: boolean;
  ariaLabel?: string;
  placeholder?: string;
}) {
  const [text, setText] = useState('');
  const search = useDirectorySearch(text, ['companies']);
  const chosen = new Set(value.map((c) => c.id));
  const full = value.length >= max && max > 1;

  const options: ComboOption[] = (search.data?.companies ?? [])
    .filter((c) => !chosen.has(c.id))
    .map((c) => ({
      id: c.id,
      label: c.name,
      description: c.domain ?? undefined,
      onSelect: () => onChange(max === 1 ? [{ id: c.id, name: c.name }] : [...value, { id: c.id, name: c.name }]),
    }));

  return (
    <div className="grid gap-2">
      {!(max === 1 && value.length === 1) && (
        <SearchCombobox
          ariaLabel={ariaLabel}
          placeholder={full ? `Up to ${max} companies` : placeholder}
          value={text}
          onValueChange={setText}
          options={options}
          loading={search.isFetching}
          disabled={disabled || full}
        />
      )}
      {value.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {value.map((c) => (
            <span key={c.id} className="inline-flex items-center gap-1.5 rounded-full border bg-muted/50 py-1 pr-1 pl-2.5 text-sm">
              <Building2 className="size-3.5 text-muted-foreground" />
              {c.name}
              <button
                type="button"
                className="rounded-full p-0.5 hover:bg-muted-foreground/20 disabled:opacity-50"
                aria-label={`Remove ${c.name}`}
                disabled={disabled}
                onClick={() => onChange(value.filter((x) => x.id !== c.id))}
              >
                <X className="size-3.5" />
              </button>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
