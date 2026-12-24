"use client";
import { createVisiblePoll } from "@/lib/visiblePoll";
import LocalizedText from "@/components/LocalizedText";

import { useState, useEffect, useRef, useMemo, useCallback } from "react";
import { motion, AnimatePresence } from "framer-motion";
import {
  Phone, Plus, X, Clock, Loader2, Check, PhoneCall, PhoneOff, Zap,
  CalendarClock, ChevronDown, ChevronUp, Trash2, Calendar, User,
  Mail, CheckCircle, Bell, Bot, AlertCircle, Mic, AudioLines, MessageCircleQuestion,
  BookOpen, Activity, Target, Radio, ArrowRight
} from "lucide-react";
import { API_BASE_URL } from "@/config";
import QuickCallPanel from "@/components/voice-agent/QuickCallPanel";
import PitchStudio from "@/components/voice-agent/PitchStudio";
import CallConsole from "@/components/voice-agent/CallConsole";
import FollowUps from "@/components/voice-agent/FollowUps";
import KnowledgeBase from "@/components/voice-agent/KnowledgeBase";
import {
  voiceAgentApi, errorText, EntityType, VoiceAgentOptions, VoiceAgentStats, VoicePitch,
} from "@/lib/voiceAgentApi";
import { cn } from "@/lib/utils";
import { useLanguage } from "@/context/LanguageContext";

const containerVariants = {
  hidden: { opacity: 0 },
  show: { opacity: 1, transition: { staggerChildren: 0.06 } },
};
const itemVariants = {
  hidden: { opacity: 0, y: 16 },
  show: { opacity: 1, y: 0, transition: { type: "spring" as const, stiffness: 120 } },
};

interface CallEntry {
  id: number;
  phone_number: string;
  received_at: string;
  duration_seconds: number | null;
  summary: string | null;
  description: string | null;
  work_done: string | null;
  important_notes?: string | null;
  assigned_to: string | null;
  assigned_to_name?: string | null;
  followup_needed: boolean;
  followup_date: string | null;
  outcome?: string | null;
  client_id: number | null;
  entity_name?: string | null;
}

interface ScheduledCall {
  id: number;
  title: string;
  scheduled_at: string | null;
  entity_type: string;
  entity_id: number | null;
  entity_name: string | null;
  entity_email: string | null;
  phone_number?: string | null;
  pitch: string | null;
  notes: string | null;
  assigned_to: string | null;
  assigned_to_name?: string | null;
  status: string;
  created_at: string;
  ai_call_id?: number | null;
  ai_call_status: string | null;
  ai_call_error?: string | null;
  ai_call_initiated_at: string | null;
  ai_call_completed_at: string | null;
}

interface AiCallLog extends CallEntry {
  entity_type: string;
  entity_id: number;
  transcript: string | null;
  recording_url: string | null;
  call_url: string | null;
  status: string;
  call_status: string;
  outcome?: string | null;
  initiated_at: string;
  completed_at: string | null;
  started_by?: number | null;
}

interface Toast {
  id: number;
  message: string;
  type: "info" | "success" | "error" | "warning";
}

let _toastId = 0;

function ToastContainer({ toasts, onRemove }: { toasts: Toast[]; onRemove: (id: number) => void }) {
  return (
    <div className="fixed top-5 right-5 z-[9999] flex flex-col gap-3 pointer-events-none">
      <AnimatePresence>
        {toasts.map((t) => (
          <motion.div key={t.id}
            initial={{ opacity: 0, x: 60, scale: 0.9 }}
            animate={{ opacity: 1, x: 0, scale: 1 }}
            exit={{ opacity: 0, x: 60, scale: 0.9 }}
            className={cn(
              "pointer-events-auto flex items-center gap-3 px-5 py-3.5 rounded-2xl shadow-2xl backdrop-blur-xl border font-bold text-sm max-w-xs",
              t.type === "success" && "bg-emerald-500/90 text-white border-emerald-400/50",
              t.type === "error"   && "bg-red-500/90 text-white border-red-400/50",
              t.type === "warning" && "bg-amber-500/90 text-white border-amber-400/50",
              t.type === "info"    && "bg-indigo-500/90 text-white border-indigo-400/50",
            )}>
            {t.type === "info"    && <Bot className="w-4 h-4 shrink-0" />}
            {t.type === "success" && <CheckCircle className="w-4 h-4 shrink-0" />}
            {t.type === "error"   && <AlertCircle className="w-4 h-4 shrink-0" />}
            {t.type === "warning" && <Bell className="w-4 h-4 shrink-0" />}
            <span className="flex-1">{t.message}</span>
            <button onClick={() => onRemove(t.id)} className="opacity-70 hover:opacity-100"><X className="w-3.5 h-3.5" /></button>
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}

function formatDuration(s: number | null) {
  if (!s) return "—";
  const m = Math.floor(s / 60);
  const sec = s % 60;
  return m > 0 ? `${m}m ${sec}s` : `${sec}s`;
}

// AI voice agent calls (past and present prefixes) live in the dedicated AI Calls tab.
// They must not appear in the Calls Logged list or count.
function isAiGeneratedCall(call: Pick<CallEntry, "summary"> | null | undefined): boolean {
  const s = (call?.summary || "").trim();
  return s.startsWith("AI Voice Call") || s.startsWith("AI Call");
}

function AiCallStatusBadge({ status }: { status: string | null }) {
  const { t } = useLanguage();
  if (!status) return null;
  const map: Record<string, { label: string; cls: string }> = {
    scheduled:   { label: "AI Scheduled",              cls: "bg-indigo-100 text-indigo-700" },
    pending:     { label: t("calls.status_calling"),   cls: "bg-violet-100 text-violet-700 animate-pulse" },
    dialed:      { label: t("calls.status_calling"),   cls: "bg-violet-100 text-violet-700 animate-pulse" },
    completed:   { label: t("calls.status_done"),      cls: "bg-emerald-100 text-emerald-700" },
    failed:      { label: t("calls.status_failed"),    cls: "bg-red-100 text-red-700" },
    "no-answer": { label: t("calls.status_no_answer"), cls: "bg-amber-100 text-amber-700" },
    cancelled:   { label: "AI Cancelled",              cls: "bg-slate-100 text-slate-500" },
  };
  const cfg = map[status] || { label: status, cls: "bg-slate-100 text-slate-600" };
  return <span className={cn("text-[10px] font-black px-2.5 py-1 rounded-full uppercase tracking-wider", cfg.cls)}>{cfg.label}</span>;
}

function AutoGrowTextarea({
  value,
  onChange,
  placeholder,
  className,
  minRows = 8,
  readOnly = false,
}: {
  value: string;
  onChange?: (e: React.ChangeEvent<HTMLTextAreaElement>) => void;
  placeholder?: string;
  className?: string;
  minRows?: number;
  readOnly?: boolean;
}) {
  const ref = useRef<HTMLTextAreaElement | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [value]);
  return (
    <textarea
      ref={ref}
      rows={minRows}
      value={value}
      onChange={onChange}
      readOnly={readOnly}
      placeholder={placeholder}
      className={cn("resize-y overflow-hidden", readOnly && "cursor-not-allowed", className)}
    />
  );
}

function CallDetailPanel({ call, onSave, isAiCall = false }: { call: CallEntry; onSave: () => void; isAiCall?: boolean }) {
  const { t } = useLanguage();
  const [form, setForm] = useState({
    summary: call.summary || "",
    description: call.description || "",
    work_done: call.work_done || "",
    important_notes: call.important_notes || "",
    assigned_to: call.assigned_to || "",
    followup_needed: call.followup_needed,
    followup_date: call.followup_date || "",
  });
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  const handleSave = async () => {
    setSaving(true);
    try {
      if (isAiCall) {
        // AI calls persist Summary + Important Notes (plus assignee / follow-up)
        // through the calling-agent-logs endpoint.
        await fetch(`${API_BASE_URL}/calling-agent-logs/${call.id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            summary: form.summary,
            important_notes: form.important_notes,
            assigned_to: form.assigned_to,
            followup_needed: form.followup_needed,
            followup_date: form.followup_date || null,
          }),
        });
      } else {
        await fetch(`${API_BASE_URL}/calls/${call.id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(form),
        });
      }
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
      onSave();
    } finally { setSaving(false); }
  };

  return (
    <div className="mt-4 pt-4 border-t border-slate-100 dark:border-zinc-800 space-y-4">
      {call.description && (
        <div className="bg-gradient-to-br from-indigo-50 to-purple-50 dark:from-indigo-950/40 dark:to-purple-950/40 rounded-2xl p-5 border border-indigo-100 dark:border-indigo-900/50">
          <p className="text-xs font-black text-indigo-500 uppercase tracking-widest mb-2">{t("calls.full_pitch_description")}</p>
          <p className="text-sm text-slate-700 dark:text-zinc-200 font-medium leading-relaxed whitespace-pre-wrap">{call.description}</p>
        </div>
      )}
      {isAiCall ? (
        <>
          <div>
            <label className="text-[10px] font-black text-slate-400 uppercase tracking-widest block mb-1.5">{t("calls.summary")}</label>
            <AutoGrowTextarea
              value={form.summary}
              readOnly
              placeholder={t("calls.summary_placeholder")}
              minRows={8}
              className="w-full px-4 py-3 bg-white dark:bg-zinc-900/80 border border-slate-200 dark:border-zinc-700 rounded-2xl text-sm font-medium outline-none focus:ring-2 focus:ring-amber-400/30 focus:border-amber-400 text-slate-700 dark:text-zinc-200"
            />
            <p className="mt-1.5 text-[10px] font-bold text-slate-400 uppercase tracking-wider">{t("calls.summary_auto_generated")}</p>
          </div>
          <div>
            <label className="text-[10px] font-black text-slate-400 uppercase tracking-widest block mb-1.5">{t("calls.important_notes")}</label>
            <textarea rows={4} value={form.important_notes} onChange={(e) => setForm({ ...form, important_notes: e.target.value })}
              placeholder={t("calls.important_notes_placeholder")} className="w-full px-4 py-3 bg-white dark:bg-zinc-900/80 border border-slate-200 dark:border-zinc-700 rounded-2xl text-sm font-medium outline-none focus:ring-2 focus:ring-emerald-400/30 focus:border-emerald-400 text-slate-700 dark:text-zinc-200 resize-y" />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="text-[10px] font-black text-slate-400 uppercase tracking-widest block mb-1.5">{t("calls.assigned_to")}</label>
              <input type="text" value={form.assigned_to} onChange={(e) => setForm({ ...form, assigned_to: e.target.value })}
                placeholder={t("calls.assign_placeholder")} className="w-full px-4 py-2.5 bg-white dark:bg-zinc-900/80 border border-slate-200 dark:border-zinc-700 rounded-2xl text-sm font-medium outline-none focus:ring-2 focus:ring-indigo-400/30 focus:border-indigo-400 text-slate-700 dark:text-zinc-200" />
            </div>
            <div className="flex flex-col justify-end">
              <label className="flex items-center gap-2.5 cursor-pointer">
                <div onClick={() => setForm({ ...form, followup_needed: !form.followup_needed })}
                  className={cn("w-11 h-6 rounded-full transition-all relative cursor-pointer", form.followup_needed ? "bg-red-500" : "bg-slate-200 dark:bg-zinc-700")}>
                  <div className={cn("absolute top-1 w-4 h-4 bg-white rounded-full shadow transition-all", form.followup_needed ? "right-1" : "left-1")} />
                </div>
                <span className="text-sm font-bold text-slate-700 dark:text-zinc-200">{t("calls.followup_needed")}</span>
              </label>
              {form.followup_needed && (
                <input type="date" value={form.followup_date} onChange={(e) => setForm({ ...form, followup_date: e.target.value })}
                  className="mt-2 px-4 py-2 bg-red-50 border border-red-200 rounded-2xl text-sm font-bold text-red-700 outline-none" />
              )}
            </div>
          </div>
        </>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="text-[10px] font-black text-slate-400 uppercase tracking-widest block mb-1.5">{t("calls.summary")}</label>
            <textarea rows={2} value={form.summary} onChange={(e) => setForm({ ...form, summary: e.target.value })}
              placeholder={t("calls.summary_placeholder")} className="w-full px-4 py-2.5 bg-white dark:bg-zinc-900/80 border border-slate-200 dark:border-zinc-700 rounded-2xl text-sm font-medium outline-none focus:ring-2 focus:ring-amber-400/30 focus:border-amber-400 text-slate-700 dark:text-zinc-200 resize-none" />
          </div>
          <div>
            <label className="text-[10px] font-black text-slate-400 uppercase tracking-widest block mb-1.5">{t("calls.work_done")}</label>
            <textarea rows={2} value={form.work_done} onChange={(e) => setForm({ ...form, work_done: e.target.value })}
              placeholder={t("calls.work_done_placeholder")} className="w-full px-4 py-2.5 bg-white dark:bg-zinc-900/80 border border-slate-200 dark:border-zinc-700 rounded-2xl text-sm font-medium outline-none focus:ring-2 focus:ring-emerald-400/30 focus:border-emerald-400 text-slate-700 dark:text-zinc-200 resize-none" />
          </div>
          <div>
            <label className="text-[10px] font-black text-slate-400 uppercase tracking-widest block mb-1.5">{t("calls.assigned_to")}</label>
            <input type="text" value={form.assigned_to} onChange={(e) => setForm({ ...form, assigned_to: e.target.value })}
              placeholder={t("calls.assign_placeholder")} className="w-full px-4 py-2.5 bg-white dark:bg-zinc-900/80 border border-slate-200 dark:border-zinc-700 rounded-2xl text-sm font-medium outline-none focus:ring-2 focus:ring-indigo-400/30 focus:border-indigo-400 text-slate-700 dark:text-zinc-200" />
          </div>
          <div className="flex flex-col justify-end">
            <label className="flex items-center gap-2.5 cursor-pointer">
              <div onClick={() => setForm({ ...form, followup_needed: !form.followup_needed })}
                className={cn("w-11 h-6 rounded-full transition-all relative cursor-pointer", form.followup_needed ? "bg-red-500" : "bg-slate-200 dark:bg-zinc-700")}>
                <div className={cn("absolute top-1 w-4 h-4 bg-white rounded-full shadow transition-all", form.followup_needed ? "right-1" : "left-1")} />
              </div>
              <span className="text-sm font-bold text-slate-700 dark:text-zinc-200">{t("calls.followup_needed")}</span>
            </label>
            {form.followup_needed && (
              <input type="date" value={form.followup_date} onChange={(e) => setForm({ ...form, followup_date: e.target.value })}
                className="mt-2 px-4 py-2 bg-red-50 border border-red-200 rounded-2xl text-sm font-bold text-red-700 outline-none" />
            )}
          </div>
        </div>
      )}
      <button onClick={handleSave} disabled={saving}
        className="flex items-center gap-2 px-5 py-2.5 bg-amber-500 hover:bg-amber-600 text-white rounded-2xl font-bold text-sm transition-all disabled:opacity-40">
        {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Check className="w-4 h-4" />}
        {saved ? t("calls.saved") : t("calls.save_changes")}
      </button>
    </div>
  );
}

function CallCard({
  call,
  isAiCall = false,
  expanded,
  onToggleExpand,
  onSave,
  selectable = false,
  selected = false,
  onToggleSelect,
}: {
  call: CallEntry;
  isAiCall?: boolean;
  expanded: boolean;
  onToggleExpand: () => void;
  onSave: () => void;
  selectable?: boolean;
  selected?: boolean;
  onToggleSelect?: () => void;
}) {
  const { t } = useLanguage();
  const showBot = isAiCall || !!call.summary?.startsWith("AI Call");
  const interested = isAiCall && call.outcome === "interested";
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2 }}
      className={cn("bg-white dark:bg-[#111111]/90 rounded-xl border p-2.5 sm:px-4 sm:py-2.5 transition-all shadow-xs group",
        selected
          ? (isAiCall ? "ring-2 ring-violet-400 border-violet-400" : "ring-2 ring-amber-400 border-amber-400")
          : interested
            ? "border-emerald-300 dark:border-emerald-500/40"
            : call.followup_needed ? "border-rose-300 dark:border-rose-500/40" : "border-slate-200/90 dark:border-white/10 hover:border-amber-500/60 dark:hover:border-amber-500/50")}>
      <div className="flex items-start sm:items-center gap-3">
        {selectable && (
          <input type="checkbox" checked={selected} onChange={onToggleSelect}
            className={cn("mt-1 sm:mt-0 w-3.5 h-3.5 rounded cursor-pointer shrink-0", isAiCall ? "text-violet-600 focus:ring-violet-500" : "text-amber-500 focus:ring-amber-500")} />
        )}
        <div className={cn("w-7 h-7 rounded-lg shrink-0 flex items-center justify-center border",
          interested ? "bg-emerald-50 dark:bg-emerald-500/10 text-emerald-600 border-emerald-200 dark:border-emerald-500/20" :
          showBot ? "bg-violet-50 dark:bg-violet-500/10 text-violet-600 border-violet-200 dark:border-violet-500/20" :
          call.summary ? "bg-emerald-50 dark:bg-emerald-500/10 text-emerald-600 border-emerald-200 dark:border-emerald-500/20" :
          "bg-amber-50 dark:bg-amber-500/10 text-amber-600 border-amber-200 dark:border-amber-500/20")}>
          {interested ? <CheckCircle className="w-3.5 h-3.5" /> : showBot ? <Bot className="w-3.5 h-3.5" /> : <PhoneCall className="w-3.5 h-3.5" />}
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-bold text-slate-900 dark:text-white text-xs truncate">{call.entity_name || call.phone_number}</span>
            {call.entity_name && <span className="text-[11px] text-slate-400 dark:text-zinc-500 font-mono">({call.phone_number})</span>}
            <span className={cn("text-[10px] font-bold px-2 py-0.2 rounded-full uppercase tracking-wider border",
              isAiCall ? "bg-violet-50 dark:bg-violet-500/10 text-violet-700 dark:text-violet-300 border-violet-200 dark:border-violet-500/20"
                       : "bg-amber-50 dark:bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-500/20")}>
              {isAiCall ? t("calls.badge_ai") : t("calls.badge_crm")}
            </span>
            {interested && <span className="text-[10px] bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border border-emerald-200 dark:border-emerald-500/20 font-bold px-2 py-0.2 rounded-full uppercase tracking-wider">{t("calls.badge_interested")}</span>}
            {!call.summary && <span className="text-[10px] bg-amber-50 dark:bg-amber-500/10 text-amber-700 dark:text-amber-400 border border-amber-200 dark:border-amber-500/20 font-bold px-2 py-0.2 rounded-full uppercase tracking-wider animate-pulse">{t("calls.needs_summary")}</span>}
            {call.followup_needed && <span className="text-[10px] bg-rose-50 dark:bg-rose-500/10 text-rose-700 dark:text-rose-400 border border-rose-200 dark:border-rose-500/20 font-bold px-2 py-0.2 rounded-full uppercase tracking-wider">{t("calls.followup_badge")}</span>}
            {call.assigned_to && <span className="text-[10px] bg-slate-100 dark:bg-white/5 text-slate-600 dark:text-zinc-300 font-semibold px-2 py-0.2 rounded-full border border-slate-200/60 dark:border-white/10">{call.assigned_to_name || call.assigned_to}</span>}
          </div>
          <div className="flex items-center gap-3 text-[11px] text-slate-500 dark:text-zinc-400 mt-0.5 flex-wrap">
            <span className="flex items-center gap-1"><Clock className="w-3 h-3 text-slate-400" />{formatDuration(call.duration_seconds)}</span>
            <span suppressHydrationWarning>{new Date(call.received_at).toLocaleString()}</span>
            {call.followup_date && <span className="text-rose-600 dark:text-rose-400 font-semibold"><LocalizedText text={"Due:"} /> {call.followup_date}</span>}
          </div>
          {call.summary && (
            <p className="text-xs text-slate-600 dark:text-zinc-300 bg-slate-50 dark:bg-white/5 px-2.5 py-1.5 rounded-lg border border-slate-200/60 dark:border-white/5 mt-1.5 line-clamp-1">{call.summary}</p>
          )}
        </div>
        <button onClick={onToggleExpand}
          className="shrink-0 p-1.5 hover:bg-slate-100 dark:hover:bg-white/10 rounded-lg transition-colors text-slate-400 hover:text-slate-600 dark:hover:text-zinc-200">
          {expanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </button>
      </div>
      <AnimatePresence>
        {expanded && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.25 }} style={{ overflow: "hidden" }}>
            <CallDetailPanel call={call} onSave={onSave} isAiCall={isAiCall} />
          </motion.div>
        )}
      </AnimatePresence>
    </motion.div>
  );
}

type WorkspaceTab = "history" | "studio" | "voice-calling" | "live" | "followups" | "knowledge" | "dashboard";
type HistoryTab = "all" | "logged" | "scheduled" | "ai-calls";

export default function CallsPage() {
  const { t } = useLanguage();
  const [workspaceTab, setWorkspaceTab] = useState<WorkspaceTab>("history");
  const [activeTab, setActiveTab] = useState<HistoryTab>("all");
  const [calls, setCalls] = useState<CallEntry[]>([]);
  const [scheduledCalls, setScheduledCalls] = useState<ScheduledCall[]>([]);
  const [aiCallLogs, setAiCallLogs] = useState<AiCallLog[]>([]);
  const [clients, setClients] = useState<any[]>([]);
  const [leads, setLeads] = useState<any[]>([]);
  const [contacts, setContacts] = useState<any[]>([]);
  const [teamUsers, setTeamUsers] = useState<{ id: number; name: string; email: string; role: string }[]>([]);
  const [loading, setLoading] = useState(true);
  const [showLogModal, setShowLogModal] = useState(false);
  const [showScheduleModal, setShowScheduleModal] = useState(false);
  const [showGenerateModal, setShowGenerateModal] = useState(false);
  const [logForm, setLogForm] = useState({ phone_number: "", duration_seconds: "", description: "", work_done: "", assigned_to: "", followup_needed: false, followup_date: "" });
  const [schedForm, setSchedForm] = useState({ title: "", scheduled_at: "", entity_type: "client", entity_id: "", phone_number: "", notes: "", assigned_to: "" });
  const [submitting, setSubmitting] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [generatedPitch, setGeneratedPitch] = useState("");
  const [genType, setGenType] = useState<"client" | "lead" | "contact">("client");
  const [genEntityId, setGenEntityId] = useState("");
  const [aiContext, setAiContext] = useState("");
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [expandedSchedId, setExpandedSchedId] = useState<number | null>(null);
  const [expandedAiId, setExpandedAiId] = useState<number | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [selectedCallIds, setSelectedCallIds] = useState<Set<number>>(new Set());
  const [selectedAiCallIds, setSelectedAiCallIds] = useState<Set<number>>(new Set());

  // AI Calling state (the embedded voice-agent workspace).
  const [voiceOptions, setVoiceOptions] = useState<VoiceAgentOptions | null>(null);
  const [voiceStats, setVoiceStats] = useState<VoiceAgentStats | null>(null);
  const [voicePitches, setVoicePitches] = useState<VoicePitch[]>([]);
  const [voiceError, setVoiceError] = useState("");
  const [requestedPitch, setRequestedPitch] = useState<VoicePitch | null>(null);
  const [voiceEntityType, setVoiceEntityType] = useState<EntityType>("lead");
  const [voiceEntityId, setVoiceEntityId] = useState("");
  const [voicePitchText, setVoicePitchText] = useState("");
  const [selectedVoicePitchId, setSelectedVoicePitchId] = useState("");

  // Manually logged calls only — the combined history adds AICall records beside them.
  const loggedCalls = calls.filter((c) => !isAiGeneratedCall(c));
  const allHistoryCalls = useMemo(() => [
    ...loggedCalls.map((c) => ({ ...c, source: "crm" as const, rowKey: `crm-${c.id}` })),
    ...aiCallLogs.map((c) => ({ ...c, source: "ai" as const, rowKey: `ai-${c.id}` })),
  ].sort((a, b) => new Date(b.received_at || 0).getTime() - new Date(a.received_at || 0).getTime()), [loggedCalls, aiCallLogs]);

  // Keep multi-select limited to what is visible in the Calls Logged list.
  useEffect(() => {
    if (selectedCallIds.size === 0) return;
    setSelectedCallIds((prev) => {
      const liveIds = new Set(loggedCalls.map((c) => c.id));
      let changed = false;
      const next = new Set<number>();
      prev.forEach((id) => {
        if (liveIds.has(id)) next.add(id);
        else changed = true;
      });
      return changed ? next : prev;
    });
  }, [loggedCalls, selectedCallIds]);

  const addToast = (message: string, type: Toast["type"] = "info", duration = 5000) => {
    const id = ++_toastId;
    setToasts((prev) => [...prev, { id, message, type }]);
    setTimeout(() => setToasts((prev) => prev.filter((t) => t.id !== id)), duration);
  };
  const removeToast = (id: number) => setToasts((prev) => prev.filter((t) => t.id !== id));

  const loadVoiceStats = useCallback(async () => {
    try { setVoiceStats(await voiceAgentApi.stats()); } catch { /* polling; keep last value */ }
  }, []);
  const loadVoicePitches = useCallback(async () => {
    try { setVoicePitches((await voiceAgentApi.pitches()).pitches); } catch { /* keep last value */ }
  }, []);
  const recheckWebhook = useCallback(async () => {
    try { setVoiceOptions(await voiceAgentApi.options(true)); } catch { /* keep last result */ }
  }, []);
  const refreshVoiceData = useCallback(async () => {
    await Promise.all([loadVoiceStats(), loadVoicePitches()]);
  }, [loadVoiceStats, loadVoicePitches]);

  useEffect(() => {
    voiceAgentApi.options()
      .then(setVoiceOptions)
      .catch((e) => setVoiceError(errorText(e, "Failed to load AI calling options")));
    refreshVoiceData();
    const poll = createVisiblePoll(loadVoiceStats, 15000, false);
    return () => poll.dispose();
  }, [refreshVoiceData, loadVoiceStats]);

  const webhookProblem = !!voiceOptions?.twilio?.webhook_problem;
  useEffect(() => {
    if (!webhookProblem) return;
    const poll = createVisiblePoll(recheckWebhook, 8000, false);
    return () => poll.dispose();
  }, [webhookProblem, recheckWebhook]);

  const useStudioPitch = (pitch: VoicePitch) => {
    setVoicePitchText(pitch.pitch_text);
    setSelectedVoicePitchId(String(pitch.id));
    if (pitch.entity_type) setVoiceEntityType(pitch.entity_type);
    if (pitch.entity_id) setVoiceEntityId(String(pitch.entity_id));
    setWorkspaceTab("voice-calling");
  };
  const openRequestedPitchInConsole = (pitch: VoicePitch) => {
    setRequestedPitch(pitch);
    setWorkspaceTab("live");
  };
  const selectedVoicePitch = voicePitches.find((p) => String(p.id) === selectedVoicePitchId) || null;

  const authHeaders = () => {
    const headers: Record<string, string> = {};
    try {
      const saved = localStorage.getItem("crm_user");
      if (saved) {
        const parsed = JSON.parse(saved);
        if (parsed.id) headers["X-User-ID"] = String(parsed.id);
        if (parsed.tenant_id && parsed.role !== "SuperAdmin") headers["X-Tenant-ID"] = String(parsed.tenant_id);
      }
    } catch (e) {}
    return headers;
  };

  const fetchAll = async () => {
    try {
      const [callsRes, schedRes, aiLogsRes] = await Promise.all([
        fetch(`${API_BASE_URL}/calls`, { headers: authHeaders() }),
        fetch(`${API_BASE_URL}/scheduled-calls`, { headers: authHeaders() }),
        fetch(`${API_BASE_URL}/calling-agent-logs`, { headers: authHeaders() }),
      ]);

      const [callsData, schedData, aiLogsData] = await Promise.all([
        callsRes.ok ? callsRes.json().catch(() => null) : null,
        schedRes.ok ? schedRes.json().catch(() => null) : null,
        aiLogsRes.ok ? aiLogsRes.json().catch(() => null) : null,
      ]);

      console.log("📞 Calls API Response:", callsData);
      console.log("📅 Scheduled Calls API Response:", schedData);
      console.log("🤖 AI Calls API Response:", aiLogsData);

      // Only commit state from valid 2xx responses so a slow/failed poll never
      // blanks out previously loaded data ("visible then invisible").
      if (callsRes.ok && callsData && Array.isArray(callsData.calls)) setCalls(callsData.calls);
      if (schedRes.ok && schedData && Array.isArray(schedData.scheduled_calls)) setScheduledCalls(schedData.scheduled_calls);
      if (aiLogsRes.ok && aiLogsData && Array.isArray(aiLogsData.calling_agent_logs)) setAiCallLogs(aiLogsData.calling_agent_logs);
    } catch (e) {
      console.error("❌ Error fetching calls:", e);
    } finally {
      setLoading(false);
    }
  };

  const loadEntityLists = async () => {
    try {
      const [clientsRes, leadsRes, contactsRes, usersRes] = await Promise.all([
        fetch(`${API_BASE_URL}/clients?per_page=100&page=1`, { headers: authHeaders() }),
        fetch(`${API_BASE_URL}/leads`, { headers: authHeaders() }),
        fetch(`${API_BASE_URL}/contacts`, { headers: authHeaders() }),
        fetch(`${API_BASE_URL}/users?role=Admin,SalesManager,Employee,ProjectMember,Intern`, { headers: authHeaders() }),
      ]);

      const [clientsData, leadsData, contactsData, usersData] = await Promise.all([
        clientsRes.ok ? clientsRes.json().catch(() => null) : null,
        leadsRes.ok ? leadsRes.json().catch(() => null) : null,
        contactsRes.ok ? contactsRes.json().catch(() => null) : null,
        usersRes.ok ? usersRes.json().catch(() => null) : null,
      ]);

      setClients((clientsData && clientsData.clients) || []);
      setLeads((leadsData && leadsData.leads) || []);
      setContacts((contactsData && contactsData.contacts) || []);
      if (usersData && Array.isArray(usersData.users)) setTeamUsers(usersData.users);
    } catch (e) {
      console.error(e);
    }
  };

  useEffect(() => {
    fetchAll();
    loadEntityLists();
  }, []);

  useEffect(() => {
    const hasPending = aiCallLogs.some(log => log.call_status === "pending");
    const poll = createVisiblePoll(async () => { await fetchAll(); }, hasPending ? 3000 : 20000, false);
    return () => poll.dispose();
  }, [aiCallLogs]);

  // Debug: Log state updates
  useEffect(() => {
    console.log("📊 Component State Updated:");
    console.log("  - calls:", calls.length, "items");
    console.log("  - scheduledCalls:", scheduledCalls.length, "items");
    console.log("  - aiCallLogs:", aiCallLogs.length, "items");
    console.log("  - loading:", loading);
    console.log("  - activeTab:", activeTab);
  }, [calls, scheduledCalls, aiCallLogs, loading, activeTab]);

  const getEntityName = (type: string, id: string) => {
    if (type === "client") {
      const c = clients.find((c) => c.id.toString() === id);
      return c?.companyName || c?.projectName || t("calls.unknown");
    }
    if (type === "lead") return leads.find((l) => l.id.toString() === id)?.company_name || t("calls.unknown");
    const c = contacts.find((c) => c.id.toString() === id);
    return c ? `${c.first_name} ${c.last_name || ""}`.trim() : t("calls.unknown");
  };
  const getEntityEmail = (type: string, id: string) => {
    if (type === "client") return clients.find((c) => c.id.toString() === id)?.email || null;
    if (type === "lead") return leads.find((l) => l.id.toString() === id)?.email || null;
    return contacts.find((c) => c.id.toString() === id)?.email || null;
  };
  const getEntityPhone = (type: string, id: string): string | null => {
    if (type === "client") return clients.find((c) => c.id.toString() === id)?.phone || null;
    if (type === "lead") return leads.find((l) => l.id.toString() === id)?.phone || null;
    return null;
  };

  const handleLogCall = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      const res = await fetch(`${API_BASE_URL}/calls`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify({
          phone_number: logForm.phone_number,
          duration_seconds: logForm.duration_seconds ? parseInt(logForm.duration_seconds) : null,
          description: logForm.description || null,
          work_done: logForm.work_done || null,
          assigned_to: logForm.assigned_to || null,
          followup_needed: logForm.followup_needed,
          followup_date: logForm.followup_date || null,
        }),
      });
      if (!res.ok) {
        addToast(t("calls.failed_log_toast") || "Failed to log call", "error");
        return;
      }
      setLogForm({ phone_number: "", duration_seconds: "", description: "", work_done: "", assigned_to: "", followup_needed: false, followup_date: "" });
      setShowLogModal(false);
      fetchAll();
    } finally { setSubmitting(false); }
  };

  const handleScheduleCall = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      const entityName = getEntityName(schedForm.entity_type, schedForm.entity_id);
      const entityEmail = getEntityEmail(schedForm.entity_type, schedForm.entity_id);
      const entityPhone = schedForm.phone_number.trim() || getEntityPhone(schedForm.entity_type, schedForm.entity_id);
      const res = await fetch(`${API_BASE_URL}/scheduled-calls`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...authHeaders() },
        body: JSON.stringify({
          title: schedForm.title,
          scheduled_at: schedForm.scheduled_at || null,
          entity_type: schedForm.entity_type,
          entity_id: schedForm.entity_id ? parseInt(schedForm.entity_id) : null,
          entity_name: entityName,
          entity_email: entityEmail,
          phone_number: entityPhone || null,
          notes: schedForm.notes || null,
          assigned_to: schedForm.assigned_to || null,
        }),
      });
      let data: any = null;
      try { data = await res.json(); } catch {}

      // Email confirmation UI rejected the send → do NOT schedule or close.
      if (data && data.cancelled) {
        addToast(t("calls.email_cancelled_toast") || "Email not sent. Call not scheduled.", "info");
        return;
      }
      if (!res.ok) {
        addToast(data?.detail || data?.message || t("calls.failed_schedule_toast") || "Failed to schedule call.", "error");
        return;
      }
      setSchedForm({ title: "", scheduled_at: "", entity_type: "client", entity_id: "", phone_number: "", notes: "", assigned_to: "" });
      setShowScheduleModal(false);
      setActiveTab("scheduled");
      fetchAll();
      addToast(
        schedForm.scheduled_at
          ? "Call scheduled — AI call will dial automatically at the scheduled time."
          : "Call scheduled — AI call is starting now.",
        "success"
      );
    } finally { setSubmitting(false); }
  };

  const handleCallScheduledNow = async (id: number) => {
    try {
      const res = await fetch(`${API_BASE_URL}/scheduled-calls/${id}/call-now`, {
        method: "POST",
        headers: authHeaders(),
      });
      if (!res.ok) {
        let data: any = null;
        try { data = await res.json(); } catch {}
        addToast(data?.detail || "Failed to start AI call.", "error");
        return;
      }
      addToast("AI call triggered — dialing now.", "success");
      fetchAll();
    } catch {
      addToast("Failed to start AI call.", "error");
    }
  };

  const handleDeleteScheduled = async (id: number) => {
    if (!confirm(t("calls.delete_scheduled_confirm"))) return;
    await fetch(`${API_BASE_URL}/scheduled-calls/${id}`, { method: "DELETE" });
    fetchAll();
  };
  const handleMarkCompleted = async (id: number) => {
    await fetch(`${API_BASE_URL}/scheduled-calls/${id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: "Completed" }),
    });
    fetchAll();
  };

  const toggleSelectCall = (id: number) => {
    const newSet = new Set(selectedCallIds);
    if (newSet.has(id)) newSet.delete(id); else newSet.add(id);
    setSelectedCallIds(newSet);
  };
  const toggleSelectAllCalls = () => {
    if (selectedCallIds.size === loggedCalls.length) setSelectedCallIds(new Set());
    else setSelectedCallIds(new Set(loggedCalls.map(c => c.id)));
  };
  const deleteSelectedCalls = async () => {
    if (selectedCallIds.size === 0) return;
    if (!confirm(t("calls.delete_selected_confirm"))) return;
    await fetch(`${API_BASE_URL}/calls/bulk?ids=${Array.from(selectedCallIds).join(',')}`, { method: 'DELETE' });
    setSelectedCallIds(new Set());
    fetchAll();
  };

  const toggleSelectAiCall = (id: number) => {
    const newSet = new Set(selectedAiCallIds);
    if (newSet.has(id)) newSet.delete(id); else newSet.add(id);
    setSelectedAiCallIds(newSet);
  };
  const toggleSelectAllAiCalls = () => {
    if (selectedAiCallIds.size === aiCallLogs.length) setSelectedAiCallIds(new Set());
    else setSelectedAiCallIds(new Set(aiCallLogs.map(c => c.id)));
  };
  const deleteSelectedAiCalls = async () => {
    if (selectedAiCallIds.size === 0) return;
    if (!confirm(t("calls.delete_selected_ai_confirm"))) return;
    await fetch(`${API_BASE_URL}/calling-agent-logs?ids=${Array.from(selectedAiCallIds).join(',')}`, { method: 'DELETE' });
    setSelectedAiCallIds(new Set());
    fetchAll();
  };


  return (
    <>
      <ToastContainer toasts={toasts} onRemove={removeToast} />
      <motion.div initial="hidden" animate="show" variants={containerVariants} className="space-y-4">

        {/* Compact Executive Header */}
        <motion.div variants={itemVariants} className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-white dark:bg-[#111111]/90 p-3 sm:px-4 sm:py-3 rounded-xl border border-slate-200/90 dark:border-white/10 shadow-xs">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-amber-500/10 dark:bg-amber-500/20 text-amber-600 dark:text-amber-400 border border-amber-500/20 flex items-center justify-center shrink-0">
              <PhoneCall className="w-4 h-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base sm:text-lg font-bold text-slate-900 dark:text-white leading-none">{t("calls.title")}</h1>
                <span className="text-xs px-2 py-0.5 rounded-full font-semibold bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20">
                  {loggedCalls.length + scheduledCalls.length} calls
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-zinc-400 mt-0.5">
                {loggedCalls.length} logged · {scheduledCalls.filter((s) => s.status === "Scheduled").length} scheduled · {aiCallLogs.length} <LocalizedText text={"AI calls"} /> </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2 shrink-0">
            <button onClick={() => setShowGenerateModal(true)}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-violet-600 hover:bg-violet-500 text-white rounded-lg font-semibold text-xs shadow-xs transition">
              <Zap className="w-3.5 h-3.5" /> <span>{t("calls.generate_pitch_call")}</span>
            </button>
            <button onClick={() => setShowScheduleModal(true)}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-indigo-600 hover:bg-indigo-500 text-white rounded-lg font-semibold text-xs shadow-xs transition">
              <CalendarClock className="w-3.5 h-3.5" /> <span>{t("calls.schedule_call")}</span>
            </button>
            <button onClick={() => setShowLogModal(true)}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-amber-600 hover:bg-amber-500 text-white rounded-lg font-semibold text-xs shadow-xs transition">
              <Plus className="w-3.5 h-3.5" /> <span>{t("calls.log_call")}</span>
            </button>
          </div>
        </motion.div>

        {/* Unified Calls workspace — one module for normal and AI calling */}
        <motion.div variants={itemVariants} className="flex gap-1.5 overflow-x-auto pb-1">
          {([
            { id: "history", label: t("calls.tab_history"), icon: PhoneCall },
            { id: "studio", label: t("calls.tab_pitch_studio"), icon: Mic },
            { id: "voice-calling", label: t("calls.tab_voice_calling"), icon: AudioLines },
            { id: "live", label: t("calls.tab_live"), icon: Radio },
            { id: "followups", label: t("calls.tab_followups"), icon: MessageCircleQuestion },
            { id: "knowledge", label: t("calls.tab_knowledge"), icon: BookOpen },
            { id: "dashboard", label: t("calls.tab_dashboard"), icon: Activity },
          ] as const).map((tab) => (
            <button key={tab.id} onClick={() => setWorkspaceTab(tab.id)}
              className={cn("flex items-center gap-1.5 whitespace-nowrap px-3 py-2 rounded-xl font-bold text-xs transition",
                workspaceTab === tab.id ? "bg-slate-900 dark:bg-white text-white dark:text-slate-900 shadow-xs" : "bg-white dark:bg-[#111111]/90 text-slate-500 dark:text-zinc-400 hover:bg-slate-100 dark:hover:bg-white/5 border border-slate-200/90 dark:border-white/10")}>
              <tab.icon className="w-3.5 h-3.5" /> {tab.label}
              {tab.id === "live" && !!voiceStats?.active_calls && (
                <span className="text-[10px] font-black bg-violet-600 text-white rounded-full px-1.5 py-0.5">{voiceStats.active_calls}</span>
              )}
            </button>
          ))}
        </motion.div>

        {workspaceTab === "history" && (
        <>
        {/* 4-KPI Metric Strip */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 sm:gap-2.5">
          <div className="bg-white dark:bg-[#111111]/90 rounded-xl p-2.5 sm:px-3 border border-slate-200/90 dark:border-white/10 flex items-center justify-between shadow-xs">
            <div>
              <p className="text-[11px] font-medium text-slate-500 dark:text-zinc-400 uppercase tracking-wider">Logged Calls</p>
              <p className="text-base sm:text-lg font-bold text-slate-900 dark:text-white leading-tight mt-0.5">{loggedCalls.length}</p>
            </div>
            <div className="w-7 h-7 rounded-lg bg-amber-500/10 text-amber-600 dark:text-amber-400 flex items-center justify-center shrink-0">
              <PhoneCall className="w-3.5 h-3.5" />
            </div>
          </div>

          <div className="bg-white dark:bg-[#111111]/90 rounded-xl p-2.5 sm:px-3 border border-slate-200/90 dark:border-white/10 flex items-center justify-between shadow-xs">
            <div>
              <p className="text-[11px] font-medium text-slate-500 dark:text-zinc-400 uppercase tracking-wider"><LocalizedText text={"Scheduled"} /></p>
              <p className="text-base sm:text-lg font-bold text-indigo-600 dark:text-indigo-400 leading-tight mt-0.5">
                {scheduledCalls.filter((s) => s.status === "Scheduled").length}
              </p>
            </div>
            <div className="w-7 h-7 rounded-lg bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 flex items-center justify-center shrink-0">
              <CalendarClock className="w-3.5 h-3.5" />
            </div>
          </div>

          <div className="bg-white dark:bg-[#111111]/90 rounded-xl p-2.5 sm:px-3 border border-slate-200/90 dark:border-white/10 flex items-center justify-between shadow-xs">
            <div>
              <p className="text-[11px] font-medium text-slate-500 dark:text-zinc-400 uppercase tracking-wider">AI Voice Calls</p>
              <p className="text-base sm:text-lg font-bold text-violet-600 dark:text-violet-400 leading-tight mt-0.5">{aiCallLogs.length}</p>
            </div>
            <div className="w-7 h-7 rounded-lg bg-violet-500/10 text-violet-600 dark:text-violet-400 flex items-center justify-center shrink-0">
              <Bot className="w-3.5 h-3.5" />
            </div>
          </div>

          <div className="bg-white dark:bg-[#111111]/90 rounded-xl p-2.5 sm:px-3 border border-slate-200/90 dark:border-white/10 flex items-center justify-between shadow-xs">
            <div>
              <p className="text-[11px] font-medium text-slate-500 dark:text-zinc-400 uppercase tracking-wider">Follow-up Due</p>
              <p className="text-base sm:text-lg font-bold text-rose-600 dark:text-rose-400 leading-tight mt-0.5">
                {loggedCalls.filter(c => c.followup_needed).length}
              </p>
            </div>
            <div className="w-7 h-7 rounded-lg bg-rose-500/10 text-rose-600 dark:text-rose-400 flex items-center justify-center shrink-0">
              <Clock className="w-3.5 h-3.5" />
            </div>
          </div>
        </div>

        {/* Tabs Toolbar */}
        <motion.div variants={itemVariants} className="flex items-center gap-1 bg-white dark:bg-[#111111]/90 p-1.5 rounded-xl border border-slate-200/90 dark:border-white/10 shadow-xs w-fit overflow-x-auto max-w-full">
          <button onClick={() => setActiveTab("all")}
            className={cn("flex items-center gap-1.5 px-3 py-1 rounded-lg font-semibold text-xs transition",
              activeTab === "all" ? "bg-slate-800 dark:bg-slate-200 text-white dark:text-slate-900 shadow-xs" : "text-slate-600 dark:text-zinc-400 hover:bg-slate-100 dark:hover:bg-white/5")}>
            <AudioLines className="w-3.5 h-3.5" /> <span>{t("calls.tab_all")}</span>
            <span className={cn("text-[10px] px-1.5 py-0.2 rounded-full font-bold",
              activeTab === "all" ? "bg-white/20 text-white dark:bg-slate-900/10 dark:text-slate-900" : "bg-slate-200/70 dark:bg-white/10 text-slate-500 dark:text-zinc-400")}>{allHistoryCalls.length}</span>
          </button>
          <button onClick={() => setActiveTab("logged")}
            className={cn("flex items-center gap-1.5 px-3 py-1 rounded-lg font-semibold text-xs transition",
              activeTab === "logged" ? "bg-amber-500 text-white shadow-xs" : "text-slate-600 dark:text-zinc-400 hover:bg-slate-100 dark:hover:bg-white/5")}>
            <PhoneCall className="w-3.5 h-3.5" /> <span>{t("calls.tab_logged")}</span>
            <span className={cn("text-[10px] px-1.5 py-0.2 rounded-full font-bold",
              activeTab === "logged" ? "bg-white/20 text-white" : "bg-slate-200/70 dark:bg-white/10 text-slate-500 dark:text-zinc-400")}>{loggedCalls.length}</span>
          </button>
          <button onClick={() => setActiveTab("scheduled")}
            className={cn("flex items-center gap-1.5 px-3 py-1 rounded-lg font-semibold text-xs transition",
              activeTab === "scheduled" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-600 dark:text-zinc-400 hover:bg-slate-100 dark:hover:bg-white/5")}>
            <CalendarClock className="w-3.5 h-3.5" /> <span>{t("calls.tab_scheduled")}</span>
            <span className={cn("text-[10px] px-1.5 py-0.2 rounded-full font-bold",
              activeTab === "scheduled" ? "bg-white/20 text-white" : "bg-slate-200/70 dark:bg-white/10 text-slate-500 dark:text-zinc-400")}>{scheduledCalls.filter((s) => s.status === "Scheduled").length}</span>
          </button>
          <button onClick={() => setActiveTab("ai-calls")}
            className={cn("flex items-center gap-1.5 px-3 py-1 rounded-lg font-semibold text-xs transition",
              activeTab === "ai-calls" ? "bg-violet-600 text-white shadow-xs" : "text-slate-600 dark:text-zinc-400 hover:bg-slate-100 dark:hover:bg-white/5")}>
            <Bot className="w-3.5 h-3.5" /> <span>{t("calls.tab_ai")}</span>
            {aiCallLogs.length > 0 && (
              <span className={cn("text-[10px] px-1.5 py-0.2 rounded-full font-bold",
                activeTab === "ai-calls" ? "bg-white/20 text-white" : "bg-slate-200/70 dark:bg-white/10 text-slate-500 dark:text-zinc-400")}>{aiCallLogs.length}</span>
            )}
          </button>
        </motion.div>

        {/* Tab Content */}
        <AnimatePresence mode="wait">

          {/* Combined Call History */}
          {activeTab === "all" && (
            <motion.div key="all" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }} className="space-y-1.5">
              {loading ? (
                <div className="flex justify-center py-24"><Loader2 className="w-8 h-8 animate-spin text-slate-500" /></div>
              ) : allHistoryCalls.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-28 text-slate-400 gap-4">
                  <PhoneOff className="w-14 h-14 opacity-30" />
                  <p className="font-bold text-lg">{t("calls.no_logged")}</p>
                  <button onClick={() => setShowLogModal(true)} className="text-amber-600 font-bold hover:underline">{t("calls.log_first")}</button>
                </div>
              ) : (
                allHistoryCalls.map((call) => (
                  <CallCard
                    key={call.rowKey}
                    call={call}
                    isAiCall={call.source === "ai"}
                    expanded={(call.source === "ai" ? expandedAiId : expandedId) === call.id}
                    onToggleExpand={() => call.source === "ai"
                      ? setExpandedAiId(expandedAiId === call.id ? null : call.id)
                      : setExpandedId(expandedId === call.id ? null : call.id)}
                    onSave={fetchAll}
                  />
                ))
              )}
            </motion.div>
          )}

          {/* Logged Calls */}
          {activeTab === "logged" && (
            <motion.div key="logged" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }} className="space-y-1.5">
              {loggedCalls.length > 0 && !loading && (
                <div className="flex items-center justify-between bg-slate-50 dark:bg-zinc-800/50 p-3 rounded-2xl">
                  <label className="flex items-center gap-3 cursor-pointer pl-2">
                    <input type="checkbox" checked={selectedCallIds.size === loggedCalls.length && loggedCalls.length > 0} onChange={toggleSelectAllCalls}
                      className="w-4 h-4 rounded text-amber-500 focus:ring-amber-500 cursor-pointer" />
                    <span className="text-sm font-bold text-slate-600 dark:text-zinc-300">{t("calls.select_all")}</span>
                  </label>
                  {selectedCallIds.size > 0 && (
                    <button onClick={deleteSelectedCalls} className="flex items-center gap-2 px-4 py-2 bg-red-100 hover:bg-red-200 text-red-700 rounded-xl text-sm font-bold transition-colors">
                      <Trash2 className="w-4 h-4" /> {t("calls.delete_count").replace("{count}", String(selectedCallIds.size))}
                    </button>
                  )}
                </div>
              )}
              {loading ? (
                <div className="flex justify-center py-24"><Loader2 className="w-8 h-8 animate-spin text-amber-500" /></div>
              ) : loggedCalls.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-28 text-slate-400 gap-4">
                  <PhoneOff className="w-14 h-14 opacity-30" />
                  <p className="font-bold text-lg">{t("calls.no_logged")}</p>
                  <button onClick={() => setShowLogModal(true)} className="text-amber-600 font-bold hover:underline">{t("calls.log_first")}</button>
                </div>
              ) : (
                loggedCalls.map((call) => (
                  <CallCard
                    key={call.id}
                    call={call}
                    expanded={expandedId === call.id}
                    onToggleExpand={() => setExpandedId(expandedId === call.id ? null : call.id)}
                    onSave={fetchAll}
                    selectable
                    selected={selectedCallIds.has(call.id)}
                    onToggleSelect={() => toggleSelectCall(call.id)}
                  />
                ))
              )}
            </motion.div>
          )}

          {/* Scheduled Calls */}
          {activeTab === "scheduled" && (
            <motion.div key="scheduled" variants={containerVariants} initial="hidden" animate="show" exit="hidden" className="space-y-1.5">
              {loading ? (
                <div className="flex justify-center py-24"><Loader2 className="w-8 h-8 animate-spin text-indigo-500" /></div>
              ) : scheduledCalls.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-28 text-slate-400 gap-4">
                  <CalendarClock className="w-14 h-14 opacity-30" />
                  <p className="font-bold text-lg">{t("calls.no_scheduled")}</p>
                  <button onClick={() => setShowScheduleModal(true)} className="text-indigo-600 font-bold hover:underline">{t("calls.schedule_first")}</button>
                </div>
              ) : (
                scheduledCalls.map((sc) => (
                  <motion.div key={sc.id} variants={itemVariants} initial="hidden" animate="show"
                    className={cn("bg-white dark:bg-[#111111]/90 rounded-xl border p-2.5 sm:px-4 sm:py-2.5 transition-all shadow-xs group",
                      sc.status === "Completed" ? "opacity-75 border-slate-200/80 dark:border-white/5" : "border-slate-200/90 dark:border-white/10 hover:border-indigo-500/60 dark:hover:border-indigo-500/50")}>
                    <div className="flex items-start sm:items-center gap-3">
                      <div className={cn("w-7 h-7 rounded-lg shrink-0 flex items-center justify-center border",
                        sc.status === "Completed" ? "bg-emerald-50 dark:bg-emerald-500/10 text-emerald-600 border-emerald-200 dark:border-emerald-500/20" : "bg-indigo-50 dark:bg-indigo-500/10 text-indigo-600 border-indigo-200 dark:border-indigo-500/20")}>
                        {sc.status === "Completed" ? <CheckCircle className="w-3.5 h-3.5" /> : <CalendarClock className="w-3.5 h-3.5" />}
                      </div>
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-bold text-slate-900 dark:text-white text-xs truncate">{sc.title}</span>
                          <span className={cn("text-[10px] font-bold px-2 py-0.2 rounded-full uppercase tracking-wider border",
                            sc.status === "Completed" ? "bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border-emerald-200 dark:border-emerald-500/20" : "bg-indigo-50 dark:bg-indigo-500/10 text-indigo-700 dark:text-indigo-400 border-indigo-200 dark:border-indigo-500/20")}>{sc.status}</span>
                          {sc.pitch && <span className="text-[10px] bg-purple-50 dark:bg-purple-500/10 text-purple-700 dark:text-purple-400 border border-purple-200 dark:border-purple-500/20 font-bold px-2 py-0.2 rounded-full">{t("calls.pitch_ready")}</span>}
                          <AiCallStatusBadge status={sc.ai_call_status} />
                        </div>
                        <div className="flex items-center gap-3 text-[11px] text-slate-500 dark:text-zinc-400 mt-0.5 flex-wrap">
                          {sc.entity_name && <span className="font-semibold text-slate-700 dark:text-zinc-200">{sc.entity_name} ({sc.entity_type})</span>}
                          {sc.phone_number && <span className="font-mono text-slate-600 dark:text-zinc-300">{sc.phone_number}</span>}
                          {sc.scheduled_at && <span suppressHydrationWarning>{new Date(sc.scheduled_at).toLocaleString()}</span>}
                          {sc.entity_email && <span className="truncate max-w-[150px]">{sc.entity_email}</span>}
                          {sc.assigned_to && <span className="text-slate-400">→ {sc.assigned_to_name || sc.assigned_to}</span>}
                        </div>
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        {sc.status !== "Completed" && sc.ai_call_status !== "pending" && sc.ai_call_status !== "dialed" && (
                          <button onClick={() => handleCallScheduledNow(sc.id)} title="Call Now via AI"
                            className="p-1.5 hover:bg-violet-50 dark:hover:bg-violet-900/20 rounded-lg transition-colors text-slate-400 hover:text-violet-600">
                            <PhoneCall className="w-3.5 h-3.5" />
                          </button>
                        )}
                        {sc.status !== "Completed" && (
                          <button onClick={() => handleMarkCompleted(sc.id)} title={t("calls.mark_completed")}
                            className="p-1.5 hover:bg-emerald-50 dark:hover:bg-emerald-900/20 rounded-lg transition-colors text-slate-400 hover:text-emerald-600">
                            <CheckCircle className="w-3.5 h-3.5" />
                          </button>
                        )}
                        <button onClick={() => setExpandedSchedId(expandedSchedId === sc.id ? null : sc.id)}
                          className="p-1.5 hover:bg-slate-100 dark:hover:bg-white/10 rounded-lg transition-colors text-slate-400 hover:text-slate-600">
                          {expandedSchedId === sc.id ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                        </button>
                        <button onClick={() => handleDeleteScheduled(sc.id)}
                          className="p-1.5 hover:bg-rose-50 dark:hover:bg-rose-950/20 rounded-lg transition-colors text-slate-400 hover:text-rose-500">
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                    <AnimatePresence>
                      {expandedSchedId === sc.id && (
                        <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.25 }} style={{ overflow: "hidden" }}>
                          <div className="mt-4 pt-4 border-t border-slate-100 dark:border-zinc-800 space-y-4">
                            {sc.pitch && (
                              <div className="bg-gradient-to-br from-purple-50 to-indigo-50 dark:from-purple-950/40 dark:to-indigo-950/40 rounded-2xl p-5 border border-purple-100 dark:border-purple-900/50">
                                <div className="flex items-center justify-between mb-3">
                                 <p className="text-xs font-black text-purple-600 uppercase tracking-widest">{t("calls.ai_call_pitch")}</p>
                                 <button onClick={() => navigator.clipboard.writeText(sc.pitch!)}
                                   className="text-xs font-bold text-purple-600 hover:text-purple-800 bg-purple-100 hover:bg-purple-200 px-3 py-1 rounded-lg transition-colors">{t("calls.copy")}</button>
                                </div>
                                <p className="text-sm text-slate-700 dark:text-zinc-200 font-medium leading-relaxed whitespace-pre-wrap">{sc.pitch}</p>
                              </div>
                            )}
                            {sc.notes && (
                              <div className="bg-slate-50 dark:bg-zinc-800/50 rounded-2xl p-4">
                                 <p className="text-xs font-black text-slate-400 uppercase tracking-widest mb-2">{t("calls.notes")}</p>
                                <p className="text-sm text-slate-700 dark:text-zinc-300">{sc.notes}</p>
                              </div>
                            )}
                            {sc.ai_call_error && (
                              <div className="bg-rose-50 dark:bg-rose-950/20 rounded-2xl p-4 border border-rose-100 dark:border-rose-900/40">
                                <p className="text-xs font-black text-rose-600 uppercase tracking-widest mb-1">AI Call Error</p>
                                <p className="text-sm text-rose-700 dark:text-rose-300">{sc.ai_call_error}</p>
                              </div>
                            )}
                          </div>
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </motion.div>
                ))
              )}
            </motion.div>
          )}

          {/* AI Calls Tab */}
          {activeTab === "ai-calls" && (
            <motion.div key="ai-calls" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }} className="space-y-1.5">
              {loading ? (
                <div className="flex justify-center py-24"><Loader2 className="w-8 h-8 animate-spin text-violet-500" /></div>
              ) : aiCallLogs.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-28 text-slate-400 gap-4">
                  <Bot className="w-14 h-14 opacity-30" />
                  <p className="font-bold text-lg">{t("calls.no_ai_calls")}</p>
                </div>
              ) : (
                <>
                  <div className="flex items-center justify-between bg-violet-50/50 dark:bg-violet-900/10 p-3 rounded-2xl">
                    <label className="flex items-center gap-3 cursor-pointer pl-2">
                      <input type="checkbox" checked={selectedAiCallIds.size === aiCallLogs.length && aiCallLogs.length > 0} onChange={toggleSelectAllAiCalls}
                        className="w-4 h-4 rounded text-violet-600 focus:ring-violet-500 cursor-pointer" />
                      <span className="text-sm font-bold text-violet-700 dark:text-violet-300">{t("calls.select_all")}</span>
                    </label>
                    {selectedAiCallIds.size > 0 && (
                      <button onClick={deleteSelectedAiCalls} className="flex items-center gap-2 px-4 py-2 bg-red-100 hover:bg-red-200 text-red-700 rounded-xl text-sm font-bold transition-colors">
                        <Trash2 className="w-4 h-4" /> {t("calls.delete_count").replace("{count}", String(selectedAiCallIds.size))}
                      </button>
                    )}
                  </div>
                  {aiCallLogs.map((log) => (
                    <CallCard
                      key={log.id}
                      call={log}
                      isAiCall
                      expanded={expandedAiId === log.id}
                      onToggleExpand={() => setExpandedAiId(expandedAiId === log.id ? null : log.id)}
                      onSave={fetchAll}
                      selectable
                      selected={selectedAiCallIds.has(log.id)}
                      onToggleSelect={() => toggleSelectAiCall(log.id)}
                    />
                  ))}
                </>
              )}
            </motion.div>
          )}

        </AnimatePresence>
        </>
        )}

        {workspaceTab !== "history" && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="space-y-4">
            {voiceError ? (
              <div className="p-6 rounded-2xl bg-red-50 dark:bg-red-950/30 text-red-700 dark:text-red-300 font-bold">{voiceError}</div>
            ) : !voiceOptions ? (
              <div className="py-20 flex justify-center"><Loader2 className="w-8 h-8 animate-spin text-violet-500" /></div>
            ) : (
              <>
                {/* Keep the studio and console mounted so in-progress work survives tab switches. */}
                <div className={workspaceTab === "studio" ? "" : "hidden"}>
                  <PitchStudio options={voiceOptions} notify={addToast} onStartCall={useStudioPitch} onPitchesChanged={refreshVoiceData} />
                </div>
                <div className={workspaceTab === "live" ? "" : "hidden"}>
                  <CallConsole options={voiceOptions} notify={addToast} requestedPitch={requestedPitch}
                    onRequestHandled={() => setRequestedPitch(null)} onRecheck={recheckWebhook} />
                </div>

                {workspaceTab === "voice-calling" && (
                  <div className="bg-white dark:bg-[#111111]/90 rounded-2xl border border-slate-200/90 dark:border-white/10 p-4 sm:p-6 space-y-5 shadow-xs">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <h2 className="text-lg font-black text-slate-900 dark:text-white flex items-center gap-2">
                          <AudioLines className="w-5 h-5 text-violet-600" /> {t("calls.tab_voice_calling")}
                        </h2>
                        <p className="text-xs text-slate-500 dark:text-zinc-400 mt-1">{t("calls.voice_calling_desc")}</p>
                      </div>
                      <button onClick={() => setWorkspaceTab("studio")}
                        className="flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-bold bg-violet-50 dark:bg-violet-500/10 text-violet-700 dark:text-violet-300 hover:bg-violet-100 dark:hover:bg-violet-500/20">
                        <Mic className="w-3.5 h-3.5" /> {t("calls.tab_pitch_studio")}
                      </button>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="text-[10px] font-black text-slate-400 uppercase tracking-widest block mb-1.5">{t("calls.type")}</label>
                        <select value={voiceEntityType}
                          onChange={(e) => { setVoiceEntityType(e.target.value as EntityType); setVoiceEntityId(""); setSelectedVoicePitchId(""); }}
                          className="w-full px-3 py-2.5 rounded-xl bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 text-sm font-bold text-slate-700 dark:text-zinc-200 outline-none">
                          <option value="client"><LocalizedText text={"Client"} /></option>
                          <option value="lead"><LocalizedText text={"Lead"} /></option>
                          <option value="contact"><LocalizedText text={"Contact"} /></option>
                        </select>
                      </div>
                      <div>
                        <label className="text-[10px] font-black text-slate-400 uppercase tracking-widest block mb-1.5">{t("calls.select_entity").replace("{entity}", voiceEntityType)}</label>
                        <select value={voiceEntityId} onChange={(e) => { setVoiceEntityId(e.target.value); setSelectedVoicePitchId(""); }}
                          className="w-full px-3 py-2.5 rounded-xl bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 text-sm font-bold text-slate-700 dark:text-zinc-200 outline-none">
                          <option value="">{t("calls.manual_number_option")}</option>
                          {voiceEntityType === "client" && clients.map((c) => <option key={c.id} value={c.id}>{c.companyName || c.projectName || c.email}</option>)}
                          {voiceEntityType === "lead" && leads.map((l) => <option key={l.id} value={l.id}>{l.company_name || l.email}</option>)}
                          {voiceEntityType === "contact" && contacts.map((c) => <option key={c.id} value={c.id}>{c.first_name} {c.last_name || ""}</option>)}
                        </select>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-[2fr_1fr] gap-3">
                      <div>
                        <label className="text-[10px] font-black text-slate-400 uppercase tracking-widest block mb-1.5">{t("calls.voice_pitch")}</label>
                        <textarea value={voicePitchText} onChange={(e) => { setVoicePitchText(e.target.value); setSelectedVoicePitchId(""); }}
                          placeholder={t("calls.voice_pitch_placeholder")} rows={4}
                          className="w-full px-3 py-2.5 rounded-xl bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 text-sm font-medium text-slate-700 dark:text-zinc-200 outline-none resize-y" />
                      </div>
                      <div className="space-y-2">
                        <label className="text-[10px] font-black text-slate-400 uppercase tracking-widest block mb-1.5">{t("calls.saved_pitches")}</label>
                        <select value={selectedVoicePitchId}
                          onChange={(e) => {
                            setSelectedVoicePitchId(e.target.value);
                            const p = voicePitches.find((pitch) => String(pitch.id) === e.target.value);
                            if (p) {
                              setVoicePitchText(p.pitch_text);
                              if (p.entity_type) setVoiceEntityType(p.entity_type);
                              if (p.entity_id) setVoiceEntityId(String(p.entity_id));
                            }
                          }}
                          className="w-full px-3 py-2.5 rounded-xl bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 text-sm font-bold text-slate-700 dark:text-zinc-200 outline-none">
                          <option value="">{t("calls.select_pitch")}</option>
                          {voicePitches.map((p) => <option key={p.id} value={p.id}>{p.title || `#${p.id}`}</option>)}
                        </select>
                        {selectedVoicePitch && (
                          <button onClick={() => openRequestedPitchInConsole(selectedVoicePitch)}
                            className="w-full flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl text-xs font-bold bg-slate-900 dark:bg-white text-white dark:text-slate-900">
                            {t("calls.open_live")} <ArrowRight className="w-3.5 h-3.5" />
                          </button>
                        )}
                        {!voicePitchText && <p className="text-[11px] text-slate-500">{t("calls.no_pitch")}</p>}
                      </div>
                    </div>

                    <QuickCallPanel
                      key={`voice-${voiceEntityType}-${voiceEntityId}-${selectedVoicePitchId}`}
                      entityType={voiceEntityType}
                      entityId={voiceEntityId}
                      entityName={voiceEntityId ? getEntityName(voiceEntityType, voiceEntityId) : ""}
                      defaultPhone={voiceEntityId ? getEntityPhone(voiceEntityType, voiceEntityId) : null}
                      pitchText={voicePitchText}
                      notify={addToast}
                      onCallStarted={() => { fetchAll(); loadVoiceStats(); }}
                    />
                  </div>
                )}

                {workspaceTab === "followups" && <FollowUps notify={addToast} onChanged={() => { loadVoiceStats(); fetchAll(); }} />}
                {workspaceTab === "knowledge" && <KnowledgeBase notify={addToast} />}

                {workspaceTab === "dashboard" && (
                  <div className="space-y-4">
                    <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                      {[
                        { label: t("calls.total_ai_calls"), value: voiceStats?.total_calls ?? "—", icon: PhoneCall, cls: "bg-violet-50 text-violet-600 dark:bg-violet-500/10 dark:text-violet-300" },
                        { label: t("calls.live_now"), value: voiceStats?.active_calls ?? "—", icon: Radio, cls: "bg-emerald-50 text-emerald-600 dark:bg-emerald-500/10 dark:text-emerald-300" },
                        { label: t("calls.avg_interest"), value: voiceStats?.avg_interest != null ? `${voiceStats.avg_interest}%` : "—", icon: Target, cls: "bg-sky-50 text-sky-600 dark:bg-sky-500/10 dark:text-sky-300" },
                        { label: t("calls.need_follow_up"), value: voiceStats ? voiceStats.open_follow_ups + voiceStats.escalated : "—", icon: AlertCircle, cls: "bg-amber-50 text-amber-600 dark:bg-amber-500/10 dark:text-amber-300" },
                      ].map((card) => (
                        <div key={card.label} className="bg-white dark:bg-[#111111]/90 rounded-2xl border border-slate-200/90 dark:border-white/10 p-4 flex items-center gap-3 shadow-xs">
                          <div className={cn("p-2.5 rounded-xl", card.cls)}><card.icon className="w-5 h-5" /></div>
                          <div>
                            <p className="text-2xl font-black text-slate-800 dark:text-white">{card.value}</p>
                            <p className="text-[10px] font-black uppercase tracking-widest text-slate-400">{card.label}</p>
                          </div>
                        </div>
                      ))}
                    </div>

                    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                      <div className="bg-white dark:bg-[#111111]/90 rounded-2xl border border-slate-200/90 dark:border-white/10 p-5 shadow-xs">
                        <h3 className="text-sm font-black text-slate-900 dark:text-white mb-3">{t("calls.recent_ai_calls")}</h3>
                        {aiCallLogs.length === 0 ? (
                          <p className="text-xs text-slate-500">{t("calls.no_ai_calls")}</p>
                        ) : (
                          <div className="space-y-2">
                            {aiCallLogs.slice(0, 5).map((log) => (
                              <button key={log.id} onClick={() => { setExpandedAiId(log.id); setWorkspaceTab("history"); setActiveTab("ai-calls"); }}
                                className="w-full flex items-center justify-between gap-3 p-2.5 rounded-xl bg-slate-50 dark:bg-white/5 text-left hover:bg-slate-100 dark:hover:bg-white/10">
                                <span className="text-xs font-bold text-slate-700 dark:text-zinc-200 truncate">{log.entity_name || log.phone_number}</span>
                                <span className="text-[10px] font-bold text-violet-600 dark:text-violet-300 uppercase">{log.status}</span>
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                      <div className="bg-white dark:bg-[#111111]/90 rounded-2xl border border-slate-200/90 dark:border-white/10 p-5 shadow-xs">
                        <h3 className="text-sm font-black text-slate-900 dark:text-white mb-3">{t("calls.quick_actions")}</h3>
                        <div className="grid grid-cols-2 gap-2">
                          {[
                            { label: t("calls.tab_pitch_studio"), icon: Mic, tab: "studio" as const },
                            { label: t("calls.tab_voice_calling"), icon: AudioLines, tab: "voice-calling" as const },
                            { label: t("calls.tab_live"), icon: Radio, tab: "live" as const },
                            { label: t("calls.tab_history"), icon: PhoneCall, tab: "history" as const },
                          ].map((action) => (
                            <button key={action.tab} onClick={() => setWorkspaceTab(action.tab)}
                              className="flex items-center gap-2 p-3 rounded-xl bg-slate-50 dark:bg-white/5 text-xs font-bold text-slate-700 dark:text-zinc-200 hover:bg-slate-100 dark:hover:bg-white/10">
                              <action.icon className="w-4 h-4 text-violet-600" /> {action.label}
                            </button>
                          ))}
                        </div>
                      </div>
                    </div>
                  </div>
                )}
              </>
            )}
          </motion.div>
        )}

        {/* Log Call Modal */}
        <AnimatePresence>
          {showLogModal && (
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
              className="fixed inset-0 bg-slate-900/50 backdrop-blur-md flex items-center justify-center z-50 p-4">
              <motion.div initial={{ scale: 0.95, y: 20 }} animate={{ scale: 1, y: 0 }} exit={{ scale: 0.95, y: 20 }}
                className="bg-white dark:bg-zinc-900/95 backdrop-blur-2xl rounded-[2rem] border border-slate-200 dark:border-zinc-700 shadow-2xl w-full max-w-lg p-8 relative max-h-[90vh] overflow-y-auto">
                <button onClick={() => setShowLogModal(false)} className="absolute top-6 right-6 text-slate-400 hover:text-slate-700"><X className="w-5 h-5" /></button>
                <h2 className="text-2xl font-black text-slate-800 dark:text-zinc-100 mb-6 flex items-center gap-3">
                  <div className="p-2 bg-amber-50 text-amber-600 rounded-xl"><Phone className="w-5 h-5" /></div>
                  {t("calls.log_new_call")}
                </h2>
                <form onSubmit={handleLogCall} className="space-y-5">
                  <div className="grid grid-cols-2 gap-4">
                    <div className="col-span-2">
                      <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">{t("calls.phone_number")}</label>
                      <input type="text" required placeholder="+91 98765 43210" value={logForm.phone_number}
                        onChange={(e) => setLogForm({ ...logForm, phone_number: e.target.value })}
                        className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-amber-400/30 focus:border-amber-400" />
                    </div>
                    <div>
                      <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">{t("calls.duration_seconds")}</label>
                      <input type="number" placeholder="e.g. 180" min={0} value={logForm.duration_seconds}
                        onChange={(e) => setLogForm({ ...logForm, duration_seconds: e.target.value })}
                        className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-amber-400/30" />
                    </div>
                    <div>
                      <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">{t("calls.assigned_to")}</label>
                      <select value={logForm.assigned_to} onChange={(e) => setLogForm({ ...logForm, assigned_to: e.target.value })}
                        className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-indigo-400/30">
                        <option value="">{t("calls.select_team_member")}</option>
                        {teamUsers.map((u) => <option key={u.id} value={String(u.id)}>{u.name}</option>)}
                      </select>
                    </div>
                  </div>
                  <div>
                    <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">{t("calls.description")}</label>
                    <textarea rows={3} placeholder={t("calls.description_placeholder")} value={logForm.description}
                      onChange={(e) => setLogForm({ ...logForm, description: e.target.value })}
                      className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-amber-400/30 resize-none" />
                  </div>
                  <div>
                    <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">{t("calls.work_done")}</label>
                    <textarea rows={2} placeholder={t("calls.work_done_placeholder")} value={logForm.work_done}
                      onChange={(e) => setLogForm({ ...logForm, work_done: e.target.value })}
                      className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-emerald-400/30 resize-none" />
                  </div>
                  <div className="flex items-center gap-4">
                    <label className="flex items-center gap-2.5 cursor-pointer">
                      <div onClick={() => setLogForm({ ...logForm, followup_needed: !logForm.followup_needed })}
                        className={cn("w-11 h-6 rounded-full transition-all relative cursor-pointer", logForm.followup_needed ? "bg-red-500" : "bg-slate-200 dark:bg-zinc-700")}>
                        <div className={cn("absolute top-1 w-4 h-4 bg-white rounded-full shadow transition-all", logForm.followup_needed ? "right-1" : "left-1")} />
                      </div>
                      <span className="text-sm font-bold text-slate-700 dark:text-zinc-200">{t("calls.followup_needed")}</span>
                    </label>
                    {logForm.followup_needed && (
                      <input type="date" value={logForm.followup_date}
                        onChange={(e) => setLogForm({ ...logForm, followup_date: e.target.value })}
                        className="px-4 py-2 bg-red-50 border border-red-200 rounded-2xl text-sm font-bold text-red-700 outline-none" />
                    )}
                  </div>
                  <button type="submit" disabled={submitting}
                    className="w-full py-4 bg-gradient-to-r from-amber-500 to-orange-500 text-white rounded-2xl font-bold shadow-lg hover:-translate-y-0.5 transition-all disabled:opacity-50 flex items-center justify-center gap-2">
                    {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Phone className="w-4 h-4" />}
                    {t("calls.save_call_log")}
                  </button>
                </form>
              </motion.div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Schedule Call Modal */}
        <AnimatePresence>
          {showScheduleModal && (
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
              className="fixed inset-0 bg-slate-900/50 backdrop-blur-md flex items-center justify-center z-50 p-4">
              <motion.div initial={{ scale: 0.95, y: 20 }} animate={{ scale: 1, y: 0 }} exit={{ scale: 0.95, y: 20 }}
                className="bg-white dark:bg-zinc-900/95 backdrop-blur-2xl rounded-[2rem] border border-slate-200 dark:border-zinc-700 shadow-2xl w-full max-w-xl p-8 relative max-h-[90vh] overflow-y-auto">
                <button onClick={() => setShowScheduleModal(false)} className="absolute top-6 right-6 text-slate-400 hover:text-slate-700"><X className="w-5 h-5" /></button>
                <h2 className="text-2xl font-black text-slate-800 dark:text-zinc-100 mb-6 flex items-center gap-3">
                  <div className="p-2 bg-indigo-50 text-indigo-600 rounded-xl"><CalendarClock className="w-5 h-5" /></div>
                  {t("calls.schedule_a_call")}
                </h2>
                <form onSubmit={handleScheduleCall} className="space-y-5">
                  <div>
                    <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">{t("calls.call_title")}</label>
                    <input type="text" required placeholder="e.g. Discovery call with Acme Corp" value={schedForm.title}
                      onChange={(e) => setSchedForm({ ...schedForm, title: e.target.value })}
                      className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-indigo-400/30" />
                  </div>
                  <div>
                    <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">{t("calls.scheduled_datetime")}</label>
                    <input type="datetime-local" value={schedForm.scheduled_at}
                      onChange={(e) => setSchedForm({ ...schedForm, scheduled_at: e.target.value })}
                      className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-indigo-400/30" />
                  </div>
                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">{t("calls.type")}</label>
                      <select value={schedForm.entity_type} onChange={(e) => setSchedForm({ ...schedForm, entity_type: e.target.value, entity_id: "", phone_number: "" })}
                        className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-indigo-400/30">
                        <option value="client"><LocalizedText text={"Client"} /></option>
                        <option value="lead"><LocalizedText text={"Lead"} /></option>
                        <option value="contact"><LocalizedText text={"Contact"} /></option>
                      </select>
                    </div>
                    <div>
                      <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">{t("calls.select_entity").replace("{entity}", schedForm.entity_type)}</label>
                      <select value={schedForm.entity_id} onChange={(e) => {
                        const nextId = e.target.value;
                        const autoPhone = nextId ? (getEntityPhone(schedForm.entity_type, nextId) || "") : "";
                        setSchedForm({ ...schedForm, entity_id: nextId, phone_number: autoPhone });
                      }}
                        className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-indigo-400/30">
                        <option value="">{t("calls.select_placeholder")}</option>
                        {schedForm.entity_type === "client" && clients.map((c) => <option key={c.id} value={c.id}>{c.companyName || c.projectName || c.email}</option>)}
                        {schedForm.entity_type === "lead" && leads.map((l) => <option key={l.id} value={l.id}>{l.company_name || l.email}</option>)}
                        {schedForm.entity_type === "contact" && contacts.map((c) => <option key={c.id} value={c.id}>{c.first_name} {c.last_name || ""}</option>)}
                      </select>
                    </div>
                  </div>
                  <div>
                    <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">Phone Number (for AI Call)</label>
                    <input type="tel" placeholder="+1 555 000 0000" value={schedForm.phone_number}
                      onChange={(e) => setSchedForm({ ...schedForm, phone_number: e.target.value })}
                      className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-indigo-400/30" />
                  </div>
                  {schedForm.entity_id && (() => {
                    const em = getEntityEmail(schedForm.entity_type, schedForm.entity_id);
                    return em ? (
                      <div className="flex items-start gap-2 p-3 bg-sky-50 dark:bg-sky-950/20 rounded-xl border border-sky-100 dark:border-sky-900/40">
                        <Mail className="w-4 h-4 text-sky-600 dark:text-sky-400 shrink-0 mt-0.5" />
                        <p className="text-xs text-sky-700 dark:text-sky-300 font-medium break-all">
                          {t("calls.notify_email").replace("{email}", em)}
                        </p>
                      </div>
                    ) : null;
                  })()}
                  <div>
                    <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">{t("calls.notes")}</label>
                    <textarea rows={2} placeholder={t("calls.notes_placeholder")} value={schedForm.notes}
                      onChange={(e) => setSchedForm({ ...schedForm, notes: e.target.value })}
                      className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-indigo-400/30 resize-none" />
                  </div>
                  <div>
                    <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">{t("calls.assign_to")}</label>
                    <select value={schedForm.assigned_to} onChange={(e) => setSchedForm({ ...schedForm, assigned_to: e.target.value })}
                      className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-indigo-400/30">
                      <option value="">{t("calls.select_team_member")}</option>
                      {teamUsers.map((u) => <option key={u.id} value={String(u.id)}>{u.name}</option>)}
                    </select>
                  </div>
                  <div className="flex items-start gap-3 p-4 bg-violet-50 dark:bg-violet-950/20 rounded-2xl border border-violet-100 dark:border-violet-900/30">
                    <PhoneCall className="w-4 h-4 text-violet-600 shrink-0 mt-0.5" />
                    <p className="text-xs text-violet-700 dark:text-violet-300 font-medium">
                      This call will be placed automatically through the AI Voice Agent at the scheduled time (or immediately if no future time is set).
                    </p>
                  </div>
                  <div className="flex items-start gap-3 p-4 bg-amber-50 dark:bg-amber-950/20 rounded-2xl border border-amber-100 dark:border-amber-900/30">
                    <Bell className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                    <p className="text-xs text-amber-700 dark:text-amber-400 font-medium">
                      {t("calls.email_notification")}
                    </p>
                  </div>
                  <button type="submit" disabled={submitting || !schedForm.title}
                    className="w-full py-4 bg-gradient-to-r from-indigo-500 to-purple-600 text-white rounded-2xl font-bold shadow-lg hover:-translate-y-0.5 transition-all disabled:opacity-50 flex items-center justify-center gap-2">
                    {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <CalendarClock className="w-4 h-4" />}
                    {t("calls.schedule_and_notify")}
                  </button>
                </form>
              </motion.div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Generate Pitch Modal — with Call via AI button at bottom */}
        <AnimatePresence>
          {showGenerateModal && (
            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
              className="fixed inset-0 bg-slate-900/50 backdrop-blur-md flex items-center justify-center z-50 p-4">
              <motion.div initial={{ scale: 0.95, y: 20 }} animate={{ scale: 1, y: 0 }} exit={{ scale: 0.95, y: 20 }}
                className="bg-white dark:bg-zinc-900/95 backdrop-blur-2xl rounded-[2rem] border border-slate-200 dark:border-zinc-700 shadow-2xl w-full max-w-2xl relative overflow-hidden flex flex-col max-h-[90vh]">
                <div className="flex justify-between items-center px-8 py-6 border-b border-slate-100 dark:border-zinc-800">
                  <h2 className="text-2xl font-black text-slate-800 dark:text-zinc-100 flex items-center gap-3">
                    <div className="p-2 bg-amber-50 text-amber-600 rounded-xl"><Zap className="w-5 h-5" /></div>
                    {t("calls.generate_ai_pitch")}
                  </h2>
                  <button onClick={() => { setShowGenerateModal(false); setGeneratedPitch(""); setGenEntityId(""); setAiContext(""); }} className="text-slate-400 hover:text-slate-700">
                    <X className="w-5 h-5" />
                  </button>
                </div>
                <div className="p-8 space-y-6 overflow-y-auto">
                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">{t("calls.type")}</label>
                      <select value={genType} onChange={(e) => { setGenType(e.target.value as "client" | "lead" | "contact"); setGenEntityId(""); setGeneratedPitch(""); setAiContext(""); }}
                        className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-amber-400/30">
                        <option value="client"><LocalizedText text={"Client"} /></option>
                        <option value="lead"><LocalizedText text={"Lead"} /></option>
                        <option value="contact"><LocalizedText text={"Contact"} /></option>
                      </select>
                    </div>
                    <div>
                      <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">{t("calls.select_entity").replace("{entity}", "")}</label>
                      <select value={genEntityId} onChange={(e) => { setGenEntityId(e.target.value); setGeneratedPitch(""); setAiContext(""); }}
                        className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl font-bold text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-amber-400/30">
                        <option value="">{t("calls.select_placeholder")}</option>
                        {genType === "client" && clients.map((c) => <option key={c.id} value={c.id}>{c.companyName || c.projectName || c.email}</option>)}
                        {genType === "lead" && leads.map((l) => <option key={l.id} value={l.id}>{l.company_name || l.email}</option>)}
                        {genType === "contact" && contacts.map((c) => <option key={c.id} value={c.id}>{c.first_name} {c.last_name || ""}</option>)}
                      </select>
                    </div>
                  </div>

                  {genEntityId && (
                    <div className="animate-in fade-in slide-in-from-bottom-2 duration-300">
                      <label className="text-[10px] font-black uppercase tracking-widest text-slate-400 block mb-2">Additional Context / Questions (Optional)</label>
                      <textarea
                        value={aiContext}
                        onChange={(e) => setAiContext(e.target.value)}
                        placeholder="E.g., Focus on our new SEO package, or mention we saw their recent LinkedIn post..."
                        className="w-full px-4 py-3 bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-2xl text-sm font-medium text-slate-700 dark:text-zinc-200 outline-none focus:ring-2 focus:ring-amber-400/30 resize-none h-24"
                      />
                    </div>
                  )}

                  <button type="button" disabled={generating || !genEntityId}
                    onClick={async () => {
                      if (!genEntityId) return;
                      setGenerating(true);
                      try {
                        const res = await fetch(`${API_BASE_URL}/${genType}s/${genEntityId}/simulate-call`, { 
                          method: "POST",
                          headers: { "Content-Type": "application/json" },
                          body: JSON.stringify({ context: aiContext })
                        });
                        if (res.ok) { 
                          const data = await res.json(); 
                          setGeneratedPitch(data.pitch || ""); 
                          fetchAll(); 
                           addToast(t("calls.pitch_generated_toast"), "success");
                        } else {
                          const err = await res.json().catch(() => ({}));
        addToast(err.detail || t("calls.failed_generate_pitch"), "error");
                        }
                      } catch (e) { 
                        console.error(e); 
      addToast(t("calls.network_error_pitch"), "error");
                      }
                      finally { setGenerating(false); }
                    }}
                    className="w-full py-4 bg-gradient-to-r from-indigo-500 to-purple-600 text-white rounded-2xl font-bold shadow-lg hover:-translate-y-0.5 transition-all disabled:opacity-50 flex items-center justify-center gap-2">
                    {generating ? <Loader2 className="w-5 h-5 animate-spin" /> : <Zap className="w-5 h-5" />}
                    {generating ? t("calls.generating_pitch") : t("calls.generate_ai_pitch_btn")}
                  </button>

                  {generatedPitch && (
                    <>
                      <div className="bg-gradient-to-br from-slate-50 to-indigo-50 dark:from-zinc-800 dark:to-indigo-950/30 rounded-2xl p-6 border border-indigo-100 dark:border-indigo-900/40">
                        <div className="flex items-center justify-between mb-4">
                          <p className="text-xs font-black text-indigo-600 uppercase tracking-widest">{t("calls.pitch_generated")}</p>
                          <button onClick={() => navigator.clipboard.writeText(generatedPitch)}
                            className="text-xs font-bold text-indigo-600 bg-indigo-100 hover:bg-indigo-200 px-3 py-1 rounded-lg transition-colors">{t("calls.copy")}</button>
                        </div>
                        <p className="text-sm text-slate-700 dark:text-zinc-200 font-medium leading-relaxed whitespace-pre-wrap">{generatedPitch}</p>
                      </div>

                      {/* Two-way AI call: speaks the pitch above, listens to the client and answers live */}
                      <QuickCallPanel
                        key={`${genType}-${genEntityId}`}
                        entityType={genType}
                        entityId={genEntityId}
                        entityName={getEntityName(genType, genEntityId)}
                        defaultPhone={getEntityPhone(genType, genEntityId)}
                        pitchText={generatedPitch}
                        notify={addToast}
                        onCallStarted={fetchAll}
                      />

                      <div className="pt-4 border-t border-slate-100 dark:border-zinc-800">
                        <button
                          type="button"
                          onClick={() => { setShowGenerateModal(false); setGeneratedPitch(""); setGenEntityId(""); setAiContext(""); }}
                          className="w-full py-3.5 rounded-2xl font-black text-sm bg-slate-900 hover:bg-slate-800 text-white transition-all flex items-center justify-center gap-2">
                          <Check className="w-4 h-4" /> {t("calls.done")}
                        </button>
                      </div>
                    </>
                  )}
                </div>
              </motion.div>
            </motion.div>
          )}
        </AnimatePresence>

      </motion.div>
    </>
  );
}
