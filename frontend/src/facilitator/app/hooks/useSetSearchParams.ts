'use client';

// Copied from the Facilitator repo (apps/next/src/hooks/useSetSearchParams.ts) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useCallback } from 'react';

type Init = URLSearchParams | Record<string, string>;

/**
 * React Router's `setSearchParams` for Next.js: replaces the whole query string of the current page.
 * Uses the native History API, which Next.js syncs with `useSearchParams`, so filter/tab changes don't
 * trigger a server round trip or scroll the page.
 */
export function useSetSearchParams() {
  return useCallback((next: Init, opts?: { replace?: boolean }) => {
    const qs = new URLSearchParams(next).toString();
    const url = `${window.location.pathname}${qs ? `?${qs}` : ''}`;
    if (opts?.replace) window.history.replaceState(null, '', url);
    else window.history.pushState(null, '', url);
  }, []);
}
