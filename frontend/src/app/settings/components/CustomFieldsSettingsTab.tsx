"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Plus, Settings, Trash2, Check, Sparkles } from "lucide-react";
import { API_BASE_URL } from "@/config";
import { useTenantConfig } from "@/context/TenantConfigContext";
import EntityQuickForms from "./EntityQuickForms";
import {
  type CustomFieldDef,
  type EntityKey,
  type FieldType,
  loadCustomFieldDefs,
  saveCustomFieldDefs,
  toFieldKey as toKey,
} from "@/lib/customFields";

interface LeadSpace {
  id: number;
  name: string;
  stages?: { id?: number; name: string }[];
}

const CURRENCY_SYMBOL: Record<string, string> = {
  INR: "₹",
  USD: "$",
  EUR: "€",
  GBP: "£",
  MXN: "$",
};

const FIELD_TYPES: { value: FieldType; label: string }[] = [
  { value: "text", label: "Text" },
  { value: "number", label: "Number" },
  { value: "email", label: "Email" },
  { value: "phone", label: "Phone" },
  { value: "date", label: "Date" },
  { value: "select", label: "Dropdown" },
  { value: "textarea", label: "Long Text" },
];

export default function CustomFieldsSettingsTab() {
  const { settings } = useTenantConfig();
  const currency = CURRENCY_SYMBOL[String(settings?.default_currency || "INR").toUpperCase()] || "₹";

  const [activeNav, setActiveNav] = useState<"opportunity" | "contact" | "custom">("opportunity");
  const [entity, setEntity] = useState<EntityKey>("leads");
  const [fields, setFields] = useState<CustomFieldDef[]>([]);
  const [newLabel, setNewLabel] = useState("");
  const [newKey, setNewKey] = useState("");
  const [newType, setNewType] = useState<FieldType>("text");
  const [newRequired, setNewRequired] = useState(false);
  const [savedToast, setSavedToast] = useState<string | null>(null);

  const [spaces, setSpaces] = useState<LeadSpace[]>([]);
  const [owners, setOwners] = useState<{ id: number; name: string; role?: string }[]>([]);
  const [selectedFollowers, setSelectedFollowers] = useState<number[]>([]);
  const [followersOpen, setFollowersOpen] = useState(false);
  const [availableTags, setAvailableTags] = useState<string[]>([]);
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [tagsOpen, setTagsOpen] = useState(false);
  const [newTagText, setNewTagText] = useState("");
  const [selectedSpaceId, setSelectedSpaceId] = useState<string>("");
  const [previewStage, setPreviewStage] = useState<string>("Neutral");
  const [previewStatus, setPreviewStatus] = useState<string>("Open");

  const labelInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    setFields(loadCustomFieldDefs());
  }, []);

  useEffect(() => {
    fetch(`${API_BASE_URL}/lead-spaces`)
      .then(r => (r.ok ? r.json() : null))
      .then(data => {
        const list = Array.isArray(data?.spaces) ? data.spaces : Array.isArray(data) ? data : [];
        setSpaces(list);
        if (list.length > 0) {
          setSelectedSpaceId(String(list[0].id));
          if (list[0].stages?.length) setPreviewStage(list[0].stages[0].name);
        }
      })
      .catch(() => {});

    fetch(`${API_BASE_URL}/users`)
      .then(r => (r.ok ? r.json() : null))
      .then(data => {
        const list = Array.isArray(data?.users) ? data.users : [];
        setOwners(list.map((u: any) => ({ id: u.id, name: u.name || u.email || `User #${u.id}`, role: u.role || "" })));
      })
      .catch(() => {});

    fetch(`${API_BASE_URL}/contacts/tags`)
      .then(r => (r.ok ? r.json() : null))
      .then(data => {
        const raw = Array.isArray(data?.tags) ? data.tags : [];
        const parsed = raw
          .map((t: any) => (typeof t === "string" ? t.trim() : String(t?.name || t?.tag || "").trim()))
          .filter(Boolean);
        setAvailableTags(Array.from(new Set(parsed)));
      })
      .catch(() => {});
  }, []);

  const persist = (next: CustomFieldDef[]) => {
    setFields(next);
    saveCustomFieldDefs(next);
  };

  const showNotice = (msg: string) => {
    setSavedToast(msg);
    setTimeout(() => setSavedToast(null), 2200);
  };

  const handleAddField = () => {
    const label = newLabel.trim();
    if (!label) return;
    const key = (newKey.trim() || toKey(label)) || `field_${Date.now()}`;
    const next: CustomFieldDef[] = [
      ...fields,
      {
        id: `${entity}_${key}_${Date.now()}`,
        entity,
        label,
        key,
        type: newType,
        required: newRequired,
      },
    ];
    persist(next);
    setNewLabel("");
    setNewKey("");
    setNewType("text");
    setNewRequired(false);
    showNotice(`Added "${label}" to ${entity}`);
  };

  const handleRemoveField = (id: string) => {
    persist(fields.filter(f => f.id !== id));
    showNotice("Field removed");
  };

  const salesPeople = useMemo(() => {
    const filtered = owners.filter(u => /sales/i.test(u.role || ""));
    return filtered.length > 0 ? filtered : owners;
  }, [owners]);

  const toggleFollower = (id: number) => {
    setSelectedFollowers(prev =>
      prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]
    );
  };

  const toggleTag = (tag: string) => {
    setSelectedTags(prev =>
      prev.includes(tag) ? prev.filter(x => x !== tag) : [...prev, tag]
    );
  };

  const addCustomTag = () => {
    const clean = newTagText.trim();
    if (!clean) return;
    if (!availableTags.includes(clean)) setAvailableTags(prev => [...prev, clean]);
    if (!selectedTags.includes(clean)) setSelectedTags(prev => [...prev, clean]);
    setNewTagText("");
  };

  const activeSpace = useMemo(
    () => spaces.find(s => String(s.id) === selectedSpaceId) || spaces[0] || null,
    [spaces, selectedSpaceId]
  );

  const stageOptions = useMemo(() => {
    if (activeSpace?.stages && activeSpace.stages.length > 0) {
      return activeSpace.stages.map(s => s.name);
    }
    return ["New", "Contacted", "Neutral", "Positive", "Converted"];
  }, [activeSpace]);

  const entityFields = useMemo(
    () => fields.filter(f => f.entity === entity),
    [fields, entity]
  );

  const scrollTo = (id: string, nav: "opportunity" | "contact" | "custom") => {
    setActiveNav(nav);
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const focusManageFields = () => {
    setActiveNav("custom");
    document.getElementById("settings-custom-fields")?.scrollIntoView({ behavior: "smooth", block: "start" });
    setTimeout(() => labelInputRef.current?.focus(), 250);
  };

  const inputCls =
    "w-full rounded-lg border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3.5 py-2 text-sm text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition-colors";
  const labelCls = "block text-xs font-semibold text-slate-700 dark:text-zinc-200 mb-1.5";

  return (
    <div className="space-y-4">
      <EntityQuickForms
        customFields={{
          leads: fields.filter(f => f.entity === "leads"),
          contacts: fields.filter(f => f.entity === "contacts"),
          clients: fields.filter(f => f.entity === "clients"),
        }}
        leadStatuses={stageOptions}
        initialEntity={entity}
        onEntityChange={setEntity}
      />

      <div className="rounded-xl border border-slate-200/90 dark:border-white/10 bg-white dark:bg-zinc-900 shadow-2xs overflow-hidden">
      {/* Header */}
      <div className="flex items-start justify-between px-6 py-4 border-b border-slate-200 dark:border-zinc-800">
        <div>
          <h2 className="text-base font-bold text-slate-900 dark:text-white">
            Custom Fields &amp; Opportunity Form
          </h2>
          <p className="text-xs text-slate-500 dark:text-zinc-400 mt-0.5">
            Configure custom fields and preview the opportunity/lead form layout for your workspace.
          </p>
        </div>
        {savedToast && (
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-200 dark:border-emerald-800 px-2.5 py-1 text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
            <Check className="w-3 h-3" /> {savedToast}
          </span>
        )}
      </div>

      {/* Two-Column Layout */}
      <div className="flex flex-col sm:flex-row min-h-[460px]">
        {/* Left Sidebar */}
        <aside className="flex sm:flex-col justify-between sm:w-52 shrink-0 border-b sm:border-b-0 sm:border-r border-slate-200 dark:border-zinc-800 p-4 gap-2 bg-white dark:bg-zinc-900">
          <nav className="flex sm:flex-col gap-1 overflow-x-auto">
            {([
              { id: "opportunity", label: "Opportunity details", target: "settings-opportunity-details" },
              { id: "contact", label: "Contact details", target: "settings-contact-details" },
              { id: "custom", label: "Custom fields", target: "settings-custom-fields" },
            ] as const).map(item => (
              <button
                key={item.id}
                type="button"
                onClick={() => scrollTo(item.target, item.id)}
                className={`text-left px-3 py-2 rounded-lg text-sm whitespace-nowrap transition-colors cursor-pointer ${
                  activeNav === item.id
                    ? "bg-blue-50 text-blue-700 font-semibold dark:bg-blue-950/50 dark:text-blue-300"
                    : "text-slate-600 hover:bg-slate-50 dark:text-zinc-400 dark:hover:bg-zinc-800 font-medium"
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>

          <button
            type="button"
            onClick={focusManageFields}
            className="inline-flex items-center gap-2 px-3 py-2 rounded-lg text-sm font-semibold text-blue-600 hover:text-blue-700 hover:bg-blue-50 dark:text-blue-400 dark:hover:bg-blue-950/40 transition-colors cursor-pointer whitespace-nowrap"
          >
            <Settings className="w-4 h-4 shrink-0" />
            <span>Manage fields</span>
          </button>
        </aside>

        {/* Right Form & Field Manager */}
        <div className="flex-1 p-6 space-y-6 overflow-y-auto max-h-[680px]">
          {/* Contact details */}
          <section id="settings-contact-details" className="space-y-4">
            <h3 className="text-base font-medium text-slate-600 dark:text-zinc-300 border-b border-slate-100 dark:border-zinc-800 pb-2">
              Contact details
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className={labelCls}>
                  Primary contact name <span className="text-red-500">*</span>
                </label>
                <input type="text" placeholder="Enter contact name" className={inputCls} />
              </div>
              <div>
                <label className={labelCls}>Primary email</label>
                <input type="email" placeholder="Enter email" className={inputCls} />
              </div>
              <div>
                <label className={labelCls}>Primary phone</label>
                <input type="tel" placeholder="Enter phone" className={inputCls} />
              </div>
            </div>
          </section>

          {/* Opportunity details */}
          <section id="settings-opportunity-details" className="space-y-4">
            <h3 className="text-base font-medium text-slate-600 dark:text-zinc-300 border-b border-slate-100 dark:border-zinc-800 pb-2">
              Opportunity details
            </h3>
            <div className="space-y-4">
              <div>
                <label className={labelCls}>
                  Opportunity name <span className="text-red-500">*</span>
                </label>
                <input type="text" placeholder="Enter opportunity name" className={inputCls} />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className={labelCls}>Stage</label>
                  <select
                    value={previewStage}
                    onChange={e => setPreviewStage(e.target.value)}
                    className={inputCls}
                  >
                    {stageOptions.map(stage => (
                      <option key={stage} value={stage}>{stage}</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className={labelCls}>Status</label>
                  <select
                    value={previewStatus}
                    onChange={e => setPreviewStatus(e.target.value)}
                    className={inputCls}
                  >
                    <option value="Open">Open</option>
                    <option value="Won">Won</option>
                    <option value="Lost">Lost</option>
                    <option value="Abandoned">Abandoned</option>
                  </select>
                </div>

                <div>
                  <label className={labelCls}>Value</label>
                  <div className="relative">
                    <span className="absolute left-3 top-1/2 -translate-y-1/2 text-sm text-slate-400">
                      {currency}
                    </span>
                    <input
                      type="number"
                      placeholder="Please Input"
                      className={`${inputCls} pl-7`}
                    />
                  </div>
                </div>

                <div>
                  <label className={labelCls}>Owner</label>
                  <select className={inputCls} defaultValue="">
                    <option value="">Select owner</option>
                    {salesPeople.map(o => (
                      <option key={o.id} value={o.id}>{o.name}{o.role ? ` (${o.role})` : ""}</option>
                    ))}
                  </select>
                </div>

                <div className="relative">
                  <label className={labelCls}>Followers</label>
                  <button
                    type="button"
                    onClick={() => setFollowersOpen(prev => !prev)}
                    className={`${inputCls} flex items-center justify-between gap-2 text-left cursor-pointer`}
                  >
                    <span className={selectedFollowers.length > 0 ? "truncate text-slate-900 dark:text-white" : "truncate text-slate-400"}>
                      {selectedFollowers.length > 0
                        ? salesPeople
                            .filter(u => selectedFollowers.includes(u.id))
                            .map(u => u.name)
                            .join(", ")
                        : "Select sales people"}
                    </span>
                    <span className="text-[10px] text-slate-400 shrink-0">{followersOpen ? "▲" : "▼"}</span>
                  </button>
                  {followersOpen && (
                    <div className="absolute z-20 mt-1 w-full max-h-48 overflow-y-auto rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 shadow-lg py-1">
                      {salesPeople.length === 0 ? (
                        <p className="px-3 py-2 text-xs text-slate-400">No sales people found.</p>
                      ) : (
                        salesPeople.map(person => (
                          <label
                            key={person.id}
                            className="flex items-center gap-2.5 px-3 py-1.5 text-xs text-slate-700 dark:text-zinc-200 hover:bg-slate-50 dark:hover:bg-zinc-800 cursor-pointer"
                          >
                            <input
                              type="checkbox"
                              checked={selectedFollowers.includes(person.id)}
                              onChange={() => toggleFollower(person.id)}
                              className="rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                            />
                            <span className="flex-1 truncate">{person.name}</span>
                            {person.role && (
                              <span className="text-[10px] text-slate-400 dark:text-zinc-500 shrink-0">{person.role}</span>
                            )}
                          </label>
                        ))
                      )}
                    </div>
                  )}
                </div>

                {/* Tags */}
                <div className="sm:col-span-2 relative">
                  <label className={labelCls}>Tags</label>
                  <button
                    type="button"
                    onClick={() => setTagsOpen(prev => !prev)}
                    className={`${inputCls} flex items-center justify-between gap-2 text-left cursor-pointer`}
                  >
                    <span className={selectedTags.length > 0 ? "truncate text-slate-900 dark:text-white" : "truncate text-slate-400"}>
                      {selectedTags.length > 0 ? selectedTags.join(", ") : "Select or add tags"}
                    </span>
                    <span className="text-[10px] text-slate-400 shrink-0">{tagsOpen ? "▲" : "▼"}</span>
                  </button>
                  {selectedTags.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 mt-2">
                      {selectedTags.map(tag => (
                        <span
                          key={tag}
                          className="inline-flex items-center gap-1 rounded-md bg-blue-50 dark:bg-blue-950/50 border border-blue-200 dark:border-blue-800 px-2 py-0.5 text-[11px] font-semibold text-blue-700 dark:text-blue-300"
                        >
                          {tag}
                          <button
                            type="button"
                            onClick={() => toggleTag(tag)}
                            className="text-blue-400 hover:text-rose-500 cursor-pointer"
                            aria-label={`Remove ${tag}`}
                          >
                            ×
                          </button>
                        </span>
                      ))}
                    </div>
                  )}
                  {tagsOpen && (
                    <div className="absolute z-20 mt-1 w-full rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 shadow-lg p-2 space-y-2">
                      <div className="flex items-center gap-1.5">
                        <input
                          type="text"
                          value={newTagText}
                          onChange={e => setNewTagText(e.target.value)}
                          onKeyDown={e => {
                            if (e.key === "Enter") {
                              e.preventDefault();
                              addCustomTag();
                            }
                          }}
                          placeholder="Add new tag..."
                          className="flex-1 rounded-md border border-slate-200 dark:border-zinc-700 bg-slate-50 dark:bg-zinc-800 px-2.5 py-1 text-xs text-slate-900 dark:text-white focus:outline-none focus:ring-1 focus:ring-blue-500"
                        />
                        <button
                          type="button"
                          onClick={addCustomTag}
                          disabled={!newTagText.trim()}
                          className="rounded-md bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-2.5 py-1 text-xs font-semibold text-white cursor-pointer"
                        >
                          Add
                        </button>
                      </div>
                      <div className="max-h-40 overflow-y-auto space-y-0.5">
                        {availableTags.length === 0 ? (
                          <p className="px-2 py-1.5 text-xs text-slate-400">No existing tags yet.</p>
                        ) : (
                          availableTags.map(tag => (
                            <label
                              key={tag}
                              className="flex items-center gap-2 px-2 py-1.5 rounded text-xs text-slate-700 dark:text-zinc-200 hover:bg-slate-50 dark:hover:bg-zinc-800 cursor-pointer"
                            >
                              <input
                                type="checkbox"
                                checked={selectedTags.includes(tag)}
                                onChange={() => toggleTag(tag)}
                                className="rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                              />
                              <span className="truncate">{tag}</span>
                            </label>
                          ))
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>
          </section>

          {/* Manage Custom Fields */}
          <section id="settings-custom-fields" className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 dark:border-zinc-800 pb-2">
              <div className="flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-blue-600 dark:text-blue-400" />
                <h3 className="text-base font-medium text-slate-600 dark:text-zinc-300">
                  Custom fields
                </h3>
              </div>

              <div className="flex items-center gap-1 rounded-lg bg-slate-100 dark:bg-zinc-800 p-0.5">
                {(["leads", "contacts", "clients"] as const).map(ent => (
                  <button
                    key={ent}
                    type="button"
                    onClick={() => setEntity(ent)}
                    className={`px-2.5 py-1 rounded-md text-[11px] font-semibold capitalize transition-colors cursor-pointer ${
                      entity === ent
                        ? "bg-blue-600 text-white"
                        : "text-slate-600 dark:text-zinc-400 hover:text-slate-900 dark:hover:text-white"
                    }`}
                  >
                    {ent} ({fields.filter(f => f.entity === ent).length})
                  </button>
                ))}
              </div>
            </div>

            {/* Add Field Form */}
            <div className="rounded-xl border border-slate-200 dark:border-zinc-700 bg-slate-50/70 dark:bg-zinc-800/40 p-3.5 space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-zinc-400 mb-1">
                    Field Label *
                  </label>
                  <input
                    ref={labelInputRef}
                    type="text"
                    value={newLabel}
                    onChange={e => setNewLabel(e.target.value)}
                    onKeyDown={e => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        handleAddField();
                      }
                    }}
                    placeholder="e.g. GST Number"
                    className="w-full rounded-lg border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-1.5 text-xs text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>
                <div>
                  <label className="block text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-zinc-400 mb-1">
                    Field Type
                  </label>
                  <select
                    value={newType}
                    onChange={e => setNewType(e.target.value as FieldType)}
                    className="w-full rounded-lg border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-1.5 text-xs text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                  >
                    {FIELD_TYPES.map(ft => (
                      <option key={ft.value} value={ft.value}>{ft.label}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-zinc-400 mb-1">
                    Key (Optional)
                  </label>
                  <input
                    type="text"
                    value={newKey}
                    onChange={e => setNewKey(e.target.value)}
                    placeholder={toKey(newLabel) || "auto_generated"}
                    className="w-full rounded-lg border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-1.5 text-xs text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>
              </div>

              <div className="flex items-center justify-between gap-3">
                <label className="inline-flex items-center gap-2 text-xs text-slate-600 dark:text-zinc-300 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={newRequired}
                    onChange={e => setNewRequired(e.target.checked)}
                    className="rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                  />
                  Required field
                </label>

                <button
                  type="button"
                  onClick={handleAddField}
                  disabled={!newLabel.trim()}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 px-3.5 py-1.5 text-xs font-semibold text-white transition-colors cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add to {entity.charAt(0).toUpperCase() + entity.slice(1)}</span>
                </button>
              </div>
            </div>

            {/* Configured Fields List */}
            {entityFields.length === 0 ? (
              <p className="text-xs text-center text-slate-400 dark:text-zinc-500 py-4">
                No custom fields configured for {entity} yet.
              </p>
            ) : (
              <div className="divide-y divide-slate-100 dark:divide-zinc-800 rounded-xl border border-slate-200 dark:border-zinc-700 overflow-hidden">
                {entityFields.map(f => (
                  <div
                    key={f.id}
                    className="flex items-center justify-between gap-3 px-4 py-2.5 bg-white dark:bg-zinc-900"
                  >
                    <div className="min-w-0">
                      <p className="text-xs font-semibold text-slate-800 dark:text-zinc-100">
                        {f.label}
                        {f.required && <span className="text-red-500 ml-1">*</span>}
                      </p>
                      <p className="text-[11px] text-slate-400 dark:text-zinc-500 font-mono">
                        {f.key} · {f.type}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleRemoveField(f.id)}
                      className="p-1.5 rounded-lg text-slate-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-950/30 transition-colors cursor-pointer"
                      aria-label={`Remove ${f.label}`}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>

      {/* Footer */}
      <div className="flex items-center justify-end gap-3 px-6 py-3.5 border-t border-slate-200 dark:border-zinc-800 bg-white dark:bg-zinc-900">
        <button
          type="button"
          onClick={() => {
            setNewLabel("");
            setNewKey("");
            setNewType("text");
            setNewRequired(false);
          }}
          className="px-5 py-2 rounded-lg border border-slate-300 dark:border-zinc-700 text-slate-700 dark:text-zinc-200 text-sm font-semibold hover:bg-slate-50 dark:hover:bg-zinc-800 transition-colors cursor-pointer"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={() => showNotice("Form settings saved")}
          className="px-6 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold transition-colors cursor-pointer"
        >
          Save
        </button>
      </div>
    </div>
    </div>
  );
}
