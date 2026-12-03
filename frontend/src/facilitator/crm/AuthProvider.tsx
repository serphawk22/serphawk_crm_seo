'use client';

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { createMongoAbility, type MongoAbility } from '@casl/ability';
import { useQueryClient } from '@tanstack/react-query';
import type { Action, AuthMode, LoginInput, MeResponse, Subject } from '@/facilitator/shared';
import { useCompanyBrand } from '@/components/CompanyBoundary';
import { api, ApiError, errorMessage, onUnauthenticated } from './api';

/**
 * Facilitator's auth context, CRM edition: the person is signed in to the CRM, and the Facilitator add-on of the
 * CRM backend resolves them from the CRM session token (sent through the CRM's /api/backend proxy). There is no
 * Facilitator login here: without a valid CRM session the layout shows a link to the CRM's /login.
 *
 * - `anonymous`: no CRM token, or the backend answered 401 (session expired / unknown).
 * - `forbidden`: 403 (signed in, but the role has no access, the Facilitator module is off, or no company selected).
 * - `unavailable`: the backend could not be reached.
 */
export type AuthStatus = 'loading' | 'authenticated' | 'anonymous' | 'forbidden' | 'unavailable';
type UiAbility = MongoAbility<[Action, Subject]>;

interface AuthContextValue {
  status: AuthStatus;
  me: MeResponse | null;
  /** Always `crm` inside the CRM (sign-in, people and roles are managed in the CRM). */
  mode: AuthMode;
  /** e.g. "SERP Hawk CRM". */
  crmName: string | null;
  /** Why the session could not be used (for `forbidden` / `unavailable`). */
  error: string | null;
  /** UI gating only — the API enforces the real rules. */
  can: (action: Action, subject: Subject) => boolean;
  /** Not available inside the CRM (sign in on the CRM's /login). */
  login: (input: LoginInput) => Promise<void>;
  /** Forgets the session for Facilitator only; the CRM session stays as it is. */
  logout: () => Promise<void>;
  /** Re-fetch /auth/me (after profile/settings changes, or to retry). */
  reload: () => Promise<void>;
  adoptSession: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

/** Where the CRM keeps its session token (written by the CRM's login). Read-only here. */
export const CRM_TOKEN_KEY = 'crm_token';

function readCrmToken(): string | null {
  try {
    return localStorage.getItem(CRM_TOKEN_KEY);
  } catch {
    return null;
  }
}

interface Session {
  status: AuthStatus;
  me: MeResponse | null;
  error: string | null;
}

/** GET /facilitator/api/v1/auth/me (via the CRM proxy) with the CRM token → the session state to show. */
async function fetchSession(token: string | null): Promise<Session> {
  if (!token) return { status: 'anonymous', me: null, error: null };
  try {
    return { status: 'authenticated', me: await api.auth.me(), error: null };
  } catch (e) {
    const error = errorMessage(e);
    if (e instanceof ApiError && e.status === 401) return { status: 'anonymous', me: null, error };
    if (e instanceof ApiError && e.status === 403) return { status: 'forbidden', me: null, error };
    return { status: 'unavailable', me: null, error };
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading');
  const [me, setMe] = useState<MeResponse | null>(null);
  // The company's own brand name (custom company domains); otherwise the UI says "the CRM".
  const crmName = useCompanyBrand().brand_name?.trim() || null;
  const [error, setError] = useState<string | null>(null);
  const queryClient = useQueryClient();

  const apply = useCallback((s: Session) => {
    setMe(s.me);
    setError(s.error);
    setStatus(s.status);
  }, []);

  const loadMe = useCallback(async () => {
    const token = readCrmToken();
    api.auth.setCrmToken(token);
    apply(await fetchSession(token));
  }, [apply]);

  useEffect(() => {
    let cancelled = false;
    const token = readCrmToken();
    api.auth.setCrmToken(token);
    fetchSession(token).then((s) => {
      if (!cancelled) apply(s);
    });
    return () => {
      cancelled = true;
    };
  }, [apply]);

  // A request answered 401 later on (CRM session expired): show the sign-in message.
  useEffect(
    () =>
      onUnauthenticated(() => {
        setMe(null);
        setStatus('anonymous');
        queryClient.clear();
      }),
    [queryClient],
  );

  const ability = useMemo<UiAbility>(
    () => createMongoAbility<[Action, Subject]>((me?.permissions ?? []) as never),
    [me],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      me,
      mode: 'crm',
      crmName,
      error,
      can: (action, subject) => ability.can(action, subject),
      login: async () => {
        throw new Error('Sign in on the CRM login page.');
      },
      logout: async () => {
        api.auth.setCrmToken(null);
        setMe(null);
        setStatus('anonymous');
        queryClient.clear();
      },
      reload: loadMe,
      adoptSession: loadMe,
    }),
    [status, me, crmName, error, ability, loadMe, queryClient],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}
