"""Facilitator follow-up tasks (port of server/tasks/tasks.service.ts), stored in fac_tasks only - nothing is
written to CRM tasks (the TS TaskSink is the no-op LocalTaskSink).

  * CRM references: assignee/creator = CRM users (ids as strings in JSON), contact = CRM contact,
    company = CRM client or lead ("client:12" / "lead:5", stored in client_id / lead_id).
  * Due dates are date-only (YYYY-MM-DD); "today" / "overdue" use the caller's timezone.
  * Visibility: permissions.task_scope_filter / can_read_task (unreadable => 404), can_edit_task /
    can_delete_task (=> 403). Optimistic versioning on update (VERSION_CONFLICT 409).
  * Status sync with the meeting's action item: DONE <-> DONE, a reopened task reopens the action item.
  * Domain events (events.publish, after commit): task.created / task.updated, and task.assigned when a task
    gets an assignee other than the actor (the notifications area sends the TASK_ASSIGNED email).
"""
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Literal, Optional, Sequence
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import and_, case, func, or_, tuple_, update
from sqlmodel import select

from .. import audit, directory, events
from ..db import add, require_tenant, utcnow
from ..errors import FacError, validation_details
from ..models import FacActionItem, FacMeeting, FacMeetingCompany, FacParticipant, FacTask
from ..permissions import can_delete_task, can_edit_task, can_read_task, task_scope_filter
from .minutes import (Priority, assert_active_user, can_create_tasks, date_only, editable_meeting, is_uuid, iso,
                      load_meeting, parse_date_only, parse_user_id, require_uuid, to_date, trimmed, user_refs)
from . import crm_task_jobs  # noqa: F401  (registers crm.task_create job handler)

TaskStatus = Literal["TODO", "IN_PROGRESS", "DONE", "CANCELLED"]
OPEN = ("TODO", "IN_PROGRESS")
_PRIORITY_RANK = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "URGENT": 3}
_PARTICIPANT_ROLE_RANK = {"ORGANIZER": 0, "REQUIRED": 1, "OPTIONAL": 2}


# ───────────────────────── input contracts ─────────────────────────

def _parse_contact_id(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        return parse_user_id(value)
    except ValueError:
        raise ValueError("Invalid contact id") from None


def _parse_company(value: Any) -> Optional[str]:
    if value is None:
        return None
    kind, rid = directory.parse_company_ref(value)   # ValueError -> 400
    return directory.company_ref(kind, rid)


class _TaskFields(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)
    description: Optional[str] = Field(default=None, max_length=5000)
    assigneeId: Optional[int] = None
    dueDate: Optional[str] = None
    contactId: Optional[int] = None
    companyId: Optional[str] = None

    @field_validator("title", "description", mode="before")
    @classmethod
    def _trim(cls, v):
        return trimmed(v)

    @field_validator("assigneeId", mode="before")
    @classmethod
    def _uid(cls, v):
        return parse_user_id(v)

    @field_validator("contactId", mode="before")
    @classmethod
    def _cid(cls, v):
        return _parse_contact_id(v)

    @field_validator("companyId", mode="before")
    @classmethod
    def _company(cls, v):
        return _parse_company(v)

    @field_validator("dueDate", mode="before")
    @classmethod
    def _due(cls, v):
        return parse_date_only(v)


class CreateTaskInput(_TaskFields):
    title: str = Field(min_length=1, max_length=300)
    priority: Priority = "MEDIUM"
    meetingId: Optional[str] = None

    @field_validator("meetingId")
    @classmethod
    def _mid(cls, v):
        if v is not None and not is_uuid(v):
            raise ValueError("Invalid UUID")
        return v


class UpdateTaskInput(_TaskFields):
    priority: Optional[Priority] = None
    status: Optional[TaskStatus] = None
    version: int = Field(gt=0, strict=True)

    @model_validator(mode="after")
    def _no_null_required(self):
        for key in ("title", "priority", "status"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f"{key} cannot be null")
        return self


class ConvertActionItemInput(BaseModel):
    """Prefill for "Convert to task"; anything omitted is copied from the action item."""
    model_config = ConfigDict(extra="ignore")
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)
    description: Optional[str] = Field(default=None, max_length=5000)
    assigneeId: Optional[int] = None
    dueDate: Optional[str] = None
    priority: Optional[Priority] = None

    @field_validator("title", "description", mode="before")
    @classmethod
    def _trim(cls, v):
        return trimmed(v)

    @field_validator("assigneeId", mode="before")
    @classmethod
    def _uid(cls, v):
        return parse_user_id(v)

    @field_validator("dueDate", mode="before")
    @classmethod
    def _due(cls, v):
        return parse_date_only(v)


class BulkDefaults(BaseModel):
    model_config = ConfigDict(extra="ignore")
    assigneeId: Optional[int] = None
    dueDate: Optional[str] = None
    priority: Optional[Priority] = None

    @field_validator("assigneeId", mode="before")
    @classmethod
    def _uid(cls, v):
        return parse_user_id(v)

    @field_validator("dueDate", mode="before")
    @classmethod
    def _due(cls, v):
        return parse_date_only(v)


class BulkConvertInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    actionItemIds: List[str] = Field(min_length=1, max_length=100)
    defaults: Optional[BulkDefaults] = None

    @field_validator("actionItemIds")
    @classmethod
    def _uuids(cls, v):
        if not all(is_uuid(i) for i in v):
            raise ValueError("Invalid UUID")
        return v


class TaskListQuery(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: Optional[List[TaskStatus]] = None
    priority: Optional[List[Priority]] = None
    assigneeId: Optional[int] = None
    mine: bool = False
    due: Optional[Literal["overdue", "today", "week", "none"]] = None
    meetingId: Optional[str] = None
    contactId: Optional[int] = None
    companyId: Optional[str] = None
    q: Optional[str] = Field(default=None, max_length=100)
    sort: Literal["due", "created", "priority"] = "due"
    cursor: Optional[str] = None
    limit: int = Field(default=50, ge=1, le=200)

    @field_validator("status", "priority", mode="before")
    @classmethod
    def _csv(cls, v):
        if isinstance(v, str):
            parts = [p for p in v.split(",") if p]
            return parts or None
        return v

    @field_validator("mine", mode="before")
    @classmethod
    def _mine(cls, v):
        if v in (None, ""):
            return False
        if v not in ("true", "false", True, False):
            raise ValueError("Use true or false")
        return v in ("true", True)

    @field_validator("assigneeId", mode="before")
    @classmethod
    def _uid(cls, v):
        return parse_user_id(v) if v not in (None, "") else None

    @field_validator("contactId", mode="before")
    @classmethod
    def _cid(cls, v):
        return _parse_contact_id(v) if v not in (None, "") else None

    @field_validator("companyId", mode="before")
    @classmethod
    def _company(cls, v):
        return _parse_company(v) if v not in (None, "") else None

    @field_validator("meetingId", mode="before")
    @classmethod
    def _mid(cls, v):
        if v in (None, ""):
            return None
        if not is_uuid(v):
            raise ValueError("Invalid UUID")
        return v

    @field_validator("q", mode="before")
    @classmethod
    def _q(cls, v):
        v = trimmed(v)
        return v or None

    @classmethod
    def parse(cls, params) -> "TaskListQuery":
        try:
            return cls.model_validate({k: v for k, v in dict(params).items()})
        except ValidationError as exc:
            raise FacError.bad_request("Validation failed", validation_details(exc.errors())) from None


# ───────────────────────── helpers ─────────────────────────

def today_for(principal) -> date:
    """Today's date in the caller's timezone (user timezone, else the company's); due dates compare to it."""
    try:
        tz = ZoneInfo(principal.timezone or "UTC")
    except Exception:
        tz = ZoneInfo("UTC")
    return datetime.now(tz).date()


def _version_conflict(current: int) -> FacError:
    return FacError.version_conflict("This task was changed by someone else. Reload to see the latest version.", current)


def _company_of(task: FacTask) -> Optional[str]:
    if task.client_id:
        return directory.company_ref("client", task.client_id)
    if task.lead_id:
        return directory.company_ref("lead", task.lead_id)
    return None


def _company_cols(ref: Optional[str]):
    """"client:12" -> (12, None); "lead:5" -> (None, 5); None -> (None, None)."""
    if not ref:
        return None, None
    kind, rid = directory.parse_company_ref(ref)
    return (rid, None) if kind == "client" else (None, rid)


def _set_company(task: FacTask, ref: Optional[str]) -> None:
    task.client_id, task.lead_id = _company_cols(ref)


def _assert_customer(contact_id: Optional[int], company: Optional[str], tenant_id: int) -> None:
    if contact_id and not directory.contacts_by_ids([contact_id], tenant_id):
        raise FacError.bad_request("Contact not found")
    if company and not directory.companies_by_refs([company], tenant_id):
        raise FacError.bad_request("Company not found")


def _snapshot(t: FacTask) -> dict:
    return {"title": t.title, "status": t.status, "priority": t.priority,
            "assigneeId": str(t.assignee_user_id) if t.assignee_user_id else None, "dueDate": date_only(t.due_date)}


def task_dtos(session, tasks: Sequence[FacTask], principal, today: Optional[date] = None) -> List[dict]:
    """TaskDto list with batched CRM lookups (users, contacts, companies) and linked meetings."""
    if not tasks:
        return []
    today = today or today_for(principal)
    tid = principal.tenant_id
    users = user_refs([t.assignee_user_id for t in tasks] + [t.created_by_user_id for t in tasks], tid)
    contacts = directory.contacts_by_ids([t.contact_id for t in tasks if t.contact_id], tid)
    companies = directory.companies_by_refs([r for r in (_company_of(t) for t in tasks) if r], tid)
    meeting_ids = sorted({t.meeting_id for t in tasks if t.meeting_id})
    meetings = {}
    if meeting_ids:
        rows = session.exec(select(FacMeeting).where(FacMeeting.tenant_id == require_tenant(),
                                                     FacMeeting.id.in_(meeting_ids))).all()
        meetings = {m.id: m for m in rows if m.deleted_at is None}
    out = []
    for t in tasks:
        meeting = meetings.get(t.meeting_id) if t.meeting_id else None
        contact = contacts.get(t.contact_id) if t.contact_id else None
        company_ref = _company_of(t)
        company = companies.get(company_ref) if company_ref else None
        out.append({
            "id": t.id, "title": t.title, "description": t.description, "status": t.status,
            "priority": t.priority, "dueDate": date_only(t.due_date),
            "overdue": bool(t.due_date and t.due_date < today and t.status in OPEN),
            "assignee": users.get(t.assignee_user_id) if t.assignee_user_id else None,
            "createdBy": users.get(t.created_by_user_id) if t.created_by_user_id else None,
            "meeting": {"id": meeting.id, "title": meeting.title, "startAt": iso(meeting.start_at)} if meeting else None,
            "actionItemId": t.action_item_id,
            "contact": {"id": str(t.contact_id), "name": contact["name"]} if contact else None,
            "company": {"id": company["id"], "name": company["name"]} if company else None,
            "completedAt": iso(t.completed_at), "version": t.version,
            "createdAt": iso(t.created_at), "updatedAt": iso(t.updated_at),
            "can": {"update": can_edit_task(principal, t), "delete": can_delete_task(principal, t)},
        })
    return out


def task_dto(session, task: FacTask, principal) -> dict:
    return task_dtos(session, [task], principal)[0]


def _load_readable(session, task_id: str, principal) -> FacTask:
    require_uuid(task_id)
    task = session.exec(select(FacTask).where(FacTask.tenant_id == require_tenant(), FacTask.id == task_id,
                                              FacTask.deleted_at.is_(None))).first()
    if task is None or not can_read_task(principal, task):
        raise FacError.not_found("Task")
    return task


def _publish(event_type: str, task: FacTask, principal) -> None:
    actor = getattr(principal, "user_id", None)
    events.publish({"type": event_type, "tenant_id": require_tenant(), "actor_id": actor, "actor_user_id": actor,
                    "task_id": task.id, "meeting_id": task.meeting_id})


def _notify_assigned(task: FacTask, principal) -> None:
    """task.assigned event (-> TASK_ASSIGNED email); never for self-assignment."""
    if not task.assignee_user_id or task.assignee_user_id == getattr(principal, "user_id", None):
        return
    _publish("task.assigned", task, principal)


def _open_mine(principal):
    return and_(FacTask.tenant_id == require_tenant(), FacTask.assignee_user_id == principal.user_id,
                FacTask.deleted_at.is_(None), FacTask.status.in_(OPEN))


_due_nulls_last = case((FacTask.due_date.is_(None), 1), else_=0)
_priority_rank = case(*[(FacTask.priority == k, v) for k, v in _PRIORITY_RANK.items()], else_=-1)


# ───────────────────────── queries ─────────────────────────

def list_tasks(session, query: TaskListQuery, principal) -> dict:
    today = today_for(principal)
    where = [FacTask.tenant_id == require_tenant(), task_scope_filter(principal), FacTask.deleted_at.is_(None)]
    if query.status:
        where.append(FacTask.status.in_(query.status))
    if query.priority:
        where.append(FacTask.priority.in_(query.priority))
    if query.mine:
        where.append(FacTask.assignee_user_id == principal.user_id)
    if query.assigneeId:
        where.append(FacTask.assignee_user_id == query.assigneeId)
    if query.meetingId:
        where.append(FacTask.meeting_id == query.meetingId)
    if query.contactId:
        where.append(FacTask.contact_id == query.contactId)
    if query.companyId:
        kind, rid = directory.parse_company_ref(query.companyId)
        where.append(FacTask.client_id == rid if kind == "client" else FacTask.lead_id == rid)
    if query.q:
        pattern = "%" + query.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append(or_(FacTask.title.ilike(pattern, escape="\\"), FacTask.description.ilike(pattern, escape="\\")))
    if query.due == "overdue":
        where += [FacTask.status.in_(OPEN), FacTask.due_date < today]
    elif query.due == "today":
        where.append(FacTask.due_date == today)
    elif query.due == "week":
        where += [FacTask.due_date >= today, FacTask.due_date < today + timedelta(days=7)]
    elif query.due == "none":
        where.append(FacTask.due_date.is_(None))

    if query.sort == "created":
        order = [FacTask.created_at.desc(), FacTask.id.desc()]
    elif query.sort == "priority":
        order = [_priority_rank.desc(), _due_nulls_last, FacTask.due_date.asc(), FacTask.id.asc()]
    else:
        order = [_due_nulls_last, FacTask.due_date.asc(), FacTask.created_at.asc(), FacTask.id.asc()]

    if query.cursor:
        anchor = session.exec(select(FacTask).where(FacTask.tenant_id == require_tenant(),
                                                    FacTask.id == query.cursor)).first() if is_uuid(query.cursor) else None
        if anchor is None:
            return {"items": [], "nextCursor": None}
        where.append(_after(anchor, query.sort))

    rows = session.exec(select(FacTask).where(*where).order_by(*order).limit(query.limit + 1)).all()
    items = rows[: query.limit]
    return {"items": task_dtos(session, items, principal, today),
            "nextCursor": items[-1].id if len(rows) > query.limit and items else None}


def _after_due(anchor: FacTask, tail_cols, tail_vals):
    """Rows after ``anchor`` in (due_date ASC NULLS LAST, *tail ASC) order."""
    tail = tuple_(*tail_cols) > tuple_(*tail_vals)
    if anchor.due_date is None:
        return and_(FacTask.due_date.is_(None), tail)
    return or_(FacTask.due_date > anchor.due_date, FacTask.due_date.is_(None),
               and_(FacTask.due_date == anchor.due_date, tail))


def _after(anchor: FacTask, sort: str):
    """Keyset condition: rows strictly after the cursor row in the list's sort order."""
    if sort == "created":
        return tuple_(FacTask.created_at, FacTask.id) < tuple_(anchor.created_at, anchor.id)
    if sort == "priority":
        rank = _PRIORITY_RANK.get(anchor.priority, -1)
        return or_(_priority_rank < rank,
                   and_(_priority_rank == rank, _after_due(anchor, [FacTask.id], [anchor.id])))
    return _after_due(anchor, [FacTask.created_at, FacTask.id], [anchor.created_at, anchor.id])


def get_task(session, task_id: str, principal) -> dict:
    return task_dto(session, _load_readable(session, task_id, principal), principal)


def summary(session, principal) -> dict:
    """'My open follow-ups' (dashboard widget)."""
    today = today_for(principal)
    mine = _open_mine(principal)
    count = lambda *extra: session.exec(select(func.count()).select_from(FacTask).where(mine, *extra)).one()  # noqa: E731
    nxt = session.exec(select(FacTask).where(mine).order_by(_due_nulls_last, FacTask.due_date.asc(),
                                                            FacTask.created_at.asc(), FacTask.id.asc()).limit(5)).all()
    return {"open": count(), "overdue": count(FacTask.due_date < today), "dueToday": count(FacTask.due_date == today),
            "next": task_dtos(session, nxt, principal, today)}


def open_linked_to_meetings(session, principal, meeting_where, limit: int = 20) -> dict:
    """Open follow-ups whose (not deleted) meeting matches ``meeting_where`` (a FacMeeting SQL condition) -
    the reports' FollowUpsReportDto {open, overdue, items}."""
    if not can_create_tasks(principal):
        return {"open": 0, "overdue": 0, "items": []}
    today = today_for(principal)
    meeting_ids = select(FacMeeting.id).where(FacMeeting.tenant_id == require_tenant(),
                                              FacMeeting.deleted_at.is_(None), meeting_where)
    where = and_(FacTask.tenant_id == require_tenant(), task_scope_filter(principal), FacTask.deleted_at.is_(None),
                 FacTask.status.in_(OPEN), FacTask.meeting_id.in_(meeting_ids))
    open_count = session.exec(select(func.count()).select_from(FacTask).where(where)).one()
    overdue = session.exec(select(func.count()).select_from(FacTask).where(where, FacTask.due_date < today)).one()
    rows = session.exec(select(FacTask).where(where).order_by(_due_nulls_last, FacTask.due_date.asc(),
                                                              FacTask.id.asc()).limit(limit)).all()
    return {"open": open_count, "overdue": overdue, "items": task_dtos(session, rows, principal, today)}


# ───────────────────────── mutations ─────────────────────────

def _after_create(session, task: FacTask, principal, meta=None, metadata: Optional[dict] = None) -> dict:
    # Check if CRM task sync is enabled in settings
    from . import settings as settings_service
    try:
        st = settings_service.get_settings(session)
        if st.get("syncCrmTasks", True):
            from modules.crm_tasks import create_crm_task
            priority_map = {"LOW": "Low", "MEDIUM": "Medium", "HIGH": "High", "URGENT": "Urgent"}
            crm_priority = priority_map.get((task.priority or "MEDIUM").upper(), "Medium")
            due_str = task.due_date.isoformat() if task.due_date else None
            crm_res = create_crm_task({
                "title": task.title,
                "description": task.description,
                "status": "Done" if task.status == "DONE" else "todo",
                "priority": crm_priority,
                "due_date": due_str,
                "assigned_to": task.assignee_user_id,
                "client_id": task.client_id,
                "lead_id": task.lead_id,
                "created_by": task.created_by_user_id or principal.user_id,
                "meeting_id": task.meeting_id,
                "action_item_id": task.action_item_id,
                "fac_task_id": task.id,
            }, tenant_id=principal.tenant_id, actor_user_id=principal.user_id)
            if crm_res and crm_res.get("task"):
                task.crm_task_id = crm_res["task"]["id"]
                task.crm_sync_status = "SYNCED"
                task.crm_synced_at = utcnow()
                session.add(task)
                session.flush()
    except Exception as exc:
        import logging
        logging.getLogger("facilitator.tasks").warning("Failed to auto-sync task to CRM Task Sheet: %s", exc)

    audit.record(session, entity_type="Task", entity_id=task.id, action="task.created", actor=principal,
                 after=_snapshot(task), metadata={"meetingId": task.meeting_id, **(metadata or {})}, meta=meta)
    if task.meeting_id:
        audit.record(session, entity_type="Meeting", entity_id=task.meeting_id, action="meeting.task_created",
                     actor=principal, metadata={"taskId": task.id, "title": task.title}, meta=meta)
    session.commit()
    _publish("task.created", task, principal)
    _notify_assigned(task, principal)
    return task_dto(session, task, principal)


def create_task(session, data: CreateTaskInput, principal, meta=None) -> dict:
    if not can_create_tasks(principal):
        raise FacError.forbidden()
    assert_active_user(data.assigneeId, "assigneeId", principal.tenant_id)
    if data.meetingId:
        load_meeting(session, data.meetingId, principal)
    _assert_customer(data.contactId, data.companyId, principal.tenant_id)
    task = FacTask(title=data.title, description=data.description, assignee_user_id=data.assigneeId,
                   due_date=to_date(data.dueDate), priority=data.priority, meeting_id=data.meetingId,
                   contact_id=data.contactId, created_by_user_id=principal.user_id)
    _set_company(task, data.companyId)
    add(session, task)
    session.flush()
    return _after_create(session, task, principal, meta)


def update_task(session, task_id: str, data: UpdateTaskInput, principal, meta=None) -> dict:
    task = _load_readable(session, task_id, principal)
    if not can_edit_task(principal, task):
        raise FacError.forbidden()
    if task.version != data.version:
        raise _version_conflict(task.version)
    given = data.model_fields_set
    if data.assigneeId and data.assigneeId != task.assignee_user_id:
        assert_active_user(data.assigneeId, "assigneeId", principal.tenant_id)
    _assert_customer(data.contactId, data.companyId, principal.tenant_id)
    before = _snapshot(task)
    before_assignee, before_status = task.assignee_user_id, task.status
    status_changed = "status" in given and data.status != task.status
    now = utcnow()

    values: Dict[str, Any] = {"version": FacTask.version + 1, "updated_at": now}
    if "title" in given:
        values["title"] = data.title
    if "description" in given:
        values["description"] = data.description
    if "assigneeId" in given:
        values["assignee_user_id"] = data.assigneeId
    if "dueDate" in given:
        values["due_date"] = to_date(data.dueDate)
    if "priority" in given:
        values["priority"] = data.priority
    if "status" in given:
        values["status"] = data.status
    if "contactId" in given:
        values["contact_id"] = data.contactId
    if "companyId" in given:
        values["client_id"], values["lead_id"] = _company_cols(data.companyId)
    if status_changed:
        values["completed_at"] = now if data.status == "DONE" else None

    result = session.execute(
        update(FacTask)
        .where(FacTask.tenant_id == require_tenant(), FacTask.id == task_id, FacTask.version == data.version,
               FacTask.deleted_at.is_(None))
        .values(**values).execution_options(synchronize_session=False))
    if result.rowcount == 0:
        session.rollback()
        raise _version_conflict(task.version)

    # Two-way sync with the meeting's action item: DONE <-> DONE, reopened => OPEN.
    if status_changed and task.action_item_id:
        done = data.status == "DONE"
        if done or before_status == "DONE":
            session.execute(
                update(FacActionItem)
                .where(FacActionItem.tenant_id == require_tenant(), FacActionItem.id == task.action_item_id)
                .values(status="DONE" if done else "OPEN", completed_at=now if done else None, updated_at=now)
                .execution_options(synchronize_session=False))

    # Mirror status/fields to linked CRM task if exists
    if task.crm_task_id:
        try:
            import database
            from database import Task
            from modules.crm_tasks import normalize_task_status
            with database.Session(database.engine) as crm_s:
                crm_t = crm_s.exec(select(Task).where(Task.id == task.crm_task_id, Task.tenant_id == task.tenant_id)).first()
                if crm_t:
                    if "title" in given:
                        crm_t.title = data.title
                    if "description" in given:
                        crm_t.description = data.description
                    if "assigneeId" in given:
                        crm_t.assigned_to = data.assigneeId
                    if "dueDate" in given:
                        crm_t.due_date = to_date(data.dueDate).isoformat() if data.dueDate else None
                    if "priority" in given:
                        priority_map = {"LOW": "Low", "MEDIUM": "Medium", "HIGH": "High", "URGENT": "Urgent"}
                        crm_t.priority = priority_map.get((data.priority or "").upper(), "Medium")
                    if status_changed:
                        crm_t.status = "Done" if data.status == "DONE" else ("In Progress" if data.status == "IN_PROGRESS" else "Todo")
                    crm_s.add(crm_t)
                    from database import TaskSheetEntry
                    ts_entry = crm_s.exec(select(TaskSheetEntry).where(
                        TaskSheetEntry.tenant_id == task.tenant_id,
                        TaskSheetEntry.proof_of_work == f"crm_task_id:{task.crm_task_id}",
                    )).first()
                    if ts_entry:
                        if "title" in given:
                            ts_entry.summary = data.title
                        if "assigneeId" in given and data.assigneeId:
                            ts_entry.user_id = data.assigneeId
                        if "dueDate" in given:
                            ts_entry.expected_date = to_date(data.dueDate).isoformat() if data.dueDate else None
                        if status_changed:
                            ts_entry.status = crm_t.status if crm_t.status in ("Done", "In Progress", "Todo") else "Todo"
                        crm_s.add(ts_entry)
                    crm_s.commit()
        except Exception as exc:
            import logging
            logging.getLogger("facilitator.tasks").warning("Failed to update linked CRM task: %s", exc)

    session.expire_all()
    after = session.exec(select(FacTask).where(FacTask.tenant_id == require_tenant(), FacTask.id == task_id)).one()
    audit.record(session, entity_type="Task", entity_id=task_id, action="task.updated", actor=principal,
                 before=before, after=_snapshot(after), meta=meta)
    session.commit()
    _publish("task.updated", after, principal)
    if after.assignee_user_id and after.assignee_user_id != before_assignee:
        _notify_assigned(after, principal)
    return task_dto(session, after, principal)


def delete_task(session, task_id: str, principal, meta=None) -> None:
    task = _load_readable(session, task_id, principal)
    if not can_delete_task(principal, task):
        raise FacError.forbidden()
    before = _snapshot(task)
    crm_task_id = task.crm_task_id
    task.deleted_at = utcnow()
    task.action_item_id = None
    task.version = task.version + 1
    session.add(task)

    if crm_task_id:
        try:
            import database
            from database import Task
            with database.Session(database.engine) as crm_s:
                crm_t = crm_s.exec(select(Task).where(Task.id == crm_task_id, Task.tenant_id == task.tenant_id)).first()
                if crm_t:
                    crm_s.delete(crm_t)
                    crm_s.commit()
        except Exception as exc:
            import logging
            logging.getLogger("facilitator.tasks").warning("Failed to delete linked CRM task %s: %s", crm_task_id, exc)

    audit.record(session, entity_type="Task", entity_id=task_id, action="task.deleted", actor=principal,
                 before=before, meta=meta)
    session.commit()
    _publish("task.updated", task, principal)


def _primary_contact(session, meeting_id: str) -> Optional[int]:
    parts = session.exec(select(FacParticipant).where(FacParticipant.tenant_id == require_tenant(),
                                                      FacParticipant.meeting_id == meeting_id)).all()
    parts = sorted(parts, key=lambda p: (_PARTICIPANT_ROLE_RANK.get(p.role, 9), p.created_at, p.id))
    for p in parts:
        if p.contact_id and p.role == "REQUIRED":
            return p.contact_id
    return next((p.contact_id for p in parts if p.contact_id), None)


def _primary_company(session, meeting_id: str) -> Optional[str]:
    row = session.exec(select(FacMeetingCompany).where(FacMeetingCompany.tenant_id == require_tenant(),
                                                       FacMeetingCompany.meeting_id == meeting_id)
                       .order_by(FacMeetingCompany.created_at, FacMeetingCompany.id)).first()
    if row is None:
        return None
    return directory.company_ref("client", row.client_id) if row.client_id else directory.company_ref("lead", row.lead_id)


def convert(session, meeting_id: str, action_item_id: str, data: ConvertActionItemInput, principal, meta=None) -> dict:
    """'Convert to task': creates an authenticated CRM task from the approved action item."""
    if not can_create_tasks(principal):
        raise FacError.forbidden()
    editable_meeting(session, meeting_id, principal, "You can't edit this meeting's action items")
    require_uuid(action_item_id)
    item = session.exec(select(FacActionItem).where(FacActionItem.tenant_id == require_tenant(),
                                                    FacActionItem.id == action_item_id,
                                                    FacActionItem.meeting_id == meeting_id)).first()
    if item is None:
        raise FacError.not_found("Action item")

    # 1. Idempotency: If already linked to a CRM task, return the existing task
    if getattr(item, "crm_task_id", None):
        crm_tasks = directory.crm_tasks_by_ids([item.crm_task_id], principal.tenant_id)
        existing_crm = crm_tasks.get(item.crm_task_id)
        if existing_crm and not existing_crm.get("isUnavailable"):
            return {
                "id": str(existing_crm["id"]),
                "crmTaskId": existing_crm["id"],
                "title": existing_crm["title"],
                "status": existing_crm["status"],
                "priority": existing_crm["priority"],
                "dueDate": existing_crm["dueDate"],
                "actionItemId": action_item_id,
                "alreadyExisted": True,
            }

    # 2. Field mappings
    given = data.model_fields_set
    title = data.title or item.title
    description = data.description if "description" in given else item.description
    assignee_id = data.assigneeId if "assigneeId" in given else item.assignee_user_id
    if assignee_id:
        assert_active_user(assignee_id, "assigneeId", principal.tenant_id)
    due = to_date(data.dueDate) if "dueDate" in given else item.due_date
    priority_map = {"LOW": "Low", "MEDIUM": "Medium", "HIGH": "High", "URGENT": "Urgent"}
    crm_priority = priority_map.get((data.priority or item.priority).upper(), "Medium")

    company_row = session.exec(select(FacMeetingCompany).where(
        FacMeetingCompany.tenant_id == require_tenant(),
        FacMeetingCompany.meeting_id == meeting_id
    )).first()
    client_id = company_row.client_id if company_row else None
    lead_id = company_row.lead_id if company_row else None

    crm_payload = {
        "title": title,
        "description": description,
        "status": "Done" if item.status == "DONE" else "todo",
        "priority": crm_priority,
        "due_date": due.isoformat() if due else None,
        "assigned_to": assignee_id,
        "client_id": client_id,
        "lead_id": lead_id,
        "created_by": principal.user_id,
        "meeting_id": meeting_id,
        "action_item_id": action_item_id,
    }

    # 3. Create CRM task (with outbox fallback if CRM task creation fails)
    from modules.crm_tasks import create_crm_task
    crm_task = None
    already_existed = False
    try:
        crm_res = create_crm_task(
            crm_payload,
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
        )
        crm_task = crm_res["task"]
        already_existed = crm_res.get("already_existed", False)
        item.crm_task_id = crm_task["id"]
        item.crm_sync_status = "SYNCED"
        item.crm_sync_error = None
        item.crm_synced_at = utcnow()
    except Exception as exc:
        item.crm_sync_status = "PENDING"
        item.crm_sync_error = str(exc)
        from ..jobs import queue as job_queue
        job_queue.enqueue(
            "crm.task_create",
            payload={
                "meeting_id": meeting_id,
                "action_item_id": action_item_id,
                "crm_payload": crm_payload,
                "actor_user_id": principal.user_id,
                "tenant_id": principal.tenant_id,
            },
            dedupe_key=f"crm-task:{principal.tenant_id}:{action_item_id}",
            session=session,
            tenant_id=principal.tenant_id,
        )

    # 4. Keep action item consistent
    item.assignee_user_id = assignee_id
    item.assignee_name = None if assignee_id else item.assignee_name
    item.due_date = due
    item.priority = data.priority or item.priority
    session.add(item)
    session.flush()

    # Also ensure a corresponding FacTask exists so it appears under Facilitator -> Tasks
    existing_fac_task = session.exec(select(FacTask).where(
        FacTask.tenant_id == require_tenant(),
        FacTask.action_item_id == action_item_id,
        FacTask.deleted_at.is_(None)
    )).first()
    if not existing_fac_task:
        fac_task = FacTask(
            tenant_id=require_tenant(),
            title=title,
            description=description,
            status="DONE" if item.status == "DONE" else "TODO",
            priority=(data.priority or item.priority or "MEDIUM").upper(),
            due_date=due,
            assignee_user_id=assignee_id,
            created_by_user_id=principal.user_id,
            meeting_id=meeting_id,
            action_item_id=action_item_id,
            crm_task_id=crm_task["id"] if crm_task else None,
            crm_sync_status=item.crm_sync_status,
            crm_synced_at=item.crm_synced_at,
        )
        if client_id:
            fac_task.client_id = client_id
        if lead_id:
            fac_task.lead_id = lead_id
        session.add(fac_task)
        session.flush()

    audit.record(
        session,
        entity_type="Meeting",
        entity_id=meeting_id,
        action="meeting.action_item_converted",
        actor=principal,
        metadata={"actionItemId": action_item_id, "crmTaskId": item.crm_task_id},
        meta=meta,
    )
    session.commit()

    return {
        "id": str(crm_task["id"]) if crm_task else None,
        "crmTaskId": crm_task["id"] if crm_task else None,
        "title": title,
        "status": crm_task["status"] if crm_task else "PENDING_SYNC",
        "priority": crm_priority,
        "dueDate": due.isoformat() if due else None,
        "actionItemId": action_item_id,
        "syncStatus": item.crm_sync_status,
        "alreadyExisted": already_existed,
    }


def bulk_convert(session, meeting_id: str, data: BulkConvertInput, principal, meta=None) -> dict:
    created, skipped = [], []
    defaults = data.defaults
    dset = defaults.model_fields_set if defaults else set()
    for item_id in data.actionItemIds:
        item = session.exec(select(FacActionItem).where(FacActionItem.tenant_id == require_tenant(),
                                                        FacActionItem.id == item_id,
                                                        FacActionItem.meeting_id == meeting_id)).first()
        fields: Dict[str, Any] = {}
        if not (item and item.assignee_user_id) and "assigneeId" in dset:
            fields["assigneeId"] = defaults.assigneeId
        if not (item and item.due_date) and "dueDate" in dset:
            fields["dueDate"] = defaults.dueDate
        if defaults and defaults.priority:
            fields["priority"] = defaults.priority
        try:
            converted_res = convert(
                session, meeting_id, item_id,
                ConvertActionItemInput.model_construct(
                    _fields_set=set(fields),
                    **{"title": None, "description": None, "assigneeId": None, "dueDate": None, "priority": None, **fields}
                ),
                principal, meta
            )
            created.append(converted_res)
        except FacError as exc:
            if exc.status in (404, 409):
                session.rollback()
                skipped.append(item_id)
            else:
                raise
    return {"created": created, "skipped": skipped}
