"""
Reports (TS server/reports/reports.service.ts): summary, trend, by-employee, by-customer, follow-ups.

Every number is computed over ``scope()``: meetings of the caller's tenant that the caller may read
(permissions.meeting_scope_filter: admins everything, members own + participating), not deleted, starting
in [from, to), optionally filtered by owner (CRM user id) and company (CRM "client:N" / "lead:N").
Follow-up numbers use the caller's task visibility (permissions.task_scope_filter).

Dates are bucketed in the caller's timezone (CRM user timezone, else the company's, else UTC); weeks start
on Monday. The CRM has no teams: ``teamId`` is accepted for contract compatibility and ignored, and
``team`` in by-employee rows is always null.
"""
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import case, exists, func, or_
from sqlmodel import select

from .. import directory
from ..errors import FacError
from ..models import FacMeeting, FacMeetingCompany, FacTask
from ..permissions import can_delete_task, can_edit_task, is_admin, meeting_scope_filter, task_scope_filter

REPORT_NAMES = ("summary", "trend", "by-employee", "by-customer", "follow-ups")
GRANULARITIES = ("day", "week", "month")
REPORT_MAX_RANGE_DAYS = 400
OPEN_TASK = ("TODO", "IN_PROGRESS")
MAX_ROWS = 100_000          # safety cap for rows pulled into memory (bucketing, per-owner task stats)
DAY = timedelta(days=1)

_ISO_OFFSET = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$")


# ───────────────────────── small helpers ─────────────────────────

def iso_z(value: Optional[datetime]) -> Optional[str]:
    """JS Date.toISOString(): UTC, millisecond precision, 'Z'."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    value = value.astimezone(timezone.utc)
    return value.strftime("%Y-%m-%dT%H:%M:%S.") + f"{value.microsecond // 1000:03d}Z"


def date_only(value: Optional[Any]) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)[:10]


def js_round(x: float) -> int:
    """Math.round (half up), not Python's banker's rounding."""
    return int(math.floor(x + 0.5))


def rate(num: int, den: int):
    """Percentage with one decimal (0-100), None when den is 0. Integral values come out as int."""
    if not den:
        return None
    value = js_round(num / den * 1000) / 10
    return int(value) if float(value).is_integer() else value


def zone(tz: Optional[str]) -> ZoneInfo:
    try:
        return ZoneInfo(tz or "UTC")
    except Exception:
        return ZoneInfo("UTC")


def caller_timezone(principal) -> str:
    tz = getattr(principal, "timezone", None) or "UTC"
    return tz if directory.valid_timezone(tz) else "UTC"


def today_in(tz: str) -> date:
    return datetime.now(zone(tz)).date()


def parse_iso_datetime(raw: Optional[str]) -> Optional[datetime]:
    """ISO-8601 date-time WITH an offset (zod z.iso.datetime({offset: true})); None when invalid."""
    if not isinstance(raw, str) or not _ISO_OFFSET.match(raw.strip()):
        return None
    text = raw.strip()
    m = re.match(r"^(.*?\.\d+)(Z|[+-]\d{2}:\d{2})$", text)
    if m:  # Python accepts at most 6 fraction digits
        head, frac = m.group(1).split(".")
        text = f"{head}.{(frac + '000000')[:6]}{m.group(2)}"
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo is not None else None


# ───────────────────────── query ─────────────────────────

@dataclass
class ReportQuery:
    from_raw: str
    to_raw: str
    start: datetime
    end: datetime
    owner_id: Optional[int] = None
    team_id: Optional[str] = None
    company_id: Optional[str] = None
    company: Optional[Tuple[str, int]] = None
    granularity: Optional[str] = None
    extra: Dict[str, str] = field(default_factory=dict)

    def to_payload(self) -> dict:
        """JSON form for background jobs (re-parsed by parse_report_query)."""
        out = {"from": self.from_raw, "to": self.to_raw}
        if self.owner_id is not None:
            out["ownerId"] = str(self.owner_id)
        if self.team_id:
            out["teamId"] = self.team_id
        if self.company_id:
            out["companyId"] = self.company_id
        if self.granularity:
            out["granularity"] = self.granularity
        return out


def parse_report_query(params: Mapping[str, Any]) -> ReportQuery:
    """ReportQuerySchema: from/to ISO date-times with offset, to > from, range <= 400 days; ownerId (CRM user
    id), companyId (client:N / lead:N), teamId (ignored), granularity day|week|month. 400 otherwise."""
    issues: List[dict] = []
    get = (lambda k: params.get(k)) if hasattr(params, "get") else (lambda k: None)
    from_raw, to_raw = get("from"), get("to")
    start, end = parse_iso_datetime(from_raw), parse_iso_datetime(to_raw)
    if start is None:
        issues.append({"path": "from", "message": "Invalid ISO datetime" if from_raw else "Required"})
    if end is None:
        issues.append({"path": "to", "message": "Invalid ISO datetime" if to_raw else "Required"})
    owner_id = None
    raw_owner = get("ownerId")
    if raw_owner not in (None, ""):
        if str(raw_owner).isdigit() and int(raw_owner) > 0:
            owner_id = int(raw_owner)
        else:
            issues.append({"path": "ownerId", "message": "Invalid user id"})
    company = None
    raw_company = get("companyId")
    if raw_company not in (None, ""):
        try:
            company = directory.parse_company_ref(str(raw_company))
        except ValueError as exc:
            issues.append({"path": "companyId", "message": str(exc)})
    granularity = get("granularity") or None
    if granularity is not None and granularity not in GRANULARITIES:
        issues.append({"path": "granularity", "message": "Invalid option: expected one of day|week|month"})
    if start is not None and end is not None:
        span = end - start
        if span <= timedelta(0):
            issues.append({"path": "to", "message": "`to` must be after `from`"})
        elif span > timedelta(days=REPORT_MAX_RANGE_DAYS):
            issues.append({"path": "to", "message": f"Range can be at most {REPORT_MAX_RANGE_DAYS} days"})
    if issues:
        raise FacError.bad_request("Validation failed", issues)
    return ReportQuery(from_raw=from_raw, to_raw=to_raw, start=start, end=end, owner_id=owner_id,
                       team_id=get("teamId") or None, company_id=str(raw_company) if company else None,
                       company=company, granularity=granularity)


# ───────────────────────── scopes ─────────────────────────

def company_column(model, kind: str):
    return model.client_id if kind == "client" else model.lead_id


def scope(q: ReportQuery, principal) -> list:
    """WHERE conditions on FacMeeting: visible to the caller, not deleted, in range, filters."""
    conds = [FacMeeting.tenant_id == principal.tenant_id, meeting_scope_filter(principal),
             FacMeeting.deleted_at.is_(None), FacMeeting.start_at >= q.start, FacMeeting.start_at < q.end]
    if not is_admin(principal):
        # Ordinary members may only query and view reports for their own owned meetings
        if q.owner_id is not None and q.owner_id != principal.user_id:
            raise FacError.forbidden("You can only view report metrics for your own meetings")
        conds.append(FacMeeting.owner_user_id == principal.user_id)
    elif q.owner_id is not None:
        conds.append(FacMeeting.owner_user_id == q.owner_id)
    if q.company is not None:
        kind, cid = q.company
        conds.append(exists(select(FacMeetingCompany.id).where(
            FacMeetingCompany.meeting_id == FacMeeting.id, FacMeetingCompany.tenant_id == principal.tenant_id,
            company_column(FacMeetingCompany, kind) == cid)))
    return conds


def visible_meetings(principal) -> list:
    return [FacMeeting.tenant_id == principal.tenant_id, meeting_scope_filter(principal),
            FacMeeting.deleted_at.is_(None)]


def task_scope(principal) -> list:
    return [FacTask.tenant_id == principal.tenant_id, task_scope_filter(principal), FacTask.deleted_at.is_(None)]


def meeting_ids_in(conds: list):
    return select(FacMeeting.id).where(*conds)


def _company_in(model, client_ids: Iterable[int], lead_ids: Iterable[int]):
    client_ids, lead_ids = list(client_ids), list(lead_ids)
    parts = []
    if client_ids:
        parts.append(model.client_id.in_(client_ids))
    if lead_ids:
        parts.append(model.lead_id.in_(lead_ids))
    return or_(*parts)


def _ref(client_id: Optional[int], lead_id: Optional[int]) -> Optional[str]:
    if client_id:
        return directory.company_ref("client", client_id)
    if lead_id:
        return directory.company_ref("lead", lead_id)
    return None


# ───────────────────────── reports ─────────────────────────

def summary(session, q: ReportQuery, principal) -> dict:
    where = scope(q, principal)
    now = datetime.now(timezone.utc)
    tz = caller_timezone(principal)
    today = today_in(tz)
    by = dict(session.exec(select(FacMeeting.status, func.count(FacMeeting.id)).where(*where)
                           .group_by(FacMeeting.status)).all())
    overdue = session.exec(select(func.count(FacMeeting.id)).where(
        *where, FacMeeting.status == "SCHEDULED", FacMeeting.end_at < now)).one()
    avg = session.exec(select(func.avg(FacMeeting.duration_min)).where(*where, FacMeeting.status == "COMPLETED")).one()
    linked = [*task_scope(principal), FacTask.meeting_id.in_(meeting_ids_in(where))]
    t = dict(session.exec(select(FacTask.status, func.count(FacTask.id)).where(*linked).group_by(FacTask.status)).all())
    overdue_tasks = session.exec(select(func.count(FacTask.id)).where(
        *linked, FacTask.status.in_(OPEN_TASK), FacTask.due_date < today)).one()
    scheduled, completed, cancelled = (int(by.get(s, 0)) for s in ("SCHEDULED", "COMPLETED", "CANCELLED"))
    total = scheduled + completed + cancelled
    overdue = int(overdue or 0)
    return {
        "timezone": tz,
        "total": total,
        "scheduled": scheduled,
        "completed": completed,
        "cancelled": cancelled,
        "overdue": overdue,
        "completionRate": rate(completed, completed + cancelled + overdue),
        "cancellationRate": rate(cancelled, total),
        "avgDurationMin": None if avg is None else js_round(float(avg)),
        "followUps": {
            "created": int(sum(t.values())),
            "open": int(t.get("TODO", 0) + t.get("IN_PROGRESS", 0)),
            "overdue": int(overdue_tasks or 0),
            "done": int(t.get("DONE", 0)),
        },
    }


def _next_month(d: date) -> date:
    return date(d.year + 1, 1, 1) if d.month == 12 else date(d.year, d.month + 1, 1)


def trend(session, q: ReportQuery, principal) -> dict:
    tz = caller_timezone(principal)
    zi = zone(tz)
    span = q.end - q.start
    granularity = q.granularity or ("day" if span <= timedelta(days=35)
                                    else "week" if span <= timedelta(days=200) else "month")

    def bucket_of(instant: datetime) -> date:
        d = instant.astimezone(zi).date()
        if granularity == "day":
            return d
        if granularity == "week":
            return d - timedelta(days=d.weekday())          # Monday
        return d.replace(day=1)

    def next_bucket(b: date) -> date:
        return b + DAY if granularity == "day" else b + timedelta(days=7) if granularity == "week" else _next_month(b)

    points: Dict[date, dict] = {}
    last = bucket_of(q.end - timedelta(milliseconds=1))
    b = bucket_of(q.start)
    while b <= last:     # every bucket in range so charts show gaps as zeros
        points[b] = {"period": b.isoformat(), "scheduled": 0, "completed": 0, "cancelled": 0, "total": 0}
        if len(points) > 500:
            break
        b = next_bucket(b)
    rows = session.exec(select(FacMeeting.start_at, FacMeeting.status).where(*scope(q, principal)).limit(MAX_ROWS)).all()
    for start_at, status in rows:
        p = points.get(bucket_of(start_at))
        if p is None:
            continue
        p["total"] += 1
        if status == "SCHEDULED":
            p["scheduled"] += 1
        elif status == "COMPLETED":
            p["completed"] += 1
        else:
            p["cancelled"] += 1
    return {"timezone": tz, "granularity": granularity, "points": list(points.values())}


def by_employee(session, q: ReportQuery, principal) -> List[dict]:
    where = scope(q, principal)
    today = today_in(caller_timezone(principal))
    groups = session.exec(select(FacMeeting.owner_user_id, FacMeeting.status, func.count(FacMeeting.id))
                          .where(*where).group_by(FacMeeting.owner_user_id, FacMeeting.status)).all()
    tasks = session.exec(select(FacTask.status, FacTask.due_date, FacMeeting.owner_user_id)
                         .join(FacMeeting, FacMeeting.id == FacTask.meeting_id)
                         .where(*task_scope(principal), *where).limit(MAX_ROWS)).all()
    users = directory.users_by_ids({g[0] for g in groups}, principal.tenant_id)
    rows: Dict[int, dict] = {}
    for uid, u in users.items():
        rows[uid] = {"user": {"id": str(uid), "name": u.get("name") or u.get("email") or ""}, "team": None,
                     "total": 0, "scheduled": 0, "completed": 0, "cancelled": 0, "completionRate": None,
                     "followUpsCreated": 0, "followUpsOpen": 0, "followUpsOverdue": 0}
    for owner, status, n in groups:
        r = rows.get(owner)
        if r is None:
            continue
        r["total"] += n
        if status == "SCHEDULED":
            r["scheduled"] += n
        elif status == "COMPLETED":
            r["completed"] += n
        else:
            r["cancelled"] += n
    for status, due, owner in tasks:
        r = rows.get(owner)
        if r is None:
            continue
        r["followUpsCreated"] += 1
        is_open = status in OPEN_TASK
        if is_open:
            r["followUpsOpen"] += 1
        if is_open and due is not None and due < today:
            r["followUpsOverdue"] += 1
    for r in rows.values():
        r["completionRate"] = rate(r["completed"], r["completed"] + r["cancelled"])
    return sorted(rows.values(), key=lambda r: (-r["total"], r["user"]["name"].casefold()))


def by_customer(session, q: ReportQuery, principal, limit: int = 100) -> List[dict]:
    where = scope(q, principal)
    tid = principal.tenant_id
    mc = FacMeetingCompany
    cnt = func.count(mc.id)
    groups = session.exec(select(mc.client_id, mc.lead_id, cnt)
                          .join(FacMeeting, FacMeeting.id == mc.meeting_id)
                          .where(mc.tenant_id == tid, *where)
                          .group_by(mc.client_id, mc.lead_id)
                          .order_by(cnt.desc(), mc.client_id, mc.lead_id).limit(int(limit))).all()
    groups = [(_ref(c, l), c, l, n) for c, l, n in groups if _ref(c, l)]
    if not groups:
        return []
    client_ids = [c for _, c, _, _ in groups if c]
    lead_ids = [l for _, c, l, _ in groups if not c and l]
    names = directory.companies_by_refs([g[0] for g in groups], tid)
    now = datetime.now(timezone.utc)
    completed = {}
    last = {}
    nxt = {}
    open_tasks = {}
    chunk_size = 500
    for i in range(0, max(len(client_ids), len(lead_ids)), chunk_size):
        c_chunk = client_ids[i:i + chunk_size]
        l_chunk = lead_ids[i:i + chunk_size]
        if not c_chunk and not l_chunk:
            continue
        in_chunk = _company_in(mc, c_chunk, l_chunk)
        for c, l, n in session.exec(
            select(mc.client_id, mc.lead_id, func.count(mc.id)).join(FacMeeting, FacMeeting.id == mc.meeting_id)
            .where(mc.tenant_id == tid, in_chunk, *where, FacMeeting.status == "COMPLETED")
            .group_by(mc.client_id, mc.lead_id)).all():
            completed[_ref(c, l)] = n

        last_next = session.exec(
            select(mc.client_id, mc.lead_id,
                   func.max(case((FacMeeting.start_at <= now, FacMeeting.start_at))),
                   func.min(case((FacMeeting.start_at > now, FacMeeting.start_at))))
            .join(FacMeeting, FacMeeting.id == mc.meeting_id)
            .where(mc.tenant_id == tid, in_chunk, *visible_meetings(principal), FacMeeting.status != "CANCELLED")
            .group_by(mc.client_id, mc.lead_id)).all()
        for c, l, lo, hi in last_next:
            if lo is not None:
                last[_ref(c, l)] = lo
            if hi is not None:
                nxt[_ref(c, l)] = hi

        in_task_chunk = _company_in(FacTask, c_chunk, l_chunk)
        for c, l, n in session.exec(
            select(FacTask.client_id, FacTask.lead_id, func.count(FacTask.id))
            .where(*task_scope(principal), in_task_chunk, FacTask.status.in_(OPEN_TASK))
            .group_by(FacTask.client_id, FacTask.lead_id)).all():
            open_tasks[_ref(c, l)] = n

    out = []
    for ref, _, _, n in groups:
        company = names.get(ref)
        if not company:
            continue
        out.append({"company": {"id": ref, "name": company["name"]}, "meetings": int(n),
                    "completed": int(completed.get(ref, 0)), "lastMeetingAt": iso_z(last.get(ref)),
                    "nextMeetingAt": iso_z(nxt.get(ref)), "openFollowUps": int(open_tasks.get(ref, 0))})
    return out


def follow_ups(session, q: ReportQuery, principal, limit: int = 200) -> dict:
    """Open follow-up tasks linked to meetings in scope (TS TasksService.openLinkedToMeetings)."""
    today = today_in(caller_timezone(principal))
    where = [*task_scope(principal), FacTask.status.in_(OPEN_TASK),
             FacTask.meeting_id.in_(meeting_ids_in(scope(q, principal)))]
    open_count = session.exec(select(func.count(FacTask.id)).where(*where)).one()
    overdue = session.exec(select(func.count(FacTask.id)).where(*where, FacTask.due_date < today)).one()
    rows = session.exec(select(FacTask).where(*where)
                        .order_by(FacTask.due_date.asc().nulls_last(), FacTask.id.asc()).limit(int(limit))).all()
    return {"open": int(open_count or 0), "overdue": int(overdue or 0),
            "items": task_dtos(session, principal, rows, today)}


# ───────────────────────── TaskDto (packages/shared/src/schemas/tasks.ts) ─────────────────────────

def task_dtos(session, principal, tasks: List[FacTask], today: date) -> List[dict]:
    if not tasks:
        return []
    tid = principal.tenant_id
    users = directory.users_by_ids({x for t in tasks for x in (t.assignee_user_id, t.created_by_user_id) if x}, tid)
    meeting_ids = sorted({t.meeting_id for t in tasks if t.meeting_id})
    meetings = {}
    if meeting_ids:
        chunk_size = 500
        for i in range(0, len(meeting_ids), chunk_size):
            chunk = meeting_ids[i:i + chunk_size]
            for mid, title, start_at in session.exec(select(FacMeeting.id, FacMeeting.title, FacMeeting.start_at).where(
                    FacMeeting.tenant_id == tid, FacMeeting.id.in_(chunk), FacMeeting.deleted_at.is_(None))).all():
                meetings[mid] = {"id": mid, "title": title, "startAt": iso_z(start_at)}
    contacts = directory.contacts_by_ids({t.contact_id for t in tasks if t.contact_id}, tid)
    companies = directory.companies_by_refs({_ref(t.client_id, t.lead_id) for t in tasks if _ref(t.client_id, t.lead_id)}, tid)

    def person(uid):
        u = users.get(uid) if uid else None
        return {"id": str(uid), "name": u.get("name") or u.get("email") or ""} if u else None

    out = []
    for t in tasks:
        due = date_only(t.due_date)
        contact = contacts.get(t.contact_id) if t.contact_id else None
        ref = _ref(t.client_id, t.lead_id)
        company = companies.get(ref) if ref else None
        out.append({
            "id": t.id,
            "title": t.title,
            "description": t.description,
            "status": t.status,
            "priority": t.priority,
            "dueDate": due,
            "overdue": bool(due and due < today.isoformat() and t.status in OPEN_TASK),
            "assignee": person(t.assignee_user_id),
            "createdBy": person(t.created_by_user_id),
            "meeting": meetings.get(t.meeting_id) if t.meeting_id else None,
            "actionItemId": t.action_item_id,
            "contact": {"id": str(contact["id"]), "name": contact["name"]} if contact else None,
            "company": {"id": company["id"], "name": company["name"]} if company else None,
            "completedAt": iso_z(t.completed_at),
            "version": t.version,
            "createdAt": iso_z(t.created_at),
            "updatedAt": iso_z(t.updated_at),
            "can": {"update": can_edit_task(principal, t), "delete": can_delete_task(principal, t)},
        })
    return out
