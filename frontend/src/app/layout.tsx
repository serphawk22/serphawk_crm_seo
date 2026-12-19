"use client";
import LocalizedText from "@/components/LocalizedText";

import { useEffect } from "react";
import "./globals.css";
import { Inter } from "next/font/google";
import { Chatbot } from "@/components/Chatbot";
import QuickAddFab from "@/components/QuickAddFab";
import OmniSearch from "@/components/OmniSearch";
import { SidebarProvider, useSidebar } from "@/context/SidebarContext";
import { RoleProvider, useRole } from "@/context/RoleContext";
import { TenantConfigProvider, useTenantConfig } from "@/context/TenantConfigContext";
import BrandMark from "@/components/BrandMark";
import ModuleNotice from "@/components/ModuleNotice";
import ModuleGate from "@/components/ModuleGate";
import InstitutionPortalShell from "@/components/InstitutionPortalShell";
import { LanguageProvider } from "@/context/LanguageContext";
import { ThemeProvider } from "@/context/ThemeContext";
import I18nProvider from "@/i18n/I18nProvider";
import { Sidebar } from "@/components/Sidebar";
import { ClientSidebar } from "@/components/ClientSidebar";
import { SyncProvider } from "@/context/SyncContext";
import { GlobalLoader } from "@/components/GlobalLoader";
import { usePathname } from "next/navigation";
import { DeveloperHeader } from "@/components/DeveloperHeader";
import SpaceAtmosphere from "@/components/SpaceAtmosphere";
import TelemetryTracker from "@/components/TelemetryTracker";
import { WHATSAPP_LINK } from "@/config";
import Script from "next/script";
import TopRightControls from "@/components/TopRightControls";
import GoogleProviderWrapper from "@/components/GoogleProviderWrapper";
import { GlobalLimitModal } from "@/components/GlobalLimitModal";
import { NotificationProvider } from "@/context/NotificationContext";
import GlobalFooter from "@/components/GlobalFooter";
import CompanyBoundary from "@/components/CompanyBoundary";
import { isPublicPage } from "@/lib/authRoutes";
import { isAbortError } from "@/lib/apiNetworkError";
import WebsiteLeadSummary from "@/components/WebsiteLeadSummary";
import MeetingOutcomePromptModal from "@/components/MeetingOutcomePromptModal";

function AdminMainContent({ children }: { children: React.ReactNode }) {
  const { collapsed, setMobileOpen } = useSidebar();
  const { brandName } = useTenantConfig();
  const pathname = usePathname();
  const isClientDetail = pathname?.match(/^\/admin\/clients\/\d+$/);

  return (
    <main className={`relative z-10 min-h-screen transition-[margin-left] duration-200 ease-in-out motion-reduce:transition-none ml-0 ${collapsed ? "md:ml-[72px]" : "md:ml-[280px]"}`}>
      {/* Mobile Top Navigation Bar with Hamburger & Notifications */}
      <div className="md:hidden sticky top-0 z-40 flex items-center justify-between gap-2 px-3.5 py-2.5 bg-white/95 dark:bg-[#0c0c0e]/95 backdrop-blur-md border-b border-slate-200/80 dark:border-white/10">
        <button
          type="button"
          onClick={() => setMobileOpen(prev => !prev)}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-slate-100 dark:bg-white/10 text-slate-700 dark:text-zinc-200 hover:bg-slate-200 dark:hover:bg-white/15 transition-colors"
          aria-label="Toggle navigation menu"
        >
          <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 6h16M4 12h16M4 18h16" />
          </svg>
        </button>
        <div className="flex min-w-0 items-center justify-center gap-2">
          <BrandMark size={22} />
          <span className="truncate font-extrabold text-sm text-slate-900 dark:text-white tracking-tight">{brandName}</span>
        </div>
        <TopRightControls inline />
      </div>
      <TopRightControls />
      <div className={isClientDetail ? "w-full h-full px-2 sm:px-4 md:pr-20" : "pt-3 md:pt-[76px] px-2.5 sm:px-6 md:px-8 pb-6 md:pb-8 md:pr-24 max-w-[1600px] mx-auto h-full"}>
        {children}
      </div>
    </main>
  );
}

function ClientLayout({ children }: { children: React.ReactNode }) {
  const { collapsed } = useSidebar();
  return (
    <div className="client-shell relative w-full min-h-screen bg-transparent text-white" style={{ color: "var(--text-primary)" }}>
      <ClientSidebar />
      <main className={`min-h-screen transition-all duration-300 pt-6 px-4 md:px-6 ${collapsed ? "ml-[72px]" : "ml-[220px]"}`}>
        {children}
      </main>
    </div>
  );
}

const inter = Inter({ subsets: ["latin"], preload: false });

function AppContent({ children }: { children: React.ReactNode }) {
  const { role, loading, isAuthenticated, logout } = useRole();
  const pathname = usePathname();
  const isClient = role === "Client";
  const isDeveloper = role === "ProjectMember";
  const isAdminOrEmployee = ["SuperAdmin", "Admin", "Employee", "Intern", "SalesManager", "Demo", "Admissions"].includes(role);
  const showChatbot = !!role && role !== "Client"; // Show for ALL roles except unauthenticated Client

  useEffect(() => {
    const handleError = (event: ErrorEvent) => {
      console.group("Global Error Captured");
      console.error("Message:", event.message);
      if (event.error?.stack) console.error("Stack:", event.error.stack);
      console.groupEnd();
    };
    window.addEventListener("error", handleError);

    // Global fetch interceptor for LIMIT_REACHED
    const originalFetch = window.fetch;
    window.fetch = async (...args) => {
      let response: Response;
      try {
        response = await originalFetch(...args);
      } catch (netErr) {
        if (isAbortError(netErr)) throw netErr;
        console.warn('[API] Request failed (network):', netErr instanceof Error ? netErr.message : netErr);
        return new Response(
          JSON.stringify({ ok: false, message: 'Network error. Please try again.', status: 'network_error' }),
          { status: 503, headers: { 'Content-Type': 'application/json' } }
        );
      }
      if (response.status === 403) {
        try {
          const cloned = response.clone();
          const data = await cloned.json();
          if (data?.detail?.error === "LIMIT_REACHED") {
            const event = new CustomEvent("limit-reached", { detail: data.detail });
            window.dispatchEvent(event);
          }
        } catch (e) {
          // ignore parsing errors
        }
      }
      return response;
    };

    return () => {
      window.removeEventListener("error", handleError);
      window.fetch = originalFetch;
    };
  }, []);

  if (loading) {
    return <GlobalLoader />;
  }

  if (pathname !== "/" && isPublicPage(pathname)) {
    return <main className="min-h-screen w-full bg-slate-50 dark:bg-[#09090b] text-slate-900 dark:text-zinc-100">{children}</main>;
  }
  if (!isAuthenticated) {
    return pathname === "/" ? <>{children}</> : <GlobalLoader />;
  }

  // A page whose module the company does not have is closed, whatever address it was opened from.
  const gated = <ModuleGate>{["/", "/command-center", "/dashboard-b2c", "/admissions"].includes(pathname || "") && <WebsiteLeadSummary />}{children}</ModuleGate>;

  // ── Institute add-on: students and instructors get their own portal shell ──
  if (role === "Student" || role === "Instructor") {
    return <InstitutionPortalShell role={role}>{gated}</InstitutionPortalShell>;
  }

  // ── Client layout ──
  if (isClient) {
    return (
      <SidebarProvider>
        <ClientLayout>{gated}</ClientLayout>
      </SidebarProvider>
    );
  }

  // ── Supplier layout ──
  if (role === "Supplier") {
    return (
      <div className="min-h-screen bg-[#f8fafc] dark:bg-black">
        <nav className="bg-white dark:bg-black border-b border-slate-200 dark:border-slate-800 px-6 py-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-blue-600 flex items-center justify-center">
              <span className="text-white text-xs font-black">S</span>
            </div>
            <span className="font-bold text-slate-800 dark:text-white text-sm"><LocalizedText text={"Supplier Portal"} /></span>
          </div>
          <button type="button" onClick={logout}
            className="text-xs font-semibold text-slate-500 hover:text-red-500 transition-colors">
            <LocalizedText text={"Sign Out"} /> </button>
        </nav>
        <main>{gated}</main>
        <Chatbot />
      </div>
    );
  }

  // ── Admin / Employee / Intern layout ──
  if (isAdminOrEmployee) {
    return (
    <SyncProvider>
      <SidebarProvider>
        <div className="admin-shell min-h-screen" style={{ background: "var(--background)" }}>
          <Sidebar role={role} />
          <AdminMainContent>
            {gated}
          </AdminMainContent>
          {showChatbot && <Chatbot />}
        </div>
      </SidebarProvider>
    </SyncProvider>
    );
  }

  // ── Developer layout ──
  if (isDeveloper) {
    return (
      <div className="developer-shell min-h-screen bg-slate-50 dark:bg-zinc-950 flex flex-col">
        <DeveloperHeader />
        <main className="flex-1 p-6 md:p-8 max-w-[1600px] mx-auto w-full h-full">
          {gated}
        </main>
        {showChatbot && <Chatbot />}
      </div>
    );
  }

  // Fallback
  return (
    <div className="min-h-screen" style={{ background: "var(--bg-secondary)" }}>
      <main className="p-6">{gated}</main>
    </div>
  );
}

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const route = usePathname();
  if (route === "/product-guide" || route === "/privacy" || route === "/terms") {
    return <html lang="en"><body className={inter.className} style={{ paddingBottom: 0 }}>{children}</body></html>;
  }
  if (route === "/leadformpage") return <html lang="en"><body className={inter.className}><CompanyBoundary>{children}</CompanyBoundary></body></html>;
  return (
    <html lang="en" suppressHydrationWarning>
      {/* Browser extensions and Google Translate edit <head> and the inline tags below before React hydrates;
          suppressHydrationWarning keeps that from showing up as a "Hydration failed" error in development. */}
      <head suppressHydrationWarning>
        {/* Suppress Google Translate native toolbar */}
        <style suppressHydrationWarning>{`
          .goog-te-banner-frame, .goog-te-balloon-frame { display: none !important; }
          .goog-te-gadget { display: none !important; }
          body { top: 0 !important; }
          .skiptranslate { display: none !important; }
          #google_translate_element { display: none !important; }
        `}</style>
        {/*
          SYNC SCRIPT — runs before GT loads.
          If user clicked EN, we mark the html element with 'notranslate'
          so Google Translate sees it and skips the page entirely.
          This is the ONLY reliable way to prevent GT re-applying Spanish.
        */}
        <script suppressHydrationWarning dangerouslySetInnerHTML={{ __html: `
          (function() {
            if (sessionStorage.getItem('crm_gt_restore_en') === '1') {
              sessionStorage.removeItem('crm_gt_restore_en');
              document.documentElement.classList.add('notranslate');
              document.documentElement.setAttribute('translate', 'no');
            }
          })();
        `}} />
        <meta name="theme-color" content="#000000" />
        <link rel="manifest" href="/manifest.json" />
      </head>
      <body className={inter.className} suppressHydrationWarning>
        <CompanyBoundary>
        <script
          suppressHydrationWarning
          dangerouslySetInnerHTML={{
            __html: `
              if ('serviceWorker' in navigator) {
                window.addEventListener('load', function() {
                  navigator.serviceWorker.register('/sw.js').catch(function(err) {
                    console.log('ServiceWorker registration failed: ', err);
                  });
                  var refreshing = false;
                  navigator.serviceWorker.addEventListener('controllerchange', function() {
                    if (refreshing) return;
                    refreshing = true;
                    window.location.reload();
                  });
                });
              }
            `,
          }}
        />
        <GoogleProviderWrapper>
          <ThemeProvider>
            <I18nProvider>
              <LanguageProvider>
                <RoleProvider>
                  <TenantConfigProvider>
                  <NotificationProvider>
                    <TelemetryTracker />
                    <SpaceAtmosphere />
                    <AppContent>{children}</AppContent>
                    <GlobalFooter />
                    <OmniSearch />
                    <QuickAddFab />
                    <GlobalLimitModal />
                    <ModuleNotice />
                    <MeetingOutcomePromptModal />
                  </NotificationProvider>
                  </TenantConfigProvider>
                </RoleProvider>
              </LanguageProvider>
            </I18nProvider>
          </ThemeProvider>
        </GoogleProviderWrapper>

        </CompanyBoundary>
      </body>
    </html>
  );
}
