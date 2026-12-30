"use client";

import { useEffect, useState } from "react";
import { Building2, Check, Loader2, UserPlus, Briefcase, AlertCircle, Pencil, Eye, EyeOff, RotateCcw, Plus, Trash2 } from "lucide-react";
import { API_BASE_URL } from "@/config";

export type QuickFormEntity = "leads" | "contacts" | "clients";

export interface QuickFormCustomField {
  key: string;
  label: string;
  type: "text" | "number" | "date" | "select" | "email" | "phone" | "textarea";
  options?: string;
  required?: boolean;
}

interface FieldOverride {
  label?: string;
  placeholder?: string;
  required?: boolean;
  hidden?: boolean;
}

interface ExtraFieldDef {
  key: string;
  label: string;
  type: "text" | "number" | "date" | "select" | "email" | "phone" | "textarea";
  placeholder?: string;
  options?: string;
  required?: boolean;
  hidden?: boolean;
}

type FormConfigMap = Record<QuickFormEntity, Record<string, FieldOverride>>;
type ExtraFieldsMap = Record<QuickFormEntity, ExtraFieldDef[]>;

interface BaseFieldDef {
  key: string;
  defaultLabel: string;
  defaultPlaceholder: string;
  defaultRequired?: boolean;
  kind: "text" | "email" | "tel" | "textarea" | "industry" | "source" | "status";
  fullWidth?: boolean;
}

const STORAGE_KEY = "serphawk_entity_form_config_v1";

const BASE_FIELDS: Record<QuickFormEntity, BaseFieldDef[]> = {
  leads: [
    { key: "company_name", defaultLabel: "Company Name", defaultPlaceholder: "e.g. Acme Corp", defaultRequired: true, kind: "text", fullWidth: true },
    { key: "email", defaultLabel: "Email", defaultPlaceholder: "info@company.com", kind: "email" },
    { key: "phone", defaultLabel: "Phone", defaultPlaceholder: "+91 98765 43210", kind: "tel" },
    { key: "industry", defaultLabel: "Industry", defaultPlaceholder: "Select industry…", kind: "industry" },
    { key: "source", defaultLabel: "Source", defaultPlaceholder: "Select source…", kind: "source" },
    { key: "website", defaultLabel: "Website", defaultPlaceholder: "https://example.com", kind: "text" },
    { key: "status", defaultLabel: "Status", defaultPlaceholder: "Select status…", kind: "status" },
    { key: "address", defaultLabel: "Address", defaultPlaceholder: "City, Country", kind: "text", fullWidth: true },
    { key: "notes", defaultLabel: "Notes", defaultPlaceholder: "Any additional context about this lead…", kind: "textarea", fullWidth: true },
  ],
  contacts: [
    { key: "first_name", defaultLabel: "First Name", defaultPlaceholder: "e.g. John", defaultRequired: true, kind: "text" },
    { key: "last_name", defaultLabel: "Last Name", defaultPlaceholder: "e.g. Doe", kind: "text" },
    { key: "email", defaultLabel: "Email", defaultPlaceholder: "john@example.com", kind: "email" },
    { key: "mobile_number", defaultLabel: "Mobile Number", defaultPlaceholder: "+1 234 567 890", kind: "tel" },
    { key: "designation", defaultLabel: "Designation", defaultPlaceholder: "e.g. VP of Sales", kind: "text" },
    { key: "department", defaultLabel: "Department", defaultPlaceholder: "e.g. Executive", kind: "text" },
    { key: "linkedin_url", defaultLabel: "LinkedIn URL", defaultPlaceholder: "https://linkedin.com/in/...", kind: "text" },
    { key: "twitter_url", defaultLabel: "Twitter URL", defaultPlaceholder: "https://twitter.com/...", kind: "text" },
  ],
  clients: [
    { key: "companyName", defaultLabel: "Company Name", defaultPlaceholder: "Enter company name", defaultRequired: true, kind: "text" },
    { key: "websiteUrl", defaultLabel: "Website URL", defaultPlaceholder: "https://company.com", kind: "text" },
    { key: "email", defaultLabel: "Email", defaultPlaceholder: "client@company.com", kind: "email" },
    { key: "projectName", defaultLabel: "Project Name", defaultPlaceholder: "Project name", kind: "text" },
    { key: "gmbName", defaultLabel: "GMB Name", defaultPlaceholder: "Google Business name", kind: "text" },
    { key: "seoStrategy", defaultLabel: "SEO Strategy", defaultPlaceholder: "SEO strategy", kind: "text" },
    { key: "tagline", defaultLabel: "Tagline", defaultPlaceholder: "Company tagline", kind: "text", fullWidth: true },
    { key: "targetKeywords", defaultLabel: "Target Keywords (comma separated)", defaultPlaceholder: "logistics bpo, freight forwarding, supply chain", kind: "textarea", fullWidth: true },
  ],
};

interface EntityQuickFormsProps {
  customFields: Record<QuickFormEntity, QuickFormCustomField[]>;
  getDropdownOptions?: (field: QuickFormCustomField) => string[];
  industries?: string[];
  sources?: string[];
  leadStatuses?: string[];
  initialEntity?: QuickFormEntity;
  onEntityChange?: (entity: QuickFormEntity) => void;
}

const DEFAULT_INDUSTRIES = [
  "Technology", "Marketing", "E-commerce", "Healthcare", "Finance",
  "Real Estate", "Education", "Manufacturing", "Retail", "Legal",
  "Consulting", "Media", "Hospitality", "Construction", "Logistics",
  "BPO / Outsourcing", "Other",
];

const DEFAULT_SOURCES = [
  "Website", "Referral", "LinkedIn", "Cold Email", "Cold Call",
  "Google Ads", "Meta Ads", "WhatsApp", "Event / Webinar", "Other",
];

const DEFAULT_LEAD_STATUSES = [
  "New", "Contacted", "Neutral", "Positive", "Negative", "Converted",
];

export default function EntityQuickForms({
  customFields,
  getDropdownOptions,
  industries = DEFAULT_INDUSTRIES,
  sources = DEFAULT_SOURCES,
  leadStatuses = DEFAULT_LEAD_STATUSES,
  initialEntity = "leads",
  onEntityChange,
}: EntityQuickFormsProps) {
  const [entity, setEntity] = useState<QuickFormEntity>(initialEntity);
  const [editMode, setEditMode] = useState(false);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<{ text: string; isError?: boolean } | null>(null);
  const [cfValues, setCfValues] = useState<Record<string, string>>({});
  const [formConfig, setFormConfig] = useState<FormConfigMap>({ leads: {}, contacts: {}, clients: {} });
  const [extraFields, setExtraFields] = useState<ExtraFieldsMap>({ leads: [], contacts: [], clients: [] });
  const [newExtra, setNewExtra] = useState<{ label: string; type: ExtraFieldDef["type"]; placeholder: string; options: string; required: boolean }>({
    label: "",
    type: "text",
    placeholder: "",
    options: "",
    required: false,
  });

  const [values, setValues] = useState<Record<string, string>>({
    source: "Website",
    status: leadStatuses[0] || "New",
  });

  useEffect(() => {
    setEntity(initialEntity);
  }, [initialEntity]);

  useEffect(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object") {
          setFormConfig({
            leads: parsed.leads || {},
            contacts: parsed.contacts || {},
            clients: parsed.clients || {},
          });
          if (parsed.extraFields && typeof parsed.extraFields === "object") {
            setExtraFields({
              leads: Array.isArray(parsed.extraFields.leads) ? parsed.extraFields.leads : [],
              contacts: Array.isArray(parsed.extraFields.contacts) ? parsed.extraFields.contacts : [],
              clients: Array.isArray(parsed.extraFields.clients) ? parsed.extraFields.clients : [],
            });
          }
        }
      }
    } catch {}
  }, []);

  const persistAll = (nextCfg: FormConfigMap, nextExtra: ExtraFieldsMap) => {
    setFormConfig(nextCfg);
    setExtraFields(nextExtra);
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...nextCfg, extraFields: nextExtra }));
    } catch {}
  };

  const persistConfig = (next: FormConfigMap) => persistAll(next, extraFields);

  const addExtraField = () => {
    const label = newExtra.label.trim();
    if (!label) return;
    const key = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || `field_${Date.now()}`;
    const existing = extraFields[entity] || [];
    if (existing.some((f) => f.key === key)) {
      setNotice({ text: `A field named "${label}" already exists.`, isError: true });
      return;
    }
    const created: ExtraFieldDef = {
      key,
      label,
      type: newExtra.type,
      placeholder: newExtra.type === "select" ? `Select ${label.toLowerCase()}` : (newExtra.placeholder.trim() || `Enter ${label.toLowerCase()}`),
      options: newExtra.type === "select" ? newExtra.options.trim() : undefined,
      required: newExtra.required,
      hidden: false,
    };
    persistAll(formConfig, { ...extraFields, [entity]: [...existing, created] });
    setNewExtra({ label: "", type: "text", placeholder: "", options: "", required: false });
    setNotice({ text: `Added "${label}" to ${entity} form.` });
  };

  const removeExtraField = (key: string) => {
    persistAll(formConfig, {
      ...extraFields,
      [entity]: (extraFields[entity] || []).filter((f) => f.key !== key),
    });
  };

  const updateExtraField = (key: string, patch: Partial<ExtraFieldDef>) => {
    persistAll(formConfig, {
      ...extraFields,
      [entity]: (extraFields[entity] || []).map((f) => (f.key === key ? { ...f, ...patch } : f)),
    });
  };

  const updateOverride = (fieldKey: string, patch: FieldOverride) => {
    const entityMap = formConfig[entity] || {};
    const next: FormConfigMap = {
      ...formConfig,
      [entity]: {
        ...entityMap,
        [fieldKey]: {
          ...(entityMap[fieldKey] || {}),
          ...patch,
        },
      },
    };
    persistConfig(next);
  };

  const resetEntityConfig = () => {
    persistConfig({ ...formConfig, [entity]: {} });
    setNotice({ text: `Reset ${entity} form fields to defaults.` });
  };

  const switchEntity = (next: QuickFormEntity) => {
    setEntity(next);
    setNotice(null);
    setCfValues({});
    setValues({ source: "Website", status: leadStatuses[0] || "New" });
    onEntityChange?.(next);
  };

  const baseDefs = BASE_FIELDS[entity];
  const entityOverrides = formConfig[entity] || {};
  const entityExtraFields = extraFields[entity] || [];
  const activeCustomFields: QuickFormCustomField[] = [
    ...(customFields[entity] || []),
    ...entityExtraFields.filter((ef) => !ef.hidden).map((ef) => ({
      key: ef.key,
      label: ef.label,
      type: ef.type,
      options: ef.options,
      required: ef.required,
    })),
  ];

  const getFieldMeta = (def: BaseFieldDef) => {
    const ov = entityOverrides[def.key] || {};
    return {
      label: ov.label !== undefined ? ov.label : def.defaultLabel,
      placeholder: ov.placeholder !== undefined ? ov.placeholder : def.defaultPlaceholder,
      required: ov.required !== undefined ? ov.required : Boolean(def.defaultRequired),
      hidden: Boolean(ov.hidden),
    };
  };

  const buildCustomFieldsObj = () => {
    const out: Record<string, string> = {};
    for (const f of activeCustomFields) {
      const val = (cfValues[f.key] || "").trim();
      if (val) out[f.key] = val;
    }
    return out;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (editMode) {
      setEditMode(false);
      setNotice({ text: `Saved ${entity} form layout.` });
      return;
    }
    setNotice(null);
    const cfObj = buildCustomFieldsObj();

    // Validate required visible standard fields
    for (const def of baseDefs) {
      const meta = getFieldMeta(def);
      if (!meta.hidden && meta.required && !(values[def.key] || "").trim()) {
        setNotice({ text: `${meta.label || def.defaultLabel} is required.`, isError: true });
        return;
      }
    }

    setSaving(true);
    try {
      let res: Response;
      if (entity === "leads") {
        res = await fetch(`${API_BASE_URL}/leads`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            company_name: (values.company_name || "").trim(),
            email: (values.email || "").trim() || undefined,
            phone: (values.phone || "").trim() || undefined,
            industry: values.industry || undefined,
            source: values.source || "Website",
            website: (values.website || "").trim() || undefined,
            status: values.status || "New",
            address: (values.address || "").trim() || undefined,
            notes: (values.notes || "").trim() || undefined,
            custom_fields: cfObj,
          }),
        });
      } else if (entity === "contacts") {
        res = await fetch(`${API_BASE_URL}/contacts`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            first_name: (values.first_name || "").trim(),
            last_name: (values.last_name || "").trim() || undefined,
            email: (values.email || "").trim() || undefined,
            mobile_number: (values.mobile_number || "").trim() || undefined,
            designation: (values.designation || "").trim() || undefined,
            department: (values.department || "").trim() || undefined,
            linkedin_url: (values.linkedin_url || "").trim() || undefined,
            twitter_url: (values.twitter_url || "").trim() || undefined,
            custom_fields: cfObj,
          }),
        });
      } else {
        res = await fetch(`${API_BASE_URL}/clients`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            companyName: (values.companyName || "").trim(),
            websiteUrl: (values.websiteUrl || "").trim() || undefined,
            email: (values.email || "").trim() || undefined,
            projectName: (values.projectName || "").trim() || undefined,
            gmbName: (values.gmbName || "").trim() || undefined,
            seoStrategy: (values.seoStrategy || "").trim() || undefined,
            tagline: (values.tagline || "").trim() || undefined,
            targetKeywords: (values.targetKeywords || "")
              .split(",")
              .map((k) => k.trim())
              .filter(Boolean),
            customFields: cfObj,
            custom_fields: cfObj,
          }),
        });
      }

      if (!res.ok) {
        let err = `Could not save (${res.status})`;
        try {
          const d = await res.json();
          if (typeof d?.detail === "string") err = d.detail;
        } catch {}
        setNotice({ text: err, isError: true });
        return;
      }

      setValues({ source: "Website", status: leadStatuses[0] || "New" });
      setCfValues({});
      setNotice({
        text: `${entity === "leads" ? "Lead" : entity === "contacts" ? "Contact" : "Client"} created successfully.`,
      });
    } catch {
      setNotice({ text: "Network error while saving.", isError: true });
    } finally {
      setSaving(false);
    }
  };

  const labelCls = "block text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-zinc-400 mb-1";
  const inputCls =
    "w-full rounded-lg border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-2 text-xs text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500 transition-colors";

  return (
    <div className="rounded-xl border border-slate-200/90 dark:border-white/10 bg-white dark:bg-zinc-900 shadow-2xs overflow-hidden">
      {/* Header + Entity Tabs + Edit Form Toggle */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 border-b border-slate-200 dark:border-zinc-800">
        <div>
          <h2 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2 flex-wrap">
            <span>CRM Forms</span>
            <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300 border border-emerald-200/70 dark:border-emerald-800/40">
              B2B &amp; B2C
            </span>
          </h2>
          <p className="text-[11px] text-slate-500 dark:text-zinc-400 mt-0.5">
            {editMode
              ? "Rename labels, edit placeholders, toggle required flags, or hide/show fields for this form."
              : "Click Edit Form to customize field labels, placeholders, required flags, and visibility."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 bg-slate-100 dark:bg-zinc-800 p-1 rounded-lg">
            {([
              { key: "leads", label: "Add New Lead", Icon: Building2 },
              { key: "contacts", label: "Add New Contact", Icon: UserPlus },
              { key: "clients", label: "Add New Client", Icon: Briefcase },
            ] as const).map(({ key, label, Icon }) => (
              <button
                key={key}
                type="button"
                onClick={() => switchEntity(key)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition-colors cursor-pointer whitespace-nowrap ${
                  entity === key
                    ? "bg-indigo-600 text-white shadow-2xs"
                    : "text-slate-600 dark:text-zinc-300 hover:bg-white/60 dark:hover:bg-zinc-700"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{label}</span>
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => {
              setEditMode((p) => !p);
              setNotice(null);
            }}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
              editMode
                ? "bg-emerald-600 border-emerald-600 text-white hover:bg-emerald-700"
                : "bg-white dark:bg-zinc-800 border-slate-300 dark:border-zinc-700 text-slate-700 dark:text-zinc-200 hover:bg-slate-50 dark:hover:bg-zinc-700"
            }`}
          >
            {editMode ? <Check className="w-3.5 h-3.5" /> : <Pencil className="w-3.5 h-3.5" />}
            <span>{editMode ? "Done Editing" : "Edit Form"}</span>
          </button>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="p-5 space-y-4">
        {notice && (
          <div
            className={`rounded-lg border px-3 py-2 text-xs font-semibold flex items-center gap-2 ${
              notice.isError
                ? "border-rose-200 bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:border-rose-800 dark:text-rose-200"
                : "border-emerald-200 bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:border-emerald-800 dark:text-emerald-200"
            }`}
          >
            {notice.isError ? <AlertCircle className="w-3.5 h-3.5" /> : <Check className="w-3.5 h-3.5" />}
            <span>{notice.text}</span>
          </div>
        )}

        {/* ── EDIT MODE: customize every standard field inline ── */}
        {editMode ? (
          <div className="space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:text-zinc-400">
                Customize {entity} Form Fields
              </span>
              <button
                type="button"
                onClick={resetEntityConfig}
                className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-500 hover:text-indigo-600 cursor-pointer"
              >
                <RotateCcw className="w-3 h-3" />
                Reset defaults
              </button>
            </div>
            <div className="divide-y divide-slate-100 dark:divide-zinc-800 rounded-xl border border-slate-200 dark:border-zinc-700 overflow-hidden">
              {baseDefs.map((def) => {
                const meta = getFieldMeta(def);
                return (
                  <div
                    key={def.key}
                    className={`grid grid-cols-1 sm:grid-cols-[1fr_1fr_auto_auto] gap-2.5 items-center px-3 py-2.5 ${
                      meta.hidden ? "bg-slate-50/70 dark:bg-zinc-800/40 opacity-60" : "bg-white dark:bg-zinc-900"
                    }`}
                  >
                    <div>
                      <span className="block text-[9px] font-bold uppercase text-slate-400 mb-0.5">Label ({def.key})</span>
                      <input
                        type="text"
                        value={meta.label}
                        onChange={(e) => updateOverride(def.key, { label: e.target.value })}
                        className="w-full rounded-md border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2.5 py-1 text-xs font-semibold text-slate-900 dark:text-white focus:outline-none focus:ring-1 focus:ring-indigo-500"
                      />
                    </div>
                    <div>
                      <span className="block text-[9px] font-bold uppercase text-slate-400 mb-0.5">Placeholder</span>
                      <input
                        type="text"
                        value={meta.placeholder}
                        onChange={(e) => updateOverride(def.key, { placeholder: e.target.value })}
                        className="w-full rounded-md border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2.5 py-1 text-xs text-slate-700 dark:text-zinc-200 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                      />
                    </div>
                    <label className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-slate-600 dark:text-zinc-300 cursor-pointer select-none sm:pt-3">
                      <input
                        type="checkbox"
                        checked={meta.required}
                        onChange={(e) => updateOverride(def.key, { required: e.target.checked })}
                        className="rounded border-slate-300 text-indigo-600"
                      />
                      Required
                    </label>
                    <button
                      type="button"
                      onClick={() => updateOverride(def.key, { hidden: !meta.hidden })}
                      className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-semibold cursor-pointer sm:mt-3 ${
                        meta.hidden
                          ? "bg-slate-200 dark:bg-zinc-700 text-slate-600 dark:text-zinc-300"
                          : "bg-indigo-50 dark:bg-indigo-950/50 text-indigo-600 dark:text-indigo-300"
                      }`}
                      title={meta.hidden ? "Show field" : "Hide field"}
                    >
                      {meta.hidden ? <EyeOff className="w-3 h-3" /> : <Eye className="w-3 h-3" />}
                      {meta.hidden ? "Hidden" : "Visible"}
                    </button>
                  </div>
                );
              })}
            </div>

            {/* Extra custom fields added directly inside Edit Form */}
            {entityExtraFields.length > 0 && (
              <div className="divide-y divide-slate-100 dark:divide-zinc-800 rounded-xl border border-indigo-200/80 dark:border-indigo-900/50 overflow-hidden">
                {entityExtraFields.map((ef) => (
                  <div
                    key={ef.key}
                    className={`grid grid-cols-1 sm:grid-cols-[1fr_1fr_auto_auto_auto] gap-2.5 items-center px-3 py-2.5 ${
                      ef.hidden ? "bg-slate-50/70 dark:bg-zinc-800/40 opacity-60" : "bg-indigo-50/20 dark:bg-indigo-950/10"
                    }`}
                  >
                    <div>
                      <span className="block text-[9px] font-bold uppercase text-indigo-500 mb-0.5">
                        Custom ({ef.type}) · {ef.key}
                      </span>
                      <input
                        type="text"
                        value={ef.label}
                        onChange={(e) => updateExtraField(ef.key, { label: e.target.value })}
                        className="w-full rounded-md border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2.5 py-1 text-xs font-semibold text-slate-900 dark:text-white focus:outline-none focus:ring-1 focus:ring-indigo-500"
                      />
                    </div>
                    <div>
                      <span className="block text-[9px] font-bold uppercase text-slate-400 mb-0.5">
                        {ef.type === "select" ? "Options (comma-separated)" : "Placeholder"}
                      </span>
                      <input
                        type="text"
                        value={ef.type === "select" ? (ef.options || "") : (ef.placeholder || "")}
                        onChange={(e) =>
                          updateExtraField(
                            ef.key,
                            ef.type === "select" ? { options: e.target.value } : { placeholder: e.target.value }
                          )
                        }
                        className="w-full rounded-md border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2.5 py-1 text-xs text-slate-700 dark:text-zinc-200 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                      />
                    </div>
                    <label className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-slate-600 dark:text-zinc-300 cursor-pointer select-none sm:pt-3">
                      <input
                        type="checkbox"
                        checked={Boolean(ef.required)}
                        onChange={(e) => updateExtraField(ef.key, { required: e.target.checked })}
                        className="rounded border-slate-300 text-indigo-600"
                      />
                      Required
                    </label>
                    <button
                      type="button"
                      onClick={() => updateExtraField(ef.key, { hidden: !ef.hidden })}
                      className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-semibold cursor-pointer sm:mt-3 ${
                        ef.hidden
                          ? "bg-slate-200 dark:bg-zinc-700 text-slate-600 dark:text-zinc-300"
                          : "bg-indigo-50 dark:bg-indigo-950/50 text-indigo-600 dark:text-indigo-300"
                      }`}
                    >
                      {ef.hidden ? <EyeOff className="w-3 h-3" /> : <Eye className="w-3 h-3" />}
                      {ef.hidden ? "Hidden" : "Visible"}
                    </button>
                    <button
                      type="button"
                      onClick={() => removeExtraField(ef.key)}
                      className="p-1.5 rounded-md text-rose-500 hover:bg-rose-50 dark:hover:bg-rose-950/40 cursor-pointer sm:mt-3"
                      title="Delete field"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}

            {/* + Add New Field Panel */}
            <div className="rounded-xl border border-dashed border-indigo-300 dark:border-indigo-800 bg-indigo-50/40 dark:bg-indigo-950/20 p-3 space-y-2.5">
              <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-indigo-700 dark:text-indigo-300">
                <Plus className="w-3.5 h-3.5" />
                <span>Add New Field to {entity}</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-[1fr_140px_1fr_auto] gap-2 items-end">
                <div>
                  <span className="block text-[9px] font-bold uppercase text-slate-500 mb-0.5">Field Label *</span>
                  <input
                    type="text"
                    value={newExtra.label}
                    onChange={(e) => setNewExtra((p) => ({ ...p, label: e.target.value }))}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        addExtraField();
                      }
                    }}
                    placeholder="e.g. GST Number, Budget"
                    className="w-full rounded-md border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-2.5 py-1.5 text-xs focus:outline-none focus:ring-1 focus:ring-indigo-500"
                  />
                </div>
                <div>
                  <span className="block text-[9px] font-bold uppercase text-slate-500 mb-0.5">Type</span>
                  <select
                    value={newExtra.type}
                    onChange={(e) => setNewExtra((p) => ({ ...p, type: e.target.value as ExtraFieldDef["type"] }))}
                    className="w-full rounded-md border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-2 py-1.5 text-xs focus:outline-none focus:ring-1 focus:ring-indigo-500"
                  >
                    <option value="text">Text</option>
                    <option value="number">Number</option>
                    <option value="email">Email</option>
                    <option value="phone">Phone</option>
                    <option value="date">Date</option>
                    <option value="select">Dropdown</option>
                    <option value="textarea">Long Text</option>
                  </select>
                </div>
                <div>
                  <span className="block text-[9px] font-bold uppercase text-slate-500 mb-0.5">
                    {newExtra.type === "select" ? "Options (comma-separated)" : "Placeholder"}
                  </span>
                  <input
                    type="text"
                    value={newExtra.type === "select" ? newExtra.options : newExtra.placeholder}
                    onChange={(e) =>
                      setNewExtra((p) =>
                        p.type === "select" ? { ...p, options: e.target.value } : { ...p, placeholder: e.target.value }
                      )
                    }
                    placeholder={newExtra.type === "select" ? "Option A, Option B" : "Optional placeholder"}
                    className="w-full rounded-md border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-2.5 py-1.5 text-xs focus:outline-none focus:ring-1 focus:ring-indigo-500"
                  />
                </div>
                <button
                  type="button"
                  onClick={addExtraField}
                  disabled={!newExtra.label.trim()}
                  className="inline-flex items-center justify-center gap-1 rounded-md bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-white cursor-pointer whitespace-nowrap"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add Field</span>
                </button>
              </div>
              <label className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-slate-600 dark:text-zinc-300 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={newExtra.required}
                  onChange={(e) => setNewExtra((p) => ({ ...p, required: e.target.checked }))}
                  className="rounded border-slate-300 text-indigo-600"
                />
                Required field
              </label>
            </div>
          </div>
        ) : (
          /* ── LIVE EDITABLE FORM ── */
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {baseDefs.map((def) => {
              const meta = getFieldMeta(def);
              if (meta.hidden) return null;
              const val = values[def.key] || "";
              const setVal = (v: string) => setValues((prev) => ({ ...prev, [def.key]: v }));
              return (
                <div key={def.key} className={def.fullWidth ? "sm:col-span-2" : ""}>
                  <label className={labelCls}>
                    {meta.label || def.defaultLabel}
                    {meta.required && <span className="text-rose-500 ml-0.5">*</span>}
                  </label>
                  {def.kind === "industry" ? (
                    <select value={val} onChange={(e) => setVal(e.target.value)} className={inputCls}>
                      <option value="">{meta.placeholder || "Select industry…"}</option>
                      {industries.map((ind) => (
                        <option key={ind} value={ind}>{ind}</option>
                      ))}
                    </select>
                  ) : def.kind === "source" ? (
                    <select value={val || "Website"} onChange={(e) => setVal(e.target.value)} className={inputCls}>
                      {sources.map((src) => (
                        <option key={src} value={src}>{src}</option>
                      ))}
                    </select>
                  ) : def.kind === "status" ? (
                    <select value={val || leadStatuses[0] || "New"} onChange={(e) => setVal(e.target.value)} className={inputCls}>
                      {leadStatuses.map((st) => (
                        <option key={st} value={st}>{st}</option>
                      ))}
                    </select>
                  ) : def.kind === "textarea" ? (
                    <textarea
                      rows={2}
                      value={val}
                      onChange={(e) => setVal(e.target.value)}
                      placeholder={meta.placeholder}
                      className={`${inputCls} resize-none`}
                    />
                  ) : (
                    <input
                      type={def.kind}
                      value={val}
                      onChange={(e) => setVal(e.target.value)}
                      placeholder={meta.placeholder}
                      className={inputCls}
                    />
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* ── Permanent Custom Fields for active entity ── */}
        {!editMode && activeCustomFields.length > 0 && (
          <div className="pt-3 border-t border-slate-100 dark:border-zinc-800 space-y-2.5">
            <h4 className="text-[11px] font-bold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
              Custom Fields ({activeCustomFields.length})
            </h4>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {activeCustomFields.map((field) => {
                const opts =
                  field.type === "select"
                    ? getDropdownOptions
                      ? getDropdownOptions(field)
                      : (field.options || "").split(",").map((o) => o.trim()).filter(Boolean)
                    : [];
                return (
                  <div key={field.key}>
                    <label className={labelCls}>
                      {field.label}
                      {field.required && <span className="text-rose-500 ml-0.5">*</span>}
                    </label>
                    {field.type === "select" ? (
                      <select
                        value={cfValues[field.key] || ""}
                        onChange={(e) => setCfValues((prev) => ({ ...prev, [field.key]: e.target.value }))}
                        className={inputCls}
                      >
                        <option value="">Select {field.label.toLowerCase()}</option>
                        {opts.map((opt) => (
                          <option key={opt} value={opt}>{opt}</option>
                        ))}
                      </select>
                    ) : field.type === "textarea" ? (
                      <textarea
                        rows={2}
                        value={cfValues[field.key] || ""}
                        onChange={(e) => setCfValues((prev) => ({ ...prev, [field.key]: e.target.value }))}
                        placeholder={`Enter ${field.label.toLowerCase()}`}
                        className={`${inputCls} resize-none`}
                      />
                    ) : (
                      <input
                        type={field.type === "phone" ? "tel" : field.type}
                        value={cfValues[field.key] || ""}
                        onChange={(e) => setCfValues((prev) => ({ ...prev, [field.key]: e.target.value }))}
                        placeholder={`Enter ${field.label.toLowerCase()}`}
                        className={inputCls}
                      />
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Footer Actions */}
        <div className="flex items-center justify-end gap-2.5 pt-3 border-t border-slate-100 dark:border-zinc-800">
          <button
            type="button"
            onClick={() => {
              if (editMode) {
                setEditMode(false);
              } else {
                setValues({ source: "Website", status: leadStatuses[0] || "New" });
                setCfValues({});
                setNotice(null);
              }
            }}
            className="px-4 py-2 rounded-lg border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 text-xs font-semibold text-slate-700 dark:text-zinc-200 hover:bg-slate-50 dark:hover:bg-zinc-800 cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-1.5 px-5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-xs font-semibold text-white cursor-pointer"
          >
            {saving && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
            <span>
              {editMode
                ? "Save Form Layout"
                : entity === "leads"
                  ? "Create Lead"
                  : entity === "contacts"
                    ? "Save Contact"
                    : "Create Client"}
            </span>
          </button>
        </div>
      </form>
    </div>
  );
}
