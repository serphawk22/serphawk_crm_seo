"""
READ-ONLY lookups of CRM records in neondb through the CRM's own session/engine: tenant users, contacts,
leads, clients (Facilitator "companies" = clients and leads, ids "client:12" / "lead:5") and the tenant.

Nothing here ever adds, updates, deletes or commits. ``database.engine`` is looked up on every call (the
CRM's test support swaps it for an in-memory engine).

By-id lookups (names/emails for display) use ``skip_tenant`` with an explicit ``tenant_id`` filter, so a
meeting shows its participants' and companies' names even when the CRM would hide that lead from a sales
user's own lists. Searches (pickers) keep the CRM's visibility rules: they run through the CRM's ORM hook
(tenant + sales scoping) and also filter the tenant explicitly.
"""
from contextlib import contextmanager
from typing import Dict, Iterable, List, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_
from sqlmodel import Session, select

import database
from database import ClientProfile, Contact, Lead, Tenant, User

from . import config
from .db import require_tenant
from .permissions import map_crm_role


@contextmanager
def _read_session():
    session = Session(database.engine)
    try:
        yield session
    finally:
        session.close()  # releases the connection; its transaction is rolled back, nothing is ever persisted


def _ids(values: Iterable) -> List[int]:
    out = []
    for v in values or ():
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            continue
    return sorted(set(out))


def valid_timezone(tz: Optional[str]) -> Optional[str]:
    if not tz or not isinstance(tz, str):
        return None
    try:
        ZoneInfo(tz)
        return tz
    except Exception:
        return None


def _like(q: str) -> str:
    q = (q or "").strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{q.lower()}%"


# ───────────────────────── tenant ─────────────────────────

def tenant_info(tenant_id: Optional[int] = None) -> dict:
    """{id, name, slug, timezone} of the CRM company (name = brand name, else company name)."""
    tid = int(tenant_id or require_tenant())
    from modules import tenant_settings
    settings = tenant_settings.get_settings(tid)
    with _read_session() as s:
        tenant = s.exec(select(Tenant).where(Tenant.id == tid).execution_options(skip_tenant=True)).first()
    name = (settings.get("brand_name") or (tenant.business_name if tenant else None)
            or (tenant.name if tenant else None) or config.default_company_name())
    return {"id": tid, "name": name, "slug": f"{config.crm_source()}-{tid}".lower(),
            "timezone": valid_timezone(settings.get("timezone")) or "UTC"}


# ───────────────────────── users ─────────────────────────

def _user_dto(u: User) -> dict:
    return {"id": u.id, "name": u.name or u.email, "email": u.email, "role": u.role,
            "timezone": valid_timezone(u.timezone), "isActive": bool(u.is_active)}


def get_user(user_id: int, tenant_id: Optional[int] = None) -> Optional[dict]:
    return users_by_ids([user_id], tenant_id).get(int(user_id))


def users_by_ids(ids: Iterable, tenant_id: Optional[int] = None) -> Dict[int, dict]:
    ids = _ids(ids)
    if not ids:
        return {}
    tid = int(tenant_id or require_tenant())
    rows = []
    chunk_size = 500
    with _read_session() as s:
        for i in range(0, len(ids), chunk_size):
            chunk = ids[i:i + chunk_size]
            rows.extend(s.exec(select(User).where(User.tenant_id == tid, User.id.in_(chunk))
                               .execution_options(skip_tenant=True)).all())
    return {u.id: _user_dto(u) for u in rows}


def search_users(q: str = "", limit: int = 20, tenant_id: Optional[int] = None, internal_only: bool = True) -> List[dict]:
    """Active users of the tenant (by default only roles that can use Facilitator), by name/email."""
    tid = int(tenant_id or require_tenant())
    stmt = select(User).where(User.tenant_id == tid, User.is_active == True)  # noqa: E712
    if q and q.strip():
        pattern = _like(q)
        stmt = stmt.where(or_(func.lower(User.name).like(pattern, escape="\\"),
                              func.lower(User.email).like(pattern, escape="\\")))
    with _read_session() as s:
        rows = s.exec(stmt.order_by(User.name, User.id).execution_options(skip_tenant=True)).all()
    out = [_user_dto(u) for u in rows if not internal_only or map_crm_role(u.role)]
    return out[: max(1, min(int(limit), 100))]


# ───────────────────────── contacts ─────────────────────────

def _contact_dto(c: Contact) -> dict:
    name = c.full_name or " ".join(p for p in (c.first_name, c.last_name) if p) or (c.email or "")
    company = f"client:{c.client_id}" if c.client_id else (f"lead:{c.lead_id}" if c.lead_id else None)
    return {"id": c.id, "firstName": c.first_name, "lastName": c.last_name or "", "name": name, "email": c.email,
            "phone": c.mobile_number, "title": c.designation, "companyId": company,
            "clientId": c.client_id, "leadId": c.lead_id}


def contacts_by_ids(ids: Iterable, tenant_id: Optional[int] = None) -> Dict[int, dict]:
    ids = _ids(ids)
    if not ids:
        return {}
    tid = int(tenant_id or require_tenant())
    rows = []
    chunk_size = 500
    with _read_session() as s:
        for i in range(0, len(ids), chunk_size):
            chunk = ids[i:i + chunk_size]
            rows.extend(s.exec(select(Contact).where(Contact.tenant_id == tid, Contact.id.in_(chunk))
                               .execution_options(skip_tenant=True)).all())
    return {c.id: _contact_dto(c) for c in rows}


def search_contacts(q: str = "", limit: int = 20, tenant_id: Optional[int] = None,
                    company: Optional[str] = None) -> List[dict]:
    tid = int(tenant_id or require_tenant())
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
    stmt = stmt.order_by(Contact.first_name, Contact.id).limit(max(1, min(int(limit), 100)))
    with _read_session() as s:
        rows = s.exec(stmt).all()   # CRM ORM hook: tenant + sales visibility
    return [_contact_dto(c) for c in rows]


# ───────────────────────── companies: clients + leads ─────────────────────────

def parse_company_ref(ref: str) -> Tuple[str, int]:
    """"client:12" -> ("client", 12); "lead:5" -> ("lead", 5). Raises ValueError otherwise."""
    if not isinstance(ref, str) or ":" not in ref:
        raise ValueError("Company id must look like client:<id> or lead:<id>")
    kind, _, raw = ref.partition(":")
    if kind not in ("client", "lead") or not raw.isdigit() or int(raw) < 1:
        raise ValueError("Company id must look like client:<id> or lead:<id>")
    return kind, int(raw)


def company_ref(kind: str, row_id: int) -> str:
    return f"{kind}:{int(row_id)}"


def _client_dto(c: ClientProfile, email: Optional[str] = None) -> dict:
    return {"id": company_ref("client", c.id), "kind": "client", "crmId": c.id,
            "name": c.companyName or c.projectName or f"Client #{c.id}",
            "email": email, "phone": c.phone, "website": c.websiteUrl}


def _lead_dto(l: Lead) -> dict:
    return {"id": company_ref("lead", l.id), "kind": "lead", "crmId": l.id, "name": l.company_name or f"Lead #{l.id}",
            "email": l.email, "phone": l.phone, "website": l.website}


def clients_by_ids(ids: Iterable, tenant_id: Optional[int] = None) -> Dict[int, dict]:
    ids = _ids(ids)
    if not ids:
        return {}
    tid = int(tenant_id or require_tenant())
    rows = []
    chunk_size = 500
    with _read_session() as s:
        for i in range(0, len(ids), chunk_size):
            chunk = ids[i:i + chunk_size]
            rows.extend(s.exec(select(ClientProfile).where(ClientProfile.tenant_id == tid, ClientProfile.id.in_(chunk))
                               .execution_options(skip_tenant=True)).all())
        user_ids = _ids(r.userId for r in rows if r.userId)
        emails = {}
        if user_ids:
            for i in range(0, len(user_ids), chunk_size):
                u_chunk = user_ids[i:i + chunk_size]
                emails.update(dict(s.exec(select(User.id, User.email).where(User.id.in_(u_chunk))
                                          .execution_options(skip_tenant=True)).all()))
    return {c.id: _client_dto(c, emails.get(c.userId)) for c in rows}


def leads_by_ids(ids: Iterable, tenant_id: Optional[int] = None) -> Dict[int, dict]:
    ids = _ids(ids)
    if not ids:
        return {}
    tid = int(tenant_id or require_tenant())
    rows = []
    chunk_size = 500
    with _read_session() as s:
        for i in range(0, len(ids), chunk_size):
            chunk = ids[i:i + chunk_size]
            rows.extend(s.exec(select(Lead).where(Lead.tenant_id == tid, Lead.id.in_(chunk))
                               .execution_options(skip_tenant=True)).all())
    return {l.id: _lead_dto(l) for l in rows}


def companies_by_refs(refs: Iterable[str], tenant_id: Optional[int] = None) -> Dict[str, dict]:
    clients, leads = [], []
    for ref in refs or ():
        try:
            kind, rid = parse_company_ref(ref)
        except ValueError:
            continue
        (clients if kind == "client" else leads).append(rid)
    out = {d["id"]: d for d in clients_by_ids(clients, tenant_id).values()}
    out.update({d["id"]: d for d in leads_by_ids(leads, tenant_id).values()})
    return out


def search_companies(q: str = "", limit: int = 20, tenant_id: Optional[int] = None) -> List[dict]:
    """Clients first, then leads, by name (CRM visibility rules apply)."""
    tid = int(tenant_id or require_tenant())
    limit = max(1, min(int(limit), 100))
    cstmt = select(ClientProfile).where(ClientProfile.tenant_id == tid)
    lstmt = select(Lead).where(Lead.tenant_id == tid)
    if q and q.strip():
        pattern = _like(q)
        cstmt = cstmt.where(func.lower(ClientProfile.companyName).like(pattern, escape="\\"))
        lstmt = lstmt.where(func.lower(Lead.company_name).like(pattern, escape="\\"))
    with _read_session() as s:
        clients = s.exec(cstmt.order_by(ClientProfile.companyName, ClientProfile.id).limit(limit)).all()
        leads = s.exec(lstmt.order_by(Lead.company_name, Lead.id).limit(limit)).all()
    out = [_client_dto(c) for c in clients] + [_lead_dto(l) for l in leads]
    return out[:limit]


# ───────────────────────── tasks ─────────────────────────

def _task_dto(t, assignee_name: Optional[str] = None) -> dict:
    return {
        "id": t.id,
        "title": t.title,
        "status": t.status,
        "priority": t.priority,
        "dueDate": t.due_date,
        "assignedTo": t.assigned_to,
        "assigneeName": assignee_name,
        "clientId": t.client_id,
        "leadId": t.lead_id,
        "projectId": t.project_id,
        "meetingId": getattr(t, "meeting_id", None),
        "actionItemId": getattr(t, "action_item_id", None),
        "isUnavailable": False,
    }


def crm_tasks_by_ids(ids: Iterable, tenant_id: Optional[int] = None) -> Dict[int, dict]:
    """Read-only lookup of CRM tasks by ids for the active tenant."""
    task_ids = _ids(ids)
    if not task_ids:
        return {}
    tid = int(tenant_id or require_tenant())
    try:
        from database import Task, User
        with _read_session() as s:
            rows = s.exec(select(Task).where(Task.tenant_id == tid, Task.id.in_(task_ids))
                          .execution_options(skip_tenant=True)).all()
            user_ids = _ids(r.assigned_to for r in rows if r.assigned_to)
            users = dict(s.exec(select(User.id, User.name).where(User.id.in_(user_ids))
                                .execution_options(skip_tenant=True)).all()) if user_ids else {}
        return {t.id: _task_dto(t, users.get(t.assigned_to)) for t in rows}
    except Exception as exc:
        # Fallback when CRM database is temporarily unavailable: return unavailable indicator
        return {
            x: {"id": x, "status": "UNAVAILABLE", "isUnavailable": True, "error": str(exc)}
            for x in task_ids
        }

