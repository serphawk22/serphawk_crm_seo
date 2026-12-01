"use client";
import { useLanguage } from "@/context/LanguageContext";
import { useCallback, useEffect, useMemo, useState } from "react";
import { dashboardParent } from "@/lib/dashboardEntitlements";
import { API_BASE_URL } from "@/config";

type Access = {
  catalog: { key: string; label: string; locked?: boolean; requires_any?: string[] }[];
  entitlements: Record<string, boolean>;
  access: Record<string, boolean>;
  overrides: Record<string, boolean>;
};

export interface AccessController {
  save: () => Promise<void>;
  discard: () => void;
}

const NON_ROLE_SECTION_SUFFIXES = [
  "_client_metrics",
  "_client_services",
  "_client_strategy",
  "_client_profile",
  "_developer_work",
  "_onboarding",
];

function isRoleConfigurableKey(key: string, locked?: boolean): boolean {
  if (locked || key === "teams" || key === "dashboard" || dashboardParent(key) === "dashboard") return false;
  return !NON_ROLE_SECTION_SUFFIXES.some((suffix) => key.endsWith(suffix));
}

function broadcastTenantConfigUpdate(tenantId?: number) {
  if (typeof window === "undefined") return;
  const payload = JSON.stringify({ tenantId: tenantId ?? null, ts: Date.now() });
  try {
    localStorage.setItem("crm-tenant-config-updated", payload);
  } catch {}
  try {
    window.dispatchEvent(new CustomEvent("crm-tenant-config-updated", { detail: { tenantId } }));
  } catch {}
  try {
    if (typeof BroadcastChannel !== "undefined") {
      const ch = new BroadcastChannel("crm-tenant-config");
      ch.postMessage(payload);
      ch.close();
    }
  } catch {}
}

export default function SalesAccessSettings({
  tenantId,
  admissions = false,
  entitlementsOverride,
  refreshKey = 0,
  onDirtyChange,
  controllerRef,
}: {
  tenantId?: number;
  admissions?: boolean;
  entitlementsOverride?: Record<string, boolean>;
  refreshKey?: number;
  onDirtyChange?: (dirty: boolean) => void;
  controllerRef?: { current: AccessController | null };
}) {
  const { t } = useLanguage();
  const endpoint = tenantId ? `/superadmin/tenants/${tenantId}/${admissions ? "admissions-access" : "sales-access"}` : "/tenant/sales-access";
  const [data, setData] = useState<Access | null>(null);
  const [draft, setDraft] = useState<Record<string, boolean>>({});
  const [message, setMessage] = useState("");
  const [isError, setIsError] = useState(false);
  const [busy, setBusy] = useState(false);

  const sanitizeOverrides = useCallback((catalog: Access["catalog"], raw: Record<string, boolean> | undefined) => {
    const allowedKeys = new Set(catalog.filter((f) => !f.locked && f.key !== "teams").map((f) => f.key));
    const out: Record<string, boolean> = {};
    for (const [k, v] of Object.entries(raw || {})) {
      if (allowedKeys.has(k) && typeof v === "boolean") out[k] = v;
    }
    return out;
  }, []);

  useEffect(() => {
    let alive = true;
    setMessage("");
    setIsError(false);
    fetch(`${API_BASE_URL}${endpoint}`, { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error("Could not load module access");
        const value: Access = await res.json();
        if (alive) {
          const clean = sanitizeOverrides(value.catalog, value.overrides);
          setData({ ...value, overrides: clean });
          setDraft(clean);
        }
      })
      .catch((error) => {
        if (alive) {
          setIsError(true);
          setMessage(error.message);
        }
      });
    return () => {
      alive = false;
    };
  }, [endpoint, refreshKey, sanitizeOverrides]);

  const dirty = useMemo(() => {
    if (!data) return false;
    const a = data.overrides || {};
    const keys = new Set([...Object.keys(a), ...Object.keys(draft)]);
    for (const k of keys) {
      const defaultAllowed = admissions ? true : k !== "reports";
      const prevEffective = a[k] ?? defaultAllowed;
      const nextEffective = draft[k] ?? defaultAllowed;
      if (prevEffective !== nextEffective) return true;
    }
    return false;
  }, [data, draft, admissions]);

  useEffect(() => {
    onDirtyChange?.(dirty);
  }, [dirty, onDirtyChange]);

  useEffect(() => {
    return () => {
      onDirtyChange?.(false);
    };
  }, [onDirtyChange]);

  const save = useCallback(async () => {
    if (!data) return;
    setBusy(true);
    setMessage("");
    setIsError(false);
    try {
      const payload = sanitizeOverrides(data.catalog, draft);
      const res = await fetch(`${API_BASE_URL}${endpoint}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const value = await res.json();
      if (!res.ok) throw new Error(value.detail || "Could not save module access");
      const clean = sanitizeOverrides(value.catalog, value.overrides);
      setData({ ...value, overrides: clean });
      setDraft(clean);
      setMessage(admissions ? "Admissions access saved." : "Sales Manager access saved.");
      broadcastTenantConfigUpdate(tenantId);
    } catch (error) {
      setIsError(true);
      const msg = error instanceof Error ? error.message : "Could not save access";
      setMessage(msg);
      throw error;
    } finally {
      setBusy(false);
    }
  }, [data, draft, endpoint, admissions, sanitizeOverrides, tenantId]);

  const discard = useCallback(() => {
    if (!data) return;
    setDraft(data.overrides || {});
    setMessage("");
    setIsError(false);
  }, [data]);

  if (controllerRef) {
    controllerRef.current = { save, discard };
  }

  const activeEntitlements = entitlementsOverride || data?.entitlements || {};

  return (
    <section className="rounded-xl border border-slate-200 p-5 dark:border-zinc-800 space-y-3 bg-white/80 dark:bg-zinc-900/40">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-bold">{t(admissions ? "Admissions access" : "Sales Manager access")}</h2>
        {dirty && (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
            <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
            {t("Unsaved changes")}
          </span>
        )}
      </div>
      <p className="text-sm text-slate-500">
        {t(
          admissions
            ? "Choose which company modules Admissions accounts can use within their role permissions."
            : "Choose modules for the sales team within the company plan. Sales Managers see records they created or were assigned. Team Directory is reserved for Admins.",
        )}
      </p>
      {!data && !message && <p role="status">{t("Loading access…")}</p>}
      <div className="grid gap-2 sm:grid-cols-2">
        {data?.catalog
          .filter(
            (f) =>
              isRoleConfigurableKey(f.key, f.locked) &&
              activeEntitlements[f.key] &&
              (!dashboardParent(f.key) || activeEntitlements[dashboardParent(f.key)!]) &&
              (!f.requires_any?.length || f.requires_any.some((key) => activeEntitlements[key])),
          )
          .map((f) => {
            const defaultAllowed = admissions ? true : f.key !== "reports";
            const checked = !!activeEntitlements[f.key] && (draft[f.key] ?? defaultAllowed);
            return (
              <label key={f.key} className="flex items-center gap-2 text-sm cursor-pointer select-none">
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={checked}
                  onChange={(e) => {
                    setMessage("");
                    setDraft((previous) => ({ ...previous, [f.key]: e.target.checked }));
                  }}
                />
                {t(f.label)}
              </label>
            );
          })}
      </div>
      {message && (
        <p role="status" className={`text-sm font-medium ${isError ? "text-red-600 dark:text-red-400" : "text-emerald-600 dark:text-emerald-400"}`}>
          {t(message)}
        </p>
      )}
      <div className="flex items-center gap-2">
        <button
          type="button"
          disabled={!data || busy}
          onClick={() => {
            save().catch(() => undefined);
          }}
          className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 hover:bg-blue-700 transition cursor-pointer"
        >
          {t(busy ? "Saving…" : admissions ? "Save Admissions access" : "Save sales access")}
        </button>
        {dirty && !busy && (
          <button
            type="button"
            onClick={discard}
            className="rounded-lg border border-slate-200 dark:border-zinc-700 px-3 py-2 text-sm font-medium text-slate-600 dark:text-zinc-300 hover:bg-slate-50 dark:hover:bg-zinc-800 transition cursor-pointer"
          >
            {t("Discard")}
          </button>
        )}
      </div>
    </section>
  );
}
