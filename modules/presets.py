"""
Product presets: a named bundle of features + default settings applied when a client is onboarded.

They mirror what each of today's separate deployments exposes (derived from the forks' sidebars), so a new
tenant created from a preset starts with the same menu those clients have. Anything can be changed
afterwards per tenant. Add-on modules ported from the forks (institute, finance suite, ...) are added to the
relevant preset when they land.
"""
from typing import Dict, Optional

from sqlmodel import Session

from modules import features, tenant_settings

_CRM_BASE = {"leads", "contacts", "clients", "work_queue", "projects", "task_sheet", "reports",
             "meetings", "calls", "teams", "leaderboard", "inbox", "followups", "email_agent", "support", "cases"}

# The business-suite modules the SerpHawk flagship ships to its own users (ported from the SCM BPO deployment).
_FLAGSHIP_SUITE = {"cases", "invoices", "support_sh", "lead_sources", "lead_source_analytics", "finance_suite", "ownership", "stock_movements", "meeting_history", "command_center",
                   "ai_reports", "dropped_clients", "proposals_portal", "followup_board"}

CLIENT_SETUP_KEYS = ("serphawk", "institute", "full")

PRESETS: Dict[str, dict] = {
    "sales_instance": {
        "label": "Sales Instance",
        "description": "Focused sales operations workspace: lead pipeline, salesperson activity dashboard, upcoming "
                       "follow-ups, meetings, individual lead source reports per salesperson, and conversion tracking.",
        "features": {"command_center", "leads", "contacts", "work_queue", "followups", "meetings", "calls", "teams",
                     "leaderboard", "inbox", "email_agent", "lead_sources", "lead_source_analytics", "billing",
                     "invoices", "proposals", "proposals_portal", "ai_reports", "followup_board"},
        "settings": {"sales_scoping": True, "lead_auto_assign": True, "lead_assignment": "roundrobin",
                     "home_dashboard": "command_center",
                     "lead_statuses": ["New", "Contacted", "Not Responded", "Neutral", "Positive", "Negative", "Converted"]},
    },
    "administrator_instance": {
        "label": "Administrator Instance (Admissions)",
        "description": "Institute administration & admissions workspace: student directory, course batches, enrollments, "
                       "fee collection on remaining balance, admission slips, advance slips, and payment recording.",
        "features": {"dashboard_b2c", "institute", "work_queue", "teams", "leaderboard", "inbox",
                     "reports", "billing", "invoices", "followups", "followup_board"},
        "settings": {"sales_scoping": True, "home_dashboard": "dashboard_b2c", "default_currency": "INR",
                     "timezone": "Asia/Kolkata",
                     "lead_statuses": ["New", "Contacted", "Enrolled", "Lost"]},
    },
    "combined_instance": {
        "label": "Combined (Sales + Administrator)",
        "description": "Complete end-to-end workflow: Sales converts leads to students with advance payment, and Administrators "
                       "follow up on remaining fees, issue admission/advance slips, and record fee collections.",
        "features": {"dashboard_b2c", "leads", "contacts", "clients", "work_queue", "task_sheet", "reports",
                     "meetings", "calls", "teams", "leaderboard", "inbox", "followups", "email_agent", "lead_sources",
                     "lead_source_analytics", "institute", "billing", "invoices", "proposals", "proposals_portal",
                     "ai_reports", "followup_board"},
        "settings": {"sales_scoping": True, "lead_auto_assign": True, "lead_assignment": "roundrobin",
                     "home_dashboard": "dashboard_b2c", "default_currency": "INR", "timezone": "Asia/Kolkata",
                     "lead_statuses": ["New", "Contacted", "Not Responded", "Webinar Scheduled", "Walk-in Scheduled",
                                       "Converted", "Enrolled", "Lost"]},
    },
    "serphawk": {
        "label": "SerpHawk Flagship",
        "description": "B2B sales workspace with leads, clients, meetings, outreach, proposals and sales reporting.",
        "features": {k for k, f in features.FEATURES.items() if f.default_on and f.group != "Institute"
                     and k != "dashboard_b2c" and f.parent_key != "dashboard_b2c"} | _FLAGSHIP_SUITE | {"public_lead_pages"},
        "settings": {"sales_scoping": True, "home_dashboard": "command_center",
                     "lead_statuses": ["New", "Contacted", "Not Responded", "Neutral", "Positive", "Negative", "Converted"]},
    },
    "institute": {
        "label": "Institute",
        "description": "B2C workspace for Sales and Admissions. Track enquiries, enroll students, and manage courses, batches, fees and attendance.",
        "features": {"dashboard_b2c", "cases", "leads", "work_queue", "task_sheet", "reports", "calls", "teams", "leaderboard", "inbox",
                     "followups", "email_agent", "support", "institute", "ai_reports", "lead_sources", "lead_source_analytics",
                     "meetings", "invoices", "followup_board", "public_lead_pages"},
        "settings": {"default_currency": "INR", "timezone": "Asia/Kolkata", "lead_assignment": "revenue",
                     "sales_scoping": True, "home_dashboard": "dashboard_b2c",
                     "lead_statuses": ["New", "Contacted", "Not Responded", "Follow-up", "Webinar Scheduled",
                                       "Webinar Attended", "Webinar Not Attended", "Walk-in Scheduled",
                                       "Walk-in Attended", "Walk-in Not Attended", "Converted", "Lost"]},
    },
    "full": {
        "label": "Everything",
        "description": "Every module switched on. What existing tenants had before feature entitlements.",
        "features": {k for k, f in features.FEATURES.items() if k != "dashboard" and f.parent_key != "dashboard"},
        "settings": {},
    },
}

_LEGACY_PRESETS: Dict[str, dict] = {
    "standard": {
        "label": "Standard CRM",
        "description": "The CRM every business starts from: leads, contacts, clients, projects and tasks, reports, "
                       "inbox, follow-ups, email agent, products, billing and proposals. Brand-neutral.",
        "features": _CRM_BASE | {"products", "billing", "invoices", "proposals"},
        "settings": {},
    },
    "bpo": {
        "label": "BPO / logistics",
        "description": "SCM BPO-style: CRM plus inventory, billing, proposals and the business suite "
                       "(lead sources, revenue and costs, ownership history, command center, AI reports).",
        "features": _CRM_BASE | {"inventory", "billing", "invoices", "proposals", "lead_sources", "lead_source_analytics", "finance_suite", "ownership",
                                 "stock_movements", "meeting_history", "command_center", "ai_reports",
                                 "dropped_clients", "proposals_portal", "followup_board", "lead_webhook"},
        "settings": {"default_currency": "INR", "timezone": "Asia/Kolkata", "home_dashboard": "command_center",
                     "lead_auto_assign": True, "lead_assignment": "workload", "sales_scoping": True,
                     "lead_statuses": ["New", "Contacted", "Not Responded", "Neutral", "Positive", "Negative", "Converted"]},
    },
    "agency": {
        "label": "Digital agency CRM",
        "description": "SerpHawk-style CRM: leads, clients, projects, inbox, follow-ups, email agent, billing, proposals.",
        "features": _CRM_BASE | {"billing", "invoices", "proposals"},
        "settings": {},
    },
    "agency-voice": {
        "label": "Digital agency CRM (legacy voice bundle)",
        "description": "Legacy name kept for existing clients; AI voice calling is now part of the Calls module.",
        "features": _CRM_BASE | {"billing", "invoices", "proposals"},
        "settings": {},
    },
    "institute": {
        "label": "Training institute",
        "description": "SCM HB-style: leads and admissions tracking, students, courses, batches, enrollments and fees, "
                       "attendance, portals, reports, inbox, follow-ups and email agent.",
        "features": {"dashboard_b2c", "cases", "leads", "work_queue", "task_sheet", "reports", "calls", "teams", "leaderboard", "inbox",
                     "followups", "email_agent", "support", "institute", "ai_reports", "lead_sources", "lead_source_analytics", "followup_board"},
        "settings": {"default_currency": "INR", "timezone": "Asia/Kolkata", "lead_assignment": "revenue",
                     "sales_scoping": True, "home_dashboard": "dashboard_b2c",
                     "lead_statuses": ["New", "Contacted", "Not Responded", "Follow-up", "Webinar Scheduled",
                                       "Webinar Attended", "Webinar Not Attended", "Walk-in Scheduled",
                                       "Walk-in Attended", "Walk-in Not Attended", "Converted", "Lost"]},
    },
    "design-agency": {
        "label": "Design / marketing agency (Spanish-first)",
        "description": "DaPros-style CRM with MXN, +52 and Mexico City defaults.",
        "features": _CRM_BASE | {"inventory", "products", "billing", "invoices", "proposals", "marketplace", "support_sh"},
        "settings": {
            "default_currency": "MXN", "default_dial_code": "+52", "timezone": "America/Mexico_City",
            "append_signature_on_replies": True,
            "ai_business_type": "a graphic design, marketing and web agency",
            "ai_triage_notes": "enquiries from prospects, existing clients and partners, often in Spanish",
            "signoff_keywords": ["Atentamente"],
        },
    },
}


def is_known_preset(name: str) -> bool:
    """Keep saved/API preset names valid even when hidden from the chooser."""
    return name in PRESETS or name in _LEGACY_PRESETS


def list_presets() -> list:
    setups = []
    for key in CLIENT_SETUP_KEYS:
        preset = PRESETS[key]
        setups.append({"key": key, "label": preset["label"], "description": preset["description"],
                       "features": sorted(preset["features"]), "settings": preset["settings"],
                       "module_count": features.module_count(dict.fromkeys(preset["features"], True))})
    return setups


def supports_admissions(name: str) -> bool:
    preset = PRESETS.get(name) or _LEGACY_PRESETS.get(name)
    return bool(preset and "institute" in preset["features"])


def apply_preset(session: Session, tenant_id: int, name: str, settings_override: Optional[dict] = None, *, commit: bool = True) -> dict:
    """Write an explicit entitlement row for every feature and merge the preset's default settings."""
    preset = PRESETS.get(name) or _LEGACY_PRESETS.get(name)
    if not preset:
        raise ValueError(f"Unknown preset '{name}'")
    def included(key):
        if key.startswith("dashboard_b2c_"):
            return "dashboard_b2c" in preset["features"]
        if key.startswith("command_center_"):
            return "command_center" in preset["features"]
        if key == "dashboard_b2c":
            return "dashboard_b2c" in preset["features"]
        if key.startswith("dashboard_"):
            return "dashboard" in preset["features"]
        # New automation is opt-in even on the voice preset; an admin turns it on per client.
        if key == "auto_call_new_leads":
            return False
        return key in preset["features"]
    applied = features.set_features(session, tenant_id, {k: included(k) for k in features.FEATURES}, commit=commit)
    merged = dict(preset["settings"])
    merged.update(settings_override or {})
    stored = tenant_settings.update_settings(session, tenant_id, merged, preset=name, commit=commit)
    return {"preset": name, "features": applied, "settings": stored}
