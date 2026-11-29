"use client";

import { createContext, useContext, useEffect, useState, ReactNode } from "react";
import { API_BASE_URL } from "@/config";
import { cacheClear } from "@/lib/cache";
import { useRole } from "@/context/RoleContext";
import { useCompanyBrand } from "@/components/CompanyBoundary";

export interface TenantSettings {
  brand_name?: string | null;
  brand_logo_url?: string | null;
  primary_color?: string | null;
  website_url?: string | null;
  default_currency?: string | null;
  locale?: string | null;
  timezone?: string | null;
  default_dial_code?: string | null;
  home_dashboard?: string | null;
  lead_statuses?: string[] | null;
  deal_stages?: string[] | null;
  client_statuses?: string[] | null;
  company_type?: string | null;
  [key: string]: any;
}

interface TenantConfig {
  loaded: boolean;
  features: Record<string, boolean>;
  settings: TenantSettings;
  preset: string | null;
  /** True when the module is on for this tenant. Fails open until the config is known, and for unknown keys. */
  hasFeature: (key?: string) => boolean;
  /** Strict: true only once the config is loaded AND the add-on is explicitly on (add-ons are off by default). */
  isOn: (key: string) => boolean;
  /** Tenant brand name, or the built-in product name when the tenant has not set one. */
  brandName: string;
  refresh: () => void;
}

const DEFAULT_BRAND = "SERP Hawk";

const TenantConfigContext = createContext<TenantConfig>({
  loaded: false,
  features: {},
  settings: {},
  preset: null,
  hasFeature: () => true,
  isOn: () => false,
  brandName: DEFAULT_BRAND,
  refresh: () => {},
});

export function TenantConfigProvider({ children }: { children: ReactNode }) {
  const publicBrand = useCompanyBrand();
  const { isAuthenticated, user } = useRole();
  const [features, setFeatures] = useState<Record<string, boolean>>({});
  const [settings, setSettings] = useState<TenantSettings>({});
  const [preset, setPreset] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    if (!isAuthenticated || !user?.id) {
      setFeatures({});
      setSettings({});
      setPreset(null);
      setLoaded(false);
      return;
    }
    let alive = true;
    (async () => {
      try {
        const res = await fetch(`${API_BASE_URL}/me/features`, { cache: "no-store" });
        if (!res.ok) return; // older backend or a transient error: stay fail-open
        const data = await res.json();
        if (!alive) return;
        // keep the same objects when nothing changed, so a quiet re-check does not re-render the whole app
        setFeatures((prev) => {
          const next = data.features || {};
          if (JSON.stringify(prev) === JSON.stringify(next)) return prev;
          cacheClear();
          return next;
        });
        setSettings((prev) => {
          const next = data.settings || {};
          if (JSON.stringify(prev) === JSON.stringify(next)) return prev;
          cacheClear();
          return next;
        });
        setPreset(data.preset ?? null);
        if (data.settings?.locale && typeof window !== "undefined" && !localStorage.getItem("crm-language-manual")) {
          const desired = data.settings.locale === "es" ? "es" : "en";
          localStorage.setItem("language", desired);
          localStorage.setItem("crm-language", desired);
          document.documentElement.lang = desired;
        }
        setLoaded(true);
      } catch {
        /* keep the previous config; every module stays visible */
      }
    })();
    return () => {
      alive = false;
    };
  }, [isAuthenticated, user?.id, nonce]);

  // The company's modules can be switched on or off by its administrator while people are signed in: look again when the
  // tab regains focus or receives a live config-change broadcast, so menus and pages update without signing in again.
  useEffect(() => {
    if (!isAuthenticated || !user?.id) return;
    let last = 0;
    const recheck = (force = false) => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden" && !force) return;
      const now = Date.now();
      if (!force && now - last < 500) return;
      last = now;
      setNonce((n) => n + 1);
    };
    const onFocus = () => recheck(false);
    const onStorage = (e: StorageEvent) => {
      if (e.key === "crm-tenant-config-updated") recheck(true);
    };
    const onCustom = () => recheck(true);
    let channel: BroadcastChannel | null = null;
    try {
      if (typeof BroadcastChannel !== "undefined") {
        channel = new BroadcastChannel("crm-tenant-config");
        channel.onmessage = () => recheck(true);
      }
    } catch {}
    // Module settings refresh on return to the app or an explicit settings change, without idle queries.
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onFocus);
    window.addEventListener("storage", onStorage);
    window.addEventListener("crm-tenant-config-updated", onCustom);
    return () => {
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onFocus);
      window.removeEventListener("storage", onStorage);
      window.removeEventListener("crm-tenant-config-updated", onCustom);
      if (channel) channel.close();
    };
  }, [isAuthenticated, user?.id]);

  const value: TenantConfig = {
    loaded,
    features,
    settings: publicBrand.company ? { ...publicBrand, ...settings } : settings,
    preset,
    hasFeature: (key?: string) => !key || !loaded || features[key] !== false,
    isOn: (key: string) => loaded && features[key] === true,
    brandName: settings.brand_name || publicBrand.brand_name || DEFAULT_BRAND,
    refresh: () => setNonce((n) => n + 1),
  };

  return <TenantConfigContext.Provider value={value}>{children}</TenantConfigContext.Provider>;
}

export function useTenantConfig() {
  return useContext(TenantConfigContext);
}
