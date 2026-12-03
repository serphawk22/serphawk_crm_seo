"""Notes, minutes items and action items of a meeting (port of server/minutes/minutes.service.ts).

Access (same rules as the TS MinutesService):
  * the meeting must be readable, else 404 (``load_meeting``);
  * edits need ``can_edit_minutes``: whoever may edit the meeting plus its INTERNAL participants (TS
    MeetingsService.canEditMinutes, "Ticket 6"), else 403.

``insert_item`` / ``insert_action_item`` carry no permission check: the AI auto-fill (phase 4) calls them as
the system with ``source='AI'``. Every mutation writes fac_activity_log (never the notes content).
"""
import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterable, List, Literal, Optional, Sequence

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from .. import audit, directory
from ..db import add, require_tenant, utcnow
from ..errors import FacError
from ..models import FacActionItem, FacMeeting, FacMinutesItem, FacNote, FacParticipant, FacTask
from ..permissions import ORG_ADMIN, MANAGER, MEMBER, can_edit_minutes as _can_edit_meeting_minutes, can_read_meeting
from .tiptap_text import tiptap_to_text

# Autosaves by the same person within this window share one activity-log entry.
NOTES_AUDIT_COALESCE = timedelta(minutes=5)
MAX_NOTE_JSON_CHARS = 200_000

_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

Priority = Literal["LOW", "MEDIUM", "HIGH", "URGENT"]
MinutesItemType = Literal["DISCUSSION_POINT", "DECISION"]
ActionItemStatus = Literal["OPEN", "DONE"]


# ───────────────────────── shared validation helpers ─────────────────────────

def is_uuid(value: Any) -> bool:
    return isinstance(value, str) and bool(_UUID.match(value))


def require_uuid(value: Any) -> str:
    """Path ids: the TS router answers 400 'Validation failed (uuid is expected)'."""
    if not is_uuid(value):
        raise FacError.bad_request("Validation failed (uuid is expected)")
    return value


def trimmed(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


def parse_date_only(value: Any) -> Optional[str]:
    """YYYY-MM-DD (DateOnlySchema) that is also a real calendar date."""
    if value is None:
        return None
    if not isinstance(value, str) or not _DATE.match(value):
        raise ValueError("Use YYYY-MM-DD")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError("Use YYYY-MM-DD") from None
    return value


def parse_user_id(value: Any) -> Optional[int]:
    """CRM user ids travel as strings in JSON ("12"); ints are accepted too."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Invalid user id")
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str) and value.strip().isdigit() and int(value.strip()) > 0:
        return int(value.strip())
    raise ValueError("Invalid user id")


def to_date(value: Optional[str]) -> Optional[date]:
    return date.fromisoformat(value) if value else None


def date_only(value: Optional[date]) -> Optional[str]:
    return value.isoformat() if value else None


def iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    return value.isoformat().replace("+00:00", "Z")


# ───────────────────────── input contracts ─────────────────────────

class SaveNotesInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    content: Dict[str, Any]
    version: int = Field(ge=0, strict=True)

    @field_validator("content")
    @classmethod
    def _doc(cls, v):
        import json
        if v.get("type") != "doc":
            raise ValueError("Must be a TipTap document (type 'doc')")
        if "content" in v and not isinstance(v["content"], list):
            raise ValueError("content must be an array")
        if len(json.dumps(v, ensure_ascii=False, separators=(",", ":"))) > MAX_NOTE_JSON_CHARS:
            raise ValueError("Notes are too long")
        return v


class CreateMinutesItemInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    type: MinutesItemType
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("text", mode="before")
    @classmethod
    def _trim(cls, v):
        return trimmed(v)


class UpdateMinutesItemInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("text", mode="before")
    @classmethod
    def _trim(cls, v):
        return trimmed(v)


class ReorderInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    ids: List[str] = Field(min_length=1, max_length=500)

    @field_validator("ids")
    @classmethod
    def _uuids(cls, v):
        if not all(is_uuid(i) for i in v):
            raise ValueError("Invalid UUID")
        return v


class ReorderMinutesInput(ReorderInput):
    type: MinutesItemType


class _ActionFields(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)
    description: Optional[str] = Field(default=None, max_length=5000)
    assigneeUserId: Optional[int] = None
    assigneeName: Optional[str] = Field(default=None, max_length=200)
    dueDate: Optional[str] = None

    @field_validator("title", "description", "assigneeName", mode="before")
    @classmethod
    def _trim(cls, v):
        return trimmed(v)

    @field_validator("assigneeUserId", mode="before")
    @classmethod
    def _uid(cls, v):
        return parse_user_id(v)

    @field_validator("dueDate", mode="before")
    @classmethod
    def _due(cls, v):
        return parse_date_only(v)


class CreateActionItemInput(_ActionFields):
    title: str = Field(min_length=1, max_length=300)
    priority: Priority = "MEDIUM"


class UpdateActionItemInput(_ActionFields):
    priority: Optional[Priority] = None
    status: Optional[ActionItemStatus] = None

    @model_validator(mode="after")
    def _no_null_required(self):
        for key in ("title", "priority", "status"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f"{key} cannot be null")
        return self


# ───────────────────────── access ─────────────────────────

def _participants(session, meeting_id: str) -> List[FacParticipant]:
    return list(session.exec(select(FacParticipant).where(
        FacParticipant.tenant_id == require_tenant(), FacParticipant.meeting_id == meeting_id)).all())


def load_meeting(session, meeting_id: str, principal) -> FacMeeting:
    """The meeting if the caller may read it (not deleted); otherwise 404 (never 403)."""
    require_uuid(meeting_id)
    meeting = session.exec(select(FacMeeting).where(
        FacMeeting.tenant_id == require_tenant(), FacMeeting.id == meeting_id,
        FacMeeting.deleted_at.is_(None))).first()
    if meeting is None:
        raise FacError.not_found("Meeting")
    participant_ids = [p.user_id for p in _participants(session, meeting_id) if p.user_id]
    if not can_read_meeting(principal, meeting, participant_ids):
        raise FacError.not_found("Meeting")
    return meeting


def can_edit_minutes(session, principal, meeting: FacMeeting) -> bool:
    """Meeting editors plus internal participants (viewers never edit)."""
    if principal.role not in (ORG_ADMIN, MANAGER, MEMBER):
        return False
    if _can_edit_meeting_minutes(principal, meeting):
        return True
    return any(p.user_id == principal.user_id and p.kind == "INTERNAL" for p in _participants(session, meeting.id))


def can_create_tasks(principal) -> bool:
    return principal.role in (ORG_ADMIN, MANAGER, MEMBER)


def editable_meeting(session, meeting_id: str, principal, message: str = "You can't edit this meeting's notes", meta=None) -> FacMeeting:
    """Readable (else 404) and editable (else 403)."""
    meeting = load_meeting(session, meeting_id, principal)
    if not can_edit_minutes(session, principal, meeting):
        from ..audit import record_denied
        record_denied(tenant_id=principal.tenant_id, actor=principal, entity_type="Meeting",
                      entity_id=meeting.id, attempted_action="meeting.edit_minutes",
                      reason=message, meta=meta)
        raise FacError.forbidden(message)
    return meeting


def assert_active_user(user_id: Optional[int], field: str, tenant_id: Optional[int] = None) -> None:
    if not user_id:
        return
    user = directory.get_user(int(user_id), tenant_id)
    if not user or not user.get("isActive"):
        raise FacError.bad_request("Assignee must be an active user", [{"path": field, "message": "Not an active user"}])


def user_refs(ids: Iterable[Optional[int]], tenant_id: Optional[int] = None) -> Dict[int, dict]:
    """{id: {id: "12", name}} for display; unknown ids keep their id with a placeholder name."""
    wanted = sorted({int(i) for i in ids if i})
    found = directory.users_by_ids(wanted, tenant_id) if wanted else {}
    return {uid: {"id": str(uid), "name": (found.get(uid) or {}).get("name") or f"User {uid}"} for uid in wanted}


# ───────────────────────── DTOs ─────────────────────────

def item_dto(item: FacMinutesItem) -> dict:
    return {"id": item.id, "type": item.type, "text": item.text, "position": item.position, "source": item.source,
            "createdAt": iso(item.created_at)}


def _linked_tasks(session, action_ids: Sequence[str]) -> Dict[str, FacTask]:
    if not action_ids:
        return {}
    rows = session.exec(select(FacTask).where(
        FacTask.tenant_id == require_tenant(), FacTask.action_item_id.in_(list(action_ids)),
        FacTask.deleted_at.is_(None))).all()
    return {t.action_item_id: t for t in rows}


def action_item_dtos(session, items: Sequence[FacActionItem]) -> List[dict]:
    users = user_refs([i.assignee_user_id for i in items])
    crm_task_ids = [i.crm_task_id for i in items if getattr(i, "crm_task_id", None)]
    crm_tasks = directory.crm_tasks_by_ids(crm_task_ids, require_tenant()) if crm_task_ids else {}
    legacy_tasks = _linked_tasks(session, [i.id for i in items])
    out = []
    for a in items:
        crm_task = crm_tasks.get(a.crm_task_id) if getattr(a, "crm_task_id", None) else None
        legacy_task = legacy_tasks.get(a.id)

        task_payload = None
        if crm_task:
            task_payload = {
                "id": crm_task["id"],
                "status": crm_task["status"],
                "priority": crm_task.get("priority"),
                "dueDate": crm_task.get("dueDate"),
                "assignedTo": crm_task.get("assignedTo"),
                "assigneeName": crm_task.get("assigneeName"),
                "isUnavailable": crm_task.get("isUnavailable", False),
                "isCrm": True,
            }
        elif getattr(a, "crm_sync_status", None) in ("PENDING", "FAILED"):
            task_payload = {
                "id": None,
                "status": "PENDING_SYNC" if a.crm_sync_status == "PENDING" else "SYNC_FAILED",
                "syncStatus": a.crm_sync_status,
                "syncError": a.crm_sync_error,
                "isCrm": True,
            }
        elif legacy_task:
            task_payload = {
                "id": legacy_task.id,
                "status": legacy_task.status,
                "priority": legacy_task.priority,
                "dueDate": date_only(legacy_task.due_date),
                "isCrm": False,
            }

        out.append({
            "id": a.id, "meetingId": a.meeting_id, "title": a.title, "description": a.description,
            "assignee": users.get(a.assignee_user_id) if a.assignee_user_id else None,
            "assigneeName": a.assignee_name, "dueDate": date_only(a.due_date), "priority": a.priority,
            "status": a.status, "position": a.position, "source": a.source,
            "crmTaskId": getattr(a, "crm_task_id", None),
            "crmSyncStatus": getattr(a, "crm_sync_status", "NOT_SYNCED"),
            "crmSyncError": getattr(a, "crm_sync_error", None),
            "task": task_payload,
            "createdAt": iso(a.created_at),
        })
    return out


def action_item_dto(session, item: FacActionItem) -> dict:
    return action_item_dtos(session, [item])[0]


# ───────────────────────── notes ─────────────────────────

def _note(session, meeting_id: str) -> Optional[FacNote]:
    return session.exec(select(FacNote).where(FacNote.tenant_id == require_tenant(),
                                              FacNote.meeting_id == meeting_id)).first()


def _notes_dto(session, meeting: FacMeeting, principal) -> dict:
    note = _note(session, meeting.id)
    updated_by = None
    if note and note.updated_by_user_id:
        updated_by = user_refs([note.updated_by_user_id]).get(note.updated_by_user_id)
    return {
        "content": note.content if note else None,
        "contentText": note.content_text if note else "",
        "version": note.version if note else 0,
        "updatedAt": iso(note.updated_at) if note else None,
        "updatedBy": updated_by,
        "canEdit": can_edit_minutes(session, principal, meeting),
    }


def _notes_conflict(current_version: int) -> FacError:
    return FacError.version_conflict("Someone else edited these notes. Load the latest version to continue.",
                                     current_version)


def get_notes(session, meeting_id: str, principal) -> dict:
    meeting = load_meeting(session, meeting_id, principal)
    return _notes_dto(session, meeting, principal)


def save_notes(session, meeting_id: str, data: SaveNotesInput, principal, meta=None) -> dict:
    meeting = editable_meeting(session, meeting_id, principal)
    content_text = tiptap_to_text(data.content)
    existing = _note(session, meeting_id)
    prev_by = existing.updated_by_user_id if existing else None
    prev_at = existing.updated_at if existing else None
    now = utcnow()

    if existing is None:
        if data.version != 0:
            raise _notes_conflict(0)
        try:
            add(session, FacNote(meeting_id=meeting_id, content=data.content, content_text=content_text,
                                 updated_by_user_id=principal.user_id, ai_summary_id=None))
            session.flush()
        except IntegrityError:
            session.rollback()
            raise _notes_conflict(1) from None   # someone created them a moment ago
    else:
        result = session.execute(
            update(FacNote)
            .where(FacNote.tenant_id == require_tenant(), FacNote.meeting_id == meeting_id,
                   FacNote.version == data.version)
            .values(content=data.content, content_text=content_text, updated_by_user_id=principal.user_id,
                    ai_summary_id=None, version=FacNote.version + 1, updated_at=now)
            .execution_options(synchronize_session=False))
        if result.rowcount == 0:
            session.rollback()
            raise _notes_conflict(existing.version)

    recently_mine = (prev_by == principal.user_id and prev_at is not None and now - prev_at < NOTES_AUDIT_COALESCE)
    if not recently_mine:
        audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.notes_updated",
                     actor=principal, metadata={"characters": len(content_text)}, meta=meta)
    session.commit()
    session.expire_all()
    return _notes_dto(session, meeting, principal)


# ───────────────────────── minutes ─────────────────────────

def get_minutes(session, meeting_id: str, principal) -> dict:
    meeting = load_meeting(session, meeting_id, principal)
    items = session.exec(select(FacMinutesItem).where(
        FacMinutesItem.tenant_id == require_tenant(), FacMinutesItem.meeting_id == meeting_id)
        .order_by(FacMinutesItem.position, FacMinutesItem.created_at, FacMinutesItem.id)).all()
    actions = session.exec(select(FacActionItem).where(
        FacActionItem.tenant_id == require_tenant(), FacActionItem.meeting_id == meeting_id)
        .order_by(FacActionItem.position, FacActionItem.created_at, FacActionItem.id)).all()
    return {
        "discussionPoints": [item_dto(i) for i in items if i.type == "DISCUSSION_POINT"],
        "decisions": [item_dto(i) for i in items if i.type == "DECISION"],
        "actionItems": action_item_dtos(session, actions),
        "outcome": meeting.outcome,
        "outcomeNotes": meeting.outcome_notes,
        "canEdit": can_edit_minutes(session, principal, meeting),
        "canCreateTasks": can_create_tasks(principal),
    }


def _find_item(session, meeting_id: str, item_id: str) -> FacMinutesItem:
    require_uuid(item_id)
    item = session.exec(select(FacMinutesItem).where(
        FacMinutesItem.tenant_id == require_tenant(), FacMinutesItem.id == item_id,
        FacMinutesItem.meeting_id == meeting_id)).first()
    if item is None:
        raise FacError.not_found("Item")
    return item


def add_item(session, meeting_id: str, data: CreateMinutesItemInput, principal, meta=None) -> dict:
    editable_meeting(session, meeting_id, principal)
    item = insert_item(session, meeting_id, data.type, data.text, "MANUAL", principal, meta=meta)
    session.commit()
    return item_dto(item)


def insert_item(session, meeting_id: str, item_type: str, text: str, source: str = "MANUAL", actor=None,
                meta=None) -> FacMinutesItem:
    """No permission check and no commit: callers check access (request) or run as the system (AI auto-fill,
    actor=None). Appends after the last item of the same type."""
    last = session.exec(select(func.max(FacMinutesItem.position)).where(
        FacMinutesItem.tenant_id == require_tenant(), FacMinutesItem.meeting_id == meeting_id,
        FacMinutesItem.type == item_type)).first()
    item = FacMinutesItem(meeting_id=meeting_id, type=item_type, text=text,
                          position=(last if last is not None else -1) + 1, source=source,
                          created_by_user_id=getattr(actor, "user_id", None))
    add(session, item)
    session.flush()
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.minutes_item_added",
                 actor=actor, metadata={"itemId": item.id, "type": item.type}, meta=meta)
    return item


def update_item(session, meeting_id: str, item_id: str, text: str, principal, meta=None) -> dict:
    editable_meeting(session, meeting_id, principal)
    item = _find_item(session, meeting_id, item_id)
    before = item.text
    item.text = text
    session.add(item)
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.minutes_item_updated",
                 actor=principal, before={"text": before}, after={"text": text},
                 metadata={"itemId": item_id, "type": item.type}, meta=meta)
    session.commit()
    return item_dto(item)


def remove_item(session, meeting_id: str, item_id: str, principal, meta=None) -> None:
    editable_meeting(session, meeting_id, principal)
    item = _find_item(session, meeting_id, item_id)
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.minutes_item_removed",
                 actor=principal, before={"text": item.text}, metadata={"itemId": item_id, "type": item.type},
                 meta=meta)
    session.delete(item)
    session.commit()


def _assert_same_set(current: Sequence[str], given: Sequence[str]) -> None:
    cur = set(current)
    if len(given) != len(cur) or len(set(given)) != len(given) or not all(i in cur for i in given):
        raise FacError.bad_request("Reorder must list every item exactly once")


def reorder_items(session, meeting_id: str, item_type: str, ids: List[str], principal, meta=None) -> List[dict]:
    editable_meeting(session, meeting_id, principal)
    rows = session.exec(select(FacMinutesItem).where(
        FacMinutesItem.tenant_id == require_tenant(), FacMinutesItem.meeting_id == meeting_id,
        FacMinutesItem.type == item_type)).all()
    _assert_same_set([r.id for r in rows], ids)
    by_id = {r.id: r for r in rows}
    for position, row_id in enumerate(ids):
        by_id[row_id].position = position
        session.add(by_id[row_id])
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.minutes_reordered",
                 actor=principal, metadata={"type": item_type}, meta=meta)
    session.commit()
    return [item_dto(by_id[i]) for i in ids]


# ───────────────────────── action items ─────────────────────────

def _find_action(session, meeting_id: str, item_id: str) -> FacActionItem:
    require_uuid(item_id)
    item = session.exec(select(FacActionItem).where(
        FacActionItem.tenant_id == require_tenant(), FacActionItem.id == item_id,
        FacActionItem.meeting_id == meeting_id)).first()
    if item is None:
        raise FacError.not_found("Action item")
    return item


def add_action_item(session, meeting_id: str, data: CreateActionItemInput, principal, meta=None) -> dict:
    editable_meeting(session, meeting_id, principal)
    assert_active_user(data.assigneeUserId, "assigneeUserId", principal.tenant_id)
    item = insert_action_item(session, meeting_id, title=data.title, description=data.description,
                              assignee_user_id=data.assigneeUserId, assignee_name=data.assigneeName,
                              due_date=data.dueDate, priority=data.priority, source="MANUAL", actor=principal,
                              meta=meta)
    session.commit()
    return action_item_dto(session, item)


def insert_action_item(session, meeting_id: str, *, title: str, description: Optional[str] = None,
                       assignee_user_id: Optional[int] = None, assignee_name: Optional[str] = None,
                       due_date: Optional[str] = None, priority: str = "MEDIUM", source: str = "MANUAL",
                       actor=None, meta=None) -> FacActionItem:
    """No permission check and no commit (see insert_item). The assignee must already be known to be active."""
    last = session.exec(select(func.max(FacActionItem.position)).where(
        FacActionItem.tenant_id == require_tenant(), FacActionItem.meeting_id == meeting_id)).first()
    item = FacActionItem(
        meeting_id=meeting_id, title=title, description=description, assignee_user_id=assignee_user_id,
        assignee_name=None if assignee_user_id else assignee_name, due_date=to_date(due_date), priority=priority,
        position=(last if last is not None else -1) + 1, source=source,
        created_by_user_id=getattr(actor, "user_id", None))
    add(session, item)
    session.flush()
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.action_item_added",
                 actor=actor, metadata={"actionItemId": item.id, "title": item.title}, meta=meta)
    return item


def _action_snapshot(a: FacActionItem) -> dict:
    return {"title": a.title, "status": a.status,
            "assigneeUserId": str(a.assignee_user_id) if a.assignee_user_id else None,
            "dueDate": date_only(a.due_date), "priority": a.priority}


def update_action_item(session, meeting_id: str, item_id: str, data: UpdateActionItemInput, principal,
                       meta=None) -> dict:
    editable_meeting(session, meeting_id, principal)
    item = _find_action(session, meeting_id, item_id)
    given = data.model_fields_set
    if data.assigneeUserId:
        assert_active_user(data.assigneeUserId, "assigneeUserId", principal.tenant_id)
    before = _action_snapshot(item)
    status_changed = "status" in given and data.status != item.status

    if "title" in given:
        item.title = data.title
    if "description" in given:
        item.description = data.description
    if "assigneeUserId" in given:
        item.assignee_user_id = data.assigneeUserId
    if data.assigneeUserId:
        item.assignee_name = None
    elif "assigneeName" in given:
        item.assignee_name = data.assigneeName
    if "dueDate" in given:
        item.due_date = to_date(data.dueDate)
    if "priority" in given:
        item.priority = data.priority
    if "status" in given:
        item.status = data.status
    if status_changed:
        item.completed_at = utcnow() if data.status == "DONE" else None
    session.add(item)

    # Two-way sync: finishing/reopening the action item moves its task too.
    if status_changed:
        task = _linked_tasks(session, [item.id]).get(item.id)
        if task is not None:
            task_status = "DONE" if data.status == "DONE" else ("TODO" if task.status == "DONE" else task.status)
            if task_status != task.status:
                task.status = task_status
                task.completed_at = utcnow() if task_status == "DONE" else None
                task.version = task.version + 1
                session.add(task)

    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.action_item_updated",
                 actor=principal, before=before, after=_action_snapshot(item),
                 metadata={"actionItemId": item_id}, meta=meta)
    session.commit()
    return action_item_dto(session, item)


def remove_action_item(session, meeting_id: str, item_id: str, principal, meta=None) -> None:
    editable_meeting(session, meeting_id, principal)
    item = _find_action(session, meeting_id, item_id)
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.action_item_removed",
                 actor=principal, metadata={"actionItemId": item_id, "title": item.title}, meta=meta)
    session.delete(item)   # a linked task keeps living (FK ON DELETE SET NULL clears action_item_id)
    session.commit()


def reorder_action_items(session, meeting_id: str, ids: List[str], principal, meta=None) -> List[dict]:
    editable_meeting(session, meeting_id, principal)
    rows = session.exec(select(FacActionItem).where(
        FacActionItem.tenant_id == require_tenant(), FacActionItem.meeting_id == meeting_id)).all()
    _assert_same_set([r.id for r in rows], ids)
    by_id = {r.id: r for r in rows}
    for position, row_id in enumerate(ids):
        by_id[row_id].position = position
        session.add(by_id[row_id])
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.action_items_reordered",
                 actor=principal, meta=meta)
    session.commit()
    return action_item_dtos(session, [by_id[i] for i in ids])
