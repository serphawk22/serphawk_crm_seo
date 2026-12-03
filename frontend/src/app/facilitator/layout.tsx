'use client';

import { useEffect, type ReactNode } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import '@fontsource-variable/geist';
// Facilitator's Tailwind styles, every rule scoped under `.fac-root` (npm run facilitator:css).
import '@/facilitator/facilitator.generated.css';
import { FacilitatorShell } from '@/facilitator/crm/FacilitatorShell';

/** Facilitator (meeting management) pages inside the CRM shell. */
export default function FacilitatorLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  // /facilitator → /facilitator/dashboard. Done here, client-side: the CRM's root layout holds pages back while it
  // restores the session (so a server redirect() is never followed), and the page itself is not rendered when signed out.
  useEffect(() => {
    if (pathname === '/facilitator' || pathname === '/facilitator/') router.replace('/facilitator/dashboard');
  }, [pathname, router]);
  return <FacilitatorShell>{children}</FacilitatorShell>;
}
