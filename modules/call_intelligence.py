"""360° Business & Lead Intelligence Dossier for AI Voice Calling.

Assembles everything the AI caller needs BEFORE a call connects so it speaks like an informed
human specialist who genuinely knows:
1. **Our own business** — company overview, services, products, pricing, courses & upcoming batches,
   marketplace services, FAQs, policies, location, and live website details (cached per tenant).
2. **The lead & the lead's business** — smart person-vs-company name separation, inbound form/UTM
   enquiry intent vs. the lead's own external business website, live homepage intelligence snapshot
   for unresearched business websites, AI research / SWOT / SEO audit / Google Radar stats, all CRM
   fields & custom fields, academic/course profile, all notes, past calls, emails/WhatsApp
   conversations, quotes/proposals/deals, and pending follow-ups.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup
from sqlmodel import Session, select

import database as db
from modules import lead_calls, tenant_settings

_WEB_CACHE: Dict[str, Tuple[float, str]] = {}
_TENANT_BIZ_CACHE: Dict[int, Tuple[float, Dict[str, Any]]] = {}
_WEB_TTL = 3600.0
_TENANT_BIZ_TTL = 300.0

_FREE_EMAIL_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "ymail.com",
    "outlook.com", "hotmail.com", "live.com", "msn.com", "icloud.com", "me.com", "mac.com",
    "aol.com", "proton.me", "protonmail.com", "zoho.com", "zohomail.in", "rediffmail.com",
    "mail.com", "gmx.com",
}

_TEST_TLDS = (".example", ".test", ".invalid", ".localhost", "example.com", "example.org", "example.net")

# Words that strongly indicate an organization/company name rather than a person's given name.
_COMPANY_WORDS = {
    "pvt", "ltd", "limited", "llc", "inc", "corp", "corporation", "company", "co", "llp", "plc",
    "group", "holdings", "enterprises", "enterprise", "solutions", "services", "technologies",
    "technology", "tech", "systems", "labs", "studio", "studios", "agency", "digital", "media",
    "marketing", "consulting", "consultants", "partners", "associates", "law", "legal", "attorneys",
    "clinic", "dental", "medical", "hospital", "healthcare", "pharma", "diagnostics", "care",
    "hotel", "hotels", "resort", "resorts", "restaurant", "cafe", "hospitality", "foods",
    "logistics", "freight", "shipping", "cargo", "transport", "supply", "exports", "imports", "trade",
    "manufacturing", "industries", "industrial", "engineering", "construction", "builders", "realty",
    "properties", "estates", "retail", "store", "stores", "shop", "mart", "ecommerce", "fashion",
    "academy", "institute", "school", "college", "university", "education", "training", "learning",
    "bank", "finance", "financial", "capital", "ventures", "insurance", "advisors", "global",
    "international", "india", "usa", "uk", "netherlands", "dubai", "uae", "motors", "auto", "fitness",
    "gym", "salon", "spa",
}

_ROLE_WORDS = {
    "director", "founder", "cofounder", "co-founder", "ceo", "cto", "cfo", "coo", "cmo",
    "owner", "partner", "president", "vp", "manager", "head", "lead", "principal", "md",
    "chairman", "dean", "professor", "dr", "advocate", "engineer", "consultant",
}

# Noisy CRM import/sync keys in custom_fields that clutter prompts without adding human context.
_IGNORED_CUSTOM_FIELD_SUBSTRINGS = (
    "pipeline stage id", "pipeline id", "opportunity id", "contact id", "days since last",
    "created on", "updated on", "gclid", "fbclid", "revision",
)


# --------------------------------------------------------------------------------------------
# Fast, SSRF-Safe Website Snapshot (for both Tenant's business & Lead's business)
# --------------------------------------------------------------------------------------------

def _normalize_url(raw: Optional[str]) -> Optional[str]:
    u = (raw or "").strip()
    if not u or " " in u:
        return None
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    try:
        parsed = urlparse(u)
    except Exception:
        return None
    host = (parsed.hostname or "").lower().strip(".")
    if not host or "." not in host:
        return None
    return u


def _domain_root(raw: Optional[str]) -> str:
    u = _normalize_url(raw)
    if not u:
        return ""
    host = (urlparse(u).hostname or "").lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def _is_safe_public_url(url: str) -> bool:
    if os.getenv("VOICE_AGENT_LIVE_WEB_LOOKUP", "true").lower() in ("0", "false", "no", "off"):
        return False
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower().strip(".")
    if not host or host in ("localhost",) or any(host.endswith(t) for t in _TEST_TLDS):
        return False
    try:
        ip_str = socket.gethostbyname(host)
        ip = ipaddress.ip_address(ip_str)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    except Exception:
        return False
    return True


def fetch_website_snapshot(raw_url: Optional[str], *, timeout: float = 2.2) -> str:
    """Fetch a fast, compact plain-text digest of a business website (cached 1 hour)."""
    url = _normalize_url(raw_url)
    if not url:
        return ""
    # Strip heavy tracking query strings for cleaner caching (keep path!)
    parsed = urlparse(url)
    clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path or '/'}"
    now = time.monotonic()
    cached = _WEB_CACHE.get(clean_url)
    if cached and (now - cached[0]) < _WEB_TTL:
        return cached[1]

    if not _is_safe_public_url(clean_url):
        return ""

    summary = ""
    try:
        resp = requests.get(
            clean_url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; SerpHawkCRM/2.0; +https://serphawk.com)",
                "Accept": "text/html,application/xhtml+xml",
            },
            timeout=(1.3, timeout),
            stream=True,
        )
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if resp.status_code < 400 and ("html" in ctype or not ctype):
            chunks = []
            total = 0
            for chunk in resp.iter_content(chunk_size=16384):
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total >= 131072:
                    break
            html_bytes = b"".join(chunks)
            soup = BeautifulSoup(html_bytes, "html.parser")
            for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
                tag.decompose()

            title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
            meta_desc = ""
            for m in soup.find_all("meta"):
                mname = (m.get("name") or m.get("property") or "").lower()
                if mname in ("description", "og:description", "twitter:description") and m.get("content"):
                    meta_desc = m["content"].strip()
                    if len(meta_desc) > 30:
                        break

            headings = []
            for h in soup.find_all(["h1", "h2", "h3"]):
                ht = re.sub(r"\s+", " ", h.get_text(" ", strip=True)).strip()
                if 4 <= len(ht) <= 120 and ht not in headings:
                    headings.append(ht)
                if len(headings) >= 6:
                    break

            paragraphs = []
            for p in soup.find_all(["p", "li"]):
                pt = re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
                if 35 <= len(pt) <= 260 and not any(x in pt.lower() for x in ("cookie", "privacy policy", "all rights reserved")):
                    if pt not in paragraphs:
                        paragraphs.append(pt)
                if len(" ".join(paragraphs)) >= 520:
                    break

            parts = []
            if title:
                parts.append(f"Site title: {title[:160]}")
            if meta_desc:
                parts.append(f"Overview: {meta_desc[:280]}")
            if headings:
                parts.append("Key sections/offerings: " + " | ".join(headings[:6]))
            if paragraphs:
                parts.append("Details: " + " ".join(paragraphs)[:520])
            summary = "\n".join(parts)
    except Exception:
        summary = ""

    if len(_WEB_CACHE) > 500:
        _WEB_CACHE.clear()
    _WEB_CACHE[clean_url] = (now, summary)
    return summary


# --------------------------------------------------------------------------------------------
# Part 1: Tenant Business Intelligence (Know Our Business)
# --------------------------------------------------------------------------------------------

def _scoped(stmt, model_cls, tenant_id: Optional[int]):
    if tenant_id is not None and hasattr(model_cls, "tenant_id"):
        return stmt.where(getattr(model_cls, "tenant_id") == tenant_id)
    return stmt


_PREWARM_INFLIGHT: set = set()


def prewarm_async(tenant_id: Optional[int]) -> None:
    """Fill the tenant business cache (KB, products, website snapshot) in the background.

    Called when a rep opens a lead / the call panel, so the first dial doesn't pay the cold-cache cost
    (several DB reads + a website fetch) synchronously inside the call-start request.
    """
    import threading
    tid_key = int(tenant_id or 0)
    cached = _TENANT_BIZ_CACHE.get(tid_key)
    if cached and (time.monotonic() - cached[0]) < _TENANT_BIZ_TTL:
        return
    if tid_key in _PREWARM_INFLIGHT:
        return
    _PREWARM_INFLIGHT.add(tid_key)

    def _work() -> None:
        token = None
        try:
            from modules.tenant_scope import current_tenant_id
            if tenant_id:
                token = current_tenant_id.set(int(tenant_id))
            with Session(db.engine) as s:
                gather_tenant_business(s, tenant_id)
        except Exception:
            pass
        finally:
            _PREWARM_INFLIGHT.discard(tid_key)
            if token is not None:
                try:
                    current_tenant_id.reset(token)
                except Exception:
                    pass

    threading.Thread(target=_work, name="call-biz-prewarm", daemon=True).start()


def gather_tenant_business(session: Session, tenant_id: Optional[int]) -> Dict[str, Any]:
    """Return `{overview_text, services_summary, knowledge_items, website_domain}` for `tenant_id`."""
    tid_key = int(tenant_id or 0)
    now = time.monotonic()
    cached = _TENANT_BIZ_CACHE.get(tid_key)
    if cached and (now - cached[0]) < _TENANT_BIZ_TTL:
        return cached[1]

    settings = tenant_settings.get_settings(tenant_id, use_cache=True) if tenant_id else {}
    tenant_row = None
    if tenant_id and int(tenant_id) > 0:
        try:
            tenant_row = session.exec(
                select(db.Tenant).where(db.Tenant.id == int(tenant_id)).execution_options(skip_tenant=True)
            ).first()
        except Exception:
            session.rollback()

    company_name = (
        settings.get("brand_name")
        or (tenant_row.business_name if tenant_row else None)
        or (tenant_row.name if tenant_row else None)
        or "our company"
    )
    website_url = settings.get("website_url") or ""
    website_domain = _domain_root(website_url)
    currency = settings.get("default_currency") or "INR"

    items: List[dict] = []
    offering_names: List[str] = []

    # 1. Explicit CallKnowledge FAQs / Pricing / Policies / Objection handlers
    try:
        kb_rows = session.exec(
            _scoped(select(db.CallKnowledge).where(db.CallKnowledge.is_active == True), db.CallKnowledge, tenant_id)  # noqa: E712
        ).all()
        for k in kb_rows:
            items.append({
                "id": f"kb{k.id}",
                "kind": k.kind or "faq",
                "title": k.title,
                "answer": (k.answer or "")[:700],
                "tags": k.tags or [],
            })
    except Exception:
        session.rollback()

    # 2. Active Products / Service Packages
    try:
        prod_rows = session.exec(
            _scoped(select(db.Product).where(db.Product.is_active == True), db.Product, tenant_id).limit(40)  # noqa: E712
        ).all()
        for p in prod_rows:
            offering_names.append(p.name)
            price_str = f" Price: {p.unit_price:g} {p.currency or currency}." if p.unit_price and p.unit_price > 0 else ""
            cat_str = f" ({p.category})" if p.category else ""
            items.append({
                "id": f"product{p.id}",
                "kind": "product",
                "title": f"{p.name}{cat_str}",
                "answer": f"{(p.description or '').strip()[:550]}{price_str}".strip(),
                "tags": [p.category or ""],
            })
    except Exception:
        session.rollback()

    # 3. Marketplace Services (used heavily by agency/B2B tenants like DaPros, AllyTech, SerpHawk)
    try:
        ms_rows = session.exec(
            _scoped(select(db.MarketplaceService).where(db.MarketplaceService.is_active == True), db.MarketplaceService, tenant_id).limit(35)  # noqa: E712
        ).all()
        seen_ms = {x.lower() for x in offering_names}
        for ms in ms_rows:
            title = (ms.service_name or ms.category or "Service").strip()
            desc = (ms.description or "").strip()
            dedup_key = f"{title.lower()}:{desc[:40].lower()}"
            if dedup_key in seen_ms:
                continue
            seen_ms.add(dedup_key)
            if title and title.lower() not in ("other", "service") and title not in offering_names:
                offering_names.append(title)
            cost_str = f" Estimated cost: {ms.estimated_cost:g} {currency}." if getattr(ms, "estimated_cost", None) else ""
            items.append({
                "id": f"mkt{ms.id}",
                "kind": "service",
                "title": f"{title}" + (f" ({ms.category})" if ms.category and ms.category != title else ""),
                "answer": f"{desc[:500]}{cost_str}".strip(),
                "tags": [ms.category or ""],
            })
    except Exception:
        session.rollback()

    # 4. Published Solutions / Help Articles
    try:
        sol_rows = session.exec(
            _scoped(select(db.Solution).where(db.Solution.is_published == True), db.Solution, tenant_id).limit(30)  # noqa: E712
        ).all()
        for s in sol_rows:
            items.append({
                "id": f"solution{s.id}",
                "kind": "faq",
                "title": s.title,
                "answer": (s.content or "")[:550],
                "tags": s.tags or [],
            })
    except Exception:
        session.rollback()

    # 5. Institute Courses & Active/Upcoming Batches (critical for academies/institutes!)
    if tenant_id:
        try:
            from addons.institute.models import Batch, Course
            courses = session.exec(
                select(Course).where(Course.tenant_id == tenant_id, Course.is_active == True).limit(30)  # noqa: E712
            ).all()
            batches_by_course: Dict[int, List[str]] = {}
            if courses:
                try:
                    batches = session.exec(
                        select(Batch).where(Batch.tenant_id == tenant_id).limit(50)
                    ).all()
                    for b in batches:
                        bstatus = (getattr(b, "status", "") or "").lower()
                        if bstatus in ("completed", "cancelled", "archived"):
                            continue
                        bparts = [b.batch_name]
                        if getattr(b, "mode", None):
                            bparts.append(str(b.mode))
                        if getattr(b, "start_date", None):
                            bparts.append(f"starts {b.start_date}")
                        if getattr(b, "schedule", None):
                            bparts.append(str(b.schedule))
                        batches_by_course.setdefault(b.course_id, []).append(" - ".join(filter(None, bparts)))
                except Exception:
                    session.rollback()

            for c in courses:
                offering_names.append(c.title)
                details = []
                if c.category:
                    details.append(f"Category: {c.category}")
                if c.duration_weeks:
                    details.append(f"Duration: {c.duration_weeks} weeks")
                elif c.duration_hours:
                    details.append(f"Duration: {c.duration_hours} hours")
                if c.price:
                    details.append(f"Fee: {c.price:,.0f} {currency}")
                if c.advance_amount:
                    details.append(f"Registration/Advance: {c.advance_amount:,.0f} {currency}")
                if c.prerequisites:
                    details.append(f"Prerequisites: {c.prerequisites[:160]}")
                if c.description:
                    details.append(c.description.strip().replace("\n", " ")[:320])
                c_batches = batches_by_course.get(c.id)
                if c_batches:
                    details.append("Batches: " + "; ".join(c_batches[:3]))
                items.append({
                    "id": f"course{c.id}",
                    "kind": "course",
                    "title": c.title,
                    "answer": ". ".join(details),
                    "tags": [c.category or "course"],
                })
        except Exception:
            session.rollback()

    # 6. Build Rich Tenant Business Overview
    overview_lines = [f"Company Name: {company_name}"]
    if settings.get("brand_tagline"):
        overview_lines.append(f"Tagline: {settings['brand_tagline']}")
    if settings.get("industry"):
        overview_lines.append(f"Business Type / Industry: {settings['industry']}")
    if settings.get("contact_address"):
        overview_lines.append(f"Location / Office: {settings['contact_address']}")
    if website_url:
        overview_lines.append(f"Official Website: {website_url}")
    if settings.get("contact_email") or settings.get("support_email"):
        overview_lines.append(f"Contact Email: {settings.get('contact_email') or settings.get('support_email')}")
    if settings.get("contact_phone"):
        overview_lines.append(f"Office Phone: {settings['contact_phone']}")
    if settings.get("voice_agent_offer"):
        overview_lines.append(f"Core Offer: {settings['voice_agent_offer']}")
    if settings.get("ai_company_description"):
        overview_lines.append(f"About Our Business: {settings['ai_company_description']}")
    if settings.get("ai_triage_notes"):
        overview_lines.append(f"Sales & Qualification Notes: {settings['ai_triage_notes']}")
    if offering_names:
        overview_lines.append("Main Offerings: " + ", ".join(dict.fromkeys(offering_names[:15])))

    # If the tenant hasn't written an AI company description yet, pull a cached snapshot of their website!
    if not settings.get("ai_company_description") and website_url:
        web_snap = fetch_website_snapshot(website_url)
        if web_snap:
            overview_lines.append(f"From Our Website ({website_url}):\n{web_snap}")

    overview_text = "\n".join(overview_lines)
    items.insert(0, {
        "id": "company_overview",
        "kind": "company",
        "title": f"About {company_name}",
        "answer": overview_text[:1200],
        "tags": ["company", "about", "location", "services"],
    })

    services_summary = (
        settings.get("voice_agent_offer")
        or settings.get("ai_company_description")
        or (", ".join(dict.fromkeys(offering_names[:8])) if offering_names else "")
        or settings.get("brand_tagline")
        or ""
    )

    result = {
        "company_name": company_name,
        "overview_text": overview_text,
        "services_summary": services_summary[:900],
        "knowledge_items": items,
        "website_domain": website_domain,
        "currency": currency,
    }
    if tenant_id is not None:
        _TENANT_BIZ_CACHE[tid_key] = (now, result)
    return result


# --------------------------------------------------------------------------------------------
# Part 2: Smart Name & Entity Graph Resolution + 360° Lead Dossier
# --------------------------------------------------------------------------------------------

def looks_like_company_name(raw: Optional[str]) -> bool:
    """Return True if `raw` looks like an organization/business name rather than a person's name."""
    s = (raw or "").strip()
    if not s:
        return False
    tokens = re.findall(r"[A-Za-z0-9&'-]+", s.lower())
    if not tokens:
        return False
    if any(t in _COMPANY_WORDS for t in tokens):
        return True
    if "&" in s or ".com" in s.lower() or ".in" in s.lower() or any(ch.isdigit() for ch in s):
        return True
    return False


def split_person_and_company(
    raw_name: Optional[str],
    *,
    explicit_person: Optional[str] = None,
    explicit_company: Optional[str] = None,
    custom_fields: Optional[dict] = None,
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Smartly separate `(person_name, business_name, role_title)` from real-world CRM lead fields.

    Handles all common SerpHawk patterns:
    - `company_name="Northstar Dental"` -> `(None, "Northstar Dental", None)`
    - `company_name="Midhilaj"` (individual website enquiry) -> `("Midhilaj", None, None)`
    - `company_name="vadim potorac"`, `custom_fields={"Opportunity name": "eight freight Pvt Ltd"}`
      -> `("Vadim Potorac", "eight freight Pvt Ltd", None)`
    - `company_name="Ashish Uppal Director Ectrade Netherlands"`
      -> `("Ashish Uppal", "Ectrade Netherlands", "Director")`
    """
    cf = custom_fields if isinstance(custom_fields, dict) else {}
    person = (explicit_person or "").strip() or None
    company = (explicit_company or "").strip() or None
    role = None

    # Check custom_fields for explicit person / company / role keys
    for k, v in cf.items():
        if not v or not isinstance(v, (str, int, float)):
            continue
        kl = str(k).strip().lower()
        val = str(v).strip()
        if not val:
            continue
        if kl in ("contact_name", "contact person", "person_name", "full_name", "first_name", "student_name", "applicant_name"):
            person = person or val
        elif kl in ("company", "company_name", "company name", "business_name", "organization", "account_name"):
            company = company or val
        elif kl == "opportunity name" and looks_like_company_name(val):
            opp_words = [w.lower().strip(",.()-") for w in val.split()]
            if val.strip() != (raw_name or "").strip() and not any(w in _ROLE_WORDS for w in opp_words[1:]):
                company = company or val
        elif kl in ("designation", "role", "job_title", "job title", "title", "position"):
            role = role or val

    raw = (raw_name or "").strip()
    if raw:
        words = raw.split()
        lower_words = [w.lower().strip(",.()-") for w in words]
        role_idx = next((i for i, w in enumerate(lower_words) if w in _ROLE_WORDS and i >= 1), None)

        if role_idx is not None:
            # E.g. "Ashish Uppal Director Ectrade Netherlands"
            p_cand = " ".join(words[:role_idx]).strip(" ,.-")
            person = person or (p_cand.title() if p_cand.islower() or p_cand.isupper() else p_cand)
            role = role or words[role_idx].strip(" ,.-")
            rest = " ".join(words[role_idx + 1:]).strip(" ,.-")
            if rest:
                company = company or rest
        elif looks_like_company_name(raw):
            company = company or raw
        else:
            # Looks like a person's name (1-4 capitalized/alphabetic words with no company keywords)
            if 1 <= len(words) <= 4 and all(re.match(r"^[A-Za-z.'-]+$", w) for w in words):
                person = person or (raw.title() if raw.islower() or raw.isupper() else raw)
            else:
                company = company or raw

    if person and (person.islower() or person.isupper()):
        person = person.title()
    return person, company, role


def _format_ai_analysis(data: Any) -> str:
    if not data:
        return ""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except Exception:
            return data[:900]
    if not isinstance(data, dict):
        return str(data)[:700]

    lines = []
    # Common keys produced by SerpHawk Smart Research / scraper / fallback_analyzer
    ca = data.get("company_analysis") if isinstance(data.get("company_analysis"), dict) else data
    for key, label in (
        ("summary", "Business Summary"),
        ("company_overview", "Overview"),
        ("industry", "Detected Industry"),
        ("business_model", "Business Model"),
        ("target_audience", "Target Customers"),
        ("key_value_props", "Their Offerings / Value Props"),
        ("services", "Their Services"),
        ("pain_points", "Likely Pain Points / Opportunities"),
        ("seo_observations", "Digital / SEO Observations"),
        ("pitch_angle", "Suggested Pitch Angle"),
    ):
        val = ca.get(key) or data.get(key)
        if val:
            if isinstance(val, list):
                val_str = ", ".join(str(x) for x in val[:10] if x)
            elif isinstance(val, dict):
                val_str = "; ".join(f"{k}: {v}" for k, v in list(val.items())[:6] if v)
            else:
                val_str = str(val).strip()
            if val_str:
                lines.append(f"  - {label}: {val_str[:350]}")

    mappings = data.get("service_mapping")
    if isinstance(mappings, list) and mappings:
        mapped = [
            f"{m.get('company_service')} -> {m.get('dapros_service')}"
            for m in mappings[:5]
            if isinstance(m, dict) and m.get("dapros_service") and m.get("dapros_service") != "None"
        ]
        if mapped:
            lines.append("  - Relevant Service Fit: " + "; ".join(mapped))

    if not lines:
        # Generic fallback for arbitrary dict keys
        for k, v in list(data.items())[:8]:
            if k == "raw_text" or not v:
                continue
            lines.append(f"  - {k}: {str(v)[:250]}")
    return "\n".join(lines)


def _extract_enquiry_from_url_and_notes(
    raw_url: Optional[str],
    notes: Optional[str],
    tenant_domain: str,
) -> Tuple[bool, List[str], Optional[str]]:
    """Detect if `raw_url` / `notes` represent an inbound landing-page form submission on the
    tenant's own site rather than the lead's external business website.

    Returns `(is_tenant_landing_page, enquiry_lines, external_business_url)`.
    """
    enquiry_lines: List[str] = []
    notes_txt = (notes or "").strip()
    lead_domain = _domain_root(raw_url)

    has_form_markers = any(m in notes_txt for m in ("Form:", "Page Title:", "Page URL:"))
    is_same_as_tenant = bool(lead_domain and tenant_domain and (
        lead_domain == tenant_domain or lead_domain.endswith("." + tenant_domain) or tenant_domain.endswith("." + lead_domain)
    ))

    # Also detect when notes explicitly show `Page URL: https://<same_domain>/...`
    if not is_same_as_tenant and lead_domain and has_form_markers:
        m = re.search(r"Page URL:\s*(https?://\S+)", notes_txt, flags=re.IGNORECASE)
        if m and _domain_root(m.group(1)) == lead_domain:
            is_same_as_tenant = True

    if raw_url and ("utm_" in raw_url.lower() or "gclid=" in raw_url.lower()):
        try:
            qs = parse_qs(urlparse(_normalize_url(raw_url) or "").query)
            kw = (qs.get("utm_keyword") or qs.get("utm_term") or [None])[0]
            camp = (qs.get("utm_campaign") or [None])[0]
            src = (qs.get("utm_source") or [None])[0]
            bits = []
            if src:
                bits.append(f"source={src}")
            if camp:
                bits.append(f"campaign={camp}")
            if kw:
                bits.append(f"searched keyword='{kw}'")
            if bits:
                enquiry_lines.append("Ad / Search Attribution: " + ", ".join(bits))
        except Exception:
            pass

    if has_form_markers:
        for line in notes_txt.splitlines():
            ls = line.strip()
            if ls.lower().startswith(("form:", "page title:")):
                enquiry_lines.append(ls)
            elif ls.lower().startswith("page url:"):
                clean_p = ls.split("?", 1)[0]
                enquiry_lines.append(clean_p[:180])

    if is_same_as_tenant:
        parsed_path = urlparse(_normalize_url(raw_url) or "").path if raw_url else ""
        if parsed_path and parsed_path != "/":
            enquiry_lines.append(f"Enquired on our page: {parsed_path[:140]}")
        return True, enquiry_lines, None

    return False, enquiry_lines, (_normalize_url(raw_url) if raw_url else None)


def _infer_corporate_website_from_email(email: Optional[str], tenant_domain: str) -> Optional[str]:
    em = (email or "").strip().lower()
    if "@" not in em:
        return None
    dom = em.split("@", 1)[1].strip().strip(">")
    if not dom or "." not in dom or dom in _FREE_EMAIL_DOMAINS:
        return None
    if tenant_domain and (dom == tenant_domain or dom.endswith("." + tenant_domain)):
        return None
    return f"https://{dom}"


def _format_custom_fields(cf: Any) -> List[str]:
    if not isinstance(cf, dict) or not cf:
        return []
    out = []
    for k, v in cf.items():
        if v in (None, "", [], {}):
            continue
        kl = str(k).strip().lower()
        if any(bad in kl for bad in _IGNORED_CUSTOM_FIELD_SUBSTRINGS):
            continue
        if isinstance(v, list):
            v_str = ", ".join(str(x) for x in v if x)
        elif isinstance(v, dict):
            v_str = "; ".join(f"{sk}: {sv}" for sk, sv in v.items() if sv)
        else:
            v_str = str(v).strip()
        if v_str and v_str != "0":
            out.append(f"{k}: {v_str[:220]}")
    return out[:18]


def build_entity_dossier(
    session: Session,
    etype: Optional[str],
    eid: Optional[int],
    tenant_id: Optional[int] = None,
    *,
    to_number: Optional[str] = None,
) -> Dict[str, Any]:
    """Assemble the complete 360° dossier for a Lead, Client, Contact, or dialed Phone Number.

    Maintains 100% compatibility with `_entity_info`'s return keys (`name`, `company`, `industry`,
    `website`, `notes`, `phone`, `email`, `context`) while enriching `context` with all CRM data,
    lead business research, website intelligence, and interaction history.
    """
    info: Dict[str, Any] = {
        "name": None,
        "company": None,
        "industry": None,
        "website": None,
        "notes": None,
        "phone": None,
        "email": None,
        "person_name": None,
        "business_name": None,
        "contact_role": None,
        "is_inbound_enquiry": False,
        "context": "No CRM record linked.",
    }

    def owned(record) -> bool:
        return bool(record) and (tenant_id is None or getattr(record, "tenant_id", None) == tenant_id)

    ld: Optional[db.Lead] = None
    cp: Optional[db.ClientProfile] = None
    ct: Optional[db.Contact] = None
    acct: Optional[db.Account] = None

    # 1. Load primary entity and resolve linked CRM records across Lead <-> Contact <-> Client <-> Account
    if etype == "lead" and eid:
        cand = session.get(db.Lead, eid)
        if owned(cand):
            ld = cand
    elif etype == "client" and eid:
        cand = session.get(db.ClientProfile, eid)
        if owned(cand):
            cp = cand
    elif etype == "contact" and eid:
        cand = session.get(db.Contact, eid)
        if owned(cand):
            ct = cand

    # If dialed by phone number without explicit entity, try resolving the matching Lead automatically!
    if not ld and not cp and not ct and to_number:
        try:
            resolved = lead_calls.resolve_lead(
                session, entity_type=etype, entity_id=eid, to_number=to_number, tenant_id=tenant_id
            )
            if owned(resolved):
                ld = resolved
        except Exception:
            session.rollback()

    if ct:
        if ct.lead_id and not ld:
            cand = session.get(db.Lead, ct.lead_id)
            if owned(cand):
                ld = cand
        if ct.client_id and not cp:
            cand = session.get(db.ClientProfile, ct.client_id)
            if owned(cand):
                cp = cand
        if ct.account_id and not acct:
            cand = session.get(db.Account, ct.account_id)
            if owned(cand):
                acct = cand

    if ld:
        if ld.converted_client_id and not cp:
            cand = session.get(db.ClientProfile, ld.converted_client_id)
            if owned(cand):
                cp = cand
        if ld.account_id and not acct:
            cand = session.get(db.Account, ld.account_id)
            if owned(cand):
                acct = cand

    if cp and not ld:
        try:
            cand = session.exec(
                _scoped(select(db.Lead).where(db.Lead.converted_client_id == cp.id), db.Lead, tenant_id).limit(1)
            ).first()
            if owned(cand):
                ld = cand
        except Exception:
            session.rollback()

    if not ld and not cp and not ct:
        return info

    # Discover linked Contacts if we started from a Lead or ClientProfile
    linked_contacts: List[db.Contact] = []
    try:
        if ld:
            linked_contacts = list(session.exec(
                _scoped(select(db.Contact).where(db.Contact.lead_id == ld.id), db.Contact, tenant_id).limit(5)
            ).all())
        elif cp:
            linked_contacts = list(session.exec(
                _scoped(select(db.Contact).where(db.Contact.client_id == cp.id), db.Contact, tenant_id).limit(5)
            ).all())
    except Exception:
        session.rollback()

    primary_contact = ct or (linked_contacts[0] if linked_contacts else None)

    # Tenant domain (so we never confuse the tenant's own landing page with the lead's business site!)
    eff_tid = tenant_id or getattr(ld, "tenant_id", None) or getattr(cp, "tenant_id", None) or getattr(ct, "tenant_id", None)
    tenant_domain = ""
    if eff_tid:
        try:
            tset = tenant_settings.get_settings(eff_tid, use_cache=True)
            tenant_domain = _domain_root(tset.get("website_url"))
        except Exception:
            pass

    # 2. Core Identity & Backward-Compatible Pitch Fields
    explicit_person = None
    if primary_contact:
        explicit_person = (
            primary_contact.full_name
            or " ".join(filter(None, [primary_contact.first_name, primary_contact.last_name]))
        ).strip() or None
    elif cp and getattr(cp, "contact_person", None):
        explicit_person = cp.contact_person

    explicit_company = (
        ((cp.companyName or cp.projectName) if cp else None)
        or (acct.company_name if acct else None)
    )
    raw_lead_name = ld.company_name if ld else None
    merged_cf: Dict[str, Any] = {}
    for src_cf in (
        getattr(cp, "customFields", None),
        getattr(primary_contact, "custom_fields", None),
        getattr(ld, "custom_fields", None),
    ):
        if isinstance(src_cf, dict):
            merged_cf.update(src_cf)

    person_name, business_name, contact_role = split_person_and_company(
        raw_lead_name,
        explicit_person=explicit_person,
        explicit_company=explicit_company,
        custom_fields=merged_cf,
    )
    if primary_contact and primary_contact.designation and not contact_role:
        contact_role = primary_contact.designation

    # Preserve exact backward-compatible keys expected by pitch generator & tests:
    if etype == "client" and cp:
        compat_name = cp.companyName or cp.projectName
        compat_company = compat_name
        compat_industry = getattr(cp, "industry", None) or (ld.industry if ld else None)
        compat_website = cp.websiteUrl or (ld.website if ld else None)
        compat_notes = cp.services_offered or (ld.notes if ld else None)
        compat_phone = cp.phone or (ld.phone if ld else None)
        compat_email = (cp.user.email if getattr(cp, "user", None) else None) or (ld.email if ld else None)
    elif etype == "contact" and ct:
        compat_name = explicit_person or raw_lead_name
        compat_company = business_name or raw_lead_name
        compat_industry = (ld.industry if ld else None) or (getattr(cp, "industry", None) if cp else None)
        compat_website = (ld.website if ld else None) or (cp.websiteUrl if cp else None)
        compat_notes = ct.notes or (ld.notes if ld else None)
        compat_phone = ct.mobile_number or ct.alternate_number or (ld.phone if ld else None)
        compat_email = ct.email or (ld.email if ld else None)
    else:
        # Lead (or phone-resolved Lead)
        compat_name = ld.company_name if ld else (explicit_company or explicit_person)
        compat_company = business_name or (ld.company_name if ld else explicit_company)
        compat_industry = (ld.industry if ld else None) or (acct.industry if acct else None) or (getattr(cp, "industry", None) if cp else None)
        compat_website = (ld.website if ld else None) or (acct.website if acct else None) or (cp.websiteUrl if cp else None)
        compat_notes = (ld.notes if ld else None) or (cp.services_offered if cp else None)
        compat_phone = (ld.phone if ld else None) or (cp.phone if cp else None)
        compat_email = (ld.email if ld else None) or (primary_contact.email if primary_contact else None)

    # 3. Smart Attribution vs. External Business Website Analysis
    is_tenant_page, enquiry_lines, external_web = _extract_enquiry_from_url_and_notes(
        compat_website, ld.notes if ld else compat_notes, tenant_domain
    )
    if not external_web:
        if cp and cp.websiteUrl and _domain_root(cp.websiteUrl) != tenant_domain:
            external_web = _normalize_url(cp.websiteUrl)
        elif acct and acct.website and _domain_root(acct.website) != tenant_domain:
            external_web = _normalize_url(acct.website)
        else:
            external_web = _infer_corporate_website_from_email(compat_email, tenant_domain)

    # 4. Build Structured 360° Context Sections
    sections: List[str] = []

    # --- Section A: Core Identity ---
    id_lines = []
    # Keep `Company:` & `Industry:` labels at top so any legacy line parser (`_prospect_fields`) works too!
    if business_name:
        id_lines.append(f"Company: {business_name}")
    elif compat_company:
        id_lines.append(f"Company: {compat_company}")
    if person_name:
        id_lines.append(f"Contact person: {person_name}" + (f" ({contact_role})" if contact_role else ""))
    elif contact_role:
        id_lines.append(f"Role: {contact_role}")

    if compat_industry:
        if is_tenant_page or (not business_name and person_name):
            id_lines.append(f"Service / Program Enquired (Industry field): {compat_industry}")
        id_lines.append(f"Industry: {compat_industry}")

    if external_web:
        id_lines.append(f"Website: {external_web}")

    loc_bits = [x for x in (
        getattr(ld, "address", None) or getattr(cp, "address", None) or getattr(acct, "address", None),
        getattr(ld, "city", None),
        getattr(ld, "country", None),
    ) if x]
    if loc_bits:
        id_lines.append("Location: " + ", ".join(dict.fromkeys(loc_bits)))
    if compat_email:
        id_lines.append(f"Email: {compat_email}")
    if ld and ld.status:
        id_lines.append(f"Lead status: {ld.status}")
    elif cp and cp.status:
        id_lines.append(f"Existing client status: {cp.status}")
    if ld and ld.source:
        id_lines.append(f"Lead source: {ld.source}")
    deal_val = getattr(ld, "deal_value", None) or getattr(cp, "deal_value", None)
    if deal_val:
        id_lines.append(f"Estimated Deal Value: {deal_val:g}")

    socials = [
        f"{lbl}: {val}"
        for lbl, val in (
            ("LinkedIn", getattr(ld, "linkedin_url", None) or getattr(cp, "linkedin_url", None) or getattr(primary_contact, "linkedin_url", None)),
            ("Instagram", getattr(ld, "instagram_url", None)),
            ("Facebook", getattr(ld, "facebook_url", None)),
            ("Twitter/X", getattr(ld, "twitter_url", None)),
        )
        if val
    ]
    if socials:
        id_lines.append("Social Profiles: " + " | ".join(socials))

    if linked_contacts and len(linked_contacts) > 1:
        others = [
            f"{c.full_name or c.first_name}" + (f" ({c.designation})" if c.designation else "")
            for c in linked_contacts[:4]
            if (c.full_name or c.first_name)
        ]
        if others:
            id_lines.append("Key Contacts at Lead: " + ", ".join(others))

    sections.append("\n".join(id_lines))

    # --- Section B: Inbound Enquiry / Form Details ---
    if enquiry_lines:
        sections.append("INBOUND ENQUIRY DETAILS (how they reached out to us):\n" + "\n".join(f"- {x}" for x in enquiry_lines))

    # --- Section C: Custom Fields & Form Answers ---
    cf_lines = _format_custom_fields(merged_cf)
    if cf_lines:
        sections.append("CRM CUSTOM FIELDS & FORM ANSWERS:\n" + "\n".join(f"- {x}" for x in cf_lines))

    # --- Section D: Academic / Student Profile (if present on Lead or Institute.Student) ---
    acad_lines = []
    if ld:
        if ld.course_interest_id:
            try:
                from addons.institute.models import Course
                c_obj = session.get(Course, ld.course_interest_id)
                if c_obj:
                    fee_bit = f" (Fee: {c_obj.price:,.0f})" if c_obj.price else ""
                    acad_lines.append(f"Selected Course: {c_obj.title}{fee_bit}")
            except Exception:
                session.rollback()
        for attr, lbl in (
            ("education_level", "Education Level"),
            ("academic_background", "Academic Background"),
            ("gpa", "GPA / Score"),
            ("background_details", "Background Details"),
            ("career_goal", "Career Goal"),
            ("course_plan", "Course Plan"),
        ):
            v = getattr(ld, attr, None)
            if v:
                acad_lines.append(f"{lbl}: {v}")
    if acad_lines:
        sections.append("STUDENT / APPLICANT PROFILE:\n" + "\n".join(f"- {x}" for x in acad_lines))

    # --- Section E: Lead's Business Profile, AI Research, SWOT, SEO Audit & Live Website Snapshot ---
    biz_intel_lines = []
    if cp:
        if cp.services_offered:
            biz_intel_lines.append(f"Services Their Business Offers: {cp.services_offered}")
        if getattr(cp, "services_requested", None):
            biz_intel_lines.append(f"Services They Requested From Us: {cp.services_requested}")
        if getattr(cp, "recommended_services", None):
            rec = ", ".join(cp.recommended_services) if isinstance(cp.recommended_services, list) else str(cp.recommended_services)
            biz_intel_lines.append(f"Recommended Services for Them: {rec}")
        if cp.targetKeywords:
            biz_intel_lines.append("Target Keywords: " + ", ".join(cp.targetKeywords[:15]))
        if getattr(cp, "seoStrategy", None):
            biz_intel_lines.append(f"SEO Strategy: {cp.seoStrategy[:300]}")
        if getattr(cp, "cms_type", None):
            biz_intel_lines.append(f"Website Tech / CMS: {cp.cms_type}")
        if getattr(cp, "business_category", None):
            biz_intel_lines.append(f"Business Category: {cp.business_category}")
        if getattr(cp, "employee_count", None) or getattr(cp, "team_size_estimate", None):
            biz_intel_lines.append(f"Team Size: {cp.employee_count or cp.team_size_estimate}")
        if getattr(cp, "revenue_range", None):
            biz_intel_lines.append(f"Revenue Range: {cp.revenue_range}")
        if getattr(cp, "google_rating", None):
            biz_intel_lines.append(f"Google Business Rating: {cp.google_rating} stars ({cp.google_reviews or 0} reviews)")

    # Stored AI Analysis Results on Lead
    has_deep_research = False
    if ld and ld.ai_analysis_results:
        formatted_ai = _format_ai_analysis(ld.ai_analysis_results)
        if formatted_ai:
            has_deep_research = True
            biz_intel_lines.append("AI Business Research:\n" + formatted_ai)

    # Stored ClientResearch record
    try:
        cr_stmt = None
        if ld and cp:
            cr_stmt = select(db.ClientResearch).where((db.ClientResearch.lead_id == ld.id) | (db.ClientResearch.client_id == cp.id))
        elif ld:
            cr_stmt = select(db.ClientResearch).where(db.ClientResearch.lead_id == ld.id)
        elif cp:
            cr_stmt = select(db.ClientResearch).where(db.ClientResearch.client_id == cp.id)
        if cr_stmt is not None:
            cr = session.exec(_scoped(cr_stmt, db.ClientResearch, eff_tid).order_by(db.ClientResearch.id.desc()).limit(1)).first()
            if cr:
                has_deep_research = True
                for attr, lbl in (
                    ("company_overview", "Company Overview"),
                    ("pain_points", "Identified Pain Points"),
                    ("business_goals", "Business Goals"),
                    ("tech_stack", "Tech Stack"),
                    ("competitors", "Competitors"),
                    ("key_decision_makers", "Decision Makers"),
                    ("recent_news", "Recent News"),
                ):
                    val = getattr(cr, attr, None)
                    if val:
                        v_txt = ", ".join(map(str, val)) if isinstance(val, list) else (json.dumps(val) if isinstance(val, dict) else str(val))
                        biz_intel_lines.append(f"{lbl}: {v_txt[:320]}")
    except Exception:
        session.rollback()

    # SWOT Analysis
    swot = (getattr(ld, "swot_analysis", None) if ld else None) or (getattr(cp, "swot_analysis", None) if cp else None)
    if swot:
        has_deep_research = True
        biz_intel_lines.append(f"SWOT Analysis: {str(swot).strip()[:500]}")

    # SEO Audit & Google Radar Competitor Analysis
    if cp:
        try:
            seo = session.exec(
                _scoped(select(db.SEOAudit).where(db.SEOAudit.clientId == cp.id), db.SEOAudit, eff_tid)
                .order_by(db.SEOAudit.id.desc()).limit(1)
            ).first()
            if seo:
                biz_intel_lines.append(
                    f"SEO Audit: Health Score {seo.health_score}/100, Mobile Speed {seo.page_speed_mobile}, Desktop Speed {seo.page_speed_desktop}"
                )
        except Exception:
            session.rollback()

    try:
        rad_stmt = None
        if ld:
            rad_stmt = select(db.RadarAnalysis).where(db.RadarAnalysis.lead_id == ld.id)
        elif cp:
            rad_stmt = select(db.RadarAnalysis).where(db.RadarAnalysis.client_id == cp.id)
        if rad_stmt is not None:
            rad = session.exec(_scoped(rad_stmt, db.RadarAnalysis, eff_tid).order_by(db.RadarAnalysis.id.desc()).limit(1)).first()
            if rad:
                biz_intel_lines.append(
                    f"Local Market Radar: Google Rating {rad.target_rating} ({rad.target_reviews} reviews), "
                    f"{rad.competitor_count} nearby competitors in {rad.target_category or 'their category'}"
                )
    except Exception:
        session.rollback()

    # LIVE Website Snapshot if the lead has their OWN external business website and hasn't been analyzed yet!
    if external_web and not has_deep_research:
        web_digest = fetch_website_snapshot(external_web)
        if web_digest:
            biz_intel_lines.append(f"Live Snapshot of Lead's Website ({external_web}):\n{web_digest}")

    if biz_intel_lines:
        sections.append("LEAD'S BUSINESS & MARKET INTELLIGENCE:\n" + "\n".join(f"- {x}" for x in biz_intel_lines))

    # --- Section F: All Notes (Lead.notes + LeadNote + ClientNote + Remark) ---
    note_items: List[str] = []
    if ld and ld.notes:
        note_items.append(f"Lead Notes: {ld.notes.strip()[:1200]}")
    if ct and ct.notes and (not ld or ct.notes != ld.notes):
        note_items.append(f"Contact Notes: {ct.notes.strip()[:600]}")

    if ld:
        try:
            lnotes = session.exec(
                _scoped(select(db.LeadNote).where(db.LeadNote.lead_id == ld.id), db.LeadNote, eff_tid)
                .order_by(db.LeadNote.id.desc()).limit(6)
            ).all()
            for n in lnotes:
                if n.content:
                    who = f" ({n.author_name})" if n.author_name else ""
                    note_items.append(f"Rep Note{who}: {n.content.strip()[:350]}")
        except Exception:
            session.rollback()

    if ld or cp:
        try:
            cn_stmt = (
                select(db.ClientNote).where((db.ClientNote.lead_id == ld.id) | (db.ClientNote.client_id == cp.id))
                if (ld and cp)
                else (select(db.ClientNote).where(db.ClientNote.lead_id == ld.id) if ld else select(db.ClientNote).where(db.ClientNote.client_id == cp.id))
            )
            cnotes = session.exec(_scoped(cn_stmt, db.ClientNote, eff_tid).order_by(db.ClientNote.id.desc()).limit(5)).all()
            for cn in cnotes:
                if cn.content:
                    note_items.append(f"Note: {cn.content.strip()[:350]}")
        except Exception:
            session.rollback()

    if note_items:
        sections.append("NOTES:\n" + "\n".join(f"- {x}" for x in note_items))

    # --- Section G: Prior Calls, Conversations, Emails, Quotes & Follow-Ups ---
    history_lines: List[str] = []

    # 1) Previous AI Calls
    try:
        call_stmt = None
        if ld:
            call_stmt = select(db.AICall).where(db.AICall.lead_id == ld.id)
        elif etype and eid:
            call_stmt = select(db.AICall).where(db.AICall.entity_type == etype, db.AICall.entity_id == eid)
        if call_stmt is not None:
            past_calls = session.exec(
                _scoped(call_stmt, db.AICall, eff_tid).order_by(db.AICall.id.desc()).limit(4)
            ).all()
            for pc in past_calls:
                if pc.summary or pc.important_notes or pc.outcome:
                    dt_str = pc.created_at.strftime("%d %b") if pc.created_at else "earlier"
                    bits = [f"Past Call ({dt_str}, outcome={pc.outcome or pc.status})"]
                    if pc.summary:
                        bits.append(pc.summary[:260])
                    if pc.important_notes:
                        bits.append(f"Important: {pc.important_notes[:200]}")
                    if pc.next_steps:
                        bits.append(f"Next step: {pc.next_steps[:160]}")
                    history_lines.append(" — ".join(bits))
    except Exception:
        session.rollback()

    # 2) Logged Conversations (WhatsApp / Meetings / Manual Calls / Emails analyzed in ConversationLog)
    if ld or cp:
        try:
            conv_stmt = (
                select(db.ConversationLog).where((db.ConversationLog.lead_id == ld.id) | (db.ConversationLog.client_id == cp.id))
                if (ld and cp)
                else (select(db.ConversationLog).where(db.ConversationLog.lead_id == ld.id) if ld else select(db.ConversationLog).where(db.ConversationLog.client_id == cp.id))
            )
            convs = session.exec(_scoped(conv_stmt, db.ConversationLog, eff_tid).order_by(db.ConversationLog.id.desc()).limit(4)).all()
            for cv in convs:
                summary = (cv.ai_summary or cv.description or "").strip()
                if summary:
                    extra = []
                    if cv.requirements:
                        extra.append(f"Requirements: {', '.join(map(str, cv.requirements[:4])) if isinstance(cv.requirements, list) else str(cv.requirements)[:150]}")
                    if cv.objections:
                        extra.append(f"Objections: {', '.join(map(str, cv.objections[:4])) if isinstance(cv.objections, list) else str(cv.objections)[:150]}")
                    history_lines.append(
                        f"Past {cv.type or 'Conversation'} ({cv.title or 'log'}): {summary[:260]}"
                        + (" | " + " | ".join(extra) if extra else "")
                    )
        except Exception:
            session.rollback()

    # 3) Quotes, Proposals, Deals & Pending Follow-Ups
    if ld or cp:
        try:
            q_stmt = (
                select(db.CRMQuote).where((db.CRMQuote.lead_id == ld.id) | (db.CRMQuote.client_id == cp.id))
                if (ld and cp)
                else (select(db.CRMQuote).where(db.CRMQuote.lead_id == ld.id) if ld else select(db.CRMQuote).where(db.CRMQuote.client_id == cp.id))
            )
            quotes = session.exec(_scoped(q_stmt, db.CRMQuote, eff_tid).order_by(db.CRMQuote.id.desc()).limit(3)).all()
            for q in quotes:
                history_lines.append(
                    f"Quote Sent ({q.quote_number} - {q.title}): {q.grand_total:g} {q.currency}, status={q.status}"
                )
        except Exception:
            session.rollback()

        try:
            p_stmt = (
                select(db.Proposal).where((db.Proposal.lead_id == ld.id) | (db.Proposal.client_id == cp.id))
                if (ld and cp)
                else (select(db.Proposal).where(db.Proposal.lead_id == ld.id) if ld else select(db.Proposal).where(db.Proposal.client_id == cp.id))
            )
            props = session.exec(_scoped(p_stmt, db.Proposal, eff_tid).order_by(db.Proposal.id.desc()).limit(3)).all()
            for pr in props:
                val_bit = f" ({pr.total_value:g} {pr.currency})" if pr.total_value else ""
                history_lines.append(f"Proposal ({pr.title}){val_bit}: status={pr.status}")
        except Exception:
            session.rollback()

        try:
            fu_stmt = (
                select(db.FollowUp).where((db.FollowUp.lead_id == ld.id) | (db.FollowUp.client_id == cp.id))
                if (ld and cp)
                else (select(db.FollowUp).where(db.FollowUp.lead_id == ld.id) if ld else select(db.FollowUp).where(db.FollowUp.client_id == cp.id))
            )
            fus = session.exec(_scoped(fu_stmt, db.FollowUp, eff_tid).order_by(db.FollowUp.id.desc()).limit(3)).all()
            for fu in fus:
                due_bit = f" due {fu.due_at.strftime('%d %b %H:%M')}" if fu.due_at else ""
                reason = fu.notes or fu.ai_reason or fu.title
                history_lines.append(f"Follow-up ({fu.status}{due_bit}): {(reason or '')[:200]}")
        except Exception:
            session.rollback()

    if ld and ld.follow_up_reason:
        history_lines.append(f"Lead Follow-Up Reason: {ld.follow_up_reason[:220]}")

    if history_lines:
        sections.append("PRIOR INTERACTIONS, QUOTES & FOLLOW-UP HISTORY:\n" + "\n".join(f"- {x}" for x in history_lines))

    # --- Section H: Optional Student Counsellor Mode Brief ---
    student_counselling = False
    if ld and eff_tid:
        try:
            from modules import student_counsellor
            if student_counsellor.counsellor_enabled(eff_tid):
                sections.append(student_counsellor.counselling_brief(session, eff_tid))
                student_counselling = True
        except Exception as exc:
            print(f"[call_intelligence] counselling brief skipped for lead {ld.id}: {exc}")

    info.update(
        name=compat_name,
        company=compat_company,
        industry=compat_industry,
        website=external_web or compat_website,
        notes=compat_notes,
        phone=compat_phone,
        email=compat_email,
        person_name=person_name,
        business_name=business_name,
        contact_role=contact_role,
        is_inbound_enquiry=bool(is_tenant_page or enquiry_lines),
        has_prior_history=bool(history_lines),
        context="\n\n".join(filter(None, sections)),
    )
    if student_counselling:
        info["student_counselling"] = True
    return info
