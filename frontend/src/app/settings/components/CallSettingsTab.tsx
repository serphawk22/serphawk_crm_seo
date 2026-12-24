"use client";

import { useEffect, useState, type FormEvent } from "react";
import { AlertTriangle, CalendarClock, Check, CheckCircle2, Loader2, PhoneCall, Sparkles, Video } from "lucide-react";
import { API_BASE_URL } from "@/config";
import { useLanguage } from "@/context/LanguageContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import LocalizedText from "@/components/LocalizedText";

const inputCls =
  "mt-1 w-full rounded-lg border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-800 px-3 py-1.5 text-xs text-slate-900 dark:text-white outline-none focus:ring-1 focus:ring-indigo-500 transition-colors";
const cardCls =
  "space-y-4 rounded-xl border border-slate-200/90 dark:border-white/10 bg-white dark:bg-zinc-900 p-4 shadow-2xs";

const VOICE_OPTIONS = ["alloy", "echo", "fable", "onyx", "nova", "shimmer"];
const ACCENT_OPTIONS = [
  "american",
  "british",
  "australian",
  "indian",
  "canadian",
  "irish",
  "south_african",
  "mexican",
  "spain",
  "us_latino",
  "argentine",
  "colombian",
];

const DEFAULT_STAGES = [
  "New",
  "Contacted",
  "Follow-up",
  "Qualified",
  "Proposal",
  "Webinar Scheduled",
  "Walk-in Scheduled",
];

const REMINDER_MINUTES_OPTIONS = [
  { value: 10, label: "10 minutes before" },
  { value: 15, label: "15 minutes before" },
  { value: 30, label: "30 minutes before" },
  { value: 60, label: "1 hour before" },
  { value: 120, label: "2 hours before" },
  { value: 1440, label: "1 day before" },
];

interface CallSettingsForm {
  auto_call_on_lead_added: boolean;
  auto_call_lead_stages: string[];
  auto_call_bulk_imports: boolean;
  reminder_call_before_webinar: boolean;
  reminder_call_webinar_minutes: number;
  reminder_call_before_meeting: boolean;
  reminder_call_meeting_minutes: number;
  voice_agent_name: string;
  voice_agent_offer: string;
  voice_agent_tone: string;
  voice_agent_voice: string;
  voice_agent_accent: string;
  default_dial_code: string;
}

const EMPTY_FORM: CallSettingsForm = {
  auto_call_on_lead_added: true,
  auto_call_lead_stages: [],
  auto_call_bulk_imports: false,
  reminder_call_before_webinar: false,
  reminder_call_webinar_minutes: 30,
  reminder_call_before_meeting: false,
  reminder_call_meeting_minutes: 30,
  voice_agent_name: "",
  voice_agent_offer: "",
  voice_agent_tone: "",
  voice_agent_voice: "",
  voice_agent_accent: "",
  default_dial_code: "",
};

function authHeaders(): Record<string, string> {
  if (typeof window === "undefined") return {};
  const token = localStorage.getItem("crm_token");
  return token ? { Authorization: `Bearer ${token}` } : {};
}

function Toggle({
  checked,
  onChange,
  label,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={`relative h-6 w-11 shrink-0 rounded-full transition cursor-pointer ${
        checked ? "bg-indigo-600" : "bg-slate-300 dark:bg-zinc-700"
      }`}
    >
      <span
        className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${
          checked ? "left-[22px]" : "left-0.5"
        }`}
      />
    </button>
  );
}

export default function CallSettingsTab() {
  const { t } = useLanguage();
  const { features, hasFeature } = useTenantConfig();
  const aiCallingDisabled = "ai_calling" in features && !hasFeature("ai_calling");
  const [form, setForm] = useState<CallSettingsForm>(EMPTY_FORM);
  const [availableStages, setAvailableStages] = useState<string[]>(DEFAULT_STAGES);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [twilioStatus, setTwilioStatus] = useState<{
    ready: boolean;
    webhook_base?: string | null;
    webhook_problem?: string | null;
    missing?: string[];
  } | null>(null);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const [settingsRes, optionsRes] = await Promise.all([
          fetch(`${API_BASE_URL}/tenant/settings`, { headers: authHeaders() }),
          fetch(`${API_BASE_URL}/voice-agent/options`, { headers: authHeaders() }).catch(() => null),
        ]);
        if (!settingsRes.ok) throw new Error("Could not load call settings");
        const data = await settingsRes.json();
        const s = data?.settings || {};
        if (alive) {
          const tenantStages = Array.isArray(s.lead_statuses) && s.lead_statuses.length > 0
            ? s.lead_statuses.filter((x: unknown): x is string => typeof x === "string" && x.trim().length > 0)
            : DEFAULT_STAGES;
          const savedStages = Array.isArray(s.auto_call_lead_stages)
            ? s.auto_call_lead_stages.filter((x: unknown): x is string => typeof x === "string" && x.trim().length > 0)
            : [];
          // Include any previously saved stage even if it was later removed from lead_statuses
          const mergedStages = Array.from(new Set([...tenantStages, ...savedStages]));
          setAvailableStages(mergedStages);

          setForm({
            auto_call_on_lead_added: s.auto_call_on_lead_added !== false && s.auto_call_on_lead_added !== "false",
            auto_call_lead_stages: savedStages,
            auto_call_bulk_imports: s.auto_call_bulk_imports === true || s.auto_call_bulk_imports === "true",
            reminder_call_before_webinar: s.reminder_call_before_webinar === true || s.reminder_call_before_webinar === "true",
            reminder_call_webinar_minutes: Number(s.reminder_call_webinar_minutes) || 30,
            reminder_call_before_meeting: s.reminder_call_before_meeting === true || s.reminder_call_before_meeting === "true",
            reminder_call_meeting_minutes: Number(s.reminder_call_meeting_minutes) || 30,
            voice_agent_name: s.voice_agent_name || "",
            voice_agent_offer: s.voice_agent_offer || "",
            voice_agent_tone: s.voice_agent_tone || "",
            voice_agent_voice: s.voice_agent_voice || "",
            voice_agent_accent: s.voice_agent_accent || "",
            default_dial_code: s.default_dial_code || "",
          });
        }
        if (optionsRes && optionsRes.ok) {
          const optData = await optionsRes.json();
          if (alive && optData?.twilio) setTwilioStatus(optData.twilio);
        }
      } catch (err) {
        if (alive) {
          setMessage({
            type: "error",
            text: err instanceof Error ? err.message : "Could not load call settings",
          });
        }
      } finally {
        if (alive) setLoading(false);
      }
    };
    load();
    return () => {
      alive = false;
    };
  }, []);

  const toggleStage = (stage: string) => {
    setForm((prev) => {
      const exists = prev.auto_call_lead_stages.includes(stage);
      return {
        ...prev,
        auto_call_lead_stages: exists
          ? prev.auto_call_lead_stages.filter((s) => s !== stage)
          : [...prev.auto_call_lead_stages, stage],
      };
    });
  };

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    setMessage(null);
    setSaving(true);
    try {
      const payload = {
        settings: {
          auto_call_on_lead_added: form.auto_call_on_lead_added,
          auto_call_lead_stages: form.auto_call_lead_stages.length > 0 ? form.auto_call_lead_stages : null,
          auto_call_bulk_imports: form.auto_call_bulk_imports,
          reminder_call_before_webinar: form.reminder_call_before_webinar,
          reminder_call_webinar_minutes: Number(form.reminder_call_webinar_minutes) || 30,
          reminder_call_before_meeting: form.reminder_call_before_meeting,
          reminder_call_meeting_minutes: Number(form.reminder_call_meeting_minutes) || 30,
          voice_agent_name: form.voice_agent_name.trim() || null,
          voice_agent_offer: form.voice_agent_offer.trim() || null,
          voice_agent_tone: form.voice_agent_tone.trim() || null,
          voice_agent_voice: form.voice_agent_voice || null,
          voice_agent_accent: form.voice_agent_accent || null,
          default_dial_code: form.default_dial_code.trim() || null,
        },
      };
      const res = await fetch(`${API_BASE_URL}/tenant/settings`, {
        method: "PUT",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(typeof data?.detail === "string" ? data.detail : "Could not save call settings");
      }
      setMessage({ type: "success", text: "Call settings saved successfully." });
    } catch (err) {
      setMessage({
        type: "error",
        text: err instanceof Error ? err.message : "Could not save call settings",
      });
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center h-48 bg-white dark:bg-zinc-900 rounded-xl border border-slate-200/90 dark:border-white/10">
        <Loader2 className="w-6 h-6 animate-spin text-indigo-500" />
      </div>
    );
  }

  return (
    <form onSubmit={handleSave} className="space-y-3">
      {/* Header + Status */}
      <div className={cardCls}>
        <div className="flex items-start justify-between gap-3 flex-wrap">
          <div>
            <h2 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
              <PhoneCall className="w-3.5 h-3.5 text-indigo-600" />
              <LocalizedText text="Call Settings" />
            </h2>
            <p className="text-[11px] text-slate-400 dark:text-zinc-500 mt-0.5">
              {t("Control when AI calls trigger for new leads, lead stages, webinar reminders, and meeting reminders.")}
            </p>
          </div>

          {twilioStatus && (
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold border ${
                twilioStatus.ready && !twilioStatus.webhook_problem
                  ? "bg-emerald-50 dark:bg-emerald-950/30 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800/50"
                  : "bg-amber-50 dark:bg-amber-950/30 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800/50"
              }`}
            >
              {twilioStatus.ready && !twilioStatus.webhook_problem ? (
                <>
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  {t("AI Calling Ready")}
                </>
              ) : (
                <>
                  <AlertTriangle className="w-3.5 h-3.5" />
                  {t("Needs Attention")}
                </>
              )}
            </span>
          )}
        </div>

        {aiCallingDisabled && (
          <div className="rounded-lg border border-rose-200/80 dark:border-rose-800/60 bg-rose-50/80 dark:bg-rose-950/30 px-3 py-2 text-[11px] text-rose-800 dark:text-rose-200 flex items-start gap-2">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
            <span>{t("AI Calling is currently disabled for this workspace by your SuperAdmin. Enable 'AI Calling (Voice Agent)' under SuperAdmin → Clients → Configure → Modules to turn it on.")}</span>
          </div>
        )}

        {twilioStatus?.webhook_problem && (
          <div className="rounded-lg border border-amber-200/80 dark:border-amber-800/60 bg-amber-50/80 dark:bg-amber-950/30 px-3 py-2 text-[11px] text-amber-800 dark:text-amber-200 flex items-start gap-2">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
            <span>{twilioStatus.webhook_problem}</span>
          </div>
        )}

        {message && (
          <div
            role="status"
            className={`rounded-lg border px-3 py-2 text-xs font-medium flex items-center gap-2 ${
              message.type === "success"
                ? "border-emerald-200/80 dark:border-emerald-800/60 bg-emerald-50/80 dark:bg-emerald-950/30 text-emerald-900 dark:text-emerald-200"
                : "border-rose-200/80 dark:border-rose-800/60 bg-rose-50/80 dark:bg-rose-950/30 text-rose-900 dark:text-rose-200"
            }`}
          >
            {message.type === "success" ? (
              <Check className="w-3.5 h-3.5 shrink-0" />
            ) : (
              <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
            )}
            <span>{t(message.text)}</span>
          </div>
        )}
      </div>

      {/* 1. Lead Auto-Call Triggers */}
      <div className={cardCls}>
        <div>
          <h3 className="text-xs font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
            <Sparkles className="w-3.5 h-3.5 text-indigo-600" />
            {t("Lead Auto-Call Triggers")}
          </h3>
          <p className="text-[11px] text-slate-400 dark:text-zinc-500 mt-0.5">
            {t("Choose whether an AI call should go out when a lead is added to the CRM and at which stage(s).")}
          </p>
        </div>

        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-xs font-semibold text-slate-800 dark:text-zinc-100">
              {t("AI call after a lead is added to CRM")}
            </p>
            <p className="text-[11px] text-slate-400 dark:text-zinc-500">
              {t("Automatically dials newly added leads with a valid phone number.")}
            </p>
          </div>
          <Toggle
            label={t("AI call after a lead is added to CRM")}
            checked={form.auto_call_on_lead_added}
            onChange={(next) => setForm({ ...form, auto_call_on_lead_added: next })}
          />
        </div>

        <div className={`space-y-2 pt-2 border-t border-slate-100 dark:border-zinc-800 ${!form.auto_call_on_lead_added ? "opacity-50 pointer-events-none" : ""}`}>
          <div className="flex items-center justify-between gap-2">
            <p className="text-xs font-semibold text-slate-700 dark:text-zinc-300">
              {t("Trigger AI call at lead stage(s)")}
            </p>
            {form.auto_call_lead_stages.length > 0 && (
              <button
                type="button"
                onClick={() => setForm({ ...form, auto_call_lead_stages: [] })}
                className="text-[11px] font-medium text-indigo-600 dark:text-indigo-400 hover:underline"
              >
                {t("Clear (any stage)")}
              </button>
            )}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {availableStages.map((stage) => {
              const selected = form.auto_call_lead_stages.includes(stage);
              return (
                <button
                  key={stage}
                  type="button"
                  onClick={() => toggleStage(stage)}
                  className={`px-2.5 py-1 rounded-full text-[11px] font-semibold border transition-colors cursor-pointer ${
                    selected
                      ? "bg-indigo-600 text-white border-indigo-600"
                      : "bg-slate-50 dark:bg-zinc-800 text-slate-600 dark:text-zinc-300 border-slate-200 dark:border-zinc-700 hover:border-indigo-400"
                  }`}
                >
                  {stage}
                </button>
              );
            })}
          </div>
          <p className="text-[11px] text-slate-400 dark:text-zinc-500">
            {form.auto_call_lead_stages.length === 0
              ? t("No stage filter selected — AI call will trigger for any new lead stage.")
              : `${t("Selected stages")}: ${form.auto_call_lead_stages.join(", ")}`}
          </p>
        </div>

        <div className="flex items-center justify-between gap-3 pt-2 border-t border-slate-100 dark:border-zinc-800">
          <div>
            <p className="text-xs font-semibold text-slate-800 dark:text-zinc-100">
              {t("Auto-call bulk imports")}
            </p>
            <p className="text-[11px] text-slate-400 dark:text-zinc-500">
              {t("Off by default. Applies to CSV imports and campaign-created leads.")}
            </p>
          </div>
          <Toggle
            label={t("Auto-call bulk imports")}
            checked={form.auto_call_bulk_imports}
            onChange={(next) => setForm({ ...form, auto_call_bulk_imports: next })}
          />
        </div>
      </div>

      {/* 2. Event Reminder AI Calls */}
      <div className={cardCls}>
        <div>
          <h3 className="text-xs font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
            <CalendarClock className="w-3.5 h-3.5 text-indigo-600" />
            {t("Reminder AI Calls")}
          </h3>
          <p className="text-[11px] text-slate-400 dark:text-zinc-500 mt-0.5">
            {t("Automatically place a reminder AI call before scheduled webinars or meetings.")}
          </p>
        </div>

        {/* Webinar reminder */}
        <div className="space-y-2 rounded-lg border border-slate-200/80 dark:border-zinc-800 bg-slate-50/50 dark:bg-zinc-800/30 p-3">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-start gap-2">
              <Video className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
              <div>
                <p className="text-xs font-semibold text-slate-800 dark:text-zinc-100">
                  {t("Reminder call before any webinar")}
                </p>
                <p className="text-[11px] text-slate-400 dark:text-zinc-500">
                  {t("Calls the lead automatically before their scheduled webinar starts.")}
                </p>
              </div>
            </div>
            <Toggle
              label={t("Reminder call before any webinar")}
              checked={form.reminder_call_before_webinar}
              onChange={(next) => setForm({ ...form, reminder_call_before_webinar: next })}
            />
          </div>
          {form.reminder_call_before_webinar && (
            <label className="block text-[11px] font-semibold text-slate-600 dark:text-zinc-300 max-w-xs pl-6">
              {t("When to call")}
              <select
                value={form.reminder_call_webinar_minutes}
                onChange={(e) => setForm({ ...form, reminder_call_webinar_minutes: Number(e.target.value) })}
                className={inputCls}
              >
                {REMINDER_MINUTES_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {t(opt.label)}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>

        {/* Meeting reminder */}
        <div className="space-y-2 rounded-lg border border-slate-200/80 dark:border-zinc-800 bg-slate-50/50 dark:bg-zinc-800/30 p-3">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-start gap-2">
              <CalendarClock className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
              <div>
                <p className="text-xs font-semibold text-slate-800 dark:text-zinc-100">
                  {t("Reminder call before any meeting")}
                </p>
                <p className="text-[11px] text-slate-400 dark:text-zinc-500">
                  {t("Calls the linked lead, client, or contact before their scheduled meeting starts.")}
                </p>
              </div>
            </div>
            <Toggle
              label={t("Reminder call before any meeting")}
              checked={form.reminder_call_before_meeting}
              onChange={(next) => setForm({ ...form, reminder_call_before_meeting: next })}
            />
          </div>
          {form.reminder_call_before_meeting && (
            <label className="block text-[11px] font-semibold text-slate-600 dark:text-zinc-300 max-w-xs pl-6">
              {t("When to call")}
              <select
                value={form.reminder_call_meeting_minutes}
                onChange={(e) => setForm({ ...form, reminder_call_meeting_minutes: Number(e.target.value) })}
                className={inputCls}
              >
                {REMINDER_MINUTES_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {t(opt.label)}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      </div>

      {/* 3. AI Caller Identity & Voice */}
      <div className={cardCls}>
        <div>
          <h3 className="text-xs font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
            <PhoneCall className="w-3.5 h-3.5 text-indigo-600" />
            {t("AI Caller Identity & Voice")}
          </h3>
          <p className="text-[11px] text-slate-400 dark:text-zinc-500 mt-0.5">
            {t("Default persona, voice, accent, and country dial code used on AI calls.")}
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <label className="block text-xs font-semibold text-slate-700 dark:text-zinc-300">
            {t("AI Caller Name")}
            <input
              type="text"
              placeholder="e.g. Sarah from Acme"
              value={form.voice_agent_name}
              onChange={(e) => setForm({ ...form, voice_agent_name: e.target.value })}
              className={inputCls}
            />
          </label>

          <label className="block text-xs font-semibold text-slate-700 dark:text-zinc-300">
            {t("Caller Tone")}
            <input
              type="text"
              placeholder="warm, professional and friendly"
              value={form.voice_agent_tone}
              onChange={(e) => setForm({ ...form, voice_agent_tone: e.target.value })}
              className={inputCls}
            />
          </label>

          <label className="block text-xs font-semibold text-slate-700 dark:text-zinc-300 sm:col-span-2">
            {t("What the Caller Offers")}
            <textarea
              rows={2}
              placeholder="e.g. local SEO and lead generation for dentists"
              value={form.voice_agent_offer}
              onChange={(e) => setForm({ ...form, voice_agent_offer: e.target.value })}
              className={`${inputCls} resize-none`}
            />
          </label>

          <label className="block text-xs font-semibold text-slate-700 dark:text-zinc-300">
            {t("Default Voice")}
            <select
              value={form.voice_agent_voice}
              onChange={(e) => setForm({ ...form, voice_agent_voice: e.target.value })}
              className={inputCls}
            >
              <option value="">{t("Default (Nova)")}</option>
              {VOICE_OPTIONS.map((v) => (
                <option key={v} value={v}>
                  {v.charAt(0).toUpperCase() + v.slice(1)}
                </option>
              ))}
            </select>
          </label>

          <label className="block text-xs font-semibold text-slate-700 dark:text-zinc-300">
            {t("Default Accent")}
            <select
              value={form.voice_agent_accent}
              onChange={(e) => setForm({ ...form, voice_agent_accent: e.target.value })}
              className={inputCls}
            >
              <option value="">{t("Default (American)")}</option>
              {ACCENT_OPTIONS.map((a) => (
                <option key={a} value={a}>
                  {a.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}
                </option>
              ))}
            </select>
          </label>

          <label className="block text-xs font-semibold text-slate-700 dark:text-zinc-300">
            {t("Default Country Dial Code")}
            <input
              type="text"
              placeholder="+91"
              value={form.default_dial_code}
              onChange={(e) => setForm({ ...form, default_dial_code: e.target.value })}
              className={inputCls}
            />
          </label>
        </div>

        <div className="pt-2">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50 transition-colors cursor-pointer"
          >
            {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
            {t("Save call settings")}
          </button>
        </div>
      </div>
    </form>
  );
}
