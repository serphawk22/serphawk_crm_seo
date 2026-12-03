"""
Meetings service (TS meetings/meetings.service.ts): list/get, create/update/delete, lifecycle (complete,
cancel, reinstate, outcome), participants (add/remove/list), in-app RSVP, resend invite, ICS download.

Rules kept from the TS version: unreadable meeting => 404, readable but not editable => 403, optimistic
concurrency on ``version`` (409 VERSION_CONFLICT with details.currentVersion), invalid lifecycle moves =>
422 INVALID_STATE_TRANSITION, iCalendar SEQUENCE bumps on invite-relevant changes. Every mutation writes
fac_activity_log in the same transaction; domain events (events.py) are published after the commit.

Mutations lock the meeting row (SELECT ... FOR UPDATE) for the whole request instead of the TS
``updateMany(where version)`` trick - same outcome, one transaction.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import List, Optional

from sqlalchemy import and_, exists, false, or_, true
from sqlmodel import select

from .. import audit, directory, events
from ..db import add, utcnow
from ..emails.ics import build_ics, ics_filename
from ..errors import FacError
from ..models import FacMeeting, FacMeetingCompany, FacParticipant
from ..permissions import (MANAGER, MEMBER, ORG_ADMIN, VIEWER, can_create_meeting, can_delete_meeting,
                           can_edit_meeting, can_read_meeting, meeting_scope_filter)
from . import directory_api
from . import meetings_participants as resolver
from . import settings as settings_service
from .meetings_mapper import (MeetingBundle, audit_snapshot, can_reinstate, iso, list_items, load_bundle,
                              meeting_dto, participants_dto)
from .meetings_schemas import (CancelMeetingInput, CompleteMeetingInput, CreateMeetingInput, MeetingListQuery,
                               UpdateMeetingInput, UpdateOutcomeInput, validate_meeting_link)

INVITE_RELEVANT = ("title", "startAt", "endAt", "locationType", "location", "meetingUrl")
SCHEDULE_FIELDS = ("startAt", "durationMin", "timezone", "locationType", "location", "platform", "meetingUrl",
                   "ownerId", "participants")
UNDO_COMPLETE_WINDOW = timedelta(hours=24)


# ───────────────────────── small helpers ─────────────────────────

def now_ms() -> datetime:
    n = utcnow()
    return n.replace(microsecond=(n.microsecond // 1000) * 1000)


def _base(p, meeting_id: str) -> dict:
    return {"tenantId": p.tenant_id, "actorId": p.user_id, "meetingId": meeting_id}


def version_conflict(current: int) -> FacError:
    return FacError.version_conflict("This meeting was changed by someone else. Reload to see the latest version.",
                                     current)


def invalid(message: str) -> FacError:
    return FacError.invalid_transition(message)


def _assert_version(current: int, given: int) -> None:
    if current != given:
        raise version_conflict(current)


def like_pattern(q: str) -> str:
    q = (q or "").strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{q}%"


def search_clause(q: str):
    """Title, participant name or (CRM) company name contains q, case-insensitive."""
    pattern = like_pattern(q)
    clauses = [FacMeeting.title.ilike(pattern, escape="\\"),
               exists(select(FacParticipant.id).where(FacParticipant.meeting_id == FacMeeting.id,
                                                      FacParticipant.name.ilike(pattern, escape="\\")))]
    client_ids, lead_ids = directory_api.company_ids_matching(q)
    if client_ids or lead_ids:
        conds = []
        if client_ids:
            conds.append(FacMeetingCompany.client_id.in_(client_ids))
        if lead_ids:
            conds.append(FacMeetingCompany.lead_id.in_(lead_ids))
        clauses.append(exists(select(FacMeetingCompany.id).where(FacMeetingCompany.meeting_id == FacMeeting.id,
                                                                 or_(*conds))))
    return or_(*clauses)


def company_clause(ref: str):
    kind, _, raw = ref.partition(":")
    col = FacMeetingCompany.client_id if kind == "client" else FacMeetingCompany.lead_id
    return exists(select(FacMeetingCompany.id).where(FacMeetingCompany.meeting_id == FacMeeting.id, col == int(raw)))


def mine_clause(user_id: int):
    return or_(FacMeeting.owner_user_id == user_id,
               exists(select(FacParticipant.id).where(FacParticipant.meeting_id == FacMeeting.id,
                                                      FacParticipant.user_id == user_id)))


def editable_clause(p):
    """Meetings the caller may update (dashboard "needs outcome")."""
    if p.role == ORG_ADMIN:
        return true()
    if p.role in (MANAGER, MEMBER):
        return or_(FacMeeting.owner_user_id == p.user_id, FacMeeting.created_by_user_id == p.user_id)
    return false()


def visible_meetings(p):
    return select(FacMeeting).where(meeting_scope_filter(p), FacMeeting.deleted_at.is_(None))


# ───────────────────────── loading / access ─────────────────────────

def load_readable(session, p, meeting_id: str, *, for_update: bool = False) -> MeetingBundle:
    """Not readable => 404 (never confirm existence to people who can't see it)."""
    b = load_bundle(session, meeting_id, for_update=for_update)
    if b is None or not can_read_meeting(p, b.meeting, b.participant_user_ids):
        raise FacError.not_found("Meeting")
    return b


def load_for_access(session, p, meeting_id: str) -> MeetingBundle:
    """For areas that hang data off a meeting (notes, minutes, AI): readable meeting or 404."""
    return load_readable(session, p, meeting_id)


def _assert_can_update(p, m: FacMeeting, meta=None, action: str = "meeting.update") -> None:
    if not can_edit_meeting(p, m):
        audit.record_denied(tenant_id=p.tenant_id, actor=p, entity_type="Meeting",
                            entity_id=m.id, attempted_action=action,
                            reason="Caller does not own the meeting and is not an admin", meta=meta)
        raise FacError.forbidden()


def load_for_update(session, p, meeting_id: str, version: int, meta=None, action: str = "meeting.update") -> MeetingBundle:
    b = load_readable(session, p, meeting_id, for_update=True)
    _assert_can_update(p, b.meeting, meta=meta, action=action)
    _assert_version(b.meeting.version, version)
    return b


def _reload(session, p, meeting_id: str) -> MeetingBundle:
    session.expire_all()
    b = load_bundle(session, meeting_id)
    if b is None:
        raise FacError.not_found("Meeting")
    return b


# ───────────────────────── queries ─────────────────────────

def list_meetings(session, p, query: MeetingListQuery) -> dict:
    now = utcnow()
    stmt = visible_meetings(p)
    if query.status:
        stmt = stmt.where(FacMeeting.status.in_(query.status))
    if query.scope == "upcoming":
        stmt = stmt.where(FacMeeting.end_at >= now)
    elif query.scope == "past":
        stmt = stmt.where(FacMeeting.end_at < now)
    if query.from_:
        stmt = stmt.where(FacMeeting.end_at > query.from_)
    if query.to:
        stmt = stmt.where(FacMeeting.start_at < query.to)
    if query.ownerId:
        stmt = stmt.where(FacMeeting.owner_user_id == query.ownerId)
    if query.companyId:
        stmt = stmt.where(company_clause(query.companyId))
    if query.contactId:
        stmt = stmt.where(exists(select(FacParticipant.id).where(FacParticipant.meeting_id == FacMeeting.id,
                                                                 FacParticipant.contact_id == query.contactId)))
    if query.mine:
        stmt = stmt.where(mine_clause(p.user_id))
    if query.q:
        stmt = stmt.where(search_clause(query.q))
    asc = query.scope == "upcoming"
    if query.cursor:
        cur = session.exec(select(FacMeeting).where(FacMeeting.id == query.cursor)).first()
        if cur is None:
            return {"items": [], "nextCursor": None}
        if asc:
            stmt = stmt.where(or_(FacMeeting.start_at > cur.start_at,
                                  and_(FacMeeting.start_at == cur.start_at, FacMeeting.id > cur.id)))
        else:
            stmt = stmt.where(or_(FacMeeting.start_at < cur.start_at,
                                  and_(FacMeeting.start_at == cur.start_at, FacMeeting.id < cur.id)))
    order = (FacMeeting.start_at.asc(), FacMeeting.id.asc()) if asc else (FacMeeting.start_at.desc(), FacMeeting.id.desc())
    rows = session.exec(stmt.order_by(*order).limit(query.limit + 1)).all()
    page = rows[:query.limit]
    return {"items": list_items(session, page),
            "nextCursor": page[-1].id if len(rows) > query.limit and page else None}


def get_meeting(session, p, meeting_id: str) -> dict:
    return meeting_dto(load_readable(session, p, meeting_id), p)


def list_participants(session, p, meeting_id: str) -> List[dict]:
    return participants_dto(load_readable(session, p, meeting_id).participants)


# ───────────────────────── validation helpers ─────────────────────────

def resolve_owner(owner_id: int, p) -> int:
    if owner_id == p.user_id:
        return owner_id
    if p.role in (MEMBER, VIEWER):
        raise FacError.forbidden("You can only schedule meetings for yourself")
    owner = directory_api.active_internal_users([owner_id]).get(int(owner_id))
    if not owner:
        raise FacError.bad_request("Owner must be an active user")
    if p.role == MANAGER:   # the CRM has no teams
        raise FacError.forbidden("Managers can assign meetings only to members of their team")
    return owner_id


def resolve_link(location_type: str, platform: Optional[str], meeting_url: Optional[str], settings: dict) -> dict:
    if location_type != "ONLINE":
        return {"platform": None, "meeting_url": None, "platform_meeting_id": None, "passcode": None}
    if not meeting_url:
        return {"platform": platform or None, "meeting_url": None, "platform_meeting_id": None, "passcode": None}
    v = validate_meeting_link(meeting_url, platform)
    if not v["ok"]:
        raise FacError.bad_request(v["error"], [{"path": "meetingUrl", "message": v["error"]}])
    effective = "CUSTOM" if platform == "CUSTOM" else v["platform"]
    if effective not in settings["allowedPlatforms"]:
        raise FacError.bad_request("This meeting platform is not enabled for your organization",
                                   [{"path": "meetingUrl", "message": "Platform not allowed"}])
    return {"platform": effective, "meeting_url": v["url"], "platform_meeting_id": v["meetingId"],
            "passcode": v["passcode"]}


def resolve_companies(refs: List[str]) -> List[str]:
    unique = list(dict.fromkeys(refs))
    found = directory.companies_by_refs(unique)
    missing = [r for r in unique if r not in found]
    if missing:
        raise FacError.bad_request("Some companies were not found", {"companyIds": missing})
    return unique


def assert_meeting_type(key: Optional[str], settings: dict) -> None:
    if key and not any(t.get("key") == key for t in settings["meetingTypes"]):
        raise FacError.bad_request("Unknown meeting type")


def assert_outcome(key: Optional[str], settings: dict) -> None:
    if key and not any(o.get("key") == key for o in settings["outcomeOptions"]):
        raise FacError.bad_request("Unknown outcome")


def write_companies(session, meeting_id: str, refs: List[str], replace: bool) -> None:
    if replace:
        for row in session.exec(select(FacMeetingCompany).where(FacMeetingCompany.meeting_id == meeting_id)).all():
            session.delete(row)
        session.flush()
    base = now_ms()
    for i, ref in enumerate(refs):
        kind, _, raw = ref.partition(":")
        add(session, FacMeetingCompany(meeting_id=meeting_id, client_id=int(raw) if kind == "client" else None,
                                       lead_id=int(raw) if kind == "lead" else None,
                                       created_at=base + timedelta(milliseconds=i)))


def create_participants(session, meeting_id: str, rows: List[resolver.Desired]) -> List[str]:
    base = now_ms()
    ids = []
    for i, d in enumerate(rows):
        row = FacParticipant(meeting_id=meeting_id, kind=d.kind, user_id=d.user_id, contact_id=d.contact_id,
                             email=d.email, name=d.name, role=d.role, send_invite=d.send_invite,
                             created_at=base + timedelta(milliseconds=i), updated_at=base)
        add(session, row)
        ids.append(row.id)
    session.flush()
    return ids


def overlap_warnings(session, b: MeetingBundle, owner_name: str) -> List[dict]:
    m = b.meeting
    if m.status != "SCHEDULED":
        return []
    clashes = session.exec(select(FacMeeting).where(
        FacMeeting.owner_user_id == m.owner_user_id, FacMeeting.status == "SCHEDULED",
        FacMeeting.deleted_at.is_(None), FacMeeting.id != m.id, FacMeeting.start_at < m.end_at,
        FacMeeting.end_at > m.start_at).order_by(FacMeeting.start_at).limit(5)).all()
    if not clashes:
        return []
    what = f"“{clashes[0].title}”" if len(clashes) == 1 else f"{len(clashes)} meetings"
    return [{"code": "OWNER_OVERLAP", "message": f"{owner_name} already has {what} at this time",
             "meetingIds": [c.id for c in clashes]}]


def _mutation_response(session, p, b: MeetingBundle, warn: bool) -> dict:
    dto = meeting_dto(b, p)
    return {"meeting": dto, "warnings": overlap_warnings(session, b, dto["owner"]["name"]) if warn else []}


# ───────────────────────── create / update / delete ─────────────────────────

def create_meeting(session, p, body: CreateMeetingInput, meta=None) -> dict:
    if not can_create_meeting(p):
        raise FacError.forbidden()
    settings = settings_service.get_settings(session)
    owner_id = resolve_owner(body.ownerId or p.user_id, p)
    start = body.startAt
    end = start + timedelta(minutes=body.durationMin)
    link = resolve_link(body.locationType, body.platform, body.meetingUrl, settings)
    refs = resolve_companies(body.companyIds or [])
    desired = resolver.resolve(body.participants or [], owner_id)
    assert_meeting_type(body.meetingType, settings)
    reminders = body.reminderOffsets if body.reminderOffsets is not None else list(settings["defaultReminderOffsets"])

    meeting = FacMeeting(title=body.title, description=body.description or None, meeting_type=body.meetingType or None,
                         start_at=start, end_at=end, duration_min=body.durationMin, timezone=body.timezone,
                         location_type=body.locationType,
                         location=None if body.locationType == "ONLINE" else (body.location or None),
                         owner_user_id=owner_id, created_by_user_id=p.user_id, reminder_offsets=reminders, **link)
    add(session, meeting)
    session.flush()
    write_companies(session, meeting.id, refs, False)
    create_participants(session, meeting.id, desired)
    audit.record(session, entity_type="Meeting", entity_id=meeting.id, action="meeting.created", actor=p,
                 after=audit_snapshot(meeting), metadata={"participants": len(desired), "companies": len(refs)},
                 meta=meta)
    session.commit()
    b = _reload(session, p, meeting.id)
    events.publish({"type": "meeting.created", **_base(p, meeting.id)},
                   *({"type": "participant.added", **_base(p, meeting.id), "participantId": x.id}
                     for x in b.participants if x.role != "ORGANIZER"))
    return _mutation_response(session, p, b, True)


def _as_input(row: FacParticipant):
    """An existing participant as a resolver input (keeps people when only the owner changes)."""
    if row.user_id:
        return SimpleNamespace(kind="USER", userId=row.user_id, role=row.role, sendInvite=row.send_invite)
    if row.contact_id:
        return SimpleNamespace(kind="CONTACT", contactId=row.contact_id, role=row.role, sendInvite=row.send_invite)
    return SimpleNamespace(kind="GUEST", email=row.email, name=row.name, saveAsContact=False, companyId=None,
                           role=row.role, sendInvite=row.send_invite)


def update_meeting(session, p, meeting_id: str, body: UpdateMeetingInput, meta=None) -> dict:
    given = body.model_fields_set
    settings = settings_service.get_settings(session) if given & {"meetingUrl", "platform", "locationType",
                                                                  "meetingType"} else None
    b = load_readable(session, p, meeting_id, for_update=True)
    before = b.meeting
    _assert_can_update(p, before)
    _assert_version(before.version, body.version)
    if any(f in given for f in SCHEDULE_FIELDS) and before.status != "SCHEDULED":
        raise invalid("Only scheduled meetings can be rescheduled or have participants changed")

    owner_id = resolve_owner(body.ownerId, p) if body.ownerId and body.ownerId != before.owner_user_id \
        else before.owner_user_id
    start = body.startAt or before.start_at
    duration = body.durationMin or before.duration_min
    end = start + timedelta(minutes=duration)
    location_type = body.locationType or before.location_type
    link = {}
    if given & {"meetingUrl", "platform", "locationType"}:
        link = resolve_link(location_type, body.platform if "platform" in given else before.platform,
                            body.meetingUrl if "meetingUrl" in given else before.meeting_url, settings)
    if "meetingType" in given:
        assert_meeting_type(body.meetingType, settings)
    refs = resolve_companies(body.companyIds) if body.companyIds is not None else None

    desired = None
    if body.participants is not None:
        desired = resolver.resolve(body.participants, owner_id)
    elif owner_id != before.owner_user_id:
        kept = [_as_input(x) for x in b.participants if x.role != "ORGANIZER"]
        desired = resolver.resolve(kept, owner_id)

    snapshot_before = audit_snapshot(before)
    nxt = {
        "title": ("title", body.title or before.title),
        "description": ("description", body.description if "description" in given else before.description),
        "meetingType": ("meeting_type", body.meetingType if "meetingType" in given else before.meeting_type),
        "startAt": ("start_at", start),
        "endAt": ("end_at", end),
        "durationMin": ("duration_min", duration),
        "timezone": ("timezone", body.timezone or before.timezone),
        "locationType": ("location_type", location_type),
        "location": ("location", None if location_type == "ONLINE"
                     else (body.location if "location" in given else before.location)),
        "ownerId": ("owner_user_id", owner_id),
        "reminderOffsets": ("reminder_offsets",
                            body.reminderOffsets if body.reminderOffsets is not None else list(before.reminder_offsets or [])),
    }
    camel = {"platform": "platform", "meeting_url": "meetingUrl", "platform_meeting_id": "platformMeetingId",
             "passcode": "passcode"}
    for col, value in link.items():
        nxt[camel[col]] = (col, value)
    changed = [k for k, (col, value) in nxt.items() if getattr(before, col) != value]
    invite_relevant = any(k in INVITE_RELEVANT for k in changed)
    previous_start = before.start_at

    d = resolver.diff(b.participants, desired) if desired is not None else resolver.Diff()
    removed_info = [{"participantId": r.id, "email": r.email, "name": r.name, "notify": r.invited_at is not None}
                    for r in d.remove]

    for key, (col, value) in nxt.items():
        setattr(before, col, value)
    before.version += 1
    if invite_relevant or d.remove:
        before.sequence += 1
    session.add(before)
    if refs is not None:
        write_companies(session, meeting_id, refs, True)
    if d.remove:          # deletes first so unique (meeting, email/user/contact) don't clash on swaps
        for row in d.remove:
            session.delete(row)
        session.flush()
    for row, data in d.update:
        for f, value in data.items():
            setattr(row, f, value)
        session.add(row)
    session.flush()
    created_ids = create_participants(session, meeting_id, d.create)
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.updated", actor=p,
                 before=snapshot_before, after=audit_snapshot(before),
                 metadata={"participantsAdded": [x.email or x.name for x in d.create],
                           "participantsRemoved": [r["email"] or r["name"] for r in removed_info],
                           "companiesChanged": refs is not None}, meta=meta)
    session.commit()
    nb = _reload(session, p, meeting_id)
    events.publish({"type": "meeting.updated", **_base(p, meeting_id), "changed": changed,
                    "inviteRelevant": invite_relevant, "previousStartAt": iso(previous_start)},
                   *({"type": "participant.added", **_base(p, meeting_id), "participantId": pid} for pid in created_ids),
                   *({"type": "participant.removed", **_base(p, meeting_id), **info} for info in removed_info))
    timing = any(k in ("startAt", "endAt", "ownerId") for k in changed)
    return _mutation_response(session, p, nb, timing)


def delete_meeting(session, p, meeting_id: str, meta=None) -> None:
    b = load_readable(session, p, meeting_id, for_update=True)
    m = b.meeting
    if not can_delete_meeting(p, m):
        audit.record_denied(tenant_id=p.tenant_id, actor=p, entity_type="Meeting",
                            entity_id=m.id, attempted_action="meeting.delete",
                            reason="Only admins can delete meetings", meta=meta)
        raise FacError.forbidden("Only an admin can delete meetings. You can cancel it instead.")
    snapshot = audit_snapshot(m)
    m.deleted_at = now_ms()
    m.version += 1
    m.sequence += 1
    session.add(m)
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.deleted", actor=p,
                 before=snapshot, meta=meta)
    session.commit()
    events.publish({"type": "meeting.deleted", **_base(p, meeting_id)})


# ───────────────────────── status transitions ─────────────────────────

def _transition(session, p, b: MeetingBundle, kind: str, data: dict, extra: Optional[dict] = None, meta=None) -> dict:
    m = b.meeting
    snapshot = audit_snapshot(m)
    for col, value in data.items():
        setattr(m, col, value)
    m.version += 1
    if kind != "meeting.completed":       # cancel/reinstate change calendar entries
        m.sequence += 1
    session.add(m)
    audit.record(session, entity_type="Meeting", entity_id=m.id, action=kind, actor=p, before=snapshot,
                 after=audit_snapshot(m), meta=meta)
    session.commit()
    nb = _reload(session, p, m.id)
    events.publish({"type": kind, **_base(p, m.id), **(extra or {})})
    return meeting_dto(nb, p)


def complete_meeting(session, p, meeting_id: str, body: CompleteMeetingInput, meta=None) -> dict:
    settings = settings_service.get_settings(session) if body.outcome else None
    b = load_for_update(session, p, meeting_id, body.version)
    m = b.meeting
    if m.status != "SCHEDULED":
        raise invalid("Only scheduled meetings can be completed")
    if m.start_at > utcnow():
        raise invalid("A meeting can't be completed before it starts")
    if body.outcome:
        assert_outcome(body.outcome, settings)
    return _transition(session, p, b, "meeting.completed", {
        "status": "COMPLETED", "completed_at": now_ms(),
        "outcome": body.outcome if body.outcome is not None else m.outcome,
        "outcome_notes": body.outcomeNotes if body.outcomeNotes is not None else m.outcome_notes}, meta=meta)


def cancel_meeting(session, p, meeting_id: str, body: CancelMeetingInput, meta=None) -> dict:
    b = load_for_update(session, p, meeting_id, body.version)
    if b.meeting.status != "SCHEDULED":
        raise invalid("Only scheduled meetings can be cancelled")
    return _transition(session, p, b, "meeting.cancelled",
                       {"status": "CANCELLED", "cancelled_at": now_ms(), "cancel_reason": body.reason},
                       {"reason": body.reason}, meta=meta)


def reinstate_meeting(session, p, meeting_id: str, version: int, meta=None) -> dict:
    b = load_for_update(session, p, meeting_id, version)
    m = b.meeting
    if m.status == "CANCELLED":
        if not can_reinstate(p):
            raise FacError.forbidden("Only admins and managers can reinstate cancelled meetings")
        return _transition(session, p, b, "meeting.reinstated",
                           {"status": "SCHEDULED", "cancelled_at": None, "cancel_reason": None}, meta=meta)
    if m.status == "COMPLETED":
        if not m.completed_at or utcnow() - m.completed_at > UNDO_COMPLETE_WINDOW:
            raise invalid("Completion can only be undone within 24 hours")
        return _transition(session, p, b, "meeting.reinstated", {"status": "SCHEDULED", "completed_at": None},
                           meta=meta)
    raise invalid("Meeting is already scheduled")


def update_outcome(session, p, meeting_id: str, body: UpdateOutcomeInput, meta=None) -> dict:
    settings = settings_service.get_settings(session) if body.outcome else None
    b = load_for_update(session, p, meeting_id, body.version)
    m = b.meeting
    if m.status != "COMPLETED":
        raise invalid("Complete the meeting to record an outcome")
    if body.outcome:
        assert_outcome(body.outcome, settings)
    snapshot = audit_snapshot(m)
    m.outcome = body.outcome or None
    if "outcomeNotes" in body.model_fields_set:
        m.outcome_notes = body.outcomeNotes
    m.version += 1
    session.add(m)
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.outcome_updated", actor=p,
                 before=snapshot, after=audit_snapshot(m), meta=meta)
    session.commit()
    return meeting_dto(_reload(session, p, meeting_id), p)


# ───────────────────────── participants ─────────────────────────

def add_participant(session, p, meeting_id: str, item, meta=None) -> dict:
    b = load_readable(session, p, meeting_id, for_update=True)
    _assert_can_update(p, b.meeting)
    if b.meeting.status != "SCHEDULED":
        raise invalid("Participants can only be changed on scheduled meetings")
    resolved = resolver.resolve([item], b.meeting.owner_user_id)
    if len(resolved) < 2:
        raise FacError.conflict("That person is already the organizer")
    candidate = resolved[1]
    d = resolver.diff(b.participants, [candidate])
    if not d.create:
        raise FacError.conflict("That person is already a participant")
    b.meeting.version += 1
    session.add(b.meeting)
    [pid] = create_participants(session, meeting_id, d.create)
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.participant_added", actor=p,
                 metadata={"participantId": pid, "email": candidate.email, "name": candidate.name}, meta=meta)
    session.commit()
    nb = _reload(session, p, meeting_id)
    events.publish({"type": "participant.added", **_base(p, meeting_id), "participantId": pid})
    return meeting_dto(nb, p)


def remove_participant(session, p, meeting_id: str, participant_id: str, meta=None) -> dict:
    b = load_readable(session, p, meeting_id, for_update=True)
    _assert_can_update(p, b.meeting)
    if b.meeting.status != "SCHEDULED":
        raise invalid("Participants can only be changed on scheduled meetings")
    row = next((x for x in b.participants if x.id == participant_id), None)
    if row is None:
        raise FacError.not_found("Participant")
    if row.role == "ORGANIZER":
        raise FacError.conflict("The organizer cannot be removed; change the owner instead")
    info = {"participantId": row.id, "email": row.email, "name": row.name, "notify": row.invited_at is not None}
    session.delete(row)
    b.meeting.version += 1
    b.meeting.sequence += 1
    session.add(b.meeting)
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.participant_removed", actor=p,
                 metadata={"participantId": row.id, "email": row.email, "name": row.name}, meta=meta)
    session.commit()
    nb = _reload(session, p, meeting_id)
    events.publish({"type": "participant.removed", **_base(p, meeting_id), **info})
    return meeting_dto(nb, p)


def respond(session, p, meeting_id: str, response: str, meta=None) -> dict:
    """In-app RSVP of the signed-in user (internal participants)."""
    b = load_readable(session, p, meeting_id, for_update=True)
    row = next((x for x in b.participants if x.user_id == p.user_id and x.role != "ORGANIZER"), None)
    if row is None:
        raise FacError.bad_request("You're not a participant in this meeting")
    if b.meeting.status != "SCHEDULED":
        raise invalid("You can only respond to scheduled meetings")
    if row.invite_status != response:
        previous = row.invite_status
        row.invite_status = response
        row.responded_at = now_ms()
        session.add(row)
        audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.rsvp", actor=p,
                     before={"inviteStatus": previous}, after={"inviteStatus": response},
                     metadata={"participantId": row.id, "name": row.name, "via": "app"}, meta=meta)
        session.commit()
        events.publish({"type": "participant.responded", **_base(p, meeting_id), "participantId": row.id,
                        "response": response})
    else:
        session.commit()
    return meeting_dto(_reload(session, p, meeting_id), p)


def resend_invite(session, p, meeting_id: str, participant_id: str, meta=None) -> None:
    b = load_readable(session, p, meeting_id, for_update=True)
    _assert_can_update(p, b.meeting)
    if b.meeting.status != "SCHEDULED" or b.meeting.end_at < utcnow():
        raise invalid("Invitations can only be sent for upcoming scheduled meetings")
    row = next((x for x in b.participants if x.id == participant_id), None)
    if row is None:
        raise FacError.not_found("Participant")
    if row.role == "ORGANIZER" or not row.email:
        raise FacError.bad_request("This participant has no email address to send to")
    if not row.send_invite:
        row.send_invite = True
        session.add(row)
    from . import rsvp as rsvp_service
    if not row.rsvp_token_hash:
        rsvp_service.ensure_token(session, row)
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.invite_resent", actor=p,
                 metadata={"participantId": row.id, "email": row.email}, meta=meta)
    session.commit()
    events.publish({"type": "participant.reinvite", **_base(p, meeting_id), "participantId": row.id})


def revoke_invite(session, p, meeting_id: str, participant_id: str, meta=None) -> None:
    b = load_readable(session, p, meeting_id, for_update=True)
    _assert_can_update(p, b.meeting)
    row = next((x for x in b.participants if x.id == participant_id), None)
    if row is None:
        raise FacError.not_found("Participant")
    if row.role == "ORGANIZER":
        raise FacError.bad_request("The organizer's invitation cannot be revoked")
    from . import rsvp as rsvp_service
    rsvp_service.revoke_token(session, row.id)
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.invite_revoked", actor=p,
                 metadata={"participantId": row.id, "email": row.email}, meta=meta)
    session.commit()
    events.publish({"type": "participant.invite_revoked", **_base(p, meeting_id), "participantId": row.id})


# ───────────────────────── ICS ─────────────────────────

def meeting_ics(session, p, meeting_id: str) -> tuple:
    """(filename, content) of the "add to my calendar" file (METHOD:PUBLISH, CANCEL when cancelled)."""
    b = load_readable(session, p, meeting_id)
    m = b.meeting
    owner = directory.users_by_ids([m.owner_user_id]).get(m.owner_user_id) or {}
    organizer = {"name": owner.get("name") or owner.get("email") or "", "email": owner.get("email")} \
        if owner.get("email") else None
    content = build_ics(m, b.participants, "CANCEL" if m.status == "CANCELLED" else "PUBLISH", organizer=organizer)
    return ics_filename(m.title), content


__all__ = ["list_meetings", "get_meeting", "list_participants", "create_meeting", "update_meeting",
           "delete_meeting", "complete_meeting", "cancel_meeting", "reinstate_meeting", "update_outcome",
           "add_participant", "remove_participant", "respond", "resend_invite", "revoke_invite", "meeting_ics", "load_readable",
           "load_for_access", "visible_meetings", "search_clause", "company_clause", "mine_clause",
           "editable_clause"]
