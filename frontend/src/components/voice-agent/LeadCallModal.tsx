"use client";
import LocalizedText from "@/components/LocalizedText";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Bell, CalendarClock, CheckCircle2, Clock, Loader2, PhoneCall, RefreshCw, Trash2, X } from "lucide-react";
import { voiceAgentApi, errorText, CallReminderItem } from "@/lib/voiceAgentApi";
import QuickCallPanel from "./QuickCallPanel";

export interface LeadCallTarget {
  id: number;
  company_name: string;
  phone?: string | null;
  /** When set, attaches directly to an existing live/completed AI call instead of creating a new pitch. */
  activeCallId?: number | null;
  /** When true, opens immediately in automatic-call live mode and attaches as soon as the 2s call starts. */
  waitingForAutoCall?: boolean;
  /** Optional initial tab ("call" | "reminder"). */
  initialTab?: "call" | "reminder";
}

interface Props {
  open: boolean;
  target: LeadCallTarget | null;
  onClose: () => void;
  notify: (message: string, type?: "info" | "success" | "error" | "warning") => void;
  onCallStarted?: () => void;
}

function toLocalDateTimeInput(d: Date): string {
  const local = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 16);
}

/**
 * Shared "Call with AI" / "Call again" / "Calling Reminder" surface for leads.
 * Opens immediately without blocking dialing on LLM pitch generation, supports switching from
 * automatic/completed calls into a fresh manual call, and lets reps schedule AI calling reminders.
 */
export default function LeadCallModal({ open, target, onClose, notify, onCallStarted }: Props) {
  const [tab, setTab] = useState<"call" | "reminder">("call");
  const [pitch, setPitch] = useState("");
  const [pitchLoading, setPitchLoading] = useState(false);
  const [manualOverride, setManualOverride] = useState(false);
  const [generation, setGeneration] = useState(0);

  // Calling Reminder tab state
  const [reminders, setReminders] = useState<CallReminderItem[]>([]);
  const [remindersLoading, setRemindersLoading] = useState(false);
  const [remTitle, setRemTitle] = useState("");
  const [remAt, setRemAt] = useState("");
  const [remNotes, setRemNotes] = useState("");
  const [remAutoCall, setRemAutoCall] = useState(true);
  const [savingReminder, setSavingReminder] = useState(false);

  const notifyRef = useRef(notify);
  notifyRef.current = notify;

  const effectiveActiveCallId = manualOverride ? null : (target?.activeCallId || null);
  const effectiveWaitingAuto = manualOverride ? false : Boolean(target?.waitingForAutoCall);

  const loadFreshPitch = useCallback(async (leadId: number) => {
    setPitchLoading(true);
    try {
      const options = await voiceAgentApi.options().catch(() => null);
      const language = options?.tenant_voice_profile?.language || "en";
      const result = await voiceAgentApi.generatePitchText({
        entity_type: "lead",
        entity_id: leadId,
        language,
      });
      setPitch(result.pitch_text || "");
    } catch (e) {
      notifyRef.current(errorText(e, "Could not prepare the AI call pitch"), "warning");
    } finally {
      setPitchLoading(false);
    }
  }, []);

  const loadReminders = useCallback(async (leadId: number) => {
    setRemindersLoading(true);
    try {
      const res = await voiceAgentApi.reminders(leadId);
      setReminders(res.reminders || []);
    } catch {
      setReminders([]);
    } finally {
      setRemindersLoading(false);
    }
  }, []);

  // Reset modal state whenever opened for a target
  useEffect(() => {
    if (!open || !target) return;
    setTab(target.initialTab || "call");
    setManualOverride(false);
    setPitch("");
    setGeneration((n) => n + 1);

    const defaultIn15 = new Date(Date.now() + 15 * 60 * 1000);
    setRemAt(toLocalDateTimeInput(defaultIn15));
    setRemTitle(`Reminder call with ${target.company_name}`);
    setRemNotes("");
    setRemAutoCall(true);
    void loadReminders(target.id);
  }, [open, target?.id, target?.activeCallId, target?.waitingForAutoCall, target?.initialTab, loadReminders]);

  // Load pitch in the background (never blocks QuickCallPanel from rendering immediately)
  useEffect(() => {
    if (!open || !target) return;
    if (effectiveWaitingAuto) {
      setPitchLoading(false);
      return;
    }
    let active = true;
    (async () => {
      if (effectiveActiveCallId) {
        setPitchLoading(true);
        try {
          const res = await voiceAgentApi.call(effectiveActiveCallId);
          const pitchText = res?.call?.pitch_text
            || (res?.call?.transcript || []).find((t) => t.role === "ai" && t.kind === "pitch")?.text
            || (res?.call?.transcript || []).find((t) => t.role === "ai")?.text;
          if (active && pitchText) setPitch(pitchText);
        } catch {
          /* QuickCallPanel handles fallback */
        } finally {
          if (active) setPitchLoading(false);
        }
      } else {
        await loadFreshPitch(target.id);
      }
    })();
    return () => { active = false; };
  }, [open, target?.id, effectiveActiveCallId, effectiveWaitingAuto, loadFreshPitch]);

  const handleSwitchToManual = useCallback(() => {
    if (!target) return;
    setTab("call");
    setManualOverride(true);
    setPitch("");
    setGeneration((n) => n + 1);
    void loadFreshPitch(target.id);
  }, [target, loadFreshPitch]);

  const applyReminderPreset = (minutesFromNow: number, label?: string) => {
    const dt = new Date(Date.now() + minutesFromNow * 60 * 1000);
    setRemAt(toLocalDateTimeInput(dt));
    if (label && target) {
      setRemTitle(`${label} · ${target.company_name}`);
    }
  };

  const applyTomorrowMorning = () => {
    const dt = new Date();
    dt.setDate(dt.getDate() + 1);
    dt.setHours(10, 0, 0, 0);
    setRemAt(toLocalDateTimeInput(dt));
    if (target) setRemTitle(`Morning calling reminder · ${target.company_name}`);
  };

  const handleCreateReminder = async (e: FormEvent) => {
    e.preventDefault();
    if (!target || !remAt) return;
    setSavingReminder(true);
    try {
      const parsed = new Date(remAt);
      if (Number.isNaN(parsed.getTime())) {
        throw new Error("Please select a valid date and time");
      }
      await voiceAgentApi.createReminder({
        entity_type: "lead",
        entity_id: target.id,
        title: remTitle.trim() || `Calling reminder: ${target.company_name}`,
        remind_at: parsed.toISOString(),
        offset_minutes: 15,
        auto_call: remAutoCall,
        to_number: target.phone || undefined,
        notes: remNotes.trim() || undefined,
      });
      notifyRef.current("Calling reminder scheduled.", "success");
      setRemNotes("");
      await loadReminders(target.id);
      onCallStarted?.();
    } catch (err) {
      notifyRef.current(errorText(err, "Could not schedule calling reminder"), "error");
    } finally {
      setSavingReminder(false);
    }
  };

  const handleCancelReminder = async (remId: number) => {
    if (!target) return;
    try {
      await voiceAgentApi.cancelReminder(remId);
      notifyRef.current("Calling reminder cancelled.", "info");
      await loadReminders(target.id);
    } catch (err) {
      notifyRef.current(errorText(err, "Could not cancel reminder"), "error");
    }
  };

  const pendingRemindersCount = reminders.filter((r) => r.status === "pending").length;

  return (
    <AnimatePresence>
      {open && target && (
        <motion.div
          className="fixed inset-0 z-[100] flex items-center justify-center p-4"
          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
        >
          <div className="absolute inset-0 bg-slate-950/60 backdrop-blur-sm" onClick={onClose} />
          <motion.div
            initial={{ opacity: 0, y: 12, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 8, scale: 0.98 }}
            className="relative max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-5 shadow-2xl dark:bg-zinc-900"
            role="dialog" aria-modal="true"
          >
            {/* Header */}
            <div className="mb-3 flex items-start justify-between gap-3">
              <div>
                <p className="flex items-center gap-2 text-sm font-bold text-slate-900 dark:text-white">
                  <PhoneCall className="h-4 w-4 text-emerald-600" />
                  <LocalizedText text={"Call with AI"} /> · {target.company_name}
                </p>
                <p className="mt-0.5 text-xs text-slate-500 dark:text-zinc-400">
                  <LocalizedText text={"Dial live with natural AI voice or schedule an automatic calling reminder."} />
                </p>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                {(effectiveActiveCallId || effectiveWaitingAuto) && (
                  <button
                    type="button"
                    onClick={handleSwitchToManual}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 px-3 py-1.5 text-xs font-bold text-white shadow-xs transition-colors"
                  >
                    <PhoneCall className="h-3.5 w-3.5" />
                    Initiate Manual Call
                  </button>
                )}
                <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 dark:hover:bg-zinc-800">
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>

            {/* Mode Switcher: Call Now vs Calling Reminder */}
            <div className="mb-4 flex items-center gap-1.5 rounded-xl bg-slate-100 dark:bg-zinc-800/80 p-1">
              <button
                type="button"
                onClick={() => setTab("call")}
                className={`flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-xs font-bold transition-all ${
                  tab === "call"
                    ? "bg-white dark:bg-zinc-900 text-emerald-700 dark:text-emerald-300 shadow-xs"
                    : "text-slate-600 dark:text-zinc-400 hover:text-slate-900 dark:hover:text-white"
                }`}
              >
                <PhoneCall className="h-3.5 w-3.5" />
                Call Now
              </button>
              <button
                type="button"
                onClick={() => setTab("reminder")}
                className={`flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-xs font-bold transition-all ${
                  tab === "reminder"
                    ? "bg-white dark:bg-zinc-900 text-indigo-700 dark:text-indigo-300 shadow-xs"
                    : "text-slate-600 dark:text-zinc-400 hover:text-slate-900 dark:hover:text-white"
                }`}
              >
                <CalendarClock className="h-3.5 w-3.5" />
                Calling Reminder
                {pendingRemindersCount > 0 && (
                  <span className="ml-1 rounded-full bg-indigo-100 dark:bg-indigo-500/20 px-1.5 py-0.5 text-[10px] font-black text-indigo-700 dark:text-indigo-300">
                    {pendingRemindersCount}
                  </span>
                )}
              </button>
            </div>

            {tab === "call" ? (
              <div className="space-y-4">
                {((!effectiveActiveCallId && !effectiveWaitingAuto) || pitch) && (
                  <div>
                    <div className="mb-1 flex items-center justify-between gap-2">
                      <label className="block text-xs font-bold text-slate-600 dark:text-zinc-300">
                        <LocalizedText text={"Call talking points / opening context"} />
                      </label>
                      {!effectiveActiveCallId && !effectiveWaitingAuto && (
                        <button
                          type="button"
                          disabled={pitchLoading}
                          onClick={() => void loadFreshPitch(target.id)}
                          className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-600 hover:text-emerald-700 dark:text-emerald-400 disabled:opacity-50"
                        >
                          <RefreshCw className={`h-3 w-3 ${pitchLoading ? "animate-spin" : ""}`} />
                          {pitchLoading ? "Generating…" : "Regenerate"}
                        </button>
                      )}
                    </div>
                    <textarea
                      value={pitch}
                      onChange={(e) => setPitch(e.target.value)}
                      readOnly={!!effectiveActiveCallId || effectiveWaitingAuto}
                      placeholder={pitchLoading ? "Preparing tailored talking points (you can already dial now)…" : "Optional talking points or context for this call…"}
                      rows={3}
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 outline-none focus:ring-2 focus:ring-emerald-400 dark:border-zinc-700 dark:bg-zinc-800 dark:text-zinc-100"
                    />
                  </div>
                )}
                <QuickCallPanel
                  key={`${target.id}-${effectiveActiveCallId || (effectiveWaitingAuto ? "auto" : "manual")}-${generation}`}
                  entityType="lead"
                  entityId={String(target.id)}
                  entityName={target.company_name}
                  defaultPhone={target.phone || null}
                  pitchText={pitch}
                  pitchLoading={pitchLoading}
                  notify={notify}
                  onCallStarted={onCallStarted}
                  initialCallId={effectiveActiveCallId}
                  autoCallLeadId={effectiveWaitingAuto ? target.id : null}
                  onPitchLoaded={(p) => setPitch((prev) => prev || p)}
                  onSwitchToManual={handleSwitchToManual}
                />
              </div>
            ) : (
              <div className="space-y-4">
                <form onSubmit={handleCreateReminder} className="space-y-3.5 rounded-2xl border border-slate-200 dark:border-zinc-700 p-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-black uppercase tracking-widest text-indigo-600 dark:text-indigo-400 flex items-center gap-1.5">
                      <Bell className="h-3.5 w-3.5" /> Schedule Calling Reminder
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      <button
                        type="button"
                        onClick={() => applyReminderPreset(15, "15-min reminder")}
                        className="rounded-lg bg-slate-100 dark:bg-zinc-800 px-2.5 py-1 text-[11px] font-semibold text-slate-700 dark:text-zinc-200 hover:bg-indigo-50 hover:text-indigo-700 dark:hover:bg-indigo-500/20"
                      >
                        In 15 min
                      </button>
                      <button
                        type="button"
                        onClick={() => applyReminderPreset(60, "1-hour reminder")}
                        className="rounded-lg bg-slate-100 dark:bg-zinc-800 px-2.5 py-1 text-[11px] font-semibold text-slate-700 dark:text-zinc-200 hover:bg-indigo-50 hover:text-indigo-700 dark:hover:bg-indigo-500/20"
                      >
                        In 1 hour
                      </button>
                      <button
                        type="button"
                        onClick={applyTomorrowMorning}
                        className="rounded-lg bg-slate-100 dark:bg-zinc-800 px-2.5 py-1 text-[11px] font-semibold text-slate-700 dark:text-zinc-200 hover:bg-indigo-50 hover:text-indigo-700 dark:hover:bg-indigo-500/20"
                      >
                        Tomorrow 10 AM
                      </button>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="mb-1 block text-xs font-bold text-slate-600 dark:text-zinc-300">
                        Reminder Title
                      </label>
                      <input
                        type="text"
                        required
                        value={remTitle}
                        onChange={(e) => setRemTitle(e.target.value)}
                        placeholder={`Reminder call with ${target.company_name}`}
                        className="w-full rounded-xl border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 px-3 py-2 text-xs font-semibold text-slate-800 dark:text-zinc-100 outline-none focus:ring-2 focus:ring-indigo-400"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs font-bold text-slate-600 dark:text-zinc-300">
                        Call / Remind At *
                      </label>
                      <input
                        type="datetime-local"
                        required
                        value={remAt}
                        onChange={(e) => setRemAt(e.target.value)}
                        className="w-full rounded-xl border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 px-3 py-2 text-xs font-semibold text-slate-800 dark:text-zinc-100 outline-none focus:ring-2 focus:ring-indigo-400"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-bold text-slate-600 dark:text-zinc-300">
                      Notes / Meeting or Demo Context (optional)
                    </label>
                    <input
                      type="text"
                      value={remNotes}
                      onChange={(e) => setRemNotes(e.target.value)}
                      placeholder="e.g. Remind 15 min before scheduled demo / confirm joining link"
                      className="w-full rounded-xl border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 px-3 py-2 text-xs text-slate-800 dark:text-zinc-100 outline-none focus:ring-2 focus:ring-indigo-400"
                    />
                  </div>

                  <label className="flex items-start gap-2.5 rounded-xl bg-indigo-50/70 dark:bg-indigo-950/30 border border-indigo-100 dark:border-indigo-900/50 p-3 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={remAutoCall}
                      onChange={(e) => setRemAutoCall(e.target.checked)}
                      className="mt-0.5 h-4 w-4 rounded text-indigo-600 focus:ring-indigo-500"
                    />
                    <div className="text-xs">
                      <span className="font-bold text-slate-800 dark:text-zinc-100">
                        Place automatic natural AI reminder call to {target.phone || "lead"}
                      </span>
                      <p className="text-[11px] text-slate-500 dark:text-zinc-400 mt-0.5">
                        Calls the prospect at the reminder time and sends an in-app + email alert to the assigned team member.
                      </p>
                    </div>
                  </label>

                  <button
                    type="submit"
                    disabled={savingReminder || !remAt}
                    className="w-full py-3 rounded-2xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold shadow-md transition-colors disabled:opacity-50 flex items-center justify-center gap-2"
                  >
                    {savingReminder ? <Loader2 className="h-4 w-4 animate-spin" /> : <CalendarClock className="h-4 w-4" />}
                    {savingReminder ? "Scheduling Reminder…" : "Save Calling Reminder"}
                  </button>
                </form>

                {/* Active & Recent Calling Reminders for this Lead */}
                <div className="rounded-2xl border border-slate-200 dark:border-zinc-700 p-4 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <p className="text-xs font-bold text-slate-700 dark:text-zinc-200">
                      Scheduled &amp; Recent Calling Reminders
                    </p>
                    <span className="text-[11px] text-slate-400">
                      B2B meetings &amp; B2C demos auto-schedule 15m before
                    </span>
                  </div>
                  {remindersLoading ? (
                    <div className="py-4 flex justify-center">
                      <Loader2 className="h-4 w-4 animate-spin text-indigo-500" />
                    </div>
                  ) : reminders.length === 0 ? (
                    <p className="text-xs text-slate-400 dark:text-zinc-500 py-2">
                      No calling reminders scheduled for this lead yet.
                    </p>
                  ) : (
                    <div className="divide-y divide-slate-100 dark:divide-zinc-800 max-h-52 overflow-y-auto">
                      {reminders.map((r) => (
                        <div key={r.id} className="py-2.5 flex items-center justify-between gap-3 text-xs">
                          <div className="min-w-0">
                            <p className="font-bold text-slate-800 dark:text-zinc-100 truncate">
                              {r.title}
                            </p>
                            <p className="text-[11px] text-slate-500 dark:text-zinc-400 flex items-center gap-2 flex-wrap mt-0.5">
                              <span className="inline-flex items-center gap-1">
                                <Clock className="h-3 w-3" />
                                Remind: {new Date(r.remind_at).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}
                              </span>
                              <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold uppercase ${
                                r.status === "pending"
                                  ? "bg-amber-100 text-amber-800 dark:bg-amber-500/20 dark:text-amber-300"
                                  : r.status === "completed"
                                    ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/20 dark:text-emerald-300"
                                    : "bg-slate-100 text-slate-600 dark:bg-zinc-800 dark:text-zinc-400"
                              }`}>
                                {r.status}
                              </span>
                              {r.auto_call && (
                                <span className="text-[10px] font-semibold text-emerald-600 dark:text-emerald-400">
                                  AI Auto-Call
                                </span>
                              )}
                            </p>
                          </div>
                          {r.status === "pending" ? (
                            <button
                              type="button"
                              onClick={() => void handleCancelReminder(r.id)}
                              title="Cancel reminder"
                              className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/40 transition-colors shrink-0"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          ) : r.ai_call_id ? (
                            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-600 shrink-0">
                              <CheckCircle2 className="h-3.5 w-3.5" /> Dialed
                            </span>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
