'use client';

// Copied from the Facilitator repo (apps/next/src/auth/guards.tsx) by scripts/sync-facilitator.mjs. The CRM copy is now the source of truth: edit it here (never re-run the sync script).
import { useEffect, type ReactNode } from 'react';
import { useRouter } from 'next/navigation';
import type { Action, Subject } from '@/facilitator/shared';
import { useAuth } from '@/facilitator/crm/AuthProvider';
import { FullPageSpinner } from '@/facilitator/app/components/states';
import { ForbiddenState } from '@/facilitator/app/components/states';

/**
 * Where to go after signing in. React Router kept this in the history entry's state; Next.js navigation has
 * no state, so it lives in sessionStorage (per tab) for the hop to /login.
 */
const RETURN_KEY = 'fac_login_from';
let signingOut = false;

/** Call before an explicit sign-out: the login page should then open the dashboard, not the last page. */
export function markSigningOut() {
  signingOut = true;
}

/** The page that sent an anonymous visitor to /login (once), or null. */
export function takeReturnPath(): string | null {
  signingOut = false;
  try {
    const from = sessionStorage.getItem(RETURN_KEY);
    sessionStorage.removeItem(RETURN_KEY);
    return from;
  } catch {
    return null;
  }
}

/** Client-side redirect (the `<Navigate replace />` of React Router). */
export function Navigate({ to }: { to: string }) {
  const router = useRouter();
  useEffect(() => {
    router.replace(to);
  }, [router, to]);
  return <FullPageSpinner />;
}

function RedirectToLogin() {
  const router = useRouter();
  useEffect(() => {
    try {
      if (signingOut) sessionStorage.removeItem(RETURN_KEY);
      else sessionStorage.setItem(RETURN_KEY, window.location.pathname + window.location.search);
    } catch {
      // storage unavailable: just go to the dashboard after signing in
    }
    signingOut = false;
    router.replace('/login');
  }, [router]);
  return <FullPageSpinner />;
}

/** Renders its children only for signed-in users. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { status } = useAuth();
  if (status === 'loading') return <FullPageSpinner />;
  if (status === 'anonymous') return <RedirectToLogin />;
  return <>{children}</>;
}

/** Password, reset and invite pages only exist with Facilitator's own accounts (not AUTH_MODE=crm). */
export function LocalAuthOnly({ children }: { children: ReactNode }) {
  const { status, mode } = useAuth();
  if (status === 'loading') return <FullPageSpinner />;
  if (mode === 'crm') return <Navigate to="/login" />;
  return <>{children}</>;
}

/** Redirects signed-in users away from auth pages. */
export function RedirectIfAuthenticated({ children }: { children: ReactNode }) {
  const { status } = useAuth();
  if (status === 'loading') return <FullPageSpinner />;
  if (status === 'authenticated') return <Navigate to="/facilitator/dashboard" />;
  return <>{children}</>;
}

export function RequirePermission({
  action,
  subject,
  children,
}: {
  action: Action;
  subject: Subject;
  children: ReactNode;
}) {
  const { can } = useAuth();
  if (!can(action, subject)) return <ForbiddenState />;
  return <>{children}</>;
}
