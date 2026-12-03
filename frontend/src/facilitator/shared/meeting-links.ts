// Copied from the Facilitator repo (packages/shared/src/meeting-links.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
/**
 * Meeting-link detection and validation (Ticket 4). Shared by API and web so the
 * form shows exactly the errors the API would return. No network calls (no SSRF).
 */

export const PLATFORMS = ['GOOGLE_MEET', 'ZOOM', 'TEAMS', 'CUSTOM'] as const;
export type MeetingPlatform = (typeof PLATFORMS)[number];

export const PLATFORM_LABELS: Record<MeetingPlatform, string> = {
  GOOGLE_MEET: 'Google Meet',
  ZOOM: 'Zoom',
  TEAMS: 'Microsoft Teams',
  CUSTOM: 'Custom link',
};

export type LinkValidation =
  | { ok: true; platform: MeetingPlatform; url: string; meetingId: string | null; passcode: string | null }
  | { ok: false; error: string };

const MAX_URL_LENGTH = 2048;

const MEET_PATH = /^\/([a-z]{3}-[a-z]{4}-[a-z]{3})\/?$/;
const ZOOM_HOST = /^([a-z0-9-]+\.)?(zoom\.us|zoomgov\.com)$/;
const ZOOM_PATH = /^\/(j|w|my|s)\/([A-Za-z0-9.\-_]+)\/?$/;
const TEAMS_HOST = /^teams\.(microsoft|live)\.com$/;
const TEAMS_PATH = /^\/(l\/meetup-join\/.+|meet\/([A-Za-z0-9]+))\/?$/;

function isPrivateHost(host: string): boolean {
  const h = host.toLowerCase().replace(/^\[|\]$/g, '');
  if (h === 'localhost' || h.endsWith('.localhost') || h.endsWith('.local') || h.endsWith('.internal')) {
    return true;
  }
  if (h === '::1' || h === '::' || h.startsWith('fc') || h.startsWith('fd') || h.startsWith('fe80')) {
    return h.includes(':');
  }
  const v4 = h.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
  if (v4) {
    const [a, b] = [Number(v4[1]), Number(v4[2])];
    return (
      a === 0 ||
      a === 10 ||
      a === 127 ||
      (a === 169 && b === 254) ||
      (a === 172 && b >= 16 && b <= 31) ||
      (a === 192 && b === 168) ||
      (a === 100 && b >= 64 && b <= 127)
    );
  }
  return false;
}

function parse(raw: string): URL | null {
  try {
    return new URL(raw.trim());
  } catch {
    return null;
  }
}

/** Best-effort platform detection; returns null for unparseable input. */
export function detectPlatform(raw: string): MeetingPlatform | null {
  const url = parse(raw);
  if (!url) return null;
  const host = url.hostname.toLowerCase();
  if (host === 'meet.google.com') return 'GOOGLE_MEET';
  if (ZOOM_HOST.test(host)) return 'ZOOM';
  if (TEAMS_HOST.test(host)) return 'TEAMS';
  return 'CUSTOM';
}

/**
 * Validates a meeting URL. If `expected` is given, the URL must match that platform
 * (CUSTOM accepts any safe https URL).
 */
export function validateMeetingLink(raw: string, expected?: MeetingPlatform | null): LinkValidation {
  const input = raw.trim();
  if (!input) return { ok: false, error: 'Enter a meeting link' };
  if (input.length > MAX_URL_LENGTH) return { ok: false, error: 'Link is too long' };
  const url = parse(input);
  if (!url) return { ok: false, error: 'Enter a valid URL, e.g. https://meet.google.com/abc-defg-hij' };
  if (url.protocol !== 'https:') return { ok: false, error: 'Meeting links must start with https://' };
  if (url.username || url.password) return { ok: false, error: 'Links must not contain credentials' };
  if (isPrivateHost(url.hostname)) return { ok: false, error: 'Links to local or private addresses are not allowed' };

  const detected = detectPlatform(input)!;
  const platform = expected && expected !== 'CUSTOM' ? expected : detected;

  if (expected && expected !== 'CUSTOM' && detected !== expected) {
    return { ok: false, error: `This doesn't look like a ${PLATFORM_LABELS[expected]} link` };
  }

  switch (platform) {
    case 'GOOGLE_MEET': {
      const m = url.pathname.match(MEET_PATH);
      if (!m) return { ok: false, error: 'Google Meet links look like https://meet.google.com/abc-defg-hij' };
      return { ok: true, platform, url: url.toString(), meetingId: m[1]!, passcode: null };
    }
    case 'ZOOM': {
      const m = url.pathname.match(ZOOM_PATH);
      if (!m) return { ok: false, error: 'Zoom links look like https://zoom.us/j/1234567890' };
      const id = m[1] === 'j' || m[1] === 'w' || m[1] === 's' ? m[2]! : null;
      return { ok: true, platform, url: url.toString(), meetingId: id, passcode: url.searchParams.get('pwd') };
    }
    case 'TEAMS': {
      const m = url.pathname.match(TEAMS_PATH);
      if (!m) return { ok: false, error: 'Teams links look like https://teams.microsoft.com/l/meetup-join/…' };
      return { ok: true, platform, url: url.toString(), meetingId: m[2] ?? null, passcode: url.searchParams.get('p') };
    }
    default:
      return { ok: true, platform: detected === 'CUSTOM' ? 'CUSTOM' : detected, url: url.toString(), meetingId: null, passcode: null };
  }
}
