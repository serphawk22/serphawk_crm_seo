"use client";

import { useEffect, useState } from "react";
import { Building2, Check, Loader2, UserPlus, Briefcase, AlertCircle } from "lucide-react";
import { API_BASE_URL } from "@/config";

export type QuickFormEntity = "leads" | "contacts" | "clients";

export interface QuickFormCustomField {
  key: string;
  label: string;
  type: "text" | "number" | "date" | "select" | "email" | "phone" | "textarea";
  options?: string;
  required?: boolean;
}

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
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<{ text: string; isError?: boolean } | null>(null);
  const [cfValues, setCfValues] = useState<Record<string, string>>({});

  // Lead form state
  const [leadForm, setLeadForm] = useState({
    company_name: "",
    email: "",
    phone: "",
    industry: "",
    source: "Website",
    website: "",
    status: leadStatuses[0] || "New",
    address: "",
    notes: "",
  });

  // Contact form state
  const [contactForm, setContactForm] = useState({
    first_name: "",
    last_name: "",
    email: "",
    mobile_number: "",
    designation: "",
    department: "",
    linkedin_url: "",
    twitter_url: "",
  });

  // Client form state
  const [clientForm, setClientForm] = useState({
    companyName: "",
    websiteUrl: "",
    email: "",
    projectName: "",
    gmbName: "",
    seoStrategy: "",
    tagline: "",
    targetKeywords: "",
  });

  useEffect(() => {
    setEntity(initialEntity);
  }, [initialEntity]);

  const switchEntity = (next: QuickFormEntity) => {
    setEntity(next);
    setNotice(null);
    setCfValues({});
    onEntityChange?.(next);
  };

  const activeFields = customFields[entity] || [];

  const buildCustomFieldsObj = () => {
    const out: Record<string, string> = {};
    for (const f of activeFields) {
      const val = (cfValues[f.key] || "").trim();
      if (val) out[f.key] = val;
    }
    return out;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setNotice(null);
    const cfObj = buildCustomFieldsObj();

    if (entity === "leads") {
      if (!leadForm.company_name.trim()) {
        setNotice({ text: "Company name is required.", isError: true });
        return;
      }
      setSaving(true);
      try {
        const res = await fetch(`${API_BASE_URL}/leads`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            company_name: leadForm.company_name.trim(),
            email: leadForm.email.trim() || undefined,
            phone: leadForm.phone.trim() || undefined,
            industry: leadForm.industry || undefined,
            source: leadForm.source || "Website",
            website: leadForm.website.trim() || undefined,
            status: leadForm.status || "New",
            address: leadForm.address.trim() || undefined,
            notes: leadForm.notes.trim() || undefined,
            custom_fields: cfObj,
          }),
        });
        if (!res.ok) {
          let err = `Could not create lead (${res.status})`;
          try {
            const d = await res.json();
            if (typeof d?.detail === "string") err = d.detail;
          } catch {}
          setNotice({ text: err, isError: true });
          return;
        }
        setLeadForm({
          company_name: "",
          email: "",
          phone: "",
          industry: "",
          source: "Website",
          website: "",
          status: leadStatuses[0] || "New",
          address: "",
          notes: "",
        });
        setCfValues({});
        setNotice({ text: "Lead created successfully." });
      } catch {
        setNotice({ text: "Network error while creating lead.", isError: true });
      } finally {
        setSaving(false);
      }
    } else if (entity === "contacts") {
      if (!contactForm.first_name.trim()) {
        setNotice({ text: "First name is required.", isError: true });
        return;
      }
      setSaving(true);
      try {
        const res = await fetch(`${API_BASE_URL}/contacts`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            first_name: contactForm.first_name.trim(),
            last_name: contactForm.last_name.trim() || undefined,
            email: contactForm.email.trim() || undefined,
            mobile_number: contactForm.mobile_number.trim() || undefined,
            designation: contactForm.designation.trim() || undefined,
            department: contactForm.department.trim() || undefined,
            linkedin_url: contactForm.linkedin_url.trim() || undefined,
            twitter_url: contactForm.twitter_url.trim() || undefined,
            custom_fields: cfObj,
          }),
        });
        if (!res.ok) {
          let err = `Could not create contact (${res.status})`;
          try {
            const d = await res.json();
            if (typeof d?.detail === "string") err = d.detail;
          } catch {}
          setNotice({ text: err, isError: true });
          return;
        }
        setContactForm({
          first_name: "",
          last_name: "",
          email: "",
          mobile_number: "",
          designation: "",
          department: "",
          linkedin_url: "",
          twitter_url: "",
        });
        setCfValues({});
        setNotice({ text: "Contact created successfully." });
      } catch {
        setNotice({ text: "Network error while creating contact.", isError: true });
      } finally {
        setSaving(false);
      }
    } else {
      if (!clientForm.companyName.trim()) {
        setNotice({ text: "Company name is required.", isError: true });
        return;
      }
      setSaving(true);
      try {
        const res = await fetch(`${API_BASE_URL}/clients`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            companyName: clientForm.companyName.trim(),
            websiteUrl: clientForm.websiteUrl.trim() || undefined,
            email: clientForm.email.trim() || undefined,
            projectName: clientForm.projectName.trim() || undefined,
            gmbName: clientForm.gmbName.trim() || undefined,
            seoStrategy: clientForm.seoStrategy.trim() || undefined,
            tagline: clientForm.tagline.trim() || undefined,
            targetKeywords: clientForm.targetKeywords
              ? clientForm.targetKeywords.split(",").map(k => k.trim()).filter(Boolean)
              : [],
            customFields: cfObj,
            custom_fields: cfObj,
          }),
        });
        if (!res.ok) {
          let err = `Could not create client (${res.status})`;
          try {
            const d = await res.json();
            if (typeof d?.detail === "string") err = d.detail;
          } catch {}
          setNotice({ text: err, isError: true });
          return;
        }
        setClientForm({
          companyName: "",
          websiteUrl: "",
          email: "",
          projectName: "",
          gmbName: "",
          seoStrategy: "",
          tagline: "",
          targetKeywords: "",
        });
        setCfValues({});
        setNotice({ text: "Client created successfully." });
      } catch {
        setNotice({ text: "Network error while creating client.", isError: true });
      } finally {
        setSaving(false);
      }
    }
  };

  const labelCls = "block text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-zinc-400 mb-1";
  const inputCls =
    "w-full rounded-lg border border-slate-300 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-2 text-xs text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500 transition-colors";

  return (
    <div className="rounded-xl border border-slate-200/90 dark:border-white/10 bg-white dark:bg-zinc-900 shadow-2xs overflow-hidden">
      {/* Header + Entity Form Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 border-b border-slate-200 dark:border-zinc-800">
        <div>
          <h2 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2 flex-wrap">
            <span>CRM Forms (Direct Edit &amp; Create)</span>
            <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300 border border-emerald-200/70 dark:border-emerald-800/40">
              B2B &amp; B2C
            </span>
          </h2>
          <p className="text-[11px] text-slate-500 dark:text-zinc-400 mt-0.5">
            Create and edit Leads, Contacts, and Clients directly from Settings — configured custom fields appear automatically below each form.
          </p>
        </div>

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

        {/* ── ADD NEW LEAD FORM ── */}
        {entity === "leads" && (
          <div className="space-y-3">
            <div>
              <label className={labelCls}>Company Name <span className="text-rose-500">*</span></label>
              <input
                type="text"
                value={leadForm.company_name}
                onChange={e => setLeadForm(f => ({ ...f, company_name: e.target.value }))}
                placeholder="e.g. Acme Corp"
                className={inputCls}
              />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className={labelCls}>Email</label>
                <input
                  type="email"
                  value={leadForm.email}
                  onChange={e => setLeadForm(f => ({ ...f, email: e.target.value }))}
                  placeholder="info@company.com"
                  className={inputCls}
                />
              </div>
              <div>
                <label className={labelCls}>Phone</label>
                <input
                  type="tel"
                  value={leadForm.phone}
                  onChange={e => setLeadForm(f => ({ ...f, phone: e.target.value }))}
                  placeholder="+91 98765 43210"
                  className={inputCls}
                />
              </div>
              <div>
                <label className={labelCls}>Industry</label>
                <select
                  value={leadForm.industry}
                  onChange={e => setLeadForm(f => ({ ...f, industry: e.target.value }))}
                  className={inputCls}
                >
                  <option value="">Select industry…</option>
                  {industries.map(ind => (
                    <option key={ind} value={ind}>{ind}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className={labelCls}>Source</label>
                <select
                  value={leadForm.source}
                  onChange={e => setLeadForm(f => ({ ...f, source: e.target.value }))}
                  className={inputCls}
                >
                  {sources.map(src => (
                    <option key={src} value={src}>{src}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className={labelCls}>Website</label>
                <input
                  type="text"
                  value={leadForm.website}
                  onChange={e => setLeadForm(f => ({ ...f, website: e.target.value }))}
                  placeholder="https://example.com"
                  className={inputCls}
                />
              </div>
              <div>
                <label className={labelCls}>Status</label>
                <select
                  value={leadForm.status}
                  onChange={e => setLeadForm(f => ({ ...f, status: e.target.value }))}
                  className={inputCls}
                >
                  {leadStatuses.map(st => (
                    <option key={st} value={st}>{st}</option>
                  ))}
                </select>
              </div>
            </div>
            <div>
              <label className={labelCls}>Address</label>
              <input
                type="text"
                value={leadForm.address}
                onChange={e => setLeadForm(f => ({ ...f, address: e.target.value }))}
                placeholder="City, Country"
                className={inputCls}
              />
            </div>
            <div>
              <label className={labelCls}>Notes</label>
              <textarea
                rows={2}
                value={leadForm.notes}
                onChange={e => setLeadForm(f => ({ ...f, notes: e.target.value }))}
                placeholder="Any additional context about this lead…"
                className={`${inputCls} resize-none`}
              />
            </div>
          </div>
        )}

        {/* ── ADD NEW CONTACT FORM ── */}
        {entity === "contacts" && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className={labelCls}>First Name <span className="text-rose-500">*</span></label>
              <input
                type="text"
                value={contactForm.first_name}
                onChange={e => setContactForm(f => ({ ...f, first_name: e.target.value }))}
                placeholder="e.g. John"
                className={inputCls}
              />
            </div>
            <div>
              <label className={labelCls}>Last Name</label>
              <input
                type="text"
                value={contactForm.last_name}
                onChange={e => setContactForm(f => ({ ...f, last_name: e.target.value }))}
                placeholder="e.g. Doe"
                className={inputCls}
              />
            </div>
            <div>
              <label className={labelCls}>Email</label>
              <input
                type="email"
                value={contactForm.email}
                onChange={e => setContactForm(f => ({ ...f, email: e.target.value }))}
                placeholder="john@example.com"
                className={inputCls}
              />
            </div>
            <div>
              <label className={labelCls}>Mobile Number</label>
              <input
                type="tel"
                value={contactForm.mobile_number}
                onChange={e => setContactForm(f => ({ ...f, mobile_number: e.target.value }))}
                placeholder="+1 234 567 890"
                className={inputCls}
              />
            </div>
            <div>
              <label className={labelCls}>Designation</label>
              <input
                type="text"
                value={contactForm.designation}
                onChange={e => setContactForm(f => ({ ...f, designation: e.target.value }))}
                placeholder="e.g. VP of Sales"
                className={inputCls}
              />
            </div>
            <div>
              <label className={labelCls}>Department</label>
              <input
                type="text"
                value={contactForm.department}
                onChange={e => setContactForm(f => ({ ...f, department: e.target.value }))}
                placeholder="e.g. Executive"
                className={inputCls}
              />
            </div>
            <div>
              <label className={labelCls}>LinkedIn URL</label>
              <input
                type="text"
                value={contactForm.linkedin_url}
                onChange={e => setContactForm(f => ({ ...f, linkedin_url: e.target.value }))}
                placeholder="https://linkedin.com/in/..."
                className={inputCls}
              />
            </div>
            <div>
              <label className={labelCls}>Twitter URL</label>
              <input
                type="text"
                value={contactForm.twitter_url}
                onChange={e => setContactForm(f => ({ ...f, twitter_url: e.target.value }))}
                placeholder="https://twitter.com/..."
                className={inputCls}
              />
            </div>
          </div>
        )}

        {/* ── ADD NEW CLIENT FORM ── */}
        {entity === "clients" && (
          <div className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className={labelCls}>Company Name <span className="text-rose-500">*</span></label>
                <input
                  type="text"
                  value={clientForm.companyName}
                  onChange={e => setClientForm(f => ({ ...f, companyName: e.target.value }))}
                  placeholder="Enter company name"
                  className={inputCls}
                />
              </div>
              <div>
                <label className={labelCls}>Website URL</label>
                <input
                  type="text"
                  value={clientForm.websiteUrl}
                  onChange={e => setClientForm(f => ({ ...f, websiteUrl: e.target.value }))}
                  placeholder="https://company.com"
                  className={inputCls}
                />
              </div>
              <div>
                <label className={labelCls}>Email</label>
                <input
                  type="email"
                  value={clientForm.email}
                  onChange={e => setClientForm(f => ({ ...f, email: e.target.value }))}
                  placeholder="client@company.com"
                  className={inputCls}
                />
              </div>
              <div>
                <label className={labelCls}>Project Name</label>
                <input
                  type="text"
                  value={clientForm.projectName}
                  onChange={e => setClientForm(f => ({ ...f, projectName: e.target.value }))}
                  placeholder="Project name"
                  className={inputCls}
                />
              </div>
              <div>
                <label className={labelCls}>GMB Name</label>
                <input
                  type="text"
                  value={clientForm.gmbName}
                  onChange={e => setClientForm(f => ({ ...f, gmbName: e.target.value }))}
                  placeholder="Google Business name"
                  className={inputCls}
                />
              </div>
              <div>
                <label className={labelCls}>SEO Strategy</label>
                <input
                  type="text"
                  value={clientForm.seoStrategy}
                  onChange={e => setClientForm(f => ({ ...f, seoStrategy: e.target.value }))}
                  placeholder="SEO strategy"
                  className={inputCls}
                />
              </div>
            </div>
            <div>
              <label className={labelCls}>Tagline</label>
              <input
                type="text"
                value={clientForm.tagline}
                onChange={e => setClientForm(f => ({ ...f, tagline: e.target.value }))}
                placeholder="Company tagline"
                className={inputCls}
              />
            </div>
            <div>
              <label className={labelCls}>Target Keywords (comma separated)</label>
              <textarea
                rows={2}
                value={clientForm.targetKeywords}
                onChange={e => setClientForm(f => ({ ...f, targetKeywords: e.target.value }))}
                placeholder="logistics bpo, freight forwarding, supply chain"
                className={`${inputCls} resize-none`}
              />
            </div>
          </div>
        )}

        {/* ── Permanent Custom Fields for active entity ── */}
        {activeFields.length > 0 && (
          <div className="pt-3 border-t border-slate-100 dark:border-zinc-800 space-y-2.5">
            <h4 className="text-[11px] font-bold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
              Custom Fields ({activeFields.length})
            </h4>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {activeFields.map(field => {
                const opts =
                  field.type === "select"
                    ? getDropdownOptions
                      ? getDropdownOptions(field)
                      : (field.options || "").split(",").map(o => o.trim()).filter(Boolean)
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
                        onChange={e => setCfValues(prev => ({ ...prev, [field.key]: e.target.value }))}
                        className={inputCls}
                      >
                        <option value="">Select {field.label.toLowerCase()}</option>
                        {opts.map(opt => (
                          <option key={opt} value={opt}>{opt}</option>
                        ))}
                      </select>
                    ) : field.type === "textarea" ? (
                      <textarea
                        rows={2}
                        value={cfValues[field.key] || ""}
                        onChange={e => setCfValues(prev => ({ ...prev, [field.key]: e.target.value }))}
                        placeholder={`Enter ${field.label.toLowerCase()}`}
                        className={`${inputCls} resize-none`}
                      />
                    ) : (
                      <input
                        type={field.type === "phone" ? "tel" : field.type}
                        value={cfValues[field.key] || ""}
                        onChange={e => setCfValues(prev => ({ ...prev, [field.key]: e.target.value }))}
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
              setCfValues({});
              setNotice(null);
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
              {entity === "leads" ? "Create Lead" : entity === "contacts" ? "Save Contact" : "Create Client"}
            </span>
          </button>
        </div>
      </form>
    </div>
  );
}
