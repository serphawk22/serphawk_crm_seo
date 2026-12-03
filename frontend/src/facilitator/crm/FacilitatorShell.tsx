'use client';

import { Suspense, useState, useSyncExternalStore, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import Link from 'next/link';
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { Toaster } from 'sonner';
import { Loader2, LogIn, PlugZap, RotateCw, ShieldAlert } from 'lucide-react-fac';
import { TooltipProvider } from '@/facilitator/ui/components/tooltip';
import { Button } from '@/facilitator/ui/components/button';
import { qk } from '@/facilitator/app/hooks/queries';
import { AuthProvider, useAuth } from './AuthProvider';
import { FacilitatorBridge } from './FacilitatorBridge';
import { ApiError, api } from './api';
import { brandingStyle } from './branding';
import { FAC_PORTAL_ROOT_ID } from './portal';

function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: false,
        // Don't retry client errors (403/404/validation) — only transient failures.
        retry: (count, error) =>
          count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
      },
    },
  });
}

const noopSubscribe = () => () => {};
/** False while server rendering / hydrating, true in the browser after. */
function useMounted() {
  return useSyncExternalStore(noopSubscribe, () => true, () => false);
}

function GateMessage({ icon, title, children, action }: { icon: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex min-h-[60vh] items-center justify-center p-4">
      <div className="flex w-full max-w-md flex-col items-center gap-4 rounded-xl border bg-card px-6 py-10 text-center text-card-foreground shadow-sm">
        <div className="flex size-12 items-center justify-center rounded-full bg-muted text-muted-foreground">{icon}</div>
        <div className="space-y-1.5">
          <h1 className="text-lg font-semibold">{title}</h1>
          {children && <div className="text-sm text-muted-foreground">{children}</div>}
        </div>
        {action}
      </div>
    </div>
  );
}

/** Shows the page for a usable session, otherwise a friendly message (never a Facilitator login). */
function Gate({ children }: { children: ReactNode }) {
  const { status, crmName, error, reload } = useAuth();
  const crm = crmName ?? 'the CRM';
  if (status === 'loading') {
    return (
      <div className="flex min-h-[60vh] items-center justify-center text-muted-foreground" data-testid="fac-loading">
        <Loader2 className="size-6 animate-spin" aria-label="Loading" />
      </div>
    );
  }
  if (status === 'anonymous') {
    return (
      <GateMessage
        icon={<LogIn className="size-5" />}
        title="Sign in to use Facilitator"
        action={
          <Button asChild>
            <Link href="/login">Go to the {crm} sign-in</Link>
          </Button>
        }
      >
        Facilitator uses your {crm} account. Your session has ended or you are not signed in.
      </GateMessage>
    );
  }
  if (status === 'forbidden') {
    return (
      <GateMessage
        icon={<ShieldAlert className="size-5" />}
        title="No access to Facilitator"
        action={
          <Button variant="outline" asChild>
            <Link href="/login">Sign in with another account</Link>
          </Button>
        }
      >
        Your {crm} account is signed in, but it cannot use Facilitator.{error ? ` (${error})` : ''}
      </GateMessage>
    );
  }
  if (status === 'unavailable') {
    return (
      <GateMessage
        icon={<PlugZap className="size-5" />}
        title="Facilitator is not reachable"
        action={
          <Button variant="outline" onClick={() => void reload()}>
            <RotateCw /> Try again
          </Button>
        }
      >
        Could not reach the Facilitator service of the {crm} backend.
        {error ? <span className="mt-1 block">{error}</span> : null}
      </GateMessage>
    );
  }
  return (
    <FacilitatorBridge>
      {/* Pages read search params; Next.js wants a Suspense boundary above them. */}
      <Suspense fallback={null}>{children}</Suspense>
    </FacilitatorBridge>
  );
}

/** The `.fac-root` page wrapper and portal container, with the org's branding colours. */
function Frame({ children }: { children: ReactNode }) {
  const { status } = useAuth();
  const mounted = useMounted();
  // Same query (and cache entry) as Facilitator's useOrgSettings(), once signed in.
  const settings = useQuery({ queryKey: qk.settings, queryFn: api.org.getSettings, enabled: status === 'authenticated' });
  const style = brandingStyle(settings.data?.branding);
  return (
    <>
      {/* Transparent: the CRM content area shows through (Facilitator's body background would draw a box). */}
      <div className="fac-root" data-facilitator="" style={{ ...style, background: 'transparent' }}>
        <div className="mx-auto w-full max-w-6xl">{children}</div>
      </div>
      {mounted &&
        createPortal(
          // Radix popups and toasts render here: inside `.fac-root` (styled), above the CRM's own chrome.
          <div className="fac-root" id={FAC_PORTAL_ROOT_ID} style={{ ...style, position: 'relative', zIndex: 70 }}>
            <Toaster richColors position="top-right" />
          </div>,
          document.body,
        )}
    </>
  );
}

/** Everything Facilitator's pages need inside the CRM: data, session, router bridge, styles scope, portals, toasts. */
export function FacilitatorShell({ children }: { children: ReactNode }) {
  // One client per browser session (and per server render), never shared between requests.
  const [queryClient] = useState(makeQueryClient);
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <TooltipProvider>
          <Frame>
            <Gate>{children}</Gate>
          </Frame>
        </TooltipProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}
