"use client";
import LocalizedText from "@/components/LocalizedText";

import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { motion, AnimatePresence } from "framer-motion";
import {
  Plus, X, Clock, CheckCircle2, AlertTriangle, CalendarClock, Search, Loader2, Mail, Phone, Video,
  MessageCircle, Bell, BellOff, Pencil, Trash2, Sparkles, Send, RotateCcw, Hourglass, User, Building2,
  RefreshCw, ChevronRight, Flag, LayoutGrid, Table, Check, ExternalLink, Calendar, ChevronDown, UserCheck, Presentation, Lock, CalendarDays, ChevronLeft, Bot,
} from "lucide-react";
import { API_BASE_URL } from "@/config";
import { useRole } from "@/context/RoleContext";
import TimezonePicker from "@/components/TimezonePicker";
import EmailFollowUpsView from "@/components/followups/EmailFollowUpsView";
import ManualFollowUpActions from "@/components/followups/ManualFollowUpActions";
import CalendarAvailabilityModal from "@/components/CalendarAvailabilityModal";
import { ListChecks as SectionBoardIcon, Mail as SectionEmailIcon } from "lucide-react";
import {
  detectTimeZone, formatInZone, relativeTime, toZonedInput, zonedWallToUtc, gmtLabel,
} from "@/lib/timezone";

type Bucket = "overdue" | "pending" | "upcoming" | "completed";
type FollowUpStatus = "Pending" | "In Progress" | "Completed" | "Cancelled";

interface FollowUp {
  id: number;
  title: string;
  notes?: string | null;
  channel: string;
  priority: string;
  status: string;
  bucket: Bucket;
  due_at: string | null;
  due_at_local: string | null;
  timezone: string | null;
  reminder_minutes: number;
  reminder_sent: boolean;
  completed_at: string | null;
  completion_note?: string | null;
  lead_id?: number | null;
  client_id?: number | null;
  contact_id?: number | null;
  entity_type: "lead" | "client" | "contact" | null;
  entity_name: string | null;
  owner_id?: number | null;
  owner_name?: string | null;
  last_email_at?: string | null;
  phone?: string | null;
  source?: string | null;
  ai_detected?: boolean;
  ai_reason?: string | null;
  conversation_id?: number | null;
}

interface Employee {
  id: number;
  name: string;
  email?: string;
  role?: string;
}

const TABS: { key: Bucket; label: string; hint: string; icon: any; tone: string; ring: string; chip: string; bg: string }[] = [
  { key: "overdue", label: "Overdue", hint: "Past due — act now", icon: AlertTriangle, tone: "text-rose-600 dark:text-rose-400", ring: "ring-rose-500", chip: "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20", bg: "from-rose-500/10 to-transparent" },
  { key: "pending", label: "Pending (Due 24h)", hint: "Due soon or open", icon: Hourglass, tone: "text-amber-600 dark:text-amber-400", ring: "ring-amber-500", chip: "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20", bg: "from-amber-500/10 to-transparent" },
  { key: "upcoming", label: "Upcoming", hint: "Scheduled later", icon: CalendarClock, tone: "text-blue-600 dark:text-blue-400", ring: "ring-blue-500", chip: "bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/20", bg: "from-blue-500/10 to-transparent" },
  { key: "completed", label: "Completed", hint: "Finished", icon: CheckCircle2, tone: "text-emerald-600 dark:text-emerald-400", ring: "ring-emerald-500", chip: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20", bg: "from-emerald-500/10 to-transparent" },
];

const STATUS_CONFIG: Record<string, { label: string; icon: any; cls: string; selectCls: string }> = {
  Pending: {
    label: "Pending",
    icon: Hourglass,
    cls: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30",
    selectCls: "bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 border-amber-300 dark:border-amber-700",
  },
  "In Progress": {
    label: "In Progress",
    icon: Clock,
    cls: "bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-500/30",
    selectCls: "bg-sky-50 dark:bg-sky-950/40 text-sky-800 dark:text-sky-300 border-sky-300 dark:border-sky-700",
  },
  Completed: {
    label: "Completed",
    icon: CheckCircle2,
    cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
    selectCls: "bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-300 border-emerald-300 dark:border-emerald-700",
  },
  Cancelled: {
    label: "Cancelled",
    icon: X,
    cls: "bg-slate-500/15 text-slate-700 dark:text-zinc-300 border-slate-500/30",
    selectCls: "bg-slate-50 dark:bg-zinc-800 text-slate-700 dark:text-zinc-300 border-slate-300 dark:border-zinc-700",
  },
};

const CHANNELS = [
  { key: "Normal Follow-up", icon: CalendarClock },
  { key: "Webinar", icon: Presentation },
  { key: "Call", icon: Phone },
  { key: "Meeting", icon: Video },
  { key: "Walk-in", icon: Building2 },
  { key: "WhatsApp", icon: MessageCircle },
  { key: "Email", icon: Mail },
  { key: "Other", icon: Flag },
];

const PRIORITY_CLS: Record<string, string> = {
  Low: "bg-slate-500/10 text-slate-600 dark:text-slate-400 border-slate-500/20",
  Medium: "bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/20",
  High: "bg-orange-500/10 text-orange-600 dark:text-orange-400 border-orange-500/20",
  Urgent: "bg-red-500/10 text-red-600 dark:text-red-400 border-red-500/20 font-bold animate-pulse",
};

const REMINDERS = [
  { v: 0, l: "No reminder" },
  { v: 15, l: "15 minutes before" },
  { v: 30, l: "30 minutes before" },
  { v: 60, l: "1 hour before" },
  { v: 120, l: "2 hours before" },
  { v: 1440, l: "1 day before" },
];

const inputCls = "w-full px-4 py-2.5 rounded-xl bg-slate-50 dark:bg-zinc-800/80 border border-slate-200 dark:border-zinc-700 text-sm text-slate-800 dark:text-zinc-100 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-amber-500/50 transition-all";
const labelCls = "text-xs font-bold text-slate-600 dark:text-zinc-400 uppercase tracking-wider mb-1.5 block";

const emptyForm = (tz: string) => ({
  title: "",
  notes: "",
  channel: "Email",
  priority: "Medium",
  status: "Pending",
  due_local: "",
  timezone: tz,
  reminder_minutes: 60,
  linked: "",
  owner_id: null as number | null,
});

function Sheet({ open, onClose, title, children, footer }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode; footer?: React.ReactNode }) {
  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => { document.body.style.overflow = prev; window.removeEventListener("keydown", onKey); };
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          className="fixed inset-0 z-[80] bg-black/60 backdrop-blur-sm flex items-end sm:items-center justify-center sm:p-4"
          onMouseDown={onClose}
        >
          <motion.div
            initial={{ y: 60, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 60, opacity: 0 }}
            transition={{ type: "spring", stiffness: 320, damping: 32 }}
            onMouseDown={e => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
            aria-label={title}
            className="bg-white dark:bg-zinc-900 w-full sm:max-w-xl rounded-t-3xl sm:rounded-2xl shadow-2xl max-h-[92dvh] sm:max-h-[90vh] flex flex-col border border-slate-200 dark:border-zinc-800"
          >
            <div className="flex items-center justify-between px-5 sm:px-6 py-4 border-b border-slate-200 dark:border-zinc-800 shrink-0 bg-slate-50/50 dark:bg-zinc-800/40 rounded-t-3xl sm:rounded-t-2xl">
              <div>
                <h2 className="text-lg font-black text-slate-800 dark:text-zinc-100">{title}</h2>
                <p className="text-xs text-slate-400 mt-0.5">Configure schedule, sales account assignment & reminders</p>
              </div>
              <button
                onClick={onClose}
                aria-label="Close"
                className="w-9 h-9 flex items-center justify-center rounded-xl bg-slate-200/60 dark:bg-zinc-800 hover:bg-slate-200 dark:hover:bg-zinc-700 transition"
              >
                <X className="w-4 h-4 text-slate-600 dark:text-zinc-300" />
              </button>
            </div>
            <div className="p-5 sm:px-6 py-4 space-y-4 overflow-y-auto overscroll-contain flex-1">{children}</div>
            {footer && (
              <div className="px-5 sm:px-6 py-3.5 border-t border-slate-200 dark:border-zinc-800 shrink-0 bg-slate-50/50 dark:bg-zinc-800/40 rounded-b-3xl sm:rounded-b-2xl pb-[max(1rem,env(safe-area-inset-bottom))]">
                {footer}
              </div>
            )}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

function RemindersBoard({ revision = 0 }: { revision?: number }) {
  const { role, user } = useRole();
  const viewerTz = useMemo(() => detectTimeZone(), []);
  const canSeeAll = role === "Admin" || role === "SuperAdmin" || role === "Demo";

  const [items, setItems] = useState<FollowUp[]>([]);
  const [counts, setCounts] = useState<Record<Bucket, number>>({ overdue: 0, pending: 0, upcoming: 0, completed: 0 });
  const [totalMatching, setTotalMatching] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [bucket, setBucket] = useState<Bucket>("pending");
  const [autoPicked, setAutoPicked] = useState(false);
  const [scope, setScope] = useState<"mine" | "all">("all");
  const [search, setSearch] = useState("");
  const [channelFilter, setChannelFilter] = useState<string>("All");
  const [priorityFilter, setPriorityFilter] = useState<string>("All");
  const [dateFilter, setDateFilter] = useState<"all" | "today" | "tomorrow" | "next7days">("all");
  const [sortBy, setSortBy] = useState<"nearest" | "latest" | "salesperson_asc" | "salesperson_desc" | "priority_high" | "priority_low" | "recently_updated" | "recently_created">("nearest");
  const [viewMode, setViewMode] = useState<"cards" | "table" | "calendar">("table");
  const [calendarSubView, setCalendarSubView] = useState<"Year" | "Month" | "Week" | "Day" | "Agenda">("Month");
  const [calendarDate, setCalendarDate] = useState<Date>(new Date());
  const [blockedSlots, setBlockedSlots] = useState<any[]>([]);
  const [showAvailabilityModal, setShowAvailabilityModal] = useState(false);
  const [availabilityHours, setAvailabilityHours] = useState({
    start_time: "09:00",
    end_time: "18:00",
    work_days: [1, 2, 3, 4, 5],
  });
  const [blockForm, setBlockForm] = useState({
    date: new Date().toISOString().slice(0, 10),
    start_time: "",
    end_time: "",
    reason: "Blocked slot",
  });
  const [savingBlock, setSavingBlock] = useState(false);

  const fetchBlockedSlots = async () => {
    try {
      const token = typeof window !== "undefined" ? localStorage.getItem("token") : null;
      const res = await fetch(`${API_BASE_URL}/calendar/blocked-slots`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (res.ok) {
        const d = await res.json();
        setBlockedSlots(d.blocked_slots || []);
      }
    } catch (e) {
      console.error("Failed to load blocked slots", e);
    }
  };

  const fetchAvailability = async () => {
    try {
      const token = typeof window !== "undefined" ? localStorage.getItem("token") : null;
      const res = await fetch(`${API_BASE_URL}/calendar/availability`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (res.ok) {
        const d = await res.json();
        if (d.availability) {
          setAvailabilityHours({
            start_time: d.availability.start_time || "09:00",
            end_time: d.availability.end_time || "18:00",
            work_days: d.availability.work_days || [1, 2, 3, 4, 5],
          });
        }
      }
    } catch (e) {
      console.error("Failed to load availability", e);
    }
  };

  const handleCreateBlockedSlot = async () => {
    if (!blockForm.date) return;
    setSavingBlock(true);
    try {
      const token = typeof window !== "undefined" ? localStorage.getItem("token") : null;
      const res = await fetch(`${API_BASE_URL}/calendar/blocked-slots`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify(blockForm),
      });
      if (res.ok) {
        showToast("Date/Time slot blocked successfully");
        setBlockForm({
          date: new Date().toISOString().slice(0, 10),
          start_time: "",
          end_time: "",
          reason: "Blocked slot",
        });
        fetchBlockedSlots();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || "Failed to block slot", false);
      }
    } catch {
      showToast("Error blocking slot", false);
    } finally {
      setSavingBlock(false);
    }
  };

  const handleDeleteBlockedSlot = async (slotId: number) => {
    try {
      const token = typeof window !== "undefined" ? localStorage.getItem("token") : null;
      const res = await fetch(`${API_BASE_URL}/calendar/blocked-slots/${slotId}`, {
        method: "DELETE",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (res.ok) {
        showToast("Blocked slot removed");
        fetchBlockedSlots();
      }
    } catch {
      showToast("Failed to remove blocked slot", false);
    }
  };

  const handleSaveAvailability = async () => {
    setSavingBlock(true);
    try {
      const token = typeof window !== "undefined" ? localStorage.getItem("token") : null;
      const res = await fetch(`${API_BASE_URL}/calendar/availability`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify(availabilityHours),
      });
      if (res.ok) {
        showToast("Working hours saved successfully");
      }
    } catch {
      showToast("Failed to save working hours", false);
    } finally {
      setSavingBlock(false);
    }
  };
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [toast, setToast] = useState<{ msg: string; ok: boolean } | null>(null);
  const [serverSearch, setServerSearch] = useState("");

  useEffect(() => {
    const timer = setTimeout(() => setServerSearch(search), 250);
    return () => clearTimeout(timer);
  }, [search]);

  // create / edit state
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState<FollowUp | null>(null);
  const [form, setForm] = useState(emptyForm(viewerTz));
  const [saving, setSaving] = useState(false);

  // Entities loaded
  const [leads, setLeads] = useState<any[]>([]);
  const [clients, setClients] = useState<any[]>([]);
  const [contacts, setContacts] = useState<any[]>([]);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [entitiesLoaded, setEntitiesLoaded] = useState(false);

  // email drawer
  const [emailFor, setEmailFor] = useState<FollowUp | null>(null);
  const [draft, setDraft] = useState<{ to: string; subject: string; body: string; ai: boolean; used: number; counts: Record<string, number>; goal: string; complete: boolean } | null>(null);
  const [drafting, setDrafting] = useState(false);
  const [sending, setSending] = useState(false);

  const showToast = (msg: string, ok = true) => {
    setToast({ msg, ok });
    setTimeout(() => setToast(null), 3500);
  };

  const load = useCallback(async (silent = false, signal?: AbortSignal, appendOffset = 0) => {
    if (!silent) setLoading(true);
    if (appendOffset > 0) setLoadingMore(true);
    setLoadError(null);
    try {
      const params = new URLSearchParams({
        scope,
        bucket,
        limit: "100",
        offset: String(appendOffset),
      });
      if (serverSearch.trim()) params.set("q", serverSearch.trim());
      if (channelFilter !== "All") params.set("channel", channelFilter);
      if (priorityFilter !== "All") params.set("priority", priorityFilter);
      if (dateFilter !== "all") {
        params.set("date_filter", dateFilter);
        params.set("timezone", viewerTz);
      }
      params.set("sort_by", sortBy);

      const res = await fetch(`${API_BASE_URL}/follow-ups?${params.toString()}`, { signal });
      if (!res.ok) throw new Error(`Request failed (${res.status})`);
      const d = await res.json();
      if (signal?.aborted) return;
      const pageItems = Array.isArray(d.follow_ups) ? d.follow_ups : [];
      setItems(current => appendOffset > 0 ? [...current, ...pageItems] : pageItems);
      setCounts(d.counts || { overdue: 0, pending: 0, upcoming: 0, completed: 0 });
      setTotalMatching(typeof d.total === "number" ? d.total : pageItems.length);
      setHasMore(Boolean(d.has_more));
    } catch (error) {
      if (!signal?.aborted) {
        console.error("Failed to load follow-ups:", error);
        setLoadError("Unable to load follow-ups. Please refresh to try again.");
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
      if (appendOffset > 0) setLoadingMore(false);
    }
  }, [scope, bucket, serverSearch, channelFilter, priorityFilter, dateFilter, sortBy, viewerTz]);

  useEffect(() => { const controller = new AbortController(); void load(false, controller.signal); return () => controller.abort(); }, [load, revision]);

  useEffect(() => {
    const sync = () => { if (document.visibilityState === "visible") void load(true); };
    window.addEventListener("focus", sync);
    document.addEventListener("visibilitychange", sync);
    return () => {
      window.removeEventListener("focus", sync);
      document.removeEventListener("visibilitychange", sync);
    };
  }, [load]);

  // first load: land on the most urgent non-empty tab
  useEffect(() => {
    if (autoPicked || loading) return;
    const first = (["overdue", "pending", "upcoming"] as Bucket[]).find(b => counts[b] > 0);
    if (first) setBucket(first);
    setAutoPicked(true);
  }, [loading, counts, autoPicked]);

  const loadEntities = useCallback(async () => {
    if (entitiesLoaded) return;
    setEntitiesLoaded(true);
    const safe = (u: string) => fetch(`${API_BASE_URL}${u}`).then(r => r.json()).catch(() => ({}));
    const [l, c, k, e] = await Promise.all([
      safe("/leads?limit=100"),
      safe("/clients?per_page=100"),
      safe("/contacts?limit=100"),
      safe("/employees/workload"),
    ]);
    setLeads(Array.isArray(l.leads) ? l.leads : []);
    setClients(Array.isArray(c.clients) ? c.clients : []);
    setContacts(Array.isArray(k.contacts) ? k.contacts : []);
    setEmployees(Array.isArray(e.employees) ? e.employees : []);
  }, [entitiesLoaded]);

  // Deep-linking: /follow-ups?new=1&lead_id=7
  useEffect(() => {
    const p = new URLSearchParams(window.location.search);
    if (p.get("new")) {
      const linked = p.get("client_id")
        ? `client:${p.get("client_id")}`
        : p.get("lead_id")
        ? `lead:${p.get("lead_id")}`
        : p.get("contact_id")
        ? `contact:${p.get("contact_id")}`
        : "";
      setEditing(null);
      setForm({ ...emptyForm(viewerTz), linked, title: p.get("title") || "" });
      loadEntities();
      setShowForm(true);
      window.history.replaceState({}, "", window.location.pathname);
    }
  }, [loadEntities, viewerTz]);

  // Items matching search + channel + priority across all buckets
  const matchedAllBuckets = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter(i => {
      if (channelFilter !== "All" && i.channel !== channelFilter) return false;
      if (priorityFilter !== "All" && i.priority !== priorityFilter) return false;
      if (q) {
        const matchesTitle = i.title.toLowerCase().includes(q);
        const matchesEntity = (i.entity_name || "").toLowerCase().includes(q);
        const matchesNotes = (i.notes || "").toLowerCase().includes(q);
        const matchesOwner = (i.owner_name || "").toLowerCase().includes(q);
        const matchesPhone = (i.phone || "").toLowerCase().includes(q);
        if (!matchesTitle && !matchesEntity && !matchesNotes && !matchesOwner && !matchesPhone) return false;
      }
      return true;
    });
  }, [items, search, channelFilter, priorityFilter]);

  const displayCounts = counts;

  // When a filter is picked and the current bucket has no matches, jump to the first matching bucket.
  useEffect(() => {
    if (loading) return;
    if (channelFilter === "All" && priorityFilter === "All" && dateFilter === "all" && !search.trim()) return;
    if (displayCounts[bucket] > 0) return;
    const next = (["pending", "upcoming", "overdue", "completed"] as Bucket[]).find(b => displayCounts[b] > 0);
    if (next) setBucket(next);
  }, [channelFilter, priorityFilter, dateFilter, search, displayCounts, bucket, loading]);

  // Filtered visible items for the active bucket
  const visible = useMemo(() => {
    return matchedAllBuckets.filter(i => i.bucket === bucket);
  }, [matchedAllBuckets, bucket]);

  // When user selects a related Lead / Client in the creation form,
  // automatically detect that Lead's assigned salesperson!
  const handleLinkedSelect = (linkedVal: string) => {
    const [type, idStr] = linkedVal.split(":");
    const id = Number(idStr);
    let autoOwnerId: number | null = null;

    if (type === "lead") {
      const foundLead = leads.find(l => l.id === id);
      if (foundLead && foundLead.owner_id) {
        autoOwnerId = foundLead.owner_id;
      }
    } else if (type === "client") {
      const foundClient = clients.find(c => c.id === id);
      if (foundClient && foundClient.assignedEmployeeId) {
        autoOwnerId = foundClient.assignedEmployeeId;
      }
    } else if (type === "contact") {
      const foundContact = contacts.find(c => c.id === id);
      if (foundContact && foundContact.owner_id) {
        autoOwnerId = foundContact.owner_id;
      }
    }

    setForm(prev => ({
      ...prev,
      linked: linkedVal,
      owner_id: autoOwnerId ?? prev.owner_id,
    }));
  };

  // Find the currently detected salesperson for the form
  const selectedLeadOwner = useMemo(() => {
    if (!form.linked) return null;
    const [type, idStr] = form.linked.split(":");
    const id = Number(idStr);
    if (type === "lead") {
      const found = leads.find(l => l.id === id);
      if (!found) return null;
      const emp = employees.find(e => e.id === found.owner_id);
      return {
        id: found.owner_id,
        name: emp?.name || found.owner_name || found.salesperson_name || (found.owner_id ? `Sales Rep #${found.owner_id}` : "Unassigned"),
        role: emp?.role || "Lead Salesperson",
      };
    } else if (type === "client") {
      const found = clients.find(c => c.id === id);
      if (!found) return null;
      const emp = employees.find(e => e.id === found.assignedEmployeeId);
      return {
        id: found.assignedEmployeeId,
        name: emp?.name || (found.assignedEmployeeId ? `Sales Rep #${found.assignedEmployeeId}` : "Unassigned"),
        role: emp?.role || "Client Manager",
      };
    } else if (type === "contact") {
      const found = contacts.find(c => c.id === id);
      if (!found) return null;
      const emp = employees.find(e => e.id === found.owner_id);
      return {
        id: found.owner_id,
        name: emp?.name || found.owner_name || (found.owner_id ? `Assigned Rep #${found.owner_id}` : "Unassigned"),
        role: emp?.role || "Contact Owner",
      };
    }
    return null;
  }, [form.linked, leads, clients, contacts, employees]);

  // ── Open Create / Edit ──
  const openCreate = (initialDate?: string) => {
    setEditing(null);
    const ef = emptyForm(viewerTz);
    if (initialDate) {
      ef.due_local = `${initialDate}T10:00`;
    }
    setForm(ef);
    loadEntities();
    setShowForm(true);
  };

  useEffect(() => {
    fetchBlockedSlots();
    fetchAvailability();
  }, []);

  const openEdit = (f: FollowUp) => {
    const tz = f.timezone || viewerTz;
    setEditing(f);
    setForm({
      title: f.title,
      notes: f.notes || "",
      channel: f.channel,
      priority: f.priority,
      status: f.status || "Pending",
      due_local: f.due_at ? (f.due_at_local && f.timezone ? f.due_at_local : toZonedInput(f.due_at, tz)) : "",
      timezone: tz,
      reminder_minutes: f.reminder_minutes,
      linked: f.client_id ? `client:${f.client_id}` : f.lead_id ? `lead:${f.lead_id}` : f.contact_id ? `contact:${f.contact_id}` : "",
      owner_id: f.owner_id || null,
    });
    loadEntities();
    setShowForm(true);
  };

  // Quick schedule presets
  const quick = (kind: "1h" | "tomorrow" | "3d" | "monday") => {
    const tz = form.timezone || viewerTz;
    const now = new Date();
    if (kind === "1h") {
      const inst = new Date(now.getTime() + 3600000);
      setForm(f => ({ ...f, due_local: toZonedInput(inst, tz) }));
      return;
    }
    const today = toZonedInput(now, tz).slice(0, 10);
    const [y, m, d] = today.split("-").map(Number);
    const base = new Date(Date.UTC(y, m - 1, d));
    if (kind === "tomorrow") base.setUTCDate(base.getUTCDate() + 1);
    else if (kind === "3d") base.setUTCDate(base.getUTCDate() + 3);
    else {
      const dow = base.getUTCDay();
      base.setUTCDate(base.getUTCDate() + ((8 - dow) % 7 || 7));
    }
    const local = `${base.getUTCFullYear()}-${String(base.getUTCMonth() + 1).padStart(2, "0")}-${String(base.getUTCDate()).padStart(2, "0")}T09:00`;
    setForm(f => ({ ...f, due_local: local }));
  };

  // Save follow-up
  const save = async () => {
    if (!form.title.trim()) return showToast("Please enter a title", false);
    const [lt, lid] = form.linked ? form.linked.split(":") : [];

    const payload: any = {
      title: form.title.trim(),
      notes: form.notes || null,
      channel: form.channel,
      priority: form.priority,
      status: form.status,
      due_at: form.due_local || null,
      timezone: form.timezone || viewerTz,
      reminder_minutes: form.reminder_minutes,
      lead_id: lt === "lead" ? +lid : null,
      client_id: lt === "client" ? +lid : null,
      contact_id: lt === "contact" ? +lid : null,
      owner_id: form.owner_id || (selectedLeadOwner?.id ?? null),
    };

    setSaving(true);
    try {
      const res = await fetch(editing ? `${API_BASE_URL}/follow-ups/${editing.id}` : `${API_BASE_URL}/follow-ups`, {
        method: editing ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const e = await res.json().catch(() => ({}));
        showToast(e.detail || "Could not save follow-up", false);
      } else {
        showToast(editing ? "Follow-up updated" : "Follow-up scheduled and assigned");
        setShowForm(false);
        load(true);
      }
    } catch {
      showToast("Network error", false);
    }
    setSaving(false);
  };

  // Change status directly (interactive dropdown on every card / table row)
  const handleStatusChange = async (f: FollowUp, newStatus: string) => {
    setBusyId(f.id);
    try {
      const res = await fetch(`${API_BASE_URL}/follow-ups/${f.id}/status`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: newStatus }),
      });
      if (res.ok) {
        showToast(`Status changed to ${newStatus}`);
        await load(true);
      } else {
        showToast("Could not update status", false);
      }
    } catch {
      showToast("Network error", false);
    }
    setBusyId(null);
  };

  // General action helper
  const act = async (f: FollowUp, path: string, method = "POST", body?: any, okMsg?: string) => {
    setBusyId(f.id);
    try {
      const res = await fetch(`${API_BASE_URL}/follow-ups/${f.id}${path}`, {
        method,
        headers: { "Content-Type": "application/json" },
        body: body ? JSON.stringify(body) : undefined,
      });
      if (res.ok) {
        if (okMsg) showToast(okMsg);
        await load(true);
      } else showToast("Action failed", false);
    } catch {
      showToast("Network error", false);
    }
    setBusyId(null);
  };

  // Snooze
  const snooze = (f: FollowUp, kind: "1h" | "tomorrow" | "nextweek") => {
    const tz = f.timezone || viewerTz;
    let target: string;
    if (kind === "1h") {
      target = toZonedInput(new Date(Date.now() + 3600000), tz);
    } else if (kind === "tomorrow") {
      const [y, m, d] = toZonedInput(new Date(), tz).slice(0, 10).split("-").map(Number);
      const b = new Date(Date.UTC(y, m - 1, d + 1));
      target = `${b.getUTCFullYear()}-${String(b.getUTCMonth() + 1).padStart(2, "0")}-${String(b.getUTCDate()).padStart(2, "0")}T09:00`;
    } else {
      const [y, m, d] = toZonedInput(new Date(), tz).slice(0, 10).split("-").map(Number);
      const b = new Date(Date.UTC(y, m - 1, d + 7));
      target = `${b.getUTCFullYear()}-${String(b.getUTCMonth() + 1).padStart(2, "0")}-${String(b.getUTCDate()).padStart(2, "0")}T09:00`;
    }
    act(f, "/reschedule", "POST", { due_at: target, timezone: tz }, kind === "1h" ? "Pushed +1 hour" : kind === "tomorrow" ? "Moved to tomorrow 9:00 AM" : "Moved to next week");
  };

  const remove = async (f: FollowUp) => {
    if (!confirm(`Delete follow-up "${f.title}"?`)) return;
    act(f, "", "DELETE", undefined, "Follow-up deleted");
  };

  // ── AI Email Drafter ──
  const generate = async (f: FollowUp, goal = "") => {
    setDrafting(true);
    try {
      const res = await fetch(`${API_BASE_URL}/follow-ups/email-draft`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ follow_up_id: f.id, goal: goal || undefined }),
      });
      const d = await res.json();
      if (!res.ok) {
        showToast(d.detail || "Could not draft email", false);
        setEmailFor(null);
        setDrafting(false);
        return;
      }
      setDraft(prev => ({
        to: prev?.to || d.to_email || "",
        subject: d.subject,
        body: d.body,
        ai: !!d.ai,
        used: d.context_total || 0,
        counts: d.context_used || {},
        goal,
        complete: prev?.complete ?? true,
      }));
    } catch {
      showToast("Network error", false);
    }
    setDrafting(false);
  };

  const openEmail = (f: FollowUp) => {
    setEmailFor(f);
    setDraft(null);
    generate(f);
  };

  const sendEmail = async () => {
    if (!emailFor || !draft) return;
    if (!draft.to.includes("@")) return showToast("Enter a valid recipient email", false);
    setSending(true);
    try {
      const res = await fetch(`${API_BASE_URL}/follow-ups/send-email`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          follow_up_id: emailFor.id,
          to_email: draft.to,
          subject: draft.subject,
          body: draft.body,
          mark_complete: draft.complete,
        }),
      });
      const sent = res.ok ? await res.clone().json().catch(() => ({})) : null;
      if (res.ok && sent?.cancelled) {
        showToast("Email not sent", false);
      } else if (res.ok) {
        showToast("Email sent" + (draft.complete ? " · marked complete" : ""));
        setEmailFor(null);
        setDraft(null);
        load(true);
      } else {
        const e = await res.json().catch(() => ({}));
        showToast(e.detail || "Send failed", false);
      }
    } catch {
      showToast("Network error", false);
    }
    setSending(false);
  };

  const entityOptions = {
    clients: clients.map(c => ({
      v: `client:${c.id}`,
      l: c.companyName || c.projectName || c.contact_person || `Client #${c.id}`,
    })),
    leads: leads.map(l => ({
      v: `lead:${l.id}`,
      l: `${l.company_name || `Lead #${l.id}`}${l.salesperson_name ? ` (Rep: ${l.salesperson_name})` : ""}`,
    })),
    contacts: contacts.map(c => ({
      v: `contact:${c.id}`,
      l: `${c.first_name || ""} ${c.last_name || ""}`.trim() || `Contact #${c.id}`,
    })),
  };

  // Calendar days helper (Monday-first)
  const year = calendarDate.getFullYear();
  const month = calendarDate.getMonth();
  const rawFirstDay = new Date(year, month, 1).getDay(); // 0 = Sun, 1 = Mon, ...
  const firstDayIndex = (rawFirstDay + 6) % 7; // 0 = Mon, 1 = Tue, ..., 6 = Sun
  const totalDaysInMonth = new Date(year, month + 1, 0).getDate();
  const prevMonthTotalDays = new Date(year, month, 0).getDate();

  const calendarDays = useMemo(() => {
    const days: { dayNumber: number; isCurrentMonth: boolean; dateStr: string; displayLabel: string }[] = [];
    // Previous month filler days
    for (let i = firstDayIndex - 1; i >= 0; i--) {
      const d = prevMonthTotalDays - i;
      const prevDate = new Date(year, month - 1, d);
      const mStr = String(prevDate.getMonth() + 1).padStart(2, "0");
      const dStr = String(d).padStart(2, "0");
      const dateStr = `${prevDate.getFullYear()}-${mStr}-${dStr}`;
      const displayLabel = d === 1 ? `${mStr}-01` : dStr;
      days.push({ dayNumber: d, isCurrentMonth: false, dateStr, displayLabel });
    }
    // Current month days
    for (let d = 1; d <= totalDaysInMonth; d++) {
      const mStr = String(month + 1).padStart(2, "0");
      const dStr = String(d).padStart(2, "0");
      const dateStr = `${year}-${mStr}-${dStr}`;
      const displayLabel = d === 1 ? `${mStr}-01` : dStr;
      days.push({ dayNumber: d, isCurrentMonth: true, dateStr, displayLabel });
    }
    // Next month filler days (fill to 35 or 42 grid cells)
    const targetTotal = days.length > 35 ? 42 : 35;
    const remaining = targetTotal - days.length;
    for (let d = 1; d <= remaining; d++) {
      const nextDate = new Date(year, month + 1, d);
      const mStr = String(nextDate.getMonth() + 1).padStart(2, "0");
      const dStr = String(d).padStart(2, "0");
      const dateStr = `${nextDate.getFullYear()}-${mStr}-${dStr}`;
      const displayLabel = d === 1 ? `${mStr}-01` : dStr;
      days.push({ dayNumber: d, isCurrentMonth: false, dateStr, displayLabel });
    }
    return days;
  }, [year, month, firstDayIndex, totalDaysInMonth, prevMonthTotalDays]);

  const monthNames = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"
  ];

  const EVENT_COLORS = [
    "bg-[#4ade80] text-slate-900", // Soft green (like Peter Müller)
    "bg-[#22c55e] text-white",     // Emerald green (like Klaus Lewandowski)
    "bg-[#fb7185] text-white",     // Coral / red (like Stefan Groß)
    "bg-[#a3e635] text-slate-900", // Lime (like Nicole Haupt)
    "bg-[#e879f9] text-slate-900", // Magenta / purple (like Christina Wolf)
    "bg-[#38bdf8] text-slate-900", // Sky blue
    "bg-[#f97316] text-white",     // Warm orange
  ];

  const getEventBarColor = (f: FollowUp) => {
    if (f.status === "Completed") {
      return "bg-slate-400 dark:bg-zinc-700 text-white line-through opacity-75";
    }
    const name = f.entity_name || f.owner_name || f.title || "";
    const seed = name.split("").reduce((acc, c) => acc + c.charCodeAt(0), 0) + (f.id || 0);
    return EVENT_COLORS[seed % EVENT_COLORS.length];
  };

  const totalFollowups = items.length;
  const activeFollowups = counts.overdue + counts.pending + counts.upcoming;

  return (
    <div className="space-y-4 max-w-7xl mx-auto">
      {/* Toast */}
      {toast && (
        <div
          role="status"
          className={`fixed left-1/2 -translate-x-1/2 sm:left-auto sm:translate-x-0 sm:right-6 top-4 z-[90] flex items-center gap-2.5 rounded-2xl px-4 py-3 text-sm font-bold shadow-2xl backdrop-blur-md max-w-[92vw] transition-all ${
            toast.ok ? "bg-emerald-600/95 text-white shadow-emerald-600/30" : "bg-rose-600/95 text-white shadow-rose-600/30"
          }`}
        >
          {toast.ok ? <CheckCircle2 className="w-4 h-4 shrink-0" /> : <AlertTriangle className="w-4 h-4 shrink-0" />}
          {toast.msg}
        </div>
      )}

      {/* Compact Executive Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-white dark:bg-[#111111]/90 p-3 sm:px-4 sm:py-3 rounded-xl border border-slate-200/90 dark:border-white/10 shadow-xs">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-amber-500/10 dark:bg-amber-500/20 text-amber-600 dark:text-amber-400 border border-amber-500/20 flex items-center justify-center shrink-0">
            <Bell className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-base sm:text-lg font-bold text-slate-900 dark:text-white leading-none">
                Follow-ups &amp; Reminders
              </h1>
              <span className="text-xs px-2 py-0.5 rounded-full font-semibold bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20">
                {activeFollowups} <LocalizedText text={"Active"} /> </span>
            </div>
            <p className="text-xs text-slate-500 dark:text-zinc-400 mt-0.5">
              Auto-assigned to lead owners, instant status changer, timezone sync, and AI email assistant
            </p>
          </div>
        </div>

        {/* Action buttons */}
        <div className="flex items-center gap-2 flex-wrap">
          <button
            onClick={() => load()}
            aria-label="Refresh follow-ups"
            className="p-1.5 rounded-lg bg-slate-50 dark:bg-white/5 border border-slate-200/90 dark:border-white/10 text-slate-600 dark:text-zinc-300 hover:text-amber-600 dark:hover:text-amber-400 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin text-amber-500" : ""}`} />
          </button>

          {/* View Mode Switcher */}
          <div className="flex rounded-lg bg-slate-100 dark:bg-white/5 p-0.5 border border-slate-200/90 dark:border-white/10">
            <button
              onClick={() => setViewMode("cards")}
              className={`px-2.5 py-1 rounded-md text-xs font-semibold flex items-center gap-1 transition ${
                viewMode === "cards" ? "bg-white dark:bg-white/10 text-slate-900 dark:text-white shadow-xs" : "text-slate-500 hover:text-slate-700 dark:text-zinc-400"
              }`}
              title="Cards view"
            >
              <LayoutGrid className="w-3.5 h-3.5" />
              <span className="hidden md:inline">Cards</span>
            </button>
            <button
              onClick={() => setViewMode("table")}
              className={`px-2.5 py-1 rounded-md text-xs font-semibold flex items-center gap-1 transition ${
                viewMode === "table" ? "bg-white dark:bg-white/10 text-slate-900 dark:text-white shadow-xs" : "text-slate-500 hover:text-slate-700 dark:text-zinc-400"
              }`}
              title="Compact table view"
            >
              <Table className="w-3.5 h-3.5" />
              <span className="hidden md:inline">Table</span>
            </button>
            <button
              onClick={() => setViewMode("calendar")}
              className={`px-2.5 py-1 rounded-md text-xs font-semibold flex items-center gap-1 transition ${
                viewMode === "calendar" ? "bg-white dark:bg-white/10 text-slate-900 dark:text-white shadow-xs" : "text-slate-500 hover:text-slate-700 dark:text-zinc-400"
              }`}
              title="Interactive calendar view"
            >
              <Calendar className="w-3.5 h-3.5" />
              <span className="hidden md:inline">Calendar</span>
            </button>
          </div>

          <button
            type="button"
            onClick={() => setShowAvailabilityModal(true)}
            title="Configure working hours & blocked dates / blackout times"
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-white/10 bg-white dark:bg-zinc-800 text-slate-700 dark:text-zinc-200 hover:bg-slate-50 dark:hover:bg-zinc-700 text-xs font-semibold transition shadow-xs cursor-pointer"
          >
            <Clock className="w-3.5 h-3.5 text-amber-500" />
            <span className="hidden sm:inline">Availability & Blocked Times</span>
          </button>

          <button
            onClick={() => openCreate()}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-amber-600 hover:bg-amber-500 text-white rounded-lg font-semibold text-xs shadow-xs transition"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Schedule Follow-up</span>
          </button>
        </div>
      </div>

      {/* 4-KPI Metric Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 sm:gap-2.5">
        {TABS.map(t => {
          const active = bucket === t.key;
          return (
            <button
              key={t.key}
              onClick={() => setBucket(t.key)}
              aria-pressed={active}
              className={`flex items-center justify-between rounded-xl p-2.5 sm:px-3 text-left transition-all border shadow-xs ${
                active
                  ? `bg-white dark:bg-[#111111]/90 ${t.ring} ring-1 border-amber-500`
                  : "bg-white dark:bg-[#111111]/90 border-slate-200/90 dark:border-white/10 hover:border-amber-500/60"
              }`}
            >
              <div>
                <p className="text-[11px] font-medium uppercase tracking-wider text-slate-500 dark:text-zinc-400">{t.label}</p>
                <p className={`text-base sm:text-lg font-bold leading-tight mt-0.5 ${t.tone}`}>{loading ? "–" : displayCounts[t.key]}</p>
                <p className="text-[10px] text-slate-400 dark:text-zinc-500 leading-tight truncate mt-0.5">{t.hint}</p>
              </div>
              <div className={`p-1.5 rounded-lg bg-slate-50 dark:bg-white/5 ${t.tone}`}>
                <t.icon className="w-3.5 h-3.5" />
              </div>
            </button>
          );
        })}
      </div>

      {/* Filter / Scope Toolbar */}
      
      <div className="bg-white dark:bg-[#111111]/90 border border-slate-200/90 dark:border-white/10 rounded-xl p-2 sm:px-3 shadow-xs space-y-2">
        <div className="flex flex-col md:flex-row items-center gap-3">
          {/* Search bar */}
          <div className="relative flex-1 w-full">
            <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
            <input
              value={search}
              onChange={e => setSearch(e.target.value)}
              placeholder="Search by title, contact, sales rep, notes…"
              className={`${inputCls} pl-10 pr-9`}
            />
            {search && (
              <button
                onClick={() => setSearch("")}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>

          {/* Scope toggle (My Follow-ups vs Whole Team) */}
          {canSeeAll && (
            <div className="flex rounded-xl overflow-hidden border border-slate-200 dark:border-zinc-700 bg-slate-100 dark:bg-zinc-800 p-0.5 shrink-0 w-full md:w-auto">
              {(["mine", "all"] as const).map(s => (
                <button
                  key={s}
                  onClick={() => setScope(s)}
                  className={`flex-1 md:flex-none px-4 py-2 rounded-lg text-xs font-bold transition ${
                    scope === s
                      ? "bg-amber-600 text-white shadow-sm"
                      : "text-slate-600 dark:text-zinc-400 hover:text-slate-800 dark:hover:text-zinc-200"
                  }`}
                >
                  {s === "mine" ? "👤 My Account Follow-ups" : "👥 Whole Team"}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Secondary Filter Chips */}
        <div className="flex items-center justify-between gap-3 flex-wrap pt-2 border-t border-slate-100 dark:border-zinc-800/80 text-xs">
          {/* Channel Filters */}
          <div className="flex items-center gap-1.5 overflow-x-auto pb-1 [scrollbar-width:none]">
            <span className="text-slate-400 font-semibold mr-1 shrink-0">Channel:</span>
            {["All", ...CHANNELS.map(c => c.key)].map(c => (
              <button
                key={c}
                onClick={() => setChannelFilter(c)}
                className={`px-2.5 py-1 rounded-lg text-xs font-bold transition shrink-0 ${
                  channelFilter === c
                    ? "bg-slate-800 dark:bg-zinc-100 text-white dark:text-zinc-900"
                    : "bg-slate-100 dark:bg-zinc-800 text-slate-600 dark:text-zinc-400 hover:bg-slate-200 dark:hover:bg-zinc-700"
                }`}
              >
                {c}
              </button>
            ))}
          </div>

          {/* Priority Filters */}
          <div className="flex items-center gap-1.5 overflow-x-auto pb-1 [scrollbar-width:none]">
            <span className="text-slate-400 font-semibold mr-1 shrink-0">Priority:</span>
            {["All", "Urgent", "High", "Medium", "Low"].map(p => (
              <button
                key={p}
                onClick={() => setPriorityFilter(p)}
                className={`px-2.5 py-1 rounded-lg text-xs font-bold transition shrink-0 ${
                  priorityFilter === p
                    ? "bg-amber-500 text-white"
                    : "bg-slate-100 dark:bg-zinc-800 text-slate-600 dark:text-zinc-400 hover:bg-slate-200 dark:hover:bg-zinc-700"
                }`}
              >
                {p}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2 ml-auto">
            <label className="flex items-center gap-1.5 text-slate-500 font-semibold whitespace-nowrap">
              Due date
              <select
                value={dateFilter}
                onChange={e => setDateFilter(e.target.value as typeof dateFilter)}
                className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 px-2 py-1.5 text-xs text-slate-700 dark:text-zinc-200"
              >
                <option value="all">All dates</option>
                <option value="today">Today</option>
                <option value="tomorrow">Tomorrow</option>
                <option value="next7days">Next 7 days</option>
              </select>
            </label>
            <label className="flex items-center gap-1.5 text-slate-500 font-semibold whitespace-nowrap">
              Sort
              <select
                value={sortBy}
                onChange={e => setSortBy(e.target.value as typeof sortBy)}
                className="rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-800 px-2 py-1.5 text-xs text-slate-700 dark:text-zinc-200"
              >
                <option value="nearest">Nearest due</option>
                <option value="latest">Latest due</option>
                <option value="salesperson_asc">Salesperson (A → Z)</option>
                <option value="salesperson_desc">Salesperson (Z → A)</option>
                <option value="priority_high">Priority (high first)</option>
                <option value="priority_low">Priority (low first)</option>
                <option value="recently_updated">Recently updated</option>
                <option value="recently_created">Recently created (newest first)</option>
              </select>
            </label>
          </div>
        </div>
      </div>

      {/* Content Rendering: Loading / Empty / Cards / Table */}
      {loading ? (
        <div className="flex flex-col items-center justify-center py-24 gap-3 bg-white dark:bg-zinc-900 rounded-3xl border border-slate-200 dark:border-zinc-800">
          <Loader2 className="animate-spin text-amber-500 w-9 h-9" />
          <p className="text-sm font-semibold text-slate-400">Loading follow-ups & reminders…</p>
        </div>
      ) : viewMode === "calendar" ? (
        /* ── Vacation-Style Calendar View ── */
        <div className="bg-white dark:bg-zinc-900 border border-slate-200/90 dark:border-zinc-800 rounded-2xl shadow-sm overflow-hidden p-3.5 sm:p-5 space-y-3 relative">
          {/* Calendar Top Navigation Bar */}
          <div className="flex flex-col md:flex-row items-center justify-between gap-3 border-b border-slate-200/70 dark:border-zinc-800 pb-3">
            {/* Left Nav Controls: < > Today */}
            <div className="flex items-center gap-1.5 w-full md:w-auto justify-between md:justify-start">
              <button
                type="button"
                onClick={() => {
                  if (calendarSubView === "Year") setCalendarDate(new Date(year - 1, month, 1));
                  else if (calendarSubView === "Week") setCalendarDate(new Date(calendarDate.getTime() - 7 * 86400000));
                  else if (calendarSubView === "Day") setCalendarDate(new Date(calendarDate.getTime() - 86400000));
                  else setCalendarDate(new Date(year, month - 1, 1));
                }}
                className="p-1.5 rounded border border-slate-200 dark:border-zinc-700 hover:bg-slate-100 dark:hover:bg-zinc-800 text-slate-700 dark:text-zinc-200 transition cursor-pointer"
                title="Previous"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => {
                  if (calendarSubView === "Year") setCalendarDate(new Date(year + 1, month, 1));
                  else if (calendarSubView === "Week") setCalendarDate(new Date(calendarDate.getTime() + 7 * 86400000));
                  else if (calendarSubView === "Day") setCalendarDate(new Date(calendarDate.getTime() + 86400000));
                  else setCalendarDate(new Date(year, month + 1, 1));
                }}
                className="p-1.5 rounded border border-slate-200 dark:border-zinc-700 hover:bg-slate-100 dark:hover:bg-zinc-800 text-slate-700 dark:text-zinc-200 transition cursor-pointer"
                title="Next"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => setCalendarDate(new Date())}
                className="px-3 py-1 rounded text-xs font-semibold border border-orange-200 dark:border-orange-900/60 bg-orange-100/70 hover:bg-orange-100 dark:bg-orange-950/40 text-orange-700 dark:text-orange-300 transition cursor-pointer"
              >
                Today
              </button>
            </div>

            {/* Center: Month Year Title */}
            <div className="text-center">
              <h3 className="text-base sm:text-lg font-bold text-slate-800 dark:text-zinc-100 tracking-tight">
                {calendarSubView === "Year"
                  ? `${year}`
                  : calendarSubView === "Day"
                  ? calendarDate.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric", year: "numeric" })
                  : `${monthNames[month]} ${year}`}
              </h3>
            </div>

            {/* Right: Subview Switches [Year] [Month] [Week] [Day] [Agenda] */}
            <div className="flex items-center gap-0.5 bg-slate-100 dark:bg-zinc-800/80 p-0.5 rounded border border-slate-200/60 dark:border-zinc-700/60">
              {(["Year", "Month", "Week", "Day", "Agenda"] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => setCalendarSubView(mode)}
                  className={`px-2.5 sm:px-3 py-1 text-xs font-semibold rounded transition cursor-pointer ${
                    calendarSubView === mode
                      ? "bg-[#f97316] text-white shadow-xs font-bold"
                      : "text-slate-600 dark:text-zinc-400 hover:text-slate-900 dark:hover:text-white"
                  }`}
                >
                  {mode}
                </button>
              ))}
            </div>
          </div>

          {/* ── Subview: Month ── */}
          {calendarSubView === "Month" && (
            <div className="border border-slate-200/90 dark:border-zinc-800 rounded-lg overflow-hidden bg-white dark:bg-zinc-950">
              {/* Monday-first Column Headers */}
              <div className="grid grid-cols-7 border-b border-slate-200/90 dark:border-zinc-800 bg-white dark:bg-zinc-900">
                {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((dayName) => (
                  <div
                    key={dayName}
                    className="py-2 text-center text-xs font-semibold text-slate-500 dark:text-zinc-400 select-none"
                  >
                    {dayName}
                  </div>
                ))}
              </div>

              {/* Day Cells Grid */}
              <div className="grid grid-cols-7 divide-x divide-y divide-slate-100 dark:divide-zinc-800">
                {calendarDays.map((cd, idx) => {
                  const dayFollowUps = items.filter((f) =>
                    (f.due_at_local || f.due_at || "").startsWith(cd.dateStr)
                  );
                  const dayBlocked = blockedSlots.filter((b) =>
                    (b.date || "").startsWith(cd.dateStr)
                  );
                  const isToday = cd.dateStr === new Date().toISOString().slice(0, 10);

                  return (
                    <div
                      key={`${cd.dateStr}-${idx}`}
                      onClick={() => openCreate(cd.dateStr)}
                      className={`min-h-[105px] sm:min-h-[120px] p-1.5 flex flex-col justify-between cursor-pointer group hover:bg-slate-50/70 dark:hover:bg-zinc-900/50 transition ${
                        !cd.isCurrentMonth
                          ? "bg-slate-50/30 dark:bg-zinc-950/40 opacity-40"
                          : "bg-white dark:bg-zinc-950"
                      }`}
                    >
                      {/* Top Date Label */}
                      <div className="flex items-center justify-between">
                        <span
                          className={`text-xs ${
                            isToday
                              ? "bg-[#f97316] text-white rounded px-1.5 py-0.5 font-bold shadow-xs"
                              : "text-slate-700 dark:text-zinc-300 font-medium"
                          }`}
                        >
                          {cd.displayLabel}
                        </span>

                        <span className="opacity-0 group-hover:opacity-100 text-[10px] text-amber-600 dark:text-amber-400 font-bold flex items-center">
                          <Plus className="w-2.5 h-2.5" />
                        </span>
                      </div>

                      {/* Stacked Full-Width Event Bars */}
                      <div className="space-y-1 my-1 overflow-y-auto max-h-20 scrollbar-none">
                        {/* Blocked Slots */}
                        {dayBlocked.map((b) => (
                          <div
                            key={b.id}
                            onClick={(e) => {
                              e.stopPropagation();
                              setShowAvailabilityModal(true);
                            }}
                            className="w-full px-2 py-0.5 rounded-xs bg-rose-600 hover:bg-rose-700 text-white text-[11px] font-semibold truncate flex items-center gap-1 shadow-xs transition"
                            title={`Blocked: ${b.reason || "Blackout"}`}
                          >
                            <Lock className="w-2.5 h-2.5 shrink-0" />
                            <span className="truncate">Blocked: {b.reason || "Unavailable"}</span>
                          </div>
                        ))}

                        {/* Events */}
                        {dayFollowUps.map((f) => {
                          const barColor = getEventBarColor(f);
                          const displayName = f.entity_name || f.owner_name || f.title;
                          return (
                            <div
                              key={f.id}
                              onClick={(e) => {
                                e.stopPropagation();
                                openEdit(f);
                              }}
                              className={`w-full px-2 py-0.5 rounded-xs text-[11px] font-semibold truncate cursor-pointer transition shadow-xs hover:opacity-90 ${barColor}`}
                              title={`${f.title} (${f.status}) - ${f.entity_name || ""}`}
                            >
                              {displayName}
                            </div>
                          );
                        })}
                      </div>

                      <div />
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* ── Subview: Week ── */}
          {calendarSubView === "Week" && (
            <div className="grid grid-cols-1 sm:grid-cols-7 gap-2">
              {Array.from({ length: 7 }).map((_, i) => {
                const currentDayOfWeek = (calendarDate.getDay() + 6) % 7;
                const dayOffset = i - currentDayOfWeek;
                const d = new Date(calendarDate);
                d.setDate(calendarDate.getDate() + dayOffset);
                const dStr = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
                const isToday = dStr === new Date().toISOString().slice(0, 10);
                const dayFollowUps = items.filter((f) => (f.due_at_local || f.due_at || "").startsWith(dStr));
                const dayBlocked = blockedSlots.filter((b) => (b.date || "").startsWith(dStr));
                const dayNames = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

                return (
                  <div
                    key={dStr}
                    onClick={() => openCreate(dStr)}
                    className="p-3 rounded-xl border border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-950 min-h-[220px] flex flex-col justify-between cursor-pointer hover:border-orange-400 transition"
                  >
                    <div>
                      <div className="flex items-center justify-between pb-2 border-b border-slate-100 dark:border-zinc-800">
                        <span className="text-xs font-bold text-slate-500">{dayNames[i]}</span>
                        <span className={`text-xs font-bold ${isToday ? "bg-[#f97316] text-white rounded px-1.5 py-0.5" : "text-slate-800 dark:text-zinc-200"}`}>
                          {d.getDate()}
                        </span>
                      </div>
                      <div className="space-y-1.5 mt-2">
                        {dayBlocked.map((b) => (
                          <div key={b.id} className="p-1 rounded bg-rose-600 text-white text-[10px] font-bold truncate flex items-center gap-1">
                            <Lock className="w-2.5 h-2.5" /> Blocked: {b.reason}
                          </div>
                        ))}
                        {dayFollowUps.map((f) => {
                          const barColor = getEventBarColor(f);
                          return (
                            <div
                              key={f.id}
                              onClick={(e) => { e.stopPropagation(); openEdit(f); }}
                              className={`p-1.5 rounded text-xs font-semibold truncate ${barColor}`}
                            >
                              <div className="font-bold truncate">{f.entity_name || f.title}</div>
                              <div className="text-[10px] opacity-80">{f.title}</div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                    <div className="text-[10px] text-slate-400 text-center pt-2">Click to schedule</div>
                  </div>
                );
              })}
            </div>
          )}

          {/* ── Subview: Day ── */}
          {calendarSubView === "Day" && (() => {
            const dStr = `${calendarDate.getFullYear()}-${String(calendarDate.getMonth() + 1).padStart(2, "0")}-${String(calendarDate.getDate()).padStart(2, "0")}`;
            const dayFollowUps = items.filter((f) => (f.due_at_local || f.due_at || "").startsWith(dStr));
            const dayBlocked = blockedSlots.filter((b) => (b.date || "").startsWith(dStr));

            return (
              <div className="space-y-3">
                <div className="flex items-center justify-between p-3 rounded-xl bg-orange-50 dark:bg-orange-950/30 border border-orange-200 dark:border-orange-900/50">
                  <div className="font-bold text-orange-900 dark:text-orange-200 text-sm">
                    {calendarDate.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric", year: "numeric" })}
                  </div>
                  <button
                    type="button"
                    onClick={() => openCreate(dStr)}
                    className="px-3 py-1.5 rounded-lg bg-[#f97316] text-white text-xs font-bold hover:bg-[#ea580c] transition flex items-center gap-1"
                  >
                    <Plus className="w-3.5 h-3.5" /> Book Follow-up
                  </button>
                </div>

                {dayBlocked.map((b) => (
                  <div key={b.id} className="p-3 rounded-xl bg-rose-50 dark:bg-rose-950/50 border border-rose-200 dark:border-rose-900 text-rose-800 dark:text-rose-200 flex items-center gap-2">
                    <Lock className="w-4 h-4 shrink-0 text-rose-600" />
                    <div>
                      <div className="font-bold text-xs">Blocked Time Slot</div>
                      <div className="text-xs text-rose-600 dark:text-rose-400">{b.reason || "Blackout period"}</div>
                    </div>
                  </div>
                ))}

                {dayFollowUps.length === 0 && dayBlocked.length === 0 ? (
                  <div className="text-center py-12 text-slate-400 text-sm">
                    No follow-ups or blocked times scheduled for this day.
                  </div>
                ) : (
                  <div className="space-y-2">
                    {dayFollowUps.map((f) => {
                      const barColor = getEventBarColor(f);
                      return (
                        <div
                          key={f.id}
                          onClick={() => openEdit(f)}
                          className="p-3.5 rounded-xl border border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-950 hover:border-orange-400 transition cursor-pointer flex items-center justify-between gap-3"
                        >
                          <div className="flex items-center gap-3">
                            <span className={`px-2.5 py-1 rounded text-xs font-bold ${barColor}`}>
                              {f.channel || "Follow-up"}
                            </span>
                            <div>
                              <div className="font-bold text-slate-900 dark:text-white text-xs">{f.title}</div>
                              <div className="text-xs text-slate-500">{f.entity_name ? `${f.entity_name} (${f.entity_type})` : "General"}</div>
                            </div>
                          </div>
                          <div className="text-right">
                            <div className="text-xs font-bold text-slate-700 dark:text-zinc-300">
                              {f.due_at ? formatInZone(f.due_at, viewerTz, { hour: "2-digit", minute: "2-digit" }) : "Any time"}
                            </div>
                            <div className="text-[10px] text-slate-400">{f.status}</div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })()}

          {/* ── Subview: Agenda ── */}
          {calendarSubView === "Agenda" && (
            <div className="space-y-2">
              {items
                .filter((f) => f.due_at)
                .sort((a, b) => (a.due_at || "").localeCompare(b.due_at || ""))
                .map((f) => {
                  const barColor = getEventBarColor(f);
                  return (
                    <div
                      key={f.id}
                      onClick={() => openEdit(f)}
                      className="p-3 rounded-xl border border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-950 hover:border-orange-400 transition cursor-pointer flex items-center justify-between gap-3"
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <span className={`px-2.5 py-1 rounded text-xs font-bold shrink-0 ${barColor}`}>
                          {f.channel || "Follow-up"}
                        </span>
                        <div className="min-w-0">
                          <div className="font-bold text-slate-900 dark:text-white text-xs truncate">{f.title}</div>
                          <div className="text-xs text-slate-500 truncate">{f.entity_name ? `${f.entity_name} · ${f.owner_name || ""}` : (f.owner_name || "")}</div>
                        </div>
                      </div>
                      <div className="text-right shrink-0">
                        <div className="text-xs font-bold text-slate-800 dark:text-zinc-200">
                          {formatInZone(f.due_at!, viewerTz, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}
                        </div>
                        <div className="text-[10px] text-slate-400">{f.status}</div>
                      </div>
                    </div>
                  );
                })}
            </div>
          )}

          {/* ── Subview: Year ── */}
          {calendarSubView === "Year" && (
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
              {monthNames.map((mName, mIdx) => {
                const isCurrentMonth = mIdx === new Date().getMonth() && year === new Date().getFullYear();
                const countInMonth = items.filter((f) => {
                  const dateStr = f.due_at_local || f.due_at || "";
                  return dateStr.startsWith(`${year}-${String(mIdx + 1).padStart(2, "0")}`);
                }).length;

                return (
                  <div
                    key={mName}
                    onClick={() => {
                      setCalendarDate(new Date(year, mIdx, 1));
                      setCalendarSubView("Month");
                    }}
                    className={`p-3 rounded-xl border cursor-pointer hover:border-orange-500 transition flex flex-col justify-between min-h-[90px] ${
                      isCurrentMonth
                        ? "border-orange-400 bg-orange-50/40 dark:bg-orange-950/20"
                        : "border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-950"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-xs text-slate-800 dark:text-zinc-200">{mName}</span>
                      {isCurrentMonth && (
                        <span className="w-2 h-2 rounded-full bg-orange-500" />
                      )}
                    </div>
                    <div className="text-xs text-slate-500 mt-2">
                      <span className="font-extrabold text-[#f97316]">{countInMonth}</span> follow-ups
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Floating Action Button (Orange Round Plus) in Bottom Right */}
          <button
            type="button"
            onClick={() => openCreate()}
            className="fixed bottom-6 right-6 z-40 w-12 h-12 rounded-full bg-[#f97316] hover:bg-[#ea580c] text-white shadow-xl shadow-orange-500/30 flex items-center justify-center transition hover:scale-105 active:scale-95 cursor-pointer"
            title="Schedule New Follow-up"
          >
            <Plus className="w-6 h-6 stroke-[2.5]" />
          </button>
        </div>
      ) : visible.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-20 px-4 text-center bg-white dark:bg-zinc-900 border border-dashed border-slate-300 dark:border-zinc-800 rounded-3xl shadow-sm">
          <div className="w-16 h-16 rounded-3xl bg-amber-500/10 flex items-center justify-center mb-4">
            <CheckCircle2 className="w-8 h-8 text-amber-600 dark:text-amber-400" />
          </div>
          <h3 className="text-lg font-bold text-slate-800 dark:text-zinc-200">
            {search || channelFilter !== "All" || priorityFilter !== "All"
              ? "No matching follow-ups found"
              : `No ${bucket === "completed" ? "completed follow-ups yet" : `${bucket} follow-ups`}`}
          </h3>
          <p className="text-xs sm:text-sm text-slate-400 max-w-md mt-1 mb-5">
            {bucket === "completed"
              ? "Completed tasks will be archived here for your records."
              : "Everything looks clear! Schedule a new follow-up to stay ahead on your sales pipeline."}
          </p>
          <button
            onClick={() => openCreate()}
            className="px-5 h-11 rounded-xl bg-gradient-to-r from-amber-500 to-orange-600 text-white text-xs sm:text-sm font-bold flex items-center gap-2 shadow-md shadow-amber-500/20 hover:opacity-90 transition"
          >
            <Plus className="w-4 h-4" /> Schedule New Follow-up
          </button>
        </div>
      ) : viewMode === "cards" ? (
        /* ── Cards View ── */
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {visible.map((f, i) => {
            const tab = TABS.find(t => t.key === f.bucket)!;
            const ChIcon = CHANNELS.find(c => c.key === f.channel)?.icon || Flag;
            const busy = busyId === f.id;
            const foreign = f.timezone && f.timezone !== viewerTz;
            const stCfg = STATUS_CONFIG[f.status] || STATUS_CONFIG.Pending;

            return (
              <motion.div
                key={f.id}
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: Math.min(i, 8) * 0.03 }}
                className={`bg-white dark:bg-zinc-900 border rounded-xl shadow-xs hover:border-amber-500/60 transition-all duration-200 overflow-hidden flex flex-col justify-between ${
                  f.bucket === "overdue"
                    ? "border-rose-300/80 dark:border-rose-900/50 bg-gradient-to-b from-rose-500/[0.03] to-transparent"
                    : f.status === "Completed"
                    ? "border-emerald-200/80 dark:border-emerald-950/40 opacity-80"
                    : "border-slate-200/80 dark:border-zinc-800"
                }`}
              >
                <div className="p-3.5">
                  {/* Card Header: 1-Click Checkbox + Title + Interactive Status Selector */}
                  <div className="flex items-start gap-3">
                    <button
                      onClick={() =>
                        f.status === "Completed"
                          ? handleStatusChange(f, "Pending")
                          : handleStatusChange(f, "Completed")
                      }
                      disabled={busy}
                      aria-label={f.status === "Completed" ? "Reopen follow-up" : "Mark completed"}
                      className={`mt-0.5 w-7 h-7 shrink-0 rounded-lg border flex items-center justify-center transition-all ${
                        f.status === "Completed"
                          ? "bg-emerald-500 border-emerald-500 text-white shadow-md shadow-emerald-500/25"
                          : "border-slate-300 dark:border-zinc-600 text-transparent hover:border-emerald-500 hover:text-emerald-500"
                      }`}
                    >
                      {busy ? (
                        <Loader2 className="w-4 h-4 animate-spin text-slate-400" />
                      ) : (
                        <Check className="w-3.5 h-3.5 stroke-[2.5]" />
                      )}
                    </button>

                    <div className="min-w-0 flex-1">
                      <div className="flex items-start justify-between gap-2">
                        <h4
                          className={`font-black text-slate-800 dark:text-zinc-100 text-xs font-bold leading-snug break-words ${
                            f.status === "Completed" ? "line-through text-slate-400 dark:text-zinc-500" : ""
                          }`}
                        >
                          {f.title}
                        </h4>

                        {/* Interactive Status Dropdown Pill */}
                        <div className="shrink-0 relative">
                          <select
                            value={f.status}
                            disabled={busy}
                            onChange={e => handleStatusChange(f, e.target.value)}
                            className={`text-xs font-black uppercase tracking-wider px-2.5 py-1 rounded-xl border appearance-none pr-6 cursor-pointer focus:outline-none focus:ring-2 focus:ring-amber-500/50 transition ${stCfg.selectCls}`}
                          >
                            <option value="Pending">⏳ Pending</option>
                            <option value="In Progress">⚡ In Progress</option>
                            <option value="Completed">✅ Completed</option>
                            <option value="Cancelled">❌ Cancelled</option>
                          </select>
                          <ChevronDown className="w-3.5 h-3.5 absolute right-1.5 top-1/2 -translate-y-1/2 pointer-events-none opacity-60" />
                        </div>
                      </div>

                      {/* Meta Tags: Priority, Channel, Reminder */}
                      <div className="flex flex-wrap items-center gap-1.5 mt-2">
                        <span className={`text-[10px] font-black uppercase tracking-wide px-2 py-0.5 rounded-md border ${tab.chip}`}>
                          {tab.label}
                        </span>
                        <span className={`text-[10px] font-black uppercase tracking-wide px-2 py-0.5 rounded-md border ${PRIORITY_CLS[f.priority] || PRIORITY_CLS.Medium}`}>
                          {f.priority}
                        </span>
                        <span className="text-[11px] font-semibold text-slate-600 dark:text-zinc-400 flex items-center gap-1 px-2 py-0.5 rounded-md bg-slate-100 dark:bg-zinc-800">
                          <ChIcon className="w-3 h-3 text-amber-500" />
                          {f.channel}
                        </span>
                        {(f.ai_detected || f.source === "ai_auto") && (
                          <span className="text-[10px] font-black uppercase tracking-wide px-2 py-0.5 rounded-md border border-violet-500/30 bg-violet-500/10 text-violet-600 dark:text-violet-300 flex items-center gap-1">
                            <Bot className="w-3 h-3" /> AI Call
                          </span>
                        )}
                        {f.reminder_minutes > 0 && f.status !== "Completed" ? (
                          <span className="text-[11px] text-slate-400 flex items-center gap-1 px-1.5 py-0.5">
                            <Bell className="w-3 h-3 text-amber-500" />
                            {f.reminder_sent ? "Alert sent" : `${f.reminder_minutes >= 60 ? f.reminder_minutes / 60 + "h" : f.reminder_minutes + "m"} reminder`}
                          </span>
                        ) : null}
                      </div>

                      {/* Related Entity + Assigned Salesperson Badge */}
                      <div className="mt-3 pt-2.5 border-t border-slate-100 dark:border-zinc-800/80 space-y-1.5">
                        {f.entity_name && (
                          <div className="flex items-center justify-between gap-2 text-xs">
                            {f.lead_id || f.client_id ? (
                              <Link
                                href={f.client_id ? `/admin/clients/${f.client_id}?tab=followups` : `/leads/${f.lead_id}?tab=followups`}
                                className="text-slate-600 dark:text-zinc-300 hover:text-amber-600 dark:hover:text-amber-400 flex items-center gap-1.5 font-bold truncate transition-colors"
                              >
                                {f.entity_type === "contact" ? (
                                  <User className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                                ) : (
                                  <Building2 className="w-3.5 h-3.5 text-amber-500 shrink-0" />
                                )}
                                <span className="truncate">{f.entity_name}</span>
                                <span className="text-slate-400 font-normal capitalize">({f.entity_type})</span>
                              </Link>
                            ) : (
                              <span className="text-slate-600 dark:text-zinc-300 flex items-center gap-1.5 font-bold truncate">
                                {f.entity_type === "contact" ? (
                                  <User className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                                ) : (
                                  <Building2 className="w-3.5 h-3.5 text-amber-500 shrink-0" />
                                )}
                                <span className="truncate">{f.entity_name}</span>
                                <span className="text-slate-400 font-normal capitalize">({f.entity_type})</span>
                              </span>
                            )}

                            {/* Direct Communication Quick Buttons */}
                            <div className="flex items-center gap-1 shrink-0">
                              {f.channel === "Email" && (
                                <button
                                  onClick={() => openEmail(f)}
                                  className="text-[11px] text-violet-600 dark:text-violet-400 font-bold hover:underline flex items-center gap-1"
                                >
                                  <Sparkles className="w-3 h-3" /> Draft Email
                                </button>
                              )}
                            </div>
                          </div>
                        )}

                        {/* Phone Number */}
                        {f.phone && (
                          <div className="flex items-center gap-1.5 text-xs text-slate-600 dark:text-zinc-300">
                            <Phone className="w-3.5 h-3.5 text-sky-500 shrink-0" />
                            <a href={`tel:${f.phone}`} className="font-semibold hover:text-amber-600 dark:hover:text-amber-400 transition-colors">
                              {f.phone}
                            </a>
                          </div>
                        )}

                        {/* Owner / Sales Rep Pill */}
                        {f.owner_name && (
                          <div className="flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-zinc-400">
                            <UserCheck className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                            <span>Assigned Rep:</span>
                            <span className="font-bold text-slate-700 dark:text-zinc-200">{f.owner_name}</span>
                          </div>
                        )}

                        {/* Due Date & Relative Time */}
                        {f.due_at ? (
                          <div className="text-xs flex flex-wrap items-center gap-x-2 gap-y-1">
                            <span className="flex items-center gap-1.5 text-slate-600 dark:text-zinc-300 font-medium">
                              <Clock className="w-3.5 h-3.5 text-slate-400" />
                              {formatInZone(f.due_at, viewerTz)}
                            </span>
                            {f.status !== "Completed" && (
                              <span className={`font-black ${tab.tone}`}>
                                ({relativeTime(f.due_at)})
                              </span>
                            )}
                            {foreign && (
                              <span className="text-[11px] text-slate-400">
                                · in {f.timezone} ({gmtLabel(f.timezone!)})
                              </span>
                            )}
                          </div>
                        ) : (
                          <p className="text-xs text-slate-400 flex items-center gap-1.5">
                            <Clock className="w-3.5 h-3.5" /> No due date
                          </p>
                        )}

                        {/* Notes */}
                        {f.notes && (
                          <p className="text-xs text-slate-600 dark:text-zinc-400 line-clamp-2 bg-slate-50 dark:bg-zinc-800/60 p-2 rounded-xl mt-1.5 whitespace-pre-wrap">
                            {f.notes}
                          </p>
                        )}
                        {f.completion_note && (
                          <p className="text-xs text-emerald-600 dark:text-emerald-400 bg-emerald-500/10 p-2 rounded-xl mt-1.5">
                            ✓ {f.completion_note}
                          </p>
                        )}
                      </div>
                    </div>
                  </div>
                </div>

                {/* Bottom Card Action Bar */}
                <div className="px-3.5 py-2 bg-slate-50/60 dark:bg-white/5 border-t border-slate-100 dark:border-white/5 flex items-center justify-between gap-2 flex-wrap">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    {f.status !== "Completed" && (
                      <>
                        <button
                          onClick={() => openEmail(f)}
                          disabled={busy}
                          className="h-8 px-2.5 rounded-xl bg-violet-600 hover:bg-violet-500 text-white text-xs font-bold flex items-center gap-1.5 shadow-sm transition"
                        >
                          <Sparkles className="w-3 h-3" /> AI Email
                        </button>
                        <button
                          onClick={() => snooze(f, "1h")}
                          disabled={busy}
                          title="Snooze 1 hour"
                          className="h-8 px-2 rounded-xl bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 text-slate-600 dark:text-zinc-300 hover:text-amber-600 text-xs font-semibold flex items-center gap-1 transition"
                        >
                          <RotateCcw className="w-3 h-3" /> +1h
                        </button>
                        <button
                          onClick={() => snooze(f, "tomorrow")}
                          disabled={busy}
                          title="Move to tomorrow 9am"
                          className="h-8 px-2 rounded-xl bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 text-slate-600 dark:text-zinc-300 hover:text-amber-600 text-xs font-semibold flex items-center gap-1 transition"
                        >
                          <ChevronRight className="w-3 h-3" /> Tomorrow
                        </button>
                      </>
                    )}
                  </div>

                  <div className="flex items-center gap-1 ml-auto">
                    <button
                      onClick={() => openEdit(f)}
                      aria-label="Edit follow-up"
                      className="w-8 h-8 rounded-xl bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 text-slate-600 dark:text-zinc-300 hover:text-amber-600 flex items-center justify-center transition"
                    >
                      <Pencil className="w-3.5 h-3.5" />
                    </button>
                    <button
                      onClick={() => remove(f)}
                      aria-label="Delete follow-up"
                      className="w-8 h-8 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-900/60 text-rose-600 hover:bg-rose-100 flex items-center justify-center transition"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </motion.div>
            );
          })}
        </div>
      ) : (
        /* ── Compact Table View ── */
        <div className="bg-white dark:bg-zinc-900 border border-slate-200/80 dark:border-zinc-800 rounded-3xl shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 dark:bg-zinc-800/60 border-b border-slate-200 dark:border-zinc-800 text-slate-500 uppercase tracking-wider font-extrabold text-[10px]">
                <tr>
                  <th className="py-3 px-4 w-12 text-center"><LocalizedText text={"Done"} /></th>
                  <th className="py-3 px-4"><LocalizedText text={"Status"} /></th>
                  <th className="py-3 px-4">Title &amp; Notes</th>
                  <th className="py-3 px-4">Entity &amp; Sales Rep</th>
                  <th className="py-3 px-4">Channel / Priority</th>
                  <th className="py-3 px-4"><LocalizedText text={"Due Date"} /></th>
                  <th className="py-3 px-4 text-right"><LocalizedText text={"Actions"} /></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-zinc-800">
                {visible.map(f => {
                  const tab = TABS.find(t => t.key === f.bucket)!;
                  const busy = busyId === f.id;
                  const stCfg = STATUS_CONFIG[f.status] || STATUS_CONFIG.Pending;

                  return (
                    <tr
                      key={f.id}
                      className={`hover:bg-slate-50/60 dark:hover:bg-zinc-800/40 transition ${
                        f.status === "Completed" ? "opacity-75" : ""
                      }`}
                    >
                      {/* Checkbox */}
                      <td className="py-3 px-4 text-center">
                        <button
                          onClick={() =>
                            f.status === "Completed"
                              ? handleStatusChange(f, "Pending")
                              : handleStatusChange(f, "Completed")
                          }
                          disabled={busy}
                          className={`w-7 h-7 rounded-xl border flex items-center justify-center mx-auto transition ${
                            f.status === "Completed"
                              ? "bg-emerald-500 border-emerald-500 text-white"
                              : "border-slate-300 dark:border-zinc-600 text-transparent hover:border-emerald-500 hover:text-emerald-500"
                          }`}
                        >
                          {busy ? <Loader2 className="w-3 h-3 animate-spin text-slate-400" /> : <Check className="w-4 h-4 stroke-[3]" />}
                        </button>
                      </td>

                      {/* Interactive Status Dropdown */}
                      <td className="py-3 px-4">
                        <div className="relative inline-block">
                          <select
                            value={f.status}
                            disabled={busy}
                            onChange={e => handleStatusChange(f, e.target.value)}
                            className={`text-[11px] font-black uppercase tracking-wider px-2 py-1 rounded-lg border appearance-none pr-5 cursor-pointer focus:outline-none focus:ring-1 focus:ring-amber-500 ${stCfg.selectCls}`}
                          >
                            <option value="Pending">⏳ Pending</option>
                            <option value="In Progress">⚡ In Progress</option>
                            <option value="Completed">✅ Completed</option>
                            <option value="Cancelled">❌ Cancelled</option>
                          </select>
                          <ChevronDown className="w-3 h-3 absolute right-1.5 top-1/2 -translate-y-1/2 pointer-events-none opacity-60" />
                        </div>
                      </td>

                      {/* Title & Notes */}
                      <td className="py-3 px-4 max-w-xs">
                        <p className={`font-bold text-slate-800 dark:text-zinc-100 ${f.status === "Completed" ? "line-through text-slate-400" : ""}`}>
                          {f.title}
                        </p>
                        {f.notes && <p className="text-[11px] text-slate-400 truncate mt-0.5">{f.notes}</p>}
                      </td>

                      {/* Entity & Rep */}
                      <td className="py-3 px-4">
                        {f.entity_name ? (
                          f.lead_id || f.client_id ? (
                            <Link
                              href={f.client_id ? `/admin/clients/${f.client_id}?tab=followups` : `/leads/${f.lead_id}?tab=followups`}
                              className="font-semibold text-slate-700 dark:text-zinc-200 hover:text-amber-600 dark:hover:text-amber-400 truncate block transition-colors"
                            >
                              {f.entity_name}
                              <span className="text-[10px] text-slate-400 ml-1 font-normal capitalize">({f.entity_type})</span>
                            </Link>
                          ) : (
                            <div className="font-semibold text-slate-700 dark:text-zinc-200 truncate">
                              {f.entity_name}
                              <span className="text-[10px] text-slate-400 ml-1 font-normal capitalize">({f.entity_type})</span>
                            </div>
                          )
                        ) : (
                          <span className="text-slate-400 italic">—</span>
                        )}
                        {f.phone && (
                          <div className="text-[11px] text-sky-600 dark:text-sky-400 font-semibold flex items-center gap-1 mt-0.5">
                            <Phone className="w-3 h-3 shrink-0" />
                            <a href={`tel:${f.phone}`} className="hover:underline">{f.phone}</a>
                          </div>
                        )}
                        {f.owner_name && (
                          <div className="text-[11px] text-emerald-600 dark:text-emerald-400 font-semibold flex items-center gap-1 mt-0.5">
                            <UserCheck className="w-3 h-3" />
                            {f.owner_name}
                          </div>
                        )}
                      </td>

                      {/* Channel / Priority */}
                      <td className="py-3 px-4">
                        <div className="flex items-center gap-1.5">
                          <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-zinc-800 text-slate-600 dark:text-zinc-300 font-bold text-[10px]">
                            {f.channel}
                          </span>
                          <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${PRIORITY_CLS[f.priority] || PRIORITY_CLS.Medium}`}>
                            {f.priority}
                          </span>
                        </div>
                      </td>

                      {/* Due Date */}
                      <td className="py-3 px-4">
                        {f.due_at ? (
                          <div>
                            <p className="font-medium text-slate-700 dark:text-zinc-200">
                              {formatInZone(f.due_at, viewerTz, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}
                            </p>
                            {f.status !== "Completed" && (
                              <span className={`text-[10px] font-bold ${tab.tone}`}>
                                {relativeTime(f.due_at)}
                              </span>
                            )}
                          </div>
                        ) : (
                          <span className="text-slate-400">—</span>
                        )}
                      </td>

                      {/* Actions */}
                      <td className="py-3 px-4 text-right">
                        <div className="flex items-center justify-end gap-1.5">
                          <button
                            onClick={() => openEmail(f)}
                            className="p-1.5 rounded-lg bg-violet-50 hover:bg-violet-100 dark:bg-violet-950/40 text-violet-600 font-bold"
                            title="AI Email"
                          >
                            <Sparkles className="w-3.5 h-3.5" />
                          </button>
                          <button
                            onClick={() => openEdit(f)}
                            className="p-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 dark:bg-zinc-800 text-slate-600 dark:text-zinc-300"
                            title="Edit"
                          >
                            <Pencil className="w-3.5 h-3.5" />
                          </button>
                          <button
                            onClick={() => remove(f)}
                            className="p-1.5 rounded-lg bg-rose-50 hover:bg-rose-100 dark:bg-rose-950/40 text-rose-600"
                            title="Delete"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {loadError && (
        <p role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-300">
          {loadError}
        </p>
      )}
      {hasMore && (
        <div className="flex justify-center">
          <button
            type="button"
            onClick={() => void load(true, undefined, items.length)}
            disabled={loadingMore}
            className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2 text-sm font-bold text-slate-700 transition hover:border-orange-400 disabled:opacity-60 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200"
          >
            {loadingMore && <Loader2 className="h-4 w-4 animate-spin" />}
            {loadingMore ? "Loading…" : `Load more (${items.length} of ${totalMatching})`}
          </button>
        </div>
      )}

      {/* ── Create / Edit Follow-up Sheet ── */}
      <Sheet
        open={showForm}
        onClose={() => setShowForm(false)}
        title={editing ? "Edit Follow-up & Reminder" : "Schedule New Follow-up"}
        footer={
          <div className="flex items-center gap-3">
            <button
              onClick={() => setShowForm(false)}
              className="flex-1 h-11 rounded-xl bg-slate-100 dark:bg-zinc-800 text-slate-700 dark:text-zinc-200 font-bold text-sm hover:bg-slate-200 dark:hover:bg-zinc-700 transition"
            >
              <LocalizedText text={"Cancel"} /> </button>
            <button
              onClick={save}
              disabled={saving || !form.title.trim()}
              className="flex-[1.5] h-11 rounded-xl bg-gradient-to-r from-amber-500 via-orange-500 to-amber-600 text-white font-extrabold text-sm disabled:opacity-50 flex items-center justify-center gap-2 shadow-md shadow-orange-500/25 hover:opacity-95 transition"
            >
              {saving && <Loader2 className="w-4 h-4 animate-spin" />}
              {editing ? "Save Changes" : "Confirm Schedule"}
            </button>
          </div>
        }
      >
        {/* Title */}
        <div>
          <label className={labelCls}>What needs following up? *</label>
          <input
            value={form.title}
            onChange={e => setForm(f => ({ ...f, title: e.target.value }))}
            placeholder="e.g. Call regarding proposal discount, demo scheduled…"
            className={inputCls}
            autoFocus
          />
        </div>

        {/* Related Lead / Client / Contact */}
        <div>
          <label className={labelCls}>Related Lead / Client / Contact</label>
          <select
            value={form.linked}
            onChange={e => handleLinkedSelect(e.target.value)}
            className={inputCls}
          >
            <option value="">— None (General Task) —</option>
            {entityOptions.leads.length > 0 && (
              <optgroup label="Leads (Sales Pipeline)">
                {entityOptions.leads.map(o => (
                  <option key={o.v} value={o.v}>{o.l}</option>
                ))}
              </optgroup>
            )}
            {entityOptions.clients.length > 0 && (
              <optgroup label="Active Clients">
                {entityOptions.clients.map(o => (
                  <option key={o.v} value={o.v}>{o.l}</option>
                ))}
              </optgroup>
            )}
            {entityOptions.contacts.length > 0 && (
              <optgroup label="Contacts">
                {entityOptions.contacts.map(o => (
                  <option key={o.v} value={o.v}>{o.l}</option>
                ))}
              </optgroup>
            )}
          </select>
        </div>

        {/* Lead Salesperson Auto-Detection Highlight Card */}
        {selectedLeadOwner && (
          <div className="p-3.5 rounded-2xl bg-gradient-to-r from-violet-50 to-indigo-50 dark:from-violet-950/40 dark:to-indigo-950/40 border border-violet-200/80 dark:border-violet-800/60 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-violet-600 text-white font-extrabold flex items-center justify-center shrink-0 shadow-md shadow-violet-600/30">
              <UserCheck className="w-5 h-5" />
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-1.5 flex-wrap">
                <span className="text-[10px] font-black uppercase tracking-wider text-violet-700 dark:text-violet-300 bg-violet-200/60 dark:bg-violet-900/60 px-2 py-0.5 rounded-md">
                  Lead Salesperson
                </span>
                <span className="text-xs font-bold text-slate-800 dark:text-zinc-100">
                  {selectedLeadOwner.name}
                </span>
              </div>
              <p className="text-[11px] text-slate-500 dark:text-zinc-400 mt-0.5 leading-snug">
                This follow-up will automatically be created in this salesperson's account &amp; alert them.
              </p>
            </div>
          </div>
        )}

        {/* Assigned Salesperson / Account Override */}
        <div>
          <label className={labelCls}>Assigned Salesperson / Account</label>
          <select
            value={form.owner_id ?? ""}
            onChange={e => setForm(f => ({ ...f, owner_id: e.target.value ? Number(e.target.value) : null }))}
            className={inputCls}
          >
            <option value="">
              {selectedLeadOwner?.id
                ? `Auto-Assign to Lead Owner (${selectedLeadOwner.name})`
                : "Assign to My Account (Current User)"}
            </option>
            {employees.map(u => (
              <option key={u.id} value={u.id}>
                {u.name} ({u.role || "Sales Rep"})
              </option>
            ))}
          </select>
        </div>

        {/* Status & Priority */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className={labelCls}><LocalizedText text={"Status"} /></label>
            <select
              value={form.status}
              onChange={e => setForm(f => ({ ...f, status: e.target.value }))}
              className={inputCls}
            >
              <option value="Pending">⏳ Pending</option>
              <option value="In Progress">⚡ In Progress</option>
              <option value="Completed">✅ Completed</option>
              <option value="Cancelled">❌ Cancelled</option>
            </select>
          </div>
          <div>
            <label className={labelCls}><LocalizedText text={"Priority"} /></label>
            <select
              value={form.priority}
              onChange={e => setForm(f => ({ ...f, priority: e.target.value }))}
              className={inputCls}
            >
              {["Low", "Medium", "High", "Urgent"].map(p => (
                <option key={p} value={p}>{p}</option>
              ))}
            </select>
          </div>
        </div>

        {/* Channel Selection */}
        <div>
          <label className={labelCls}>Communication Channel</label>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {CHANNELS.map(c => (
              <button
                key={c.key}
                type="button"
                onClick={() => setForm(f => ({ ...f, channel: c.key }))}
                aria-pressed={form.channel === c.key}
                className={`h-14 rounded-xl border flex flex-col items-center justify-center gap-1 text-[11px] font-bold transition ${
                  form.channel === c.key
                    ? "bg-amber-500 text-white border-amber-500 shadow-md shadow-amber-500/25"
                    : "bg-slate-50 dark:bg-zinc-800 border-slate-200 dark:border-zinc-700 text-slate-600 dark:text-zinc-300 hover:bg-slate-100"
                }`}
              >
                <c.icon className="w-4 h-4" />
                {c.key}
              </button>
            ))}
          </div>
        </div>

        {/* Due Date & Time */}
        <div>
          <label className={labelCls}>Due Date &amp; Time</label>
          <input
            type="datetime-local"
            value={form.due_local}
            onChange={e => setForm(f => ({ ...f, due_local: e.target.value }))}
            className={inputCls}
          />
        </div>

        {/* Quick Date Presets */}
        <div className="flex flex-wrap gap-2 -mt-1">
          {([
            ["1h", "In 1 Hour"],
            ["tomorrow", "Tomorrow 9am"],
            ["3d", "In 3 Days"],
            ["monday", "Next Monday"],
          ] as const).map(([k, l]) => (
            <button
              key={k}
              type="button"
              onClick={() => quick(k)}
              className="px-3 py-1 rounded-full bg-slate-100 dark:bg-zinc-800 text-slate-600 dark:text-zinc-300 text-xs font-semibold hover:bg-amber-100 hover:text-amber-800 dark:hover:bg-amber-950/40 dark:hover:text-amber-300 transition"
            >
              {l}
            </button>
          ))}
        </div>

        {/* Timezone */}
        <TimezonePicker
          value={form.timezone}
          onChange={tz => setForm(f => ({ ...f, timezone: tz }))}
          localTime={form.due_local}
          label="Timezone for this follow-up"
        />

        {/* Reminders */}
        <div>
          <label className={labelCls}>Reminder Notification</label>
          <select
            value={form.reminder_minutes}
            onChange={e => setForm(f => ({ ...f, reminder_minutes: +e.target.value }))}
            className={inputCls}
          >
            {REMINDERS.map(r => (
              <option key={r.v} value={r.v}>{r.l}</option>
            ))}
          </select>
          <p className="mt-1 text-[11px] text-slate-400">
            An in-app notification &amp; email will alert the assigned salesperson before this due time.
          </p>
        </div>

        {/* Notes */}
        <div>
          <label className={labelCls}>Notes / Talking Points</label>
          <textarea
            value={form.notes}
            onChange={e => setForm(f => ({ ...f, notes: e.target.value }))}
            rows={3}
            placeholder="Key discussion points, promises made, budget discussion…"
            className={`${inputCls} resize-none`}
          />
        </div>
      </Sheet>

      {/* ── AI Email Drafter Sheet ── */}
      <Sheet
        open={!!emailFor}
        onClose={() => { setEmailFor(null); setDraft(null); }}
        title="AI-Personalised Follow-up Email"
        footer={
          draft && (
            <div className="space-y-3">
              <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-zinc-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={draft.complete}
                  onChange={e => setDraft(d => d && ({ ...d, complete: e.target.checked }))}
                  className="w-4 h-4 accent-amber-500 rounded"
                />
                Automatically mark this follow-up Completed after sending
              </label>
              <div className="flex gap-3">
                <button
                  onClick={() => emailFor && generate(emailFor, draft.goal)}
                  disabled={drafting}
                  className="h-11 px-4 rounded-xl bg-slate-100 dark:bg-zinc-800 text-slate-700 dark:text-zinc-200 font-bold text-xs flex items-center gap-2 justify-center hover:bg-slate-200 transition"
                >
                  {drafting ? <Loader2 className="w-4 h-4 animate-spin text-amber-500" /> : <RefreshCw className="w-4 h-4" />}
                  <LocalizedText text={"Regenerate"} /> </button>
                <button
                  onClick={sendEmail}
                  disabled={sending || drafting}
                  className="flex-1 h-11 rounded-xl bg-gradient-to-r from-amber-500 via-orange-500 to-amber-600 text-white font-extrabold text-sm disabled:opacity-50 flex items-center justify-center gap-2 shadow-md shadow-orange-500/25 hover:opacity-95 transition"
                >
                  {sending ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
                  Send Email Now
                </button>
              </div>
            </div>
          )
        }
      >
        {emailFor && (
          <p className="text-xs text-slate-500 dark:text-zinc-400 -mt-1">
            Target: <b className="text-slate-800 dark:text-zinc-100">{emailFor.title}</b>
            {emailFor.entity_name ? ` · ${emailFor.entity_name}` : ""}
          </p>
        )}

        {drafting && !draft && (
          <div className="py-20 flex flex-col items-center justify-center gap-3 text-slate-500">
            <Loader2 className="w-8 h-8 animate-spin text-amber-500" />
            <p className="text-sm font-semibold">Reading previous calls, proposals &amp; notes to draft…</p>
          </div>
        )}

        {draft && (
          <div className="space-y-4">
            <div
              className={`rounded-2xl p-3 text-xs flex items-start gap-2.5 border ${
                draft.ai
                  ? "bg-violet-50 dark:bg-violet-950/40 text-violet-700 dark:text-violet-300 border-violet-200 dark:border-violet-800"
                  : "bg-amber-50 dark:bg-amber-950/40 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800"
              }`}
            >
              <Sparkles className="w-4 h-4 shrink-0 mt-0.5" />
              <p>
                {draft.ai ? "Generated by SerpHawk AI" : "Template generated"}{" "}
                {draft.used > 0 ? (
                  <b>using {Object.entries(draft.counts).map(([k, v]) => `${v} ${k.toLowerCase()}`).join(", ")}</b>
                ) : (
                  <span>(no previous CRM history linked)</span>
                )}
                . You can customize the message below before sending.
              </p>
            </div>

            <div>
              <label className={labelCls}>Goal / Angle (optional)</label>
              <input
                value={draft.goal}
                onChange={e => setDraft(d => d && ({ ...d, goal: e.target.value }))}
                placeholder="e.g. Schedule a 15-minute quick demo, follow up on pricing discount"
                className={inputCls}
              />
            </div>

            <div>
              <label className={labelCls}>Recipient Email</label>
              <input
                type="email"
                value={draft.to}
                onChange={e => setDraft(d => d && ({ ...d, to: e.target.value }))}
                placeholder="lead@company.com"
                className={inputCls}
              />
            </div>

            <div>
              <label className={labelCls}>Subject Line</label>
              <input
                value={draft.subject}
                onChange={e => setDraft(d => d && ({ ...d, subject: e.target.value }))}
                className={inputCls}
              />
            </div>

            <div>
              <label className={labelCls}>Email Body</label>
              <textarea
                value={draft.body}
                onChange={e => setDraft(d => d && ({ ...d, body: e.target.value }))}
                rows={9}
                className={`${inputCls} font-mono text-xs leading-relaxed`}
              />
            </div>
          </div>
        )}
      </Sheet>

      {/* ── Admin Availability & Blocked Slots Modal ── */}
      <CalendarAvailabilityModal
        isOpen={showAvailabilityModal}
        onClose={() => setShowAvailabilityModal(false)}
        onUpdated={() => {
          fetchBlockedSlots();
          fetchAvailability();
        }}
      />
    </div>
  );
}


type FollowUpSection = "board" | "email";

const SECTIONS: { key: FollowUpSection; label: string; hint: string; Icon: typeof SectionBoardIcon }[] = [
  { key: "board", label: "Follow-ups", hint: "Schedule, reminders, status", Icon: SectionBoardIcon },
  { key: "email", label: "Email follow-ups", hint: "AI emails, auto-send, history", Icon: SectionEmailIcon },
];

/** One Follow-ups section: the reminders board and the email follow-ups view show the same follow_ups rows.
 *  The tab lives in the URL: /follow-ups?tab=email opens the email view (old /followups links redirect there). */
export default function FollowUpsPage() {
  return (
    <Suspense fallback={null}>
      <FollowUpSections />
    </Suspense>
  );
}

function FollowUpSections() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const section: FollowUpSection = params.get("tab") === "email" ? "email" : "board";

  const choose = (next: FollowUpSection) => {
    const q = new URLSearchParams(params.toString());
    if (next === "email") q.set("tab", "email");
    else {
      q.delete("tab");
      q.delete("view");
    }
    const qs = q.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-zinc-950">
      <div className="max-w-7xl mx-auto px-3 sm:px-5 md:px-8 pt-3 sm:pt-5 md:pt-8">
        <div role="tablist" aria-label="Follow-up views" className="inline-flex w-full sm:w-auto rounded-2xl bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-800 p-1 shadow-sm">
          {SECTIONS.map(({ key, label, hint, Icon }) => {
            const active = section === key;
            return (
              <button
                key={key}
                role="tab"
                aria-selected={active}
                onClick={() => choose(key)}
                className={`flex flex-1 sm:flex-none items-center gap-2 rounded-xl px-4 py-2 text-left transition ${
                  active ? "bg-slate-900 text-white dark:bg-white dark:text-zinc-900 shadow" : "text-slate-600 hover:bg-slate-100 dark:text-zinc-300 dark:hover:bg-zinc-800"
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span className="flex flex-col leading-tight">
                  <span className="text-xs sm:text-sm font-black">{label}</span>
                  <span className={`hidden sm:block text-[10px] font-semibold ${active ? "opacity-70" : "text-slate-400 dark:text-zinc-500"}`}>{hint}</span>
                </span>
              </button>
            );
          })}
        </div>
      </div>
      {section === "email" ? <EmailFollowUpsView /> : <BoardWithActions />}
    </div>
  );
}

function BoardWithActions() {
  const [revision, setRevision] = useState(0);
  return <>
    <div className="mx-auto max-w-7xl px-3 pt-3 sm:px-5 md:px-8">
      <ManualFollowUpActions onChanged={() => setRevision(n => n + 1)} />
    </div>
    <RemindersBoard revision={revision} />
  </>;
}
