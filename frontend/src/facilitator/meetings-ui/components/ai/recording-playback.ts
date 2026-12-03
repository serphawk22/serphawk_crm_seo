import type { RecordingStatus } from '@/facilitator/shared';

const REFRESH_BUFFER_MS = 15_000;

export function isRecordingPlayable(status: RecordingStatus | string): boolean {
  return status !== 'PENDING_UPLOAD' && status !== 'EXPIRED';
}

export function isSignedUrlExpired(fetchedAtMs: number, expiresInSec: number, nowMs: number = Date.now()): boolean {
  const ttlMs = Math.max(0, expiresInSec * 1000 - REFRESH_BUFFER_MS);
  return nowMs - fetchedAtMs >= ttlMs;
}

export function formatPlaybackError(err: unknown): string {
  const msg = err instanceof Error ? err.message : String(err ?? '');
  if (/expired|410/i.test(msg)) {
    return 'This audio recording has expired and is no longer available.';
  }
  if (/not set up|503/i.test(msg)) {
    return 'Recording storage is not available right now.';
  }
  return msg || 'Could not load recording audio. Please try again.';
}
