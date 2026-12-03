// Copied from the Facilitator repo (packages/shared/src/time.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
/**
 * Dependency-free timezone helpers (Intl-based), shared by API and web.
 * Meetings are stored as UTC instants + an IANA timezone; forms edit wall-clock
 * date/time in that timezone.
 */

export interface ZonedParts {
  /** YYYY-MM-DD */
  date: string;
  /** HH:mm (24h) */
  time: string;
}

const dtfCache = new Map<string, Intl.DateTimeFormat>();

function formatter(timeZone: string): Intl.DateTimeFormat {
  let f = dtfCache.get(timeZone);
  if (!f) {
    f = new Intl.DateTimeFormat('en-US', {
      timeZone,
      hourCycle: 'h23',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    });
    dtfCache.set(timeZone, f);
  }
  return f;
}

function partsOf(instant: Date, timeZone: string) {
  const out: Record<string, number> = {};
  for (const p of formatter(timeZone).formatToParts(instant)) {
    if (p.type !== 'literal') out[p.type] = Number(p.value);
  }
  return out as { year: number; month: number; day: number; hour: number; minute: number; second: number };
}

/** Offset (ms) of `timeZone` from UTC at the given instant. */
export function tzOffsetMs(instant: Date, timeZone: string): number {
  const p = partsOf(instant, timeZone);
  const asUtc = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second);
  return asUtc - Math.floor(instant.getTime() / 1000) * 1000;
}

/**
 * Converts a wall-clock date/time in `timeZone` to a UTC Date.
 * Nonexistent local times (DST spring-forward gap) resolve forward; ambiguous
 * times (fall-back overlap) resolve to the earlier instant.
 */
export function zonedTimeToUtc(date: string, time: string, timeZone: string): Date {
  const [y, mo, d] = date.split('-').map(Number) as [number, number, number];
  const [h, mi] = time.split(':').map(Number) as [number, number];
  const wallAsUtc = Date.UTC(y, mo - 1, d, h, mi);
  const wanted = `${date} ${time.slice(0, 5)}`;
  // Offsets in effect ~a day either side cover any DST transition around this wall time.
  const offsets = new Set([
    tzOffsetMs(new Date(wallAsUtc - 86_400_000), timeZone),
    tzOffsetMs(new Date(wallAsUtc), timeZone),
    tzOffsetMs(new Date(wallAsUtc + 86_400_000), timeZone),
  ]);
  const candidates = [...offsets].map((off) => wallAsUtc - off).sort((a, b) => a - b);
  const matching = candidates.filter((c) => {
    const p = utcToZonedParts(new Date(c), timeZone);
    return `${p.date} ${p.time}` === wanted;
  });
  // Ambiguous (fall-back) ⇒ earliest match; nonexistent (spring-forward gap) ⇒ latest candidate.
  return new Date(matching.length ? matching[0]! : candidates[candidates.length - 1]!);
}

/** Wall-clock date/time of a UTC instant in `timeZone`. */
export function utcToZonedParts(instant: Date | string, timeZone: string): ZonedParts {
  const p = partsOf(typeof instant === 'string' ? new Date(instant) : instant, timeZone);
  const pad = (n: number) => String(n).padStart(2, '0');
  return { date: `${p.year}-${pad(p.month)}-${pad(p.day)}`, time: `${pad(p.hour)}:${pad(p.minute)}` };
}

/** Calendar arithmetic on a YYYY-MM-DD date string (no timezone involved). */
export function addDays(date: string, days: number): string {
  const [y, m, d] = date.split('-').map(Number) as [number, number, number];
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10);
}

/** ISO weekday of a YYYY-MM-DD date: 1 = Monday … 7 = Sunday. */
export function isoWeekday(date: string): number {
  const [y, m, d] = date.split('-').map(Number) as [number, number, number];
  return new Date(Date.UTC(y, m - 1, d)).getUTCDay() || 7;
}

/** UTC instant of local midnight starting the day that contains `instant` in `timeZone`. */
export function startOfZonedDay(instant: Date, timeZone: string): Date {
  return zonedTimeToUtc(utcToZonedParts(instant, timeZone).date, '00:00', timeZone);
}

/**
 * [start, end) UTC bounds of the local week containing `instant` (weeks start on Monday).
 * DST-safe: both bounds are local midnights, so a week can be 167 or 169 hours long.
 */
export function zonedWeekRange(instant: Date, timeZone: string): { start: Date; end: Date } {
  const today = utcToZonedParts(instant, timeZone).date;
  const monday = addDays(today, 1 - isoWeekday(today));
  return {
    start: zonedTimeToUtc(monday, '00:00', timeZone),
    end: zonedTimeToUtc(addDays(monday, 7), '00:00', timeZone),
  };
}

export function addMinutes(instant: Date, minutes: number): Date {
  return new Date(instant.getTime() + minutes * 60_000);
}

/**
 * IANA timezones for pickers. Browsers omit UTC and may use legacy aliases
 * (Chromium lists "Asia/Calcutta", not "Asia/Kolkata"), so always include UTC and
 * the given values, or a <select> bound to them renders blank.
 */
export function listTimezones(...ensure: (string | null | undefined)[]): string[] {
  const intl = Intl as unknown as { supportedValuesOf?: (key: string) => string[] };
  const base = intl.supportedValuesOf?.('timeZone') ?? ['Asia/Kolkata', 'America/New_York', 'Europe/London'];
  const extra = ['UTC', ...ensure.filter((v): v is string => !!v)];
  return [...new Set([...extra, ...base])].sort((a, b) => (a === 'UTC' ? -1 : b === 'UTC' ? 1 : a.localeCompare(b)));
}
