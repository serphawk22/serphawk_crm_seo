// Copied from the Facilitator repo (apps/next/src/lib/format.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
export function formatDateTime(iso: string, timeZone?: string) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
    timeZone,
  }).format(new Date(iso));
}

export function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join('');
}

/**
 * IANA timezones for pickers. Browsers omit UTC and may use legacy aliases
 * (Chromium lists "Asia/Calcutta", not "Asia/Kolkata"), so always include UTC and
 * the currently selected values, or the <select> renders blank.
 */
export function timezones(...ensure: (string | undefined)[]): string[] {
  const intl = Intl as unknown as { supportedValuesOf?: (key: string) => string[] };
  const base = intl.supportedValuesOf?.('timeZone') ?? ['Asia/Kolkata', 'America/New_York', 'Europe/London'];
  const extra = ['UTC', ...ensure.filter((v): v is string => !!v)];
  return [...new Set([...extra, ...base])].sort((a, b) => (a === 'UTC' ? -1 : b === 'UTC' ? 1 : a.localeCompare(b)));
}
