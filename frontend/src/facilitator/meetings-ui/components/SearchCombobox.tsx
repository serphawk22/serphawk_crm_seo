/* eslint-disable react-hooks/immutability -- copied Facilitator code, linted in its own repo */
// Copied from the Facilitator repo (packages/meetings-ui/src/components/SearchCombobox.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useId, useState, type ReactNode } from 'react';
import { Loader2, Search } from 'lucide-react-fac';
import { Input } from '@/facilitator/ui/components/input';
import { Popover, PopoverAnchor, PopoverContent } from '@/facilitator/ui/components/popover';
import { cn } from '@/facilitator/ui/lib/utils';

export interface ComboOption {
  id: string;
  group?: string;
  label: ReactNode;
  description?: ReactNode;
  onSelect: () => void;
}

/**
 * Accessible typeahead: input + listbox in a popover. Arrow keys move, Enter picks,
 * Escape closes. Focus stays in the input while picking.
 */
export function SearchCombobox({
  value,
  onValueChange,
  options,
  placeholder,
  loading,
  emptyText = 'No matches',
  disabled,
  ariaLabel,
}: {
  value: string;
  onValueChange: (v: string) => void;
  options: ComboOption[];
  placeholder?: string;
  loading?: boolean;
  emptyText?: string;
  disabled?: boolean;
  ariaLabel: string;
}) {
  const listId = useId();
  const [focused, setFocused] = useState(false);
  const [active, setActive] = useState(0);
  const open = focused && value.trim().length > 0;

  const pick = (o: ComboOption | undefined) => {
    if (!o) return;
    o.onSelect();
    onValueChange('');
    setActive(0);
  };

  let lastGroup: string | undefined;

  return (
    <Popover open={open}>
      <PopoverAnchor asChild>
        <div className="relative">
          <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted-foreground" />
          <Input
            role="combobox"
            aria-label={ariaLabel}
            aria-expanded={open}
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={open && options[active] ? `${listId}-${active}` : undefined}
            className="pl-9"
            placeholder={placeholder}
            value={value}
            disabled={disabled}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            onChange={(e) => {
              onValueChange(e.target.value);
              setActive(0);
            }}
            onKeyDown={(e) => {
              if (!open) return;
              if (e.key === 'ArrowDown') {
                e.preventDefault();
                setActive((i) => Math.min(i + 1, options.length - 1));
              } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                setActive((i) => Math.max(i - 1, 0));
              } else if (e.key === 'Enter') {
                e.preventDefault();
                pick(options[active]);
              } else if (e.key === 'Escape') {
                onValueChange('');
              }
            }}
          />
          {loading && <Loader2 className="absolute top-2.5 right-3 size-4 animate-spin text-muted-foreground" />}
        </div>
      </PopoverAnchor>
      <PopoverContent
        className="w-(--radix-popover-trigger-width) max-h-80 overflow-y-auto p-1"
        onOpenAutoFocus={(e) => e.preventDefault()}
        onCloseAutoFocus={(e) => e.preventDefault()}
      >
        <ul id={listId} role="listbox" aria-label={ariaLabel}>
          {options.length === 0 && (
            <li className="px-3 py-2 text-sm text-muted-foreground">{loading ? 'Searching…' : emptyText}</li>
          )}
          {options.map((o, i) => {
            const header = o.group && o.group !== lastGroup ? o.group : null;
            lastGroup = o.group;
            return (
              <li key={o.id} role="presentation">
                {header && <p className="px-3 pt-2 pb-1 text-xs font-medium text-muted-foreground uppercase">{header}</p>}
                <div
                  id={`${listId}-${i}`}
                  role="option"
                  aria-selected={i === active}
                  className={cn(
                    'cursor-pointer rounded-md px-3 py-2 text-sm',
                    i === active ? 'bg-accent text-accent-foreground' : 'hover:bg-muted',
                  )}
                  onMouseEnter={() => setActive(i)}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => pick(o)}
                >
                  <div className="truncate font-medium">{o.label}</div>
                  {o.description && <div className="truncate text-xs text-muted-foreground">{o.description}</div>}
                </div>
              </li>
            );
          })}
        </ul>
      </PopoverContent>
    </Popover>
  );
}
