"use client";
import LocalizedText from "@/components/LocalizedText";
import OCRScannerModal, { OCRResult } from "@/components/OCRScannerModal";

import React, { useEffect, useState, useRef, useMemo } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Search,
  ExternalLink,
  Clock,
  ChevronRight,
  ChevronLeft,
  Plus,
  FileScan,
  UploadCloud,
  Loader2,
  Users,
  Briefcase,
  Globe,
  MoreVertical,
  Activity,
  Mail,
  FileSpreadsheet,
  Download,
  CheckCircle2,
  XCircle,
  RefreshCw,
  AlertCircle,
  Sparkles,
  Phone,
  Building2,
  Trash2,
  Zap,
  UserX,
  UserCheck,
  X,
  ChevronDown,
  CalendarClock,
  Calendar,
  FileText
} from 'lucide-react';
import Link from 'next/link';
import { API_BASE_URL } from '@/config';
import { cn } from '@/lib/utils';
import { useLanguage } from '@/context/LanguageContext';
import { loadCustomFieldDefs, mergeConfiguredFields } from '@/lib/customFields';
import DropClientModal from '@/components/DropClientModal';
import { useTenantConfig } from '@/context/TenantConfigContext';
import { useRole } from '@/context/RoleContext';
import PageGuide from '@/components/PageGuide';
import SalesAssignModal from '@/components/SalesAssignModal';
import AddFollowUpModal, { FollowUpTarget } from '@/components/AddFollowUpModal';
import dynamic from 'next/dynamic';
import { ContextMenu } from '@/components/ContextMenu';
import { ViewSwitcher, ViewType } from '@/components/ViewSwitcher';
import PipelineWorkflowFlowchart from "@/components/PipelineWorkflowFlowchart";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';

const ClientMapView = dynamic(() => import('./ClientMapView'), {
  ssr: false,
  loading: () => (
    <div className="w-full h-[600px] glass-card rounded-[2.5rem] flex items-center justify-center border border-white/10 dark:border-white/5">
      <div className="flex flex-col items-center gap-4 text-zinc-500">
        <Loader2 className="w-8 h-8 animate-spin" />
        <span className="font-bold">Loading Satellite Map...</span>
      </div>
    </div>
  )
});

// Framer Motion Variants
const containerVariants = {
  hidden: { opacity: 0 },
  show: {
    opacity: 1,
    transition: { staggerChildren: 0.1, delayChildren: 0.1 }
  }
};
const itemVariants = {
  hidden: { opacity: 0, y: 20 },
  show: { opacity: 1, y: 0, transition: { type: "spring" as const, stiffness: 100 } }
};

interface ActivityLogEntry {
  id: number;
  action: string;
  method: string;
  content: string;
  details?: string;
  clientId: number;
  createdAt: string;
}

interface Client {
  id: number;
  projectName: string;
  category: string;
  email: string;
  status: string;
  keywords: string[];
  website?: string;
  websiteUrl?: string;
  services_offered?: string;
  services_requested?: string;
  companyName?: string;
  lastActivity?: string;
  lastActivityDate?: string;
  assignedEmployeeName?: string;
  assignedEmployeeId?: number | null;
  lead_source?: string;
  industry?: string;
  customFields?: any;
  is_sample?: boolean;
}

interface ClientStatusOption {
  id: number;
  name: string;
  color: string;
}

const CLIENT_STAGES = [
  "Product Demo Scheduled",
  "Attended",
  "Not Attended",
  "Proposal Sent",
  "Negotiation",
  "Won",
  "Lost"
];

const CLIENT_STATUS_STYLE: Record<string, string> = {
  "Product Demo Scheduled": "bg-sky-500/10 text-sky-600 border-sky-500/20",
  Attended: "bg-indigo-500/10 text-indigo-600 border-indigo-500/20",
  "Not Attended": "bg-amber-500/10 text-amber-600 border-amber-500/20",
  "Proposal Sent": "bg-purple-500/10 text-purple-600 border-purple-500/20",
  Negotiation: "bg-blue-500/10 text-blue-600 border-blue-500/20",
  Won: "bg-emerald-500/10 text-emerald-600 border-emerald-500/20",
  Lost: "bg-rose-500/10 text-rose-600 border-rose-500/20",
  Active: "bg-emerald-500/10 text-emerald-600 border-emerald-500/20",
  Hold: "bg-amber-500/10 text-amber-600 border-amber-500/20",
  Pending: "bg-slate-500/10 text-slate-600 border-slate-500/20",
  Dropped: "bg-rose-500/10 text-rose-600 border-rose-500/20",
};

export default function ClientsPage() {
  const { t, language } = useLanguage();
  const { role, user } = useRole();
  const isAdmin = role === 'Admin' || role === 'SuperAdmin';
  const [clients, setClients] = useState<Client[]>([]);
  const [statuses, setStatuses] = useState<ClientStatusOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState('All');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [perPage] = useState(12);
  const [totalCount, setTotalCount] = useState(0);
  const [loadTime, setLoadTime] = useState<number | null>(null);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [viewMode, setViewMode] = useState<'list' | 'map' | 'kanban' | 'graph' | 'pivot'>('list');
  const [graphType, setGraphType] = useState<'status' | 'source' | 'industry'>('status');
  const router = useRouter();
  const searchParams = useSearchParams();

  useEffect(() => {
    if (searchParams && searchParams.get('action') === 'add') {
      setClientCustomFields(mergeConfiguredFields(loadCustomFieldDefs('clients'), {}));
      setIsModalOpen(true);
    }
  }, [searchParams]);
  const [hoveredId, setHoveredId] = useState<number | null>(null);
  const [isOCRModalOpen, setIsOCRModalOpen] = useState(false);
  const [ocrLoading, setOcrLoading] = useState(false);

  // Quick Actions State
  const [expandedRowId, setExpandedRowId] = useState<number | null>(null);
  const [actionLoading, setActionLoading] = useState<Record<number, string>>({});
  const [analyzingClientId, setAnalyzingClientId] = useState<number | null>(null);

  const handleManualAnalyzeClient = async (clientId: number, e: React.MouseEvent) => {
    e.stopPropagation();
    setAnalyzingClientId(clientId);
    try {
      await fetch(`${API_BASE_URL}/clients/${clientId}/auto-research`, { method: "POST" });
    } catch (err) {
      console.error("Failed to start client 360 analysis", err);
    } finally {
      setTimeout(() => setAnalyzingClientId(null), 1500);
    }
  };

  // Pitch Modal State
  const [pitchModal, setPitchModal] = useState<{isOpen: boolean, pitch: string, clientName: string}>({ isOpen: false, pitch: "", clientName: "" });
  const [reassignClient, setReassignClient] = useState<Client | null>(null);
  const [followUpTarget, setFollowUpTarget] = useState<FollowUpTarget | null>(null);

  // Dropped Clients State & Dropdown
  const [droppedClients, setDroppedClients] = useState<any[]>([]);
  const [droppedCount, setDroppedCount] = useState(0);
  const { isOn } = useTenantConfig();
  const dropOn = isOn('dropped_clients');   // dropped clients + salesperson reassignment history
  const [isDroppedDropdownOpen, setIsDroppedDropdownOpen] = useState(false);
  const [dropClientTarget, setDropClientTarget] = useState<any>(null);
  const [isDropModalOpen, setIsDropModalOpen] = useState(false);
  const droppedDropdownRef = useRef<HTMLDivElement>(null);
  const [employees, setEmployees] = useState<{ id: number; name: string }[]>([]);
  const [sampleStats, setSampleStats] = useState<{ has_sample_data: boolean; sample_clients_count: number } | null>(null);
  const [sampleBusy, setSampleBusy] = useState(false);

  const fetchSampleStatus = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/sample-data/status`);
      if (res.ok) {
        const d = await res.json();
        setSampleStats(d);
      }
    } catch (e) {}
  };

  const handleDeleteSampleData = async () => {
    if (!window.confirm("Delete all sample demo records? Your original real clients will remain untouched.")) return;
    setSampleBusy(true);
    try {
      const res = await fetch(`${API_BASE_URL}/sample-data/delete`, { method: "DELETE" });
      if (res.ok) {
        await fetchClients();
        await fetchSampleStatus();
      }
    } catch (e) {
      alert("Failed to delete sample data.");
    } finally {
      setSampleBusy(false);
    }
  };

  const clientStageCounts = useMemo(() => {
    const c: Record<string, number> = {};
    CLIENT_STAGES.forEach(st => {
      c[st] = clients.filter(cl => ((cl as any).stage || cl.status) === st).length;
    });
    return c;
  }, [clients]);

  const filteredClients = useMemo(() => {
    return clients.filter(client => {
      const name = (client.companyName || client.projectName || client.email || "").toLowerCase();
      const s = search.toLowerCase();
      const matchesSearch = !s || name.includes(s) || (client.email && client.email.toLowerCase().includes(s));
      const matchesFilter = filter === "All" || client.status === filter;
      return matchesSearch && matchesFilter;
    });
  }, [clients, search, filter]);

  const [formData, setFormData] = useState({
    companyName: '',
    websiteUrl: '',
    email: '',
    projectName: '',
    gmbName: '',
    seoStrategy: '',
    tagline: '',
    targetKeywords: ''
  });

  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    let isPaused = false;

    const handleEnter = () => isPaused = true;
    const handleLeave = () => isPaused = false;

    el.addEventListener('mouseenter', handleEnter);
    el.addEventListener('mouseleave', handleLeave);

    const interval = setInterval(() => {
      if (!isPaused && el) {
        if (el.scrollTop + el.clientHeight >= el.scrollHeight) {
          el.scrollTop = 0; // Reset to top
        } else {
          el.scrollTop += 1;
        }
      }
    }, 50);

    return () => {
      clearInterval(interval);
      el.removeEventListener('mouseenter', handleEnter);
      el.removeEventListener('mouseleave', handleLeave);
    };
  }, []);

  const handleOCRExtracted = (result: OCRResult) => {
    setFormData(prev => ({
      ...prev,
      companyName: result.company_name || prev.companyName,
      email: result.email || prev.email,
      websiteUrl: result.website || prev.websiteUrl,
      projectName: prev.projectName || (result.company_name ? `${result.company_name} SEO` : ""),
      tagline: result.designation ? `${result.designation} - ${result.name}` : prev.tagline,
    }));
    setIsOCRModalOpen(false);
    setIsModalOpen(true);
  };

  const [isAutofilling, setIsAutofilling] = useState(false);
  const handleAutofill = async () => {
    if (!formData.websiteUrl) {
      alert(language === 'es' ? 'Ingrese una URL primero' : 'Please enter a Website URL first');
      return;
    }
    setIsAutofilling(true);
    try {
      const res = await fetch(`${API_BASE_URL}/clients/auto-fill`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ website: formData.websiteUrl })
      });
      const result = await res.json();
      if (result.ok && result.data) {
        setFormData(prev => ({
          ...prev,
          companyName: result.data.companyName || prev.companyName,
          email: result.data.email || prev.email,
          tagline: result.data.tagline || prev.tagline,
          seoStrategy: result.data.seoStrategy || prev.seoStrategy,
          targetKeywords: result.data.targetKeywords
            ? (Array.isArray(result.data.targetKeywords) ? result.data.targetKeywords.join(', ') : result.data.targetKeywords)
            : prev.targetKeywords
        }));
      } else {
        alert(result.error || 'Failed to auto-fill');
      }
    } catch (e) {
      console.error(e);
      alert('An error occurred while auto-filling');
    } finally {
      setIsAutofilling(false);
    }
  };

  const [activities, setActivities] = useState<ActivityLogEntry[]>([]);

  const fetchActivities = async () => {
    try {
      const url = new URL(`${API_BASE_URL}/activities`, window.location.origin);
      if (role === 'SalesManager' && user?.id) {
        url.searchParams.append('user_id', String(user.id));
      }
      const token = localStorage.getItem('token');
      const res = await fetch(url.toString(), {
        headers: token ? { 'Authorization': `Bearer ${token}` } : {}
      });
      const data = await res.json();
      setActivities((data.activities || []).filter((a: any) => a.clientId));
    } catch (err) {
      console.error("Failed to fetch activities", err);
    }
  };

  const fetchDroppedClients = async () => {
    if (!dropOn) return;
    try {
      const res = await fetch(`${API_BASE_URL}/dropped-clients`);
      if (res.ok) {
        const data = await res.json();
        setDroppedClients(data.dropped_clients || []);
        setDroppedCount(data.total || (data.dropped_clients || []).length);
      }
    } catch (e) {
      console.error("Failed to fetch dropped clients", e);
    }
  };

  useEffect(() => {
    fetchStatuses();
    fetchActivities();
    fetchEmployees();
    fetchSampleStatus();
  }, [role, user]);

  useEffect(() => { fetchDroppedClients(); }, [dropOn]);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (droppedDropdownRef.current && !droppedDropdownRef.current.contains(e.target as Node)) {
        setIsDroppedDropdownOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  useEffect(() => {
    fetchClients();
  }, [filter, page, viewMode]);

  useEffect(() => {
    const timer = setTimeout(() => {
      setPage(1);
      fetchClients();
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  const fetchEmployees = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/employees/workload`);
      const data = await res.json();
      setEmployees(data.employees || []);
    } catch (err) {
      console.error("Failed to fetch employees", err);
    }
  };

  const fetchStatuses = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/client-statuses`);
      const data = await res.json();
      setStatuses(data.statuses || []);
    } catch (err) {
      console.error("Failed to fetch statuses", err);
    }
  };

  const fetchClients = async () => {
    setLoading(true);
    const start = performance.now();
    try {
      const url = new URL(`${API_BASE_URL}/clients`, window.location.origin);
      if (filter !== 'All') url.searchParams.append('status', filter);
      if (search.trim()) url.searchParams.append('query', search.trim());
      url.searchParams.append('page', String(page));
      const effectivePerPage = viewMode === 'kanban' || viewMode === 'graph' || viewMode === 'pivot' ? 100 : perPage;
      url.searchParams.append('per_page', String(effectivePerPage));
      if (role === 'SalesManager' && user?.id) {
        url.searchParams.append('assigned_employee_id', String(user.id));
      }

      const res = await fetch(url.toString());
      const data = await res.json();
      setClients(data.clients || []);
      setTotalCount(data.total || 0);
      setLoadTime(Math.round(performance.now() - start));
    } catch (error) {
      console.error("Error fetching clients:", error);
      setClients([]);
      setTotalCount(0);
      setLoadTime(null);
    } finally {
      setLoading(false);
    }
  };

  const handleStatusChange = async (clientId: number, newStatus: string) => {
    setClients(prev => prev.map(c => c.id === clientId ? { ...c, status: newStatus } : c));
    try {
      await fetch(`${API_BASE_URL}/clients/${clientId}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: newStatus }),
      });
    } catch (e) {
      console.error("Failed to update client status", e);
      fetchClients();
    }
  };

  const [addLoading, setAddLoading] = useState(false);
  const [showSalesAssign, setShowSalesAssign] = useState(false);
  const [pendingFormData, setPendingFormData] = useState<any>(null);
  const [clientCustomFields, setClientCustomFields] = useState<{ key: string; value: string }[]>([]);
  const handleAddClient = async (e: React.FormEvent) => {
    e.preventDefault();
    if (addLoading) return;

    // Duplicate detection
    const trimmedName = formData.companyName.trim().toLowerCase();
    const duplicate = clients.find(c => (c.companyName || "").trim().toLowerCase() === trimmedName);
    if (duplicate) {
      const shouldMerge = window.confirm(
        `⚠️ A client named "${duplicate.companyName}" already exists!\n\nDo you want to merge this entry with the existing client instead of creating a duplicate?\n\nClick OK to go to the existing client, or Cancel to create anyway.`
      );
      if (shouldMerge) {
        window.location.href = `/clients/${duplicate.id}`;
        return;
      }
    }

    // Store form data and open sales assign modal
    const cfObj = clientCustomFields.reduce((acc, curr) => {
      if (curr.key.trim()) acc[curr.key.trim()] = curr.value.trim();
      return acc;
    }, {} as Record<string, string>);
    setPendingFormData({
      ...formData,
      targetKeywords: formData.targetKeywords.split(',').map((k: string) => k.trim()),
      customFields: cfObj,
      custom_fields: cfObj,
    });
    setIsModalOpen(false);
    setShowSalesAssign(true);
  };

  const doCreateClient = async (employeeId: number | null, _employeeName: string | null) => {
    setShowSalesAssign(false);
    if (!pendingFormData) return;
    setAddLoading(true);
    try {
      const payload = { ...pendingFormData };
      if (employeeId) payload.assigned_employee_id = employeeId;
      const res = await fetch(`${API_BASE_URL}/clients`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (res.ok) {
        fetchClients();
        setFormData({
          companyName: '',
          websiteUrl: '',
          email: '',
          projectName: '',
          gmbName: '',
          seoStrategy: '',
          tagline: '',
          targetKeywords: ''
        });
        setClientCustomFields([]);
        setPendingFormData(null);
      } else {
        const data = await res.json().catch(() => ({}));
        setIsModalOpen(true);
        const detail = typeof data.detail === "string"
          ? data.detail
          : Array.isArray(data.detail)
            ? data.detail.map((d: any) => d?.msg || String(d)).join("; ")
            : "";
        alert(detail || "Could not create client");
      }
    } catch (err) {
      console.error(err);
      setIsModalOpen(true);
      alert("Could not create client");
    } finally {
      setAddLoading(false);
    }
  };

  // Delete client handler
  const handleDeleteClient = async (clientId: number) => {
    if (!window.confirm(language === 'es' ? '¿Estás seguro de que quieres eliminar este cliente?' : 'Are you sure you want to delete this client?')) return;

    // Optimistic UI: remove from list immediately
    setClients(prev => prev.filter(c => c.id !== clientId));

    try {
      const res = await fetch(`${API_BASE_URL}/clients/${clientId}`, { method: 'DELETE' });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        const errMsg = errData?.detail || `HTTP ${res.status}`;
        alert(`Delete failed: ${errMsg}`);
        fetchClients(); // revert optimistic removal
      }
    } catch (err) {
      console.error('Delete error:', err);
      alert('Delete failed: network error');
      fetchClients(); // revert optimistic removal
    }
  };

  const StatusBadge = ({ statusName }: { statusName: string }) => {
    const statusObj = statuses.find(s => s.name === statusName);
    const colorClass = statusObj ? statusObj.color.replace('bg-', 'text-').replace('500', '400') : "text-slate-400";
    const borderClass = statusObj ? statusObj.color.replace('bg-', 'border-').replace('500', '400/30') : "border-slate-500/30";

    return (
      <div className={cn("inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[10px] font-bold tracking-wider uppercase border bg-black/20 backdrop-blur-md shadow-sm", colorClass, borderClass)}>
        <div className={cn("w-1.5 h-1.5 rounded-full shadow-[0_0_4px_currentColor]", statusObj ? statusObj.color : 'bg-slate-500')}></div>
        {statusName}
      </div>
    );
  };

  const parseServices = (str?: string) => {
    if (!str) return null;
    try {
      const parsed = JSON.parse(str);
      if (Array.isArray(parsed)) return parsed.map((s: any) => s.name || s).join(', ');
      return str;
    } catch {
      return str;
    }
  };

  const handleQuickAction = async (clientId: number, actionType: string) => {
    setActionLoading(p => ({ ...p, [clientId]: actionType }));
    try {
      if (actionType === 'analyse') {
        const res = await fetch(`${API_BASE_URL}/clients/${clientId}/auto-research`, { method: 'POST' });
        if (!res.ok) throw new Error('Analysis failed');
        alert(language === 'es' ? 'Análisis completado exitosamente.' : 'Analysis completed successfully.');
      } else if (actionType === 'extract') {
        const res = await fetch(`${API_BASE_URL}/clients/${clientId}/extract-services`, { method: 'POST' });
        if (!res.ok) throw new Error('Extraction failed');
        alert(language === 'es' ? 'Servicios extraídos exitosamente.' : 'Services extracted successfully.');
      } else if (actionType === 'email') {
        const res = await fetch(`${API_BASE_URL}/clients/${clientId}/generate-outbound-draft`, { method: 'POST' });
        if (!res.ok) throw new Error('Draft generation failed');
        const data = await res.json();
        alert(language === 'es' ? 'Borrador generado y guardado en Oportunidades.' : 'Draft generated and saved in Opportunities.');
      } else if (actionType === 'opportunity') {
        router.push(`/admin/clients/${clientId}?tab=opportunities`);
      }
    } catch (error) {
      console.error(error);
      alert(language === 'es' ? 'Error al ejecutar la acción.' : 'Error executing action.');
    } finally {
      setActionLoading(p => { const next = { ...p }; delete next[clientId]; return next; });
    }
  };

  const handleSimulateCall = async (clientId: number) => {
    const clientName = clients.find(c => c.id === clientId)?.companyName || 'Unknown Client';
    setActionLoading(p => ({ ...p, [clientId]: 'call' }));
    try {
      const res = await fetch(`${API_BASE_URL}/clients/${clientId}/simulate-call`, { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        setPitchModal({ isOpen: true, pitch: data.pitch, clientName });
      } else {
        alert('Failed to generate simulation');
      }
    } catch (err) {
      console.error(err);
      alert('Error connecting to AI');
    } finally {
      setActionLoading(p => { const next = { ...p }; delete next[clientId]; return next; });
    }
  };

  if (loading && clients.length === 0) {
    return (
      <div className="h-[60vh] flex flex-col items-center justify-center gap-4">
        <div className="relative w-20 h-20">
          <div className="absolute inset-0 border-4 border-zinc-100 rounded-full"></div>
          <div className="absolute inset-0 border-4 border-zinc-600 rounded-full border-t-transparent animate-spin"></div>
        </div>
        <h2 className="text-xl font-bold text-slate-800 dark:text-zinc-100 animate-pulse">{language === 'es' ? 'Cargando Directorio de Clientes...' : 'Loading Client Directory...'}</h2>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full bg-[#f8fafc] dark:bg-[#0f172a]">
      {/* Compact Executive Header */}
      <div className="px-3 sm:px-6 py-3 border-b border-slate-200 dark:border-white/10 bg-white dark:bg-[#111111]/90">
        <div className="flex items-center justify-between flex-wrap gap-2.5">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-blue-500/10 dark:bg-blue-500/20 text-blue-600 dark:text-blue-400 border border-blue-500/20 flex items-center justify-center shrink-0">
              <Building2 className="w-4 h-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base sm:text-lg font-bold text-slate-900 dark:text-white leading-none">{t("clients.title")}</h1>
                <span className="text-xs px-2 py-0.5 rounded-full font-semibold bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/20">
                  {totalCount} accounts
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-zinc-400 mt-0.5">{t("clients.description")}</p>
            </div>
          </div>
          <div className="flex items-center gap-1.5 flex-wrap">
            {dropOn && (
            <Link
              href="/dropped-clients"
              className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-rose-50 text-rose-600 hover:bg-rose-100 dark:bg-rose-950/30 dark:text-rose-400 border border-rose-200/60 dark:border-rose-900/30 transition shadow-xs"
            >
              <UserX className="w-3.5 h-3.5" /> <span className="hidden sm:inline">Dropped</span>
            </Link>
            )}
            <button
              onClick={async () => {
                try {
                  const token = localStorage.getItem('token');
                  const res = await fetch(`${API_BASE_URL}/clients/export-csv`, {
                    headers: { 'Authorization': `Bearer ${token}` }
                  });
                  if (!res.ok) throw new Error("Export failed");
                  const blob = await res.blob();
                  const url = window.URL.createObjectURL(blob);
                  const a = document.createElement('a');
                  a.href = url;
                  a.download = 'serphawk_clients.csv';
                  document.body.appendChild(a);
                  a.click();
                  window.URL.revokeObjectURL(url);
                  a.remove();
                } catch (err) {
                  console.error(err);
                  alert("Failed to export clients.");
                }
              }}
              className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border border-slate-200 dark:border-white/10 text-slate-700 dark:text-zinc-300 hover:bg-slate-50 dark:hover:bg-white/5 transition"
            >
              <Download className="w-3.5 h-3.5" /> <span className="hidden sm:inline">CSV</span>
            </button>
            <button onClick={() => router.push('/import?target=clients')} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border border-slate-200 dark:border-white/10 text-slate-700 dark:text-zinc-300 hover:bg-slate-50 dark:hover:bg-white/5 transition">
              <FileSpreadsheet className="w-3.5 h-3.5" /> <span className="hidden sm:inline"><LocalizedText text={"Import"} /></span>
            </button>
            <button onClick={() => setIsOCRModalOpen(true)} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border border-slate-200 dark:border-white/10 text-slate-700 dark:text-zinc-300 hover:bg-slate-50 dark:hover:bg-white/5 transition">
              <FileScan className="w-3.5 h-3.5" /> <span className="hidden sm:inline">{t("clients.ocr_scan")}</span>
            </button>
            <button onClick={() => { setClientCustomFields(mergeConfiguredFields(loadCustomFieldDefs('clients'), {})); setIsModalOpen(true); }} className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white shadow-xs transition">
              <Plus className="w-3.5 h-3.5" /> <span>{t("clients.add_client")}</span>
            </button>
          </div>
        </div>

        {/* 4-KPI Metric Strip */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-2 sm:gap-2.5 mt-2.5">
          <div className="bg-slate-50 dark:bg-white/5 rounded-xl p-2 sm:px-3 border border-slate-200/80 dark:border-white/10 flex items-center justify-between">
            <div>
              <p className="text-[11px] font-medium text-slate-500 dark:text-zinc-400 uppercase tracking-wider">{t("clients.total_accounts")}</p>
              <p className="text-base sm:text-lg font-bold text-blue-600 leading-tight mt-0.5">{loading ? "—" : totalCount}</p>
            </div>
            <div className="w-7 h-7 rounded-lg bg-blue-500/10 text-blue-600 flex items-center justify-center shrink-0">
              <Building2 className="w-3.5 h-3.5" />
            </div>
          </div>
          {statuses.slice(0, 3).map((status, idx) => {
            const colors = ["text-violet-600 dark:text-violet-400", "text-amber-600 dark:text-amber-400", "text-emerald-600 dark:text-emerald-400"];
            const bgs = ["bg-violet-500/10", "bg-amber-500/10", "bg-emerald-500/10"];
            return (
              <div key={status.id} className="bg-slate-50 dark:bg-white/5 rounded-xl p-2 sm:px-3 border border-slate-200/80 dark:border-white/10 flex items-center justify-between">
                <div>
                  <p className="text-[11px] font-medium text-slate-500 dark:text-zinc-400 uppercase tracking-wider truncate max-w-[120px]">{status.name}</p>
                  <p className={`text-base sm:text-lg font-bold ${colors[idx % 3]} leading-tight mt-0.5`}>{loading ? "—" : clients.filter(c => c.status === status.name).length}</p>
                </div>
                <div className={`w-7 h-7 rounded-lg ${bgs[idx % 3]} flex items-center justify-center shrink-0`}>
                  <Users className="w-3.5 h-3.5" />
                </div>
              </div>
            )
          })}
        </div>

        {/* Radar Analysis Discovery Banner — shown when few clients exist */}
        {!loading && totalCount <= 10 && (
          <div className="mt-4 p-4 rounded-2xl bg-gradient-to-r from-violet-500/10 via-indigo-500/10 to-blue-500/10 border border-violet-500/20 flex flex-col sm:flex-row items-start sm:items-center gap-4">
            <div className="p-2.5 rounded-xl bg-violet-500/20 shrink-0">
              <svg className="w-5 h-5 text-violet-600" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}><path strokeLinecap="round" strokeLinejoin="round" d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" /></svg>
            </div>
            <div className="flex-1">
              <p className="text-sm font-bold text-violet-800 dark:text-violet-300">🎯 Discover your clients' competitors with Radar Analysis</p>
              <p className="text-xs text-violet-700/70 dark:text-violet-400/70 mt-0.5">Add a client, then use <strong><LocalizedText text={"Radar Analysis"} /></strong> to instantly see who they're competing against, what keywords they rank for, and where the SEO opportunities are.</p>
            </div>
            <a href="/admin/radar" className="shrink-0 px-4 py-2 rounded-xl bg-violet-600 hover:bg-violet-700 text-white text-xs font-bold transition-all whitespace-nowrap shadow-md">
              Try Radar Analysis →
            </a>
          </div>
        )}

      </div>

      {/* Sample Data Banner */}
      {(sampleStats?.has_sample_data || clients.some(c => c.customFields?.is_sample || c.is_sample)) && (
        <div className="mx-3 sm:mx-6 my-2 p-3 rounded-2xl bg-gradient-to-r from-amber-50 to-orange-50 dark:from-amber-950/40 dark:to-orange-950/30 border border-amber-200 dark:border-amber-800/60 flex items-center justify-between flex-wrap gap-2 shadow-xs">
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-amber-500 animate-pulse shrink-0" />
            <span className="text-xs font-bold text-amber-900 dark:text-amber-200">
              Sample Data Active: Demo client profiles loaded to preview client management.
            </span>
          </div>
          <button
            type="button"
            disabled={sampleBusy}
            onClick={handleDeleteSampleData}
            className="px-3 py-1 rounded-xl text-xs font-bold bg-white dark:bg-zinc-900 text-rose-600 border border-rose-300 dark:border-rose-800 hover:bg-rose-50 transition shadow-xs cursor-pointer"
          >
            {sampleBusy ? "Removing..." : "Delete Sample Data"}
          </button>
        </div>
      )}

      {/* Interactive Workflow Flowchart */}
      <div className="px-3 sm:px-6 pt-2">
        <PipelineWorkflowFlowchart
          entityType="clients"
          stages={CLIENT_STAGES}
          counts={clientStageCounts}
          selectedStage={filter}
          onSelectStage={(st) => setFilter(st)}
        />
      </div>

      {/* Toolbar */}
      <div className="flex items-center justify-between px-3 sm:px-6 py-3 bg-white dark:bg-[#1e293b] border-b border-slate-200 dark:border-slate-800 flex-wrap gap-3">
        <div className="relative w-full sm:w-72">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
          <input
            type="text" placeholder="Search clients..."
            value={search} onChange={e => setSearch(e.target.value)}
            className="w-full pl-10 pr-4 py-2 bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl text-sm focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 transition-all text-slate-900 dark:text-white placeholder:text-slate-400"
          />
        </div>
        <div className="flex items-center gap-1.5 sm:gap-2 flex-wrap max-w-full overflow-x-auto scrollbar-none pb-1 sm:pb-0">
          <ViewSwitcher currentView={viewMode as any} onViewChange={(v: any) => setViewMode(v)} storageKey="crm_pref_view_clients" />
          {["All", ...CLIENT_STAGES].map(s => (
            <button key={s} onClick={() => { setFilter(s === "All" ? "All" : s); setPage(1); }}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all ${(filter === "All" ? "All" : filter) === s ? (s === "Lost" ? "bg-rose-600 text-white shadow-sm shadow-rose-500/30" : "bg-blue-600 dark:bg-white text-white dark:text-black shadow-sm") : (s === "Lost" ? "bg-rose-50 dark:bg-rose-950/30 text-rose-700 dark:text-rose-300 hover:bg-rose-100 border border-rose-200 dark:border-rose-900/40" : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700")}`}>
              {s}
            </button>
          ))}

          {/* Dropped Clients Dropdown Menu */}
          {dropOn && (
          <div className="relative" ref={droppedDropdownRef}>
            <button
              type="button"
              onClick={() => setIsDroppedDropdownOpen(p => !p)}
              className={cn(
                "flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all border",
                filter === "Dropped"
                  ? "bg-rose-600 text-white border-rose-600 shadow-sm shadow-rose-500/30"
                  : isDroppedDropdownOpen
                  ? "bg-rose-50 text-rose-700 dark:bg-rose-950/40 dark:text-rose-300 border-rose-300 dark:border-rose-800"
                  : "bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-transparent hover:bg-slate-200 dark:hover:bg-slate-700"
              )}
            >
              <UserX className={cn("w-3.5 h-3.5", filter === "Dropped" ? "text-white" : "text-rose-500")} />
              <span><LocalizedText text={"Dropped Clients"} /></span>
              <span className={cn(
                "px-1.5 py-0.5 rounded-full text-[10px] font-bold leading-none",
                filter === "Dropped"
                  ? "bg-white/20 text-white"
                  : "bg-rose-100 text-rose-700 dark:bg-rose-900/50 dark:text-rose-300"
              )}>
                {droppedCount}
              </span>
              <ChevronDown className={cn("w-3 h-3 transition-transform duration-200", isDroppedDropdownOpen && "rotate-180")} />
            </button>

            {/* Dropdown Popover */}
            <AnimatePresence>
              {isDroppedDropdownOpen && (
                <motion.div
                  initial={{ opacity: 0, y: 8, scale: 0.96 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: 8, scale: 0.96 }}
                  transition={{ duration: 0.15 }}
                  className="absolute right-0 top-full mt-2 w-80 bg-white dark:bg-[#1e293b] border border-slate-200 dark:border-slate-700 rounded-2xl shadow-2xl z-50 overflow-hidden"
                >
                  {/* Dropdown Header */}
                  <div className="p-3.5 border-b border-slate-100 dark:border-slate-800 bg-rose-50/50 dark:bg-rose-950/20 flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <div className="p-1.5 rounded-lg bg-rose-500 text-white shadow-sm shadow-rose-500/30">
                        <UserX className="w-3.5 h-3.5" />
                      </div>
                      <div>
                        <h4 className="text-xs font-bold text-slate-900 dark:text-zinc-100"><LocalizedText text={"Dropped Clients"} /></h4>
                        <p className="text-[10px] text-slate-500 dark:text-zinc-400">{droppedCount} discontinued accounts</p>
                      </div>
                    </div>
                    <Link
                      href="/dropped-clients"
                      onClick={() => setIsDroppedDropdownOpen(false)}
                      className="text-[10px] font-bold text-rose-600 dark:text-rose-400 hover:underline flex items-center gap-0.5"
                    >
                      Retention Hub →
                    </Link>
                  </div>

                  {/* Quick Dropdown Actions */}
                  <div className="p-2 border-b border-slate-100 dark:border-slate-800 flex gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        setFilter("Dropped");
                        setPage(1);
                        setIsDroppedDropdownOpen(false);
                      }}
                      className={cn(
                        "flex-1 py-1.5 px-2 rounded-lg text-[11px] font-bold text-center transition-all",
                        filter === "Dropped"
                          ? "bg-rose-600 text-white shadow-sm"
                          : "bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-200"
                      )}
                    >
                      {filter === "Dropped" ? "✓ Viewing Dropped" : "Filter Table"}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setDropClientTarget({ id: 0, companyName: "" });
                        setIsDropModalOpen(true);
                        setIsDroppedDropdownOpen(false);
                      }}
                      className="flex-1 py-1.5 px-2 rounded-lg text-[11px] font-bold bg-rose-50 hover:bg-rose-100 text-rose-700 dark:bg-rose-950/40 dark:text-rose-300 transition-all text-center flex items-center justify-center gap-1 cursor-pointer"
                    >
                      <Plus className="w-3 h-3" /> Record Drop
                    </button>
                  </div>

                  {/* Dropped Clients Preview List */}
                  <div className="max-h-60 overflow-y-auto divide-y divide-slate-100 dark:divide-slate-800">
                    {droppedClients.length === 0 ? (
                      <div className="p-6 text-center text-xs text-slate-400">
                        <UserX className="w-6 h-6 mx-auto mb-2 opacity-40 text-rose-400" />
                        No dropped clients recorded yet
                      </div>
                    ) : (
                      droppedClients.slice(0, 5).map((dc) => (
                        <div
                          key={dc.id}
                          onClick={() => {
                            setIsDroppedDropdownOpen(false);
                            if (dc.client_id) {
                              router.push(`/admin/clients/${dc.client_id}`);
                            } else {
                              router.push("/dropped-clients");
                            }
                          }}
                          className="p-3 hover:bg-slate-50 dark:hover:bg-slate-800/60 cursor-pointer transition-colors"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-xs font-bold text-slate-800 dark:text-zinc-200 truncate">
                              {dc.company_name}
                            </span>
                            {dc.reason_category && (
                              <span className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-rose-100 dark:bg-rose-900/40 text-rose-700 dark:text-rose-300 shrink-0">
                                {dc.reason_category}
                              </span>
                            )}
                          </div>
                          {dc.reason && (
                            <p className="text-[10px] text-slate-500 dark:text-zinc-400 line-clamp-1 mt-0.5">
                              {dc.reason}
                            </p>
                          )}
                          <div className="flex items-center justify-between text-[9px] text-slate-400 mt-1">
                            {dc.last_revenue > 0 ? (
                              <span>${Number(dc.last_revenue).toLocaleString()} lost rev</span>
                            ) : (
                              <span>—</span>
                            )}
                            {dc.reactivation_potential && (
                              <span className="font-semibold text-slate-500">
                                {dc.reactivation_potential} Reactivation
                              </span>
                            )}
                          </div>
                        </div>
                      ))
                    )}
                  </div>

                  {/* Dropdown Footer */}
                  {droppedClients.length > 5 && (
                    <div className="p-2 border-t border-slate-100 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/30 text-center">
                      <Link
                        href="/dropped-clients"
                        onClick={() => setIsDroppedDropdownOpen(false)}
                        className="text-[11px] font-bold text-slate-600 dark:text-slate-300 hover:text-rose-600 transition-colors"
                      >
                        See all {droppedCount} dropped clients →
                      </Link>
                    </div>
                  )}
                </motion.div>
              )}
            </AnimatePresence>
          </div>
          )}
        </div>
      </div>

      <div className="w-full flex flex-1 overflow-hidden">
        {/* Main Content Area */}
        <div className="w-full flex-1 overflow-auto bg-white dark:bg-[#1e293b]">
          {loading && clients.length === 0 ? (
            <div className="flex items-center justify-center h-64">
              <Loader2 className="animate-spin w-8 h-8 text-blue-600" />
            </div>
          ) : viewMode === 'kanban' ? (
            <div className="flex gap-4 p-6 overflow-x-auto h-full items-start">
              {CLIENT_STAGES.map(stage => {
                const colClients = filteredClients.filter(c => (c.status || "Product Demo Scheduled") === stage);
                return (
                  <div
                    key={stage}
                    onDragOver={e => e.preventDefault()}
                    onDrop={e => {
                      e.preventDefault();
                      const draggedId = e.dataTransfer.getData("clientId");
                      if (draggedId) {
                        handleStatusChange(Number(draggedId), stage);
                      }
                    }}
                    className="w-80 shrink-0 flex flex-col bg-slate-50 dark:bg-[#111111] border border-slate-200 dark:border-[#222222] rounded-2xl max-h-full transition-all hover:border-blue-400/50"
                  >
                    <div className="p-4 font-bold text-slate-800 dark:text-white flex items-center justify-between border-b border-slate-200 dark:border-[#222222]">
                      <div className="flex items-center gap-2">
                        <div className="w-2 h-2 rounded-full bg-blue-500" />
                        <span className="text-xs font-bold">{stage}</span>
                      </div>
                      <span className="px-2.5 py-1 rounded-full bg-slate-200 dark:bg-[#222222] text-xs text-slate-600 dark:text-[#a3a3a3]">{colClients.length}</span>
                    </div>
                    <div className="p-3 flex-1 overflow-y-auto space-y-3 min-h-[220px]">
                      {colClients.map(client => (
                        <ContextMenu
                          key={client.id}
                          onCtrlClick={() => window.open(`/admin/clients/${client.id}`, '_blank')}
                          actions={[
                            { label: 'Open in New Tab', icon: <ExternalLink className="w-4 h-4" />, onClick: () => window.open(`/admin/clients/${client.id}`, '_blank') },
                            { label: 'Open Client', icon: <ChevronRight className="w-4 h-4" />, onClick: () => router.push(`/admin/clients/${client.id}`) },
                            { label: 'Create Proposal', icon: <FileText className="w-4 h-4 text-blue-500" />, onClick: () => router.push(`/proposals?new=true&client_id=${client.id}`) },
                            {
                              label: 'Add Follow-up',
                              icon: <CalendarClock className="w-4 h-4 text-amber-500" />,
                              onClick: () => setFollowUpTarget({
                                type: 'client',
                                id: client.id,
                                name: client.companyName || client.projectName || client.email || 'Client',
                                email: client.email,
                                salespersonName: client.assignedEmployeeName
                              })
                            },
                            ...(isAdmin ? [
                              { label: 'Reassign Salesperson', icon: <UserCheck className="w-4 h-4 text-violet-500" />, onClick: () => setReassignClient(client) },
                            ] : []),
                            { label: 'AI Call Pitch', icon: <Phone className="w-4 h-4" />, onClick: () => handleSimulateCall(client.id) },
                            { label: 'Mark as Dropped', icon: <UserX className="w-4 h-4 text-rose-500" />, onClick: () => { setDropClientTarget(client); setIsDropModalOpen(true); } },
                            ...(isAdmin ? [
                              { label: 'Delete Client', icon: <XCircle className="w-4 h-4" />, danger: true, onClick: () => handleDeleteClient(client.id) },
                            ] : []),
                          ]}
                        >
                          <motion.div
                            layoutId={`client-${client.id}`}
                            draggable={true}
                            onDragStartCapture={(e: React.DragEvent<HTMLDivElement>) => {
                              e.dataTransfer.setData("clientId", String(client.id));
                            }}
                            onClick={() => router.push(`/admin/clients/${client.id}`)}
                            className="p-4 bg-white dark:bg-[#000000] rounded-xl shadow-sm border border-slate-200 dark:border-[#222222] cursor-grab active:cursor-grabbing hover:border-blue-500 dark:hover:border-white transition-colors group"
                          >
                            <div className="font-semibold text-slate-900 dark:text-white text-sm">{client.companyName || client.projectName || client.email || 'Unnamed Client'}</div>
                            {client.website && <div className="text-[12px] text-slate-500 mt-1 line-clamp-1">{client.website}</div>}
                            {client.email && <div className="text-[11px] text-slate-400 mt-2 flex items-center gap-1"><Mail className="w-3 h-3"/>{client.email}</div>}

                            {/* Quick stage selector on card */}
                            <div className="mt-2.5 flex items-center justify-between gap-2" onClick={e => e.stopPropagation()}>
                              <select
                                value={client.status || "Product Demo Scheduled"}
                                onChange={e => handleStatusChange(client.id, e.target.value)}
                                className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded border cursor-pointer focus:outline-none ${CLIENT_STATUS_STYLE[client.status] || "bg-blue-500/10 text-blue-600 border-blue-500/20"}`}
                              >
                                {CLIENT_STAGES.map(st => (
                                  <option key={st} value={st} className="bg-white dark:bg-slate-900 text-slate-800 dark:text-zinc-100">{st}</option>
                                ))}
                              </select>
                            </div>

                            <div className="flex items-center justify-between mt-3 pt-2 border-t border-slate-100 dark:border-zinc-800">
                              <span className="text-[11px] font-semibold text-slate-600 dark:text-zinc-400 flex items-center gap-1 truncate max-w-[170px]">
                                <UserCheck className="w-3 h-3 text-violet-500 shrink-0" />
                                <span className="truncate">{client.assignedEmployeeName || 'Unassigned'}</span>
                              </span>
                              <button
                                type="button"
                                onClick={(e) => { e.stopPropagation(); setReassignClient(client); }}
                                className="text-[10px] font-bold text-violet-600 dark:text-violet-400 hover:underline px-1.5 py-0.5 rounded bg-violet-50 dark:bg-violet-950/40 shrink-0"
                              >
                                Reassign
                              </button>
                            </div>
                          </motion.div>
                        </ContextMenu>
                      ))}
                      {colClients.length === 0 && <div className="p-4 text-center text-sm text-slate-400 border-2 border-dashed border-slate-200 dark:border-[#222222] rounded-xl">No clients</div>}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : viewMode === 'graph' ? (
            <div className="p-8 h-full flex flex-col">
              <div className="flex items-center justify-between mb-6">
                <div className="flex bg-slate-100 dark:bg-[#1a1a1a] p-1 rounded-xl">
                  <button onClick={() => setGraphType('status')} className={`px-4 py-2 text-sm font-bold rounded-lg transition-all ${graphType === 'status' ? 'bg-white dark:bg-[#222222] text-blue-600 dark:text-blue-400 shadow-sm' : 'text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'}`}>By Status</button>
                  <button onClick={() => setGraphType('source')} className={`px-4 py-2 text-sm font-bold rounded-lg transition-all ${graphType === 'source' ? 'bg-white dark:bg-[#222222] text-amber-600 dark:text-amber-400 shadow-sm' : 'text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'}`}>By Source</button>
                  <button onClick={() => setGraphType('industry')} className={`px-4 py-2 text-sm font-bold rounded-lg transition-all ${graphType === 'industry' ? 'bg-white dark:bg-[#222222] text-purple-600 dark:text-purple-400 shadow-sm' : 'text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'}`}>By Industry</button>
                </div>
              </div>
              <div className="bg-white dark:bg-[#111111] p-6 rounded-2xl shadow-sm border border-slate-200 dark:border-[#222222] flex-1 min-h-0 flex flex-col">
                <h3 className="text-lg font-bold mb-6 text-slate-900 dark:text-white">
                  {graphType === 'status' ? 'Clients by Status' : graphType === 'source' ? 'Clients by Lead Source' : 'Clients by Industry'}
                </h3>
                <div className="flex-1 min-h-[400px]">
                  <ResponsiveContainer width="100%" height="100%">
                    {graphType === 'status' ? (
                      <BarChart data={statuses.map(s => ({ name: s.name, count: filteredClients.filter(c => c.status === s.name).length }))} margin={{ top: 20, right: 30, left: 20, bottom: 5 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#222" vertical={false} />
                        <XAxis dataKey="name" stroke="#888" fontSize={12} tickLine={false} axisLine={false} />
                        <YAxis stroke="#888" fontSize={12} tickLine={false} axisLine={false} allowDecimals={false} />
                        <Tooltip cursor={{fill: 'rgba(255,255,255,0.05)'}} contentStyle={{backgroundColor: '#000', borderColor: '#222', color: '#fff'}} />
                        <Bar dataKey="count" fill="currentColor" className="fill-blue-500 dark:fill-white" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    ) : graphType === 'source' ? (
                      <BarChart data={Array.from(new Set(filteredClients.map(c => c.lead_source || 'Unknown'))).map(source => ({ name: source, count: filteredClients.filter(c => (c.lead_source || 'Unknown') === source).length }))} margin={{ top: 20, right: 30, left: 20, bottom: 5 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#222" vertical={false} />
                        <XAxis dataKey="name" stroke="#888" fontSize={12} tickLine={false} axisLine={false} />
                        <YAxis stroke="#888" fontSize={12} tickLine={false} axisLine={false} allowDecimals={false} />
                        <Tooltip cursor={{fill: 'rgba(255,255,255,0.05)'}} contentStyle={{backgroundColor: '#000', borderColor: '#222', color: '#fff'}} />
                        <Bar dataKey="count" fill="currentColor" className="fill-amber-500 dark:fill-amber-400" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    ) : (
                      <BarChart data={Array.from(new Set(filteredClients.map(c => c.industry || 'Unknown'))).map(ind => ({ name: ind, count: filteredClients.filter(c => (c.industry || 'Unknown') === ind).length }))} margin={{ top: 20, right: 30, left: 20, bottom: 5 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#222" vertical={false} />
                        <XAxis dataKey="name" stroke="#888" fontSize={12} tickLine={false} axisLine={false} />
                        <YAxis stroke="#888" fontSize={12} tickLine={false} axisLine={false} allowDecimals={false} />
                        <Tooltip cursor={{fill: 'rgba(255,255,255,0.05)'}} contentStyle={{backgroundColor: '#000', borderColor: '#222', color: '#fff'}} />
                        <Bar dataKey="count" fill="currentColor" className="fill-purple-500 dark:fill-purple-400" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    )}
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          ) : viewMode === 'pivot' ? (
            <div className="p-6 h-full overflow-auto">
              <table className="w-full text-left border-collapse bg-white dark:bg-[#111111] border border-slate-200 dark:border-[#222222] rounded-2xl overflow-hidden shadow-sm">
                <thead>
                  <tr className="bg-slate-50 dark:bg-[#000000] border-b border-slate-200 dark:border-[#222222] text-xs uppercase tracking-wider text-slate-500 dark:text-[#a3a3a3]">
                    <th className="p-4 font-semibold">Assignee \ Status</th>
                    {statuses.map(s => <th key={s.id} className="p-4 font-semibold text-center">{s.name}</th>)}
                    <th className="p-4 font-bold text-center border-l border-slate-200 dark:border-[#222222]">Total</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-[#222222]">
                  {Array.from(new Set(filteredClients.map(c => c.assignedEmployeeName || 'Unassigned'))).map(assignee => {
                    const assigneeClients = filteredClients.filter(c => (c.assignedEmployeeName || 'Unassigned') === assignee);
                    return (
                      <tr key={assignee} className="hover:bg-slate-50 dark:hover:bg-[#0a0a0a]">
                        <td className="p-4 font-medium text-slate-900 dark:text-white">{assignee}</td>
                        {statuses.map(s => <td key={s.id} className="p-4 text-center text-slate-600 dark:text-[#a3a3a3]">{assigneeClients.filter(c => c.status === s.name).length || '-'}</td>)}
                        <td className="p-4 text-center font-bold text-slate-900 dark:text-white border-l border-slate-200 dark:border-[#222222]">{assigneeClients.length}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          ) : viewMode === 'map' ? (
            <div className="p-6 h-[700px]">
              <ClientMapView clients={filteredClients} statuses={statuses} />
            </div>
          ) : (
            <div className="p-3 space-y-2">
              {/* Desktop Header */}
              <div className="hidden md:grid grid-cols-12 gap-3 px-3 py-1.5 text-[11px] font-semibold text-slate-400 dark:text-zinc-500 uppercase tracking-wider">
                <div className="col-span-4"><LocalizedText text={"Client"} /></div>
                <div className="col-span-2"><LocalizedText text={"Status"} /></div>
                <div className="col-span-2"><LocalizedText text={"Salesperson"} /></div>
                <div className="col-span-2">Website & Activity</div>
                <div className="col-span-2 text-right"><LocalizedText text={"Actions"} /></div>
              </div>

              <AnimatePresence>
                {filteredClients.map((client, idx) => (
                  <motion.div
                    key={client.id}
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: idx * 0.015 }}
                    onClick={() => router.push(`/admin/clients/${client.id}`)}
                    className="bg-white dark:bg-zinc-900 border border-slate-200/90 dark:border-white/10 rounded-xl p-3 md:py-2.5 md:px-3 shadow-2xs hover:shadow-xs hover:border-blue-500/60 dark:hover:border-blue-500/50 transition-all duration-150 group cursor-pointer"
                  >
                    <div className="grid grid-cols-1 md:grid-cols-12 gap-2 md:gap-3 items-center">
                      {/* Client Info */}
                      <div className="col-span-4 flex items-center gap-2.5 min-w-0">
                        <div className="w-8 h-8 rounded-lg bg-blue-50 dark:bg-blue-950/40 border border-blue-200/60 dark:border-blue-800/40 text-blue-700 dark:text-blue-300 flex items-center justify-center text-xs font-bold shrink-0">
                          {(client.companyName || client.projectName || client.email || 'C').charAt(0).toUpperCase()}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="font-semibold text-slate-900 dark:text-white text-[13px] leading-tight truncate group-hover:text-blue-600 dark:group-hover:text-blue-400 transition-colors">
                            {client.companyName || client.projectName || client.email || 'Unnamed Client'}
                          </div>
                          {client.email && (
                            <div className="text-[11px] text-slate-500 dark:text-zinc-400 flex items-center gap-1 truncate mt-0.5">
                              <Mail className="w-2.5 h-2.5 shrink-0" />
                              <span className="truncate">{client.email}</span>
                            </div>
                          )}
                        </div>
                      </div>

                      {/* Status */}
                      <div className="col-span-2 flex items-center" onClick={e => e.stopPropagation()}>
                        <select
                          value={client.status || "Product Demo Scheduled"}
                          onChange={e => handleStatusChange(client.id, e.target.value)}
                          className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-bold uppercase tracking-wide border cursor-pointer focus:outline-none transition-all shadow-xs ${CLIENT_STATUS_STYLE[client.status] || "bg-blue-500/10 text-blue-600 border-blue-500/20"}`}
                          title="Change client stage"
                        >
                          {CLIENT_STAGES.map(st => (
                            <option key={st} value={st} className="bg-white dark:bg-slate-900 text-slate-800 dark:text-zinc-100 font-semibold">
                              {st}
                            </option>
                          ))}
                        </select>
                      </div>

                      {/* Salesperson */}
                      <div className="col-span-2 flex items-center" onClick={e => e.stopPropagation()}>
                        {isAdmin ? (
                          <div className="flex items-center gap-1">
                            <select
                              value={client.assignedEmployeeId || ""}
                              onChange={async (e) => {
                                const empId = e.target.value ? Number(e.target.value) : null;
                                const empName = employees.find(emp => emp.id === empId)?.name || undefined;
                                setClients(prev => prev.map(c => c.id === client.id ? { ...c, assignedEmployeeId: empId, assignedEmployeeName: empName } : c));
                                try {
                                  await fetch(`${API_BASE_URL}/clients/${client.id}`, {
                                    method: "PATCH",
                                    headers: { "Content-Type": "application/json" },
                                    body: JSON.stringify({ assignedEmployeeId: empId, employee_id: empId }),
                                  });
                                } catch (err) {
                                  fetchClients();
                                }
                              }}
                              className="text-[11px] font-medium bg-slate-50 dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 rounded-md px-1.5 py-0.5 text-slate-800 dark:text-zinc-200 focus:outline-none focus:ring-1 focus:ring-indigo-500 cursor-pointer max-w-[125px]"
                              title="Assign Salesperson"
                            >
                              <option value=""><LocalizedText text={"Unassigned"} /></option>
                              {employees.map(emp => (
                                <option key={emp.id} value={emp.id}>{emp.name}</option>
                              ))}
                            </select>
                            <button
                              type="button"
                              onClick={() => setReassignClient(client)}
                              title="View reassignment audit history"
                              className="p-1 rounded hover:bg-violet-100 dark:hover:bg-violet-900/30 text-violet-500 transition-colors"
                            >
                              <UserCheck className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        ) : (
                          <div className="flex items-center gap-1.5 py-0.5">
                            <div className="w-5 h-5 rounded-full bg-indigo-100 dark:bg-indigo-900/40 text-indigo-700 dark:text-indigo-300 flex items-center justify-center text-[10px] font-bold shrink-0">
                              {(client.assignedEmployeeName || 'U').charAt(0).toUpperCase()}
                            </div>
                            <span className="text-[12px] font-medium text-slate-700 dark:text-zinc-300 truncate max-w-[120px]">
                              {client.assignedEmployeeName || 'Unassigned'}
                            </span>
                          </div>
                        )}
                      </div>

                      {/* Website & Last Activity */}
                      <div className="col-span-2 flex flex-col justify-center text-[11px] leading-tight text-slate-500 dark:text-zinc-400 min-w-0">
                        <span className="truncate font-medium text-slate-700 dark:text-zinc-300">
                          {client.website || client.websiteUrl ? (client.website || client.websiteUrl || '').replace(/^https?:\/\//, '') : '—'}
                        </span>
                        <span className="text-[10px] text-slate-400 dark:text-zinc-500 mt-0.5">
                          {client.lastActivity ? `Act: ${client.lastActivity}` : 'No recent activity'}
                        </span>
                      </div>

                      {/* Actions */}
                      <div className="col-span-2 flex items-center justify-end gap-1">
                        <button
                          onClick={(e) => { e.stopPropagation(); setExpandedRowId(p => p === client.id ? null : client.id); }}
                          title="Quick Actions"
                          className="p-1 rounded-md hover:bg-slate-100 dark:hover:bg-zinc-800 text-slate-400 hover:text-slate-600 dark:hover:text-zinc-200 transition-colors"
                        >
                          <ChevronRight className={cn("w-3.5 h-3.5 transition-transform", expandedRowId === client.id && "rotate-90")} />
                        </button>
                        <button
                          type="button"
                          onClick={(e) => handleManualAnalyzeClient(client.id, e)}
                          title="Run 360° AI Analysis"
                          className="p-1 rounded-md hover:bg-purple-50 dark:hover:bg-purple-900/30 text-slate-400 hover:text-purple-600 transition-colors"
                        >
                          {analyzingClientId === client.id ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin text-purple-600" />
                          ) : (
                            <Sparkles className="w-3.5 h-3.5" />
                          )}
                        </button>
                        <Link
                          href={`/proposals?new=true&client_id=${client.id}`}
                          onClick={e => e.stopPropagation()}
                          title="Create Proposal"
                          className="p-1 rounded-md hover:bg-blue-50 dark:hover:bg-blue-900/30 text-slate-400 hover:text-blue-600 transition-colors"
                        >
                          <FileText className="w-3.5 h-3.5" />
                        </Link>
                        <Link
                          href={`/meetings?new=true&client_id=${client.id}&title=${encodeURIComponent(`Meeting with ${client.companyName || client.projectName || client.email}`)}`}
                          onClick={e => e.stopPropagation()}
                          title="Schedule Meeting"
                          className="p-1 rounded-md hover:bg-indigo-50 dark:hover:bg-indigo-900/30 text-slate-400 hover:text-indigo-600 transition-colors"
                        >
                          <Calendar className="w-3.5 h-3.5" />
                        </Link>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            setFollowUpTarget({
                              type: 'client',
                              id: client.id,
                              name: client.companyName || client.projectName || client.email || 'Client',
                              email: client.email,
                              salespersonName: client.assignedEmployeeName
                            });
                          }}
                          title="Add Follow-up"
                          className="p-1 rounded-md hover:bg-amber-50 dark:hover:bg-amber-900/30 text-slate-400 hover:text-amber-600 transition-colors"
                        >
                          <CalendarClock className="w-3.5 h-3.5" />
                        </button>
                        {isAdmin && (
                          <button
                            onClick={(e) => { e.stopPropagation(); setReassignClient(client); }}
                            title="Reassign Salesperson"
                            className="p-1 rounded-md hover:bg-violet-50 dark:hover:bg-violet-900/30 text-slate-400 hover:text-violet-600 transition-colors"
                          >
                            <UserCheck className="w-3.5 h-3.5" />
                          </button>
                        )}
                        <button
                          disabled={actionLoading[client.id] === 'call'}
                          onClick={(e) => { e.stopPropagation(); handleSimulateCall(client.id); }}
                          title="AI Call Pitch"
                          className="p-1 rounded-md hover:bg-green-50 dark:hover:bg-green-900/30 text-slate-400 hover:text-green-600 transition-colors disabled:opacity-50"
                        >
                          {actionLoading[client.id] === 'call' ? <Loader2 className="w-3.5 h-3.5 animate-spin text-green-500" /> : <Phone className="w-3.5 h-3.5" />}
                        </button>
                        <button
                          onClick={(e) => { e.stopPropagation(); setDropClientTarget(client); setIsDropModalOpen(true); }}
                          title="Mark as Dropped"
                          className="p-1 rounded-md hover:bg-rose-50 dark:hover:bg-rose-900/30 text-slate-400 hover:text-rose-600 transition-colors"
                        >
                          <UserX className="w-3.5 h-3.5" />
                        </button>
                        <button
                          onClick={(e) => { e.stopPropagation(); window.open(`/admin/clients/${client.id}`, '_blank'); }}
                          title="Open in New Tab"
                          className="p-1 rounded-md hover:bg-blue-50 dark:hover:bg-blue-900/30 text-slate-400 hover:text-blue-600 transition-colors"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                        </button>
                        {isAdmin && (
                          <button
                            onClick={(e) => { e.stopPropagation(); handleDeleteClient(client.id); }}
                            title="Delete Client"
                            className="p-1 rounded-md hover:bg-red-50 dark:hover:bg-red-900/30 text-slate-400 hover:text-red-500 transition-colors"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </div>

                    {/* Expandable Quick Actions Drawer */}
                    <AnimatePresence>
                      {expandedRowId === client.id && (
                        <motion.div
                          initial={{ opacity: 0, height: 0 }}
                          animate={{ opacity: 1, height: 'auto' }}
                          exit={{ opacity: 0, height: 0 }}
                          className="pt-2.5 mt-2.5 border-t border-slate-100 dark:border-white/5 flex items-center gap-2 flex-wrap"
                          onClick={e => e.stopPropagation()}
                        >
                          <Link
                            href={`/proposals?new=true&client_id=${client.id}`}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold transition-colors shadow-2xs"
                          >
                            <FileText className="w-3.5 h-3.5" />
                            <LocalizedText text={"Create Proposal"} /> </Link>
                          <button
                            onClick={() => setFollowUpTarget({
                              type: 'client',
                              id: client.id,
                              name: client.companyName || client.projectName || client.email || 'Client',
                              email: client.email,
                              salespersonName: client.assignedEmployeeName
                            })}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-800 text-amber-700 dark:text-amber-300 text-xs font-semibold hover:bg-amber-100 dark:hover:bg-amber-900/40 transition-colors shadow-2xs"
                          >
                            <CalendarClock className="w-3.5 h-3.5 text-amber-500" />
                            Add Follow-up
                          </button>
                          <button
                            onClick={() => setReassignClient(client)}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-violet-50 dark:bg-violet-900/20 border border-violet-200 dark:border-violet-800 text-violet-700 dark:text-violet-300 text-xs font-semibold hover:bg-violet-100 dark:hover:bg-violet-900/40 transition-colors shadow-2xs"
                          >
                            <UserCheck className="w-3.5 h-3.5 text-violet-500" />
                            Reassign Salesperson
                          </button>
                          <button
                            onClick={() => handleQuickAction(client.id, 'analyse')}
                            disabled={!!actionLoading[client.id]}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 text-slate-700 dark:text-zinc-200 text-xs font-semibold hover:bg-slate-50 dark:hover:bg-zinc-700 transition-colors shadow-2xs"
                          >
                            {actionLoading[client.id] === 'analyse' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Activity className="w-3.5 h-3.5 text-slate-500" />}
                            Analyse Client
                          </button>
                          <button
                            onClick={() => handleQuickAction(client.id, 'extract')}
                            disabled={!!actionLoading[client.id]}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 text-slate-700 dark:text-zinc-200 text-xs font-semibold hover:bg-slate-50 dark:hover:bg-zinc-700 transition-colors shadow-2xs"
                          >
                            {actionLoading[client.id] === 'extract' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Globe className="w-3.5 h-3.5 text-slate-500" />}
                            Extract Services
                          </button>
                          <button
                            onClick={() => handleQuickAction(client.id, 'email')}
                            disabled={!!actionLoading[client.id]}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 text-blue-700 dark:text-blue-400 text-xs font-semibold hover:bg-blue-100 dark:hover:bg-blue-900/40 transition-colors shadow-2xs"
                          >
                            {actionLoading[client.id] === 'email' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Mail className="w-3.5 h-3.5 text-blue-500" />}
                            Email Outbound
                          </button>
                          <button
                            onClick={() => handleQuickAction(client.id, 'opportunity')}
                            disabled={!!actionLoading[client.id]}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white dark:bg-zinc-800 border border-slate-200 dark:border-zinc-700 text-slate-700 dark:text-zinc-200 text-xs font-semibold hover:bg-slate-50 dark:hover:bg-zinc-700 transition-colors ml-auto shadow-2xs"
                          >
                            <Briefcase className="w-3.5 h-3.5 text-slate-500" />
                            View Opportunity
                          </button>
                        </motion.div>
                      )}
                    </AnimatePresence>
                  </motion.div>
                ))}
              </AnimatePresence>
            </div>
          )}
          {/* Pagination Controls */}
          {viewMode === 'list' && totalCount > perPage && (
            <div className="px-6 py-4 flex items-center justify-between border-t border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-900/50">
              <span className="text-sm text-slate-500 dark:text-slate-400 font-medium">
                <LocalizedText text={"Showing"} /> {(page - 1) * perPage + 1} <LocalizedText text={"to"} /> {Math.min(page * perPage, totalCount)} <LocalizedText text={"of"} /> {totalCount} <LocalizedText text={"clients"} /> </span>
              <div className="flex gap-2">
                <button
                  onClick={() => setPage(p => Math.max(1, p - 1))}
                  disabled={page === 1}
                  className="px-4 py-2 text-sm font-semibold bg-white dark:bg-[#0f172a] border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 rounded-xl disabled:opacity-50 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors shadow-sm flex items-center gap-2"
                >
                  <ChevronLeft className="w-4 h-4" /> <LocalizedText text={"Previous"} /> </button>
                <button
                  onClick={() => setPage(p => p + 1)}
                  disabled={page * perPage >= totalCount}
                  className="px-4 py-2 text-sm font-semibold bg-white dark:bg-[#0f172a] border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 rounded-xl disabled:opacity-50 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors shadow-sm flex items-center gap-2"
                >
                  <LocalizedText text={"Next"} /> <ChevronRight className="w-4 h-4" />
                </button>
              </div>
            </div>
          )}
          {viewMode !== 'kanban' && viewMode !== 'graph' && viewMode !== 'pivot' && viewMode !== 'map' && filteredClients.length === 0 && (
            <div className="flex flex-col items-center justify-center h-64 text-center">
              <div className="w-16 h-16 rounded-2xl bg-slate-50 dark:bg-slate-800 flex items-center justify-center mb-4">
                <Building2 className="w-8 h-8 text-slate-400" />
              </div>
              <h3 className="text-lg font-semibold text-slate-900 dark:text-white"><LocalizedText text={"No clients found"} /></h3>
              <p className="text-sm text-slate-500 dark:text-slate-400 mt-1 max-w-sm">Try adjusting filters or click "Add Client" to get started.</p>
            </div>
          )}
        </div>
      </div>
      {/* OCR Scanner with Live Camera & Photo Upload */}
      <OCRScannerModal
        isOpen={isOCRModalOpen}
        onClose={() => setIsOCRModalOpen(false)}
        onExtracted={handleOCRExtracted}
        targetEntity="client"
      />

      <AnimatePresence>
        {isModalOpen && (
          <motion.div
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="fixed inset-0 bg-slate-900/40 backdrop-blur-md flex items-center justify-center z-50 p-3 sm:p-4"
          >
            <motion.div
               initial={{ scale: 0.95, y: 20 }} animate={{ scale: 1, y: 0 }} exit={{ scale: 0.95, y: 20 }}
               className="bg-white dark:bg-zinc-900/90 backdrop-blur-2xl rounded-3xl border border-white/20 dark:border-white/10 shadow-2xl w-full max-w-2xl max-h-[92vh] overflow-hidden flex flex-col"
            >
              <div className="p-4 sm:p-6 border-b border-slate-100 dark:border-zinc-800 flex justify-between items-center bg-white dark:bg-zinc-900/50">
                <h2 className="text-xl sm:text-2xl font-black text-slate-800 dark:text-zinc-100 tracking-tight">{language === 'es' ? 'Agregar Nuevo Cliente' : 'Add New Client'}</h2>
                <button onClick={() => { setClientCustomFields([]); setIsModalOpen(false); }} className="w-9 h-9 sm:w-10 sm:h-10 bg-white dark:bg-zinc-900 shadow-sm rounded-full flex items-center justify-center text-slate-400 hover:text-slate-800 dark:text-zinc-100 transition-colors">&times;</button>
              </div>
              <div className="overflow-y-auto p-4 sm:p-8 custom-scrollbar">
                <form onSubmit={handleAddClient} className="space-y-4 sm:space-y-6">
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 sm:gap-6">
                    <div className="space-y-2">
                      <label className="text-[10px] font-black text-slate-700 dark:text-zinc-200 uppercase tracking-widest pl-1">{language === 'es' ? 'Nombre de Empresa' : 'Company Name'}</label>
                      <input required className="w-full px-5 py-3 bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 rounded-2xl outline-none focus:ring-2 focus:ring-zinc-500/20 focus:border-zinc-500 transition-all shadow-sm font-medium" value={formData.companyName} onChange={e => setFormData({...formData, companyName: e.target.value})} />
                    </div>
                    <div className="space-y-2">
                      <label className="text-[10px] font-black text-slate-700 dark:text-zinc-200 uppercase tracking-widest pl-1">{language === 'es' ? 'URL del Sitio Web' : 'Website URL'}</label>
                      <div className="flex gap-2">
                        <input required className="w-full px-5 py-3 bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 rounded-2xl outline-none focus:ring-2 focus:ring-zinc-500/20 focus:border-zinc-500 transition-all shadow-sm font-medium" value={formData.websiteUrl} onChange={e => setFormData({...formData, websiteUrl: e.target.value})} />
                        <button type="button" onClick={handleAutofill} disabled={isAutofilling} className="px-4 py-3 bg-zinc-50 text-zinc-600 rounded-2xl font-bold border border-zinc-100 hover:bg-zinc-100 transition-all shadow-sm flex items-center justify-center min-w-[120px] whitespace-nowrap">
                          {isAutofilling ? <Loader2 className="w-5 h-5 animate-spin" /> : <>🪄 Autofill</>}
                        </button>
                      </div>
                    </div>
                    <div className="space-y-2">
                      <label className="text-[10px] font-black text-slate-700 dark:text-zinc-200 uppercase tracking-widest pl-1"><LocalizedText text={"Email"} /></label>
                      <input required type="email" className="w-full px-5 py-3 bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 rounded-2xl outline-none focus:ring-2 focus:ring-zinc-500/20 focus:border-zinc-500 transition-all shadow-sm font-medium" value={formData.email} onChange={e => setFormData({...formData, email: e.target.value})} />
                    </div>
                    <div className="space-y-2">
                      <label className="text-[10px] font-black text-slate-700 dark:text-zinc-200 uppercase tracking-widest pl-1">{language === 'es' ? 'Nombre del Proyecto' : 'Project Name'}</label>
                      <input className="w-full px-5 py-3 bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 rounded-2xl outline-none focus:ring-2 focus:ring-zinc-500/20 focus:border-zinc-500 transition-all shadow-sm font-medium" value={formData.projectName} onChange={e => setFormData({...formData, projectName: e.target.value})} />
                    </div>
                    <div className="space-y-2">
                      <label className="text-[10px] font-black text-slate-700 dark:text-zinc-200 uppercase tracking-widest pl-1">{language === 'es' ? 'Nombre GMB' : 'GMB Name'}</label>
                      <input className="w-full px-5 py-3 bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 rounded-2xl outline-none focus:ring-2 focus:ring-zinc-500/20 focus:border-zinc-500 transition-all shadow-sm font-medium" value={formData.gmbName} onChange={e => setFormData({...formData, gmbName: e.target.value})} />
                    </div>
                    <div className="space-y-2">
                      <label className="text-[10px] font-black text-slate-700 dark:text-zinc-200 uppercase tracking-widest pl-1">{language === 'es' ? 'Estrategia SEO' : 'SEO Strategy'}</label>
                      <input className="w-full px-5 py-3 bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 rounded-2xl outline-none focus:ring-2 focus:ring-zinc-500/20 focus:border-zinc-500 transition-all shadow-sm font-medium" value={formData.seoStrategy} onChange={e => setFormData({...formData, seoStrategy: e.target.value})} />
                    </div>
                  </div>
                  <div className="space-y-2">
                    <label className="text-[10px] font-black text-slate-700 dark:text-zinc-200 uppercase tracking-widest pl-1">{language === 'es' ? 'Lema' : 'Tagline'}</label>
                    <input className="w-full px-5 py-3 bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 rounded-2xl outline-none focus:ring-2 focus:ring-zinc-500/20 focus:border-zinc-500 transition-all shadow-sm font-medium" value={formData.tagline} onChange={e => setFormData({...formData, tagline: e.target.value})} />
                  </div>
                  <div className="space-y-2">
                    <label className="text-[10px] font-black text-slate-700 dark:text-zinc-200 uppercase tracking-widest pl-1">{language === 'es' ? 'Palabras Clave Objetivo (separadas por coma)' : 'Target Keywords (comma separated)'}</label>
                    <textarea className="w-full px-5 py-3 bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 rounded-2xl outline-none focus:ring-2 focus:ring-zinc-500/20 focus:border-zinc-500 transition-all shadow-sm font-medium min-h-[100px]" value={formData.targetKeywords} onChange={e => setFormData({...formData, targetKeywords: e.target.value})} />
                  </div>

                  {/* Custom / Additional Fields */}
                  <div className="border border-slate-200 dark:border-zinc-700 rounded-2xl p-4 bg-slate-50/50 dark:bg-zinc-800/40 space-y-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <h4 className="text-xs font-bold text-slate-800 dark:text-zinc-200">
                          {language === 'es' ? 'Campos Personalizados' : 'Custom / Additional Fields'}
                        </h4>
                        <p className="text-[11px] text-slate-500 dark:text-zinc-400">
                          {language === 'es' ? 'Agregue campos que se mostrarán en el encabezado del cliente' : 'Add custom metadata fields that will be displayed in the client header'}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => setClientCustomFields(prev => [...prev, { key: "", value: "" }])}
                        className="px-2.5 py-1 rounded-lg text-xs font-bold bg-indigo-50 dark:bg-indigo-950/50 text-indigo-600 dark:text-indigo-400 border border-indigo-200 dark:border-indigo-800 hover:bg-indigo-100 transition flex items-center gap-1 cursor-pointer"
                      >
                        <Plus className="w-3 h-3" /> {language === 'es' ? 'Agregar Campo' : 'Add Field'}
                      </button>
                    </div>

                    {clientCustomFields.length > 0 && (
                      <div className="space-y-2 pt-1">
                        {clientCustomFields.map((cf, idx) => (
                          <div key={idx} className="flex items-center gap-2">
                            <input
                              type="text"
                              placeholder="Field Name (e.g. Account Type, Contract Term)"
                              value={cf.key}
                              onChange={(e) => {
                                const val = e.target.value;
                                setClientCustomFields(prev => prev.map((item, i) => i === idx ? { ...item, key: val } : item));
                              }}
                              className="w-1/2 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 text-xs text-slate-900 dark:text-white outline-none focus:ring-1 focus:ring-indigo-500"
                            />
                            <input
                              type="text"
                              placeholder="Value"
                              value={cf.value}
                              onChange={(e) => {
                                const val = e.target.value;
                                setClientCustomFields(prev => prev.map((item, i) => i === idx ? { ...item, value: val } : item));
                              }}
                              className="flex-1 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 text-xs text-slate-900 dark:text-white outline-none focus:ring-1 focus:ring-indigo-500"
                            />
                            <button
                              type="button"
                              onClick={() => setClientCustomFields(prev => prev.filter((_, i) => i !== idx))}
                              className="p-1.5 text-slate-400 hover:text-red-500 transition rounded-lg hover:bg-red-50 dark:hover:bg-red-950/30 cursor-pointer"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                  <div className="pt-4 sm:pt-6 flex flex-col-reverse sm:flex-row sm:justify-end gap-2.5 sm:gap-3 border-t border-slate-100 dark:border-zinc-800">
                    <button type="button" onClick={() => { setClientCustomFields([]); setIsModalOpen(false); }} className="w-full sm:w-auto px-6 py-2.5 sm:py-3 bg-white dark:bg-zinc-900 border border-slate-200 dark:border-zinc-700 rounded-xl font-bold text-slate-600 dark:text-zinc-300 hover:bg-slate-50 dark:bg-zinc-950 transition-colors shadow-sm">{language === 'es' ? 'Cancelar' : 'Cancel'}</button>
                    <button type="submit" className="w-full sm:w-auto px-8 py-2.5 sm:py-3 bg-gradient-to-r from-zinc-600 to-slate-600 text-white rounded-xl font-bold hover:shadow-[0_8px_30px_rgba(79,70,229,0.3)] shadow-[0_4px_15px_rgba(79,70,229,0.2)] hover:-translate-y-0.5 transition-all">{language === 'es' ? 'Crear Cliente' : 'Create Client'}</button>
                  </div>
                </form>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {pitchModal.isOpen && (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="fixed inset-0 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center z-50 p-4"
          >
            <motion.div initial={{ scale: 0.95, y: 20 }} animate={{ scale: 1, y: 0 }} exit={{ scale: 0.95, y: 20 }}
              className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xl rounded-3xl w-full max-w-2xl overflow-hidden flex flex-col max-h-[85vh]"
            >
              <div className="flex justify-between items-center px-6 py-4 border-b border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-900/50">
                <h2 className="text-xl font-bold flex items-center gap-2 text-slate-800 dark:text-white">
                  <Phone className="w-5 h-5 text-green-500" />
                  AI Call Pitch: {pitchModal.clientName}
                </h2>
                <button onClick={() => setPitchModal({isOpen: false, pitch: "", clientName: ""})} className="p-2 hover:bg-slate-200 dark:hover:bg-slate-800 rounded-full text-slate-400 transition-colors">
                  <X className="w-5 h-5" />
                </button>
              </div>
              <div className="p-6 overflow-y-auto flex-1">
                <div className="bg-slate-50 dark:bg-slate-800/50 rounded-2xl p-6 border border-slate-200 dark:border-slate-700">
                  <p className="whitespace-pre-wrap text-slate-700 dark:text-slate-300 font-medium leading-relaxed">
                    {pitchModal.pitch}
                  </p>
                </div>
              </div>
              <div className="p-4 border-t border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-900/50 flex justify-end gap-3">
                <button onClick={() => {
                  navigator.clipboard.writeText(pitchModal.pitch);
                  alert('Copied to clipboard!');
                }} className="px-5 py-2.5 rounded-xl text-sm font-bold bg-slate-200 dark:bg-slate-700 hover:bg-slate-300 dark:hover:bg-slate-600 text-slate-800 dark:text-white transition-colors">
                  Copy Pitch
                </button>
                <button onClick={() => setPitchModal({isOpen: false, pitch: "", clientName: ""})} className="px-5 py-2.5 rounded-xl text-sm font-bold bg-blue-600 hover:bg-blue-700 text-white transition-colors">
                  <LocalizedText text={"Done"} /> </button>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Sales Assignment Modal */}
      <SalesAssignModal
        isOpen={showSalesAssign}
        onClose={() => { setShowSalesAssign(false); setPendingFormData(null); }}
        onAssign={doCreateClient}
        entityType="client"
      />

      {/* Reassign Existing Client Modal */}
      {reassignClient && (
        <SalesAssignModal
          isOpen={!!reassignClient}
          onClose={() => setReassignClient(null)}
          onAssign={async (empId, empName, reason) => {
            if (!reassignClient || !empId) {
              setReassignClient(null);
              return;
            }
            try {
              const res = await fetch(`${API_BASE_URL}/salesperson/reassign`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                  client_id: reassignClient.id,
                  to_user_id: empId,
                  reason: reason || null,
                }),
              });
              if (res.ok) {
                // Refresh client list to show updated assignee
                const resClients = await fetch(`${API_BASE_URL}/clients?page=${page}&per_page=${perPage}`);
                if (resClients.ok) {
                  const data = await resClients.json();
                  setClients(data.clients || []);
                }
              }
            } catch (e) {
              console.error(e);
            } finally {
              setReassignClient(null);
            }
          }}
          entityType="client"
          clientId={reassignClient.id}
          currentSalespersonName={reassignClient.assignedEmployeeName}
        />
      )}

      {/* Drop Client Modal */}
      {isDropModalOpen && (
        <DropClientModal
          isOpen={isDropModalOpen}
          onClose={() => {
            setIsDropModalOpen(false);
            setDropClientTarget(null);
          }}
          client={dropClientTarget || { id: 0, companyName: "" }}
          onSuccess={() => {
            fetchClients();
            fetchDroppedClients();
            setIsDropModalOpen(false);
            setDropClientTarget(null);
          }}
        />
      )}

      {/* Add Follow-up Modal */}
      <AddFollowUpModal
        open={!!followUpTarget}
        onClose={() => setFollowUpTarget(null)}
        target={followUpTarget}
        onSuccess={fetchClients}
      />

    </div>
  );
}
