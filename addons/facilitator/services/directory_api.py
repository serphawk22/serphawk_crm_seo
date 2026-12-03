"""
Read-only CRM directory for the Facilitator UI (TS routes/directory.ts + routes/users.ts in AUTH_MODE=crm):
users (CRM users of the tenant), companies (CRM clients + leads, ids "client:N" / "lead:N"), contacts (CRM
contacts) and the typeahead search. Nothing is ever written to the CRM database.

Visibility: lists and searches go through the CRM's ORM hook (tenant + sales visibility) and also filter the
tenant explicitly; by-id lookups only filter the tenant (same rule as directory.py).
"""
from typing import Dict, Iterable, List, Optional, Tuple

from sqlalchemy import func, or_
from sqlmodel import select

from database import ClientProfile, Contact, Lead, User

from .. import directory
from ..db import require_tenant
from ..directory import _like, _read_session, parse_company_ref
from ..permissions import map_crm_role

LIST_LIMIT_DEFAULT = 50


def _iso(dt) -> Optional[str]:
    if dt is None:
        return None
    from .meetings_mapper import iso
    return iso(dt)


def _offset(cursor: Optional[str]) -> int:
    try:
        return max(0, int(cursor)) if cursor not in (None, "") else 0
    except (TypeError, ValueError):
        return 0


# ───────────────────────── users ─────────────────────────

def user_dto(u: User, tenant_tz: str) -> dict:
    return {"id": str(u.id), "email": u.email, "name": u.name or u.email, "role": map_crm_role(u.role) or "VIEWER",
            "status": "ACTIVE" if u.is_active else "DEACTIVATED", "teamId": None,
            "timezone": directory.valid_timezone(u.timezone) or tenant_tz, "createdAt": _iso(u.createdAt)}


def list_users(q: Optional[str] = None, role: Optional[str] = None, status: Optional[str] = None) -> List[dict]:
    """Users of the tenant who can use Facilitator. Default: ACTIVE only."""
    tid = require_tenant()
    tz = directory.tenant_info(tid)["timezone"]
    stmt = select(User).where(User.tenant_id == tid)
    want_active = (status or "ACTIVE") == "ACTIVE"
    if status in (None, "ACTIVE", "DEACTIVATED"):
        stmt = stmt.where(User.is_active == want_active)  # noqa: E712
    else:
        return []   # INVITED: the CRM has no invited state
    if q and q.strip():
        pattern = _like(q)
        stmt = stmt.where(or_(func.lower(User.name).like(pattern, escape="\\"),
                              func.lower(User.email).like(pattern, escape="\\")))
    with _read_session() as s:
        rows = s.exec(stmt.order_by(User.name, User.id).execution_options(skip_tenant=True)).all()
    out = [user_dto(u, tz) for u in rows if map_crm_role(u.role)]
    if role:
        out = [u for u in out if u["role"] == role]
    return out


def get_user(user_id: int) -> Optional[dict]:
    tid = require_tenant()
    with _read_session() as s:
        u = s.exec(select(User).where(User.tenant_id == tid, User.id == int(user_id))
                   .execution_options(skip_tenant=True)).first()
    if u is None or not map_crm_role(u.role):
        return None
    return user_dto(u, directory.tenant_info(tid)["timezone"])


def active_internal_users(ids: Iterable) -> Dict[int, dict]:
    """By-id lookup of users that may own/attend meetings: active, in the tenant, with a Facilitator role."""
    found = directory.users_by_ids(ids)
    return {uid: u for uid, u in found.items() if u.get("isActive") and map_crm_role(u.get("role"))}


# ───────────────────────── contacts ─────────────────────────

def _contact_full_name(c: Contact) -> str:
    return c.full_name or " ".join(p for p in (c.first_name, c.last_name) if p) or (c.email or "")


def contact_by_email(email: str) -> Optional[dict]:
    """Tenant contact with this email (case-insensitive), lowest id first."""
    if not email:
        return None
    tid = require_tenant()
    with _read_session() as s:
        c = s.exec(select(Contact).where(Contact.tenant_id == tid, func.lower(Contact.email) == email.strip().lower())
                   .order_by(Contact.id).execution_options(skip_tenant=True)).first()
    return directory._contact_dto(c) if c else None


def _companies_for(contacts: List[Contact]) -> Dict[str, dict]:
    refs = []
    for c in contacts:
        if c.client_id:
            refs.append(f"client:{c.client_id}")
        elif c.lead_id:
            refs.append(f"lead:{c.lead_id}")
    return directory.companies_by_refs(refs)


def contact_dto(c: Contact, companies: Dict[str, dict]) -> dict:
    ref = f"client:{c.client_id}" if c.client_id else (f"lead:{c.lead_id}" if c.lead_id else None)
    co = companies.get(ref) if ref else None
    created = _iso(getattr(c, "created_at", None))
    return {"id": str(c.id), "firstName": c.first_name or "", "lastName": c.last_name or "",
            "fullName": _contact_full_name(c), "email": c.email, "phone": c.mobile_number, "title": c.designation,
            "company": {"id": co["id"], "name": co["name"]} if co else None,
            "externalId": str(c.id), "externalSource": "crm", "createdAt": created, "updatedAt": created}


def list_contacts(q: Optional[str] = None, company: Optional[str] = None, cursor: Optional[str] = None,
                  limit: int = LIST_LIMIT_DEFAULT) -> dict:
    tid = require_tenant()
    offset = _offset(cursor)
    stmt = select(Contact).where(Contact.tenant_id == tid)
    if company:
        kind, cid = parse_company_ref(company)
        stmt = stmt.where(Contact.client_id == cid if kind == "client" else Contact.lead_id == cid)
    if q and q.strip():
        pattern = _like(q)
        stmt = stmt.where(or_(func.lower(Contact.full_name).like(pattern, escape="\\"),
                              func.lower(Contact.first_name).like(pattern, escape="\\"),
                              func.lower(Contact.last_name).like(pattern, escape="\\"),
                              func.lower(Contact.email).like(pattern, escape="\\")))
    stmt = stmt.order_by(Contact.first_name, Contact.last_name, Contact.id).offset(offset).limit(limit + 1)
    with _read_session() as s:
        rows = s.exec(stmt).all()    # CRM ORM hook: tenant + sales visibility
    page = rows[:limit]
    companies = _companies_for(page)
    return {"items": [contact_dto(c, companies) for c in page],
            "nextCursor": str(offset + limit) if len(rows) > limit else None}


def get_contact(contact_id: int) -> Optional[dict]:
    tid = require_tenant()
    with _read_session() as s:
        c = s.exec(select(Contact).where(Contact.tenant_id == tid, Contact.id == int(contact_id))
                   .execution_options(skip_tenant=True)).first()
    if c is None:
        return None
    return contact_dto(c, _companies_for([c]))


# ───────────────────────── companies (clients + leads) ─────────────────────────

def _domain(website: Optional[str]) -> Optional[str]:
    if not website:
        return None
    from urllib.parse import urlsplit
    raw = website if "://" in website else f"https://{website}"
    try:
        host = (urlsplit(raw).hostname or "").lower()
    except ValueError:
        return None
    return host[4:] if host.startswith("www.") else (host or None)


def _contact_counts(client_ids: List[int], lead_ids: List[int]) -> Tuple[Dict[int, int], Dict[int, int]]:
    tid = require_tenant()
    cc, lc = {}, {}
    with _read_session() as s:
        if client_ids:
            cc = dict(s.exec(select(Contact.client_id, func.count(Contact.id))
                             .where(Contact.tenant_id == tid, Contact.client_id.in_(client_ids))
                             .group_by(Contact.client_id).execution_options(skip_tenant=True)).all())
        if lead_ids:
            lc = dict(s.exec(select(Contact.lead_id, func.count(Contact.id))
                             .where(Contact.tenant_id == tid, Contact.lead_id.in_(lead_ids))
                             .group_by(Contact.lead_id).execution_options(skip_tenant=True)).all())
    return cc, lc


def _client_company(c: ClientProfile, count: int) -> dict:
    created = _iso(getattr(c, "createdAt", None) or getattr(c, "created_at", None))
    return {"id": f"client:{c.id}", "name": c.companyName or c.projectName or f"Client #{c.id}",
            "domain": _domain(c.websiteUrl), "industry": None, "website": c.websiteUrl, "phone": c.phone,
            "contactCount": count, "externalId": f"client:{c.id}", "externalSource": "crm",
            "createdAt": created, "updatedAt": created}


def _lead_company(l: Lead, count: int) -> dict:
    created = _iso(getattr(l, "created_at", None))
    return {"id": f"lead:{l.id}", "name": l.company_name or f"Lead #{l.id}", "domain": _domain(l.website),
            "industry": l.industry, "website": l.website, "phone": l.phone, "contactCount": count,
            "externalId": f"lead:{l.id}", "externalSource": "crm", "createdAt": created,
            "updatedAt": _iso(getattr(l, "updated_at", None)) or created}


def list_companies(q: Optional[str] = None, cursor: Optional[str] = None, limit: int = LIST_LIMIT_DEFAULT) -> dict:
    """Clients first, then leads, each by name (CRM visibility rules apply). Cursor = offset."""
    tid = require_tenant()
    offset = _offset(cursor)
    cstmt = select(ClientProfile).where(ClientProfile.tenant_id == tid)
    lstmt = select(Lead).where(Lead.tenant_id == tid)
    if q and q.strip():
        pattern = _like(q)
        cstmt = cstmt.where(func.lower(ClientProfile.companyName).like(pattern, escape="\\"))
        lstmt = lstmt.where(func.lower(Lead.company_name).like(pattern, escape="\\"))
    with _read_session() as s:
        n_clients = s.exec(select(func.count()).select_from(cstmt.subquery())).one()
        clients, leads = [], []
        if offset < n_clients:
            clients = s.exec(cstmt.order_by(ClientProfile.companyName, ClientProfile.id)
                             .offset(offset).limit(limit + 1)).all()
        if len(clients) <= limit:
            lead_offset = max(0, offset - n_clients)
            leads = s.exec(lstmt.order_by(Lead.company_name, Lead.id).offset(lead_offset)
                           .limit(limit + 1 - len(clients))).all()
    rows = [("client", c) for c in clients] + [("lead", l) for l in leads]
    page = rows[:limit]
    cc, lc = _contact_counts([r.id for k, r in page if k == "client"], [r.id for k, r in page if k == "lead"])
    items = [_client_company(r, cc.get(r.id, 0)) if k == "client" else _lead_company(r, lc.get(r.id, 0))
             for k, r in page]
    return {"items": items, "nextCursor": str(offset + limit) if len(rows) > limit else None}


def get_company(ref: str) -> Optional[dict]:
    tid = require_tenant()
    kind, rid = parse_company_ref(ref)
    model = ClientProfile if kind == "client" else Lead
    with _read_session() as s:
        row = s.exec(select(model).where(model.tenant_id == tid, model.id == rid)
                     .execution_options(skip_tenant=True)).first()
    if row is None:
        return None
    cc, lc = _contact_counts([rid] if kind == "client" else [], [rid] if kind == "lead" else [])
    return _client_company(row, cc.get(rid, 0)) if kind == "client" else _lead_company(row, lc.get(rid, 0))


def company_ids_matching(q: str, cap: int = 500) -> Tuple[List[int], List[int]]:
    """Client and lead ids of the tenant whose name contains ``q`` (meeting list/calendar text search)."""
    tid = require_tenant()
    pattern = _like(q)
    with _read_session() as s:
        clients = s.exec(select(ClientProfile.id).where(
            ClientProfile.tenant_id == tid, func.lower(ClientProfile.companyName).like(pattern, escape="\\"))
            .limit(cap).execution_options(skip_tenant=True)).all()
        leads = s.exec(select(Lead.id).where(
            Lead.tenant_id == tid, func.lower(Lead.company_name).like(pattern, escape="\\"))
            .limit(cap).execution_options(skip_tenant=True)).all()
    return list(clients), list(leads)


# ───────────────────────── typeahead ─────────────────────────

def search(q: str, types: List[str], limit: int) -> dict:
    """DirectorySearchResult: {users: [{id,name,email}], contacts: [{id,name,email,company}],
    companies: [{id,name,domain}]}."""
    users, contacts, companies = [], [], []
    if "users" in types:
        users = [{"id": str(u["id"]), "name": u["name"], "email": u["email"]}
                 for u in directory.search_users(q, limit=limit)]
    if "contacts" in types:
        found = directory.search_contacts(q, limit=limit)
        cos = directory.companies_by_refs([c["companyId"] for c in found if c.get("companyId")])
        contacts = [{"id": str(c["id"]), "name": c["name"], "email": c["email"],
                     "company": ({"id": cos[c["companyId"]]["id"], "name": cos[c["companyId"]]["name"]}
                                 if c.get("companyId") in cos else None)} for c in found]
    if "companies" in types:
        companies = [{"id": c["id"], "name": c["name"], "domain": _domain(c.get("website"))}
                     for c in directory.search_companies(q, limit=limit)]
    return {"users": users, "contacts": contacts, "companies": companies}
