"use client";

import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp, Check, Loader2, Plus, Trash2 } from "lucide-react";
import { API_BASE_URL } from "@/config";

interface EntityPipelineEditorProps {
  entity: "clients" | "contacts";
}

const DEFAULT_CLIENT_STAGES = [
  "Onboarding",
  "Active",
  "At Risk",
  "On Hold",
  "Renewed",
  "Churned",
];

const DEFAULT_CONTACT_STAGES = [
  "New",
  "Contacted",
  "Engaged",
  "Qualified",
  "Active",
  "Inactive",
];

const CONTACTS_STORAGE_KEY = "serphawk_contact_pipeline_stages_v1";

export default function EntityPipelineEditor({ entity }: EntityPipelineEditorProps) {
  const isClients = entity === "clients";
  const [stages, setStages] = useState<string[]>(isClients ? DEFAULT_CLIENT_STAGES : DEFAULT_CONTACT_STAGES);
  const [newStage, setNewStage] = useState("");
  const [loading, setLoading] = useState(isClients);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ text: string; isError?: boolean } | null>(null);

  useEffect(() => {
    setMessage(null);
    setNewStage("");
    if (isClients) {
      setLoading(true);
      fetch(`${API_BASE_URL}/tenant/settings`)
        .then(r => (r.ok ? r.json() : null))
        .then(data => {
          const list = data?.settings?.client_statuses;
          if (Array.isArray(list) && list.length > 0) {
            setStages(list.map((s: any) => String(s).trim()).filter(Boolean));
          } else {
            setStages(DEFAULT_CLIENT_STAGES);
          }
        })
        .catch(() => setStages(DEFAULT_CLIENT_STAGES))
        .finally(() => setLoading(false));
    } else {
      setLoading(false);
      try {
        const raw = localStorage.getItem(CONTACTS_STORAGE_KEY);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (Array.isArray(parsed) && parsed.length > 0) {
            setStages(parsed.map((s: any) => String(s).trim()).filter(Boolean));
            return;
          }
        }
      } catch {}
      setStages(DEFAULT_CONTACT_STAGES);
    }
  }, [entity, isClients]);

  const addStage = () => {
    const clean = newStage.trim();
    if (!clean) return;
    if (stages.some(s => s.toLowerCase() === clean.toLowerCase())) {
      setMessage({ text: "That stage already exists.", isError: true });
      return;
    }
    setStages(prev => [...prev, clean]);
    setNewStage("");
    setMessage(null);
  };

  const renameStage = (idx: number, val: string) => {
    setStages(prev => prev.map((s, i) => (i === idx ? val : s)));
  };

  const removeStage = (idx: number) => {
    setStages(prev => prev.filter((_, i) => i !== idx));
  };

  const moveStage = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= stages.length) return;
    setStages(prev => {
      const next = [...prev];
      const [item] = next.splice(idx, 1);
      next.splice(target, 0, item);
      return next;
    });
  };

  const savePipeline = async () => {
    const clean = stages.map(s => s.trim()).filter(Boolean);
    if (clean.length === 0) {
      setMessage({ text: "Add at least one stage before saving.", isError: true });
      return;
    }
    setSaving(true);
    setMessage(null);
    if (isClients) {
      try {
        const res = await fetch(`${API_BASE_URL}/tenant/settings`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ settings: { client_statuses: clean } }),
        });
        if (!res.ok) {
          let err = `Failed to save (${res.status})`;
          try {
            const d = await res.json();
            if (typeof d?.detail === "string") err = d.detail;
          } catch {}
          setMessage({ text: err, isError: true });
          return;
        }
        setStages(clean);
        setMessage({ text: "Clients pipeline saved successfully." });
      } catch {
        setMessage({ text: "Network error while saving Clients pipeline.", isError: true });
      } finally {
        setSaving(false);
      }
    } else {
      try {
        localStorage.setItem(CONTACTS_STORAGE_KEY, JSON.stringify(clean));
        setStages(clean);
        setMessage({ text: "Contacts pipeline saved successfully." });
      } catch {
        setMessage({ text: "Could not save Contacts pipeline.", isError: true });
      } finally {
        setSaving(false);
      }
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center h-40 bg-white dark:bg-zinc-900 rounded-xl border border-slate-200/90 dark:border-white/10">
        <Loader2 className="w-5 h-5 animate-spin text-indigo-500" />
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-slate-200/90 dark:border-white/10 bg-white dark:bg-zinc-900 p-4 space-y-4 shadow-2xs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-slate-900 dark:text-white">
            {isClients ? "Clients Pipeline Stages" : "Contacts Pipeline Stages"}
          </h3>
          <p className="text-[11px] text-slate-500 dark:text-zinc-400 mt-0.5">
            {isClients
              ? "Configure the statuses/stages used across your Clients module. Changes save directly to your workspace settings."
              : "Configure the lifecycle stages used for organizing your Contacts."}
          </p>
        </div>
        <button
          type="button"
          onClick={savePipeline}
          disabled={saving}
          className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-xs font-semibold text-white cursor-pointer"
        >
          {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
          <span>Save {isClients ? "Clients" : "Contacts"} Pipeline</span>
        </button>
      </div>

      {message && (
        <div
          className={`rounded-lg border px-3 py-2 text-xs font-semibold ${
            message.isError
              ? "border-rose-200 bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:border-rose-800 dark:text-rose-200"
              : "border-emerald-200 bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:border-emerald-800 dark:text-emerald-200"
          }`}
        >
          {message.text}
        </div>
      )}

      {/* Visual pipeline preview pills */}
      <div className="flex flex-wrap items-center gap-1.5 p-3 rounded-lg bg-slate-50 dark:bg-zinc-800/50 border border-slate-200/70 dark:border-zinc-700/50">
        {stages.map((s, idx) => (
          <div key={`${idx}-${s}`} className="flex items-center gap-1.5">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 text-slate-700 dark:text-zinc-200 shadow-2xs">
              <span className="w-1.5 h-1.5 rounded-full bg-indigo-500" />
              {s || "Untitled"}
            </span>
            {idx < stages.length - 1 && <span className="text-slate-300 dark:text-zinc-600 text-xs">→</span>}
          </div>
        ))}
      </div>

      {/* Add new stage */}
      <div className="flex items-center gap-2">
        <input
          type="text"
          value={newStage}
          onChange={e => setNewStage(e.target.value)}
          onKeyDown={e => {
            if (e.key === "Enter") {
              e.preventDefault();
              addStage();
            }
          }}
          placeholder={`Add a new ${isClients ? "client" : "contact"} stage...`}
          className="flex-1 rounded-lg border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-800 px-3 py-1.5 text-xs text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
        />
        <button
          type="button"
          onClick={addStage}
          disabled={!newStage.trim()}
          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-xs font-semibold text-white cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" />
          Add Stage
        </button>
      </div>

      {/* Editable stage rows */}
      <div className="divide-y divide-slate-100 dark:divide-zinc-800 rounded-xl border border-slate-200 dark:border-zinc-700 overflow-hidden">
        {stages.map((stage, idx) => (
          <div key={idx} className="flex items-center gap-2 px-3 py-2 bg-white dark:bg-zinc-900">
            <span className="text-[11px] font-bold text-slate-400 w-5 text-center">{idx + 1}</span>
            <input
              type="text"
              value={stage}
              onChange={e => renameStage(idx, e.target.value)}
              className="flex-1 rounded-md border border-transparent hover:border-slate-200 dark:hover:border-zinc-700 focus:border-indigo-500 bg-transparent px-2 py-1 text-xs font-semibold text-slate-800 dark:text-zinc-100 focus:outline-none"
            />
            <button
              type="button"
              disabled={idx === 0}
              onClick={() => moveStage(idx, -1)}
              className="p-1 rounded text-slate-400 hover:text-slate-700 dark:hover:text-zinc-200 disabled:opacity-30 cursor-pointer"
              title="Move up"
            >
              <ArrowUp className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              disabled={idx === stages.length - 1}
              onClick={() => moveStage(idx, 1)}
              className="p-1 rounded text-slate-400 hover:text-slate-700 dark:hover:text-zinc-200 disabled:opacity-30 cursor-pointer"
              title="Move down"
            >
              <ArrowDown className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => removeStage(idx)}
              className="p-1 rounded text-rose-500 hover:bg-rose-50 dark:hover:bg-rose-950/40 cursor-pointer"
              title="Remove stage"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
