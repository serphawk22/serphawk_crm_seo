"""15-minute AI calling reminders & alerts before B2B meetings, B2C institute demos, and scheduled calls.

Supports:
  * B2B scheduled meetings (``source_type="meeting"``) — 15 min before ``Meeting.scheduled_at``
  * B2C Institute demo sessions, webinars, and walk-ins (``source_type="demo_session" | "webinar" | "walk_in"``)
    — 15 min before ``scheduled_at``
  * Scheduled calls (``source_type="scheduled_call"``) — 15 min before ``ScheduledCall.scheduled_at``
  * Standalone manual calling reminders (``source_type="manual"``) — user-chosen ``remind_at``

Reliability & multi-instance safety:
  * Every reminder row is claimed atomically via conditional ``UPDATE ... WHERE status = 'pending'`` so
    concurrent Cloud Run instances, browser polls, and in-process timers never double-dial.
  * No continuous idle DB polling thread is started (preserving Neon scale-to-zero and thread-hygiene tests);
    an exact one-shot ``threading.Timer`` is armed only when a concrete upcoming reminder is scheduled on a
    persistent database engine, complemented by ``/voice-agent/reminders/check`` and ``/meetings/check-reminders``.
"""
from __future__ import annotations

import logging
import re
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, update
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, select

import database
from database import (
    AICall,
    ActivityLog,
    CallReminder,
    ClientProfile,
    Contact,
    Lead,
    Meeting,
    Notification,
    ScheduledCall,
    User,
)
from modules import features, lead_calls, tenant_settings, tenant_voice, voice_agent as va
from modules.tenant_scope import current_tenant_id

log = logging.getLogger(__name__)

FEATURE_KEY = "calling_reminders"
PARENT_FEATURE_KEY = "calls"
DEFAULT_OFFSET_MINUTES = 15
_ACTIVE_CALL_STATUSES = ("queued", "initiated", "ringing", "in-progress")

_TIMER_LOCK = threading.Lock()
_NEXT_TIMER: Optional[threading.Timer] = None
_NEXT_DUE_TS: Optional[float] = None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if isinstance(dt, str):
        raw = dt.strip()
        if not raw:
            return None
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _scope(tenant_id: Optional[int]):
    return current_tenant_id.set(tenant_id) if tenant_id is not None else None


def _reset_scope(token) -> None:
    if token is not None:
        current_tenant_id.reset(token)


def _is_ephemeral_test_engine(eng=None) -> bool:
    target = eng or database.engine
    return isinstance(getattr(target, "pool", None), StaticPool)


def _arm_exact_timer(remind_at: Optional[datetime], eng=None) -> None:
    """Arm a single one-shot timer for the earliest upcoming reminder (skipped on unit-test StaticPool)."""
    global _NEXT_TIMER, _NEXT_DUE_TS
    if remind_at is None or _is_ephemeral_test_engine(eng):
        return
    due = as_utc(remind_at)
    if due is None:
        return
    now = utcnow()
    delay = (due - now).total_seconds()
    if delay > 48 * 3600:
        return
    delay = max(1.0, delay + 0.5)
    target_ts = due.timestamp()
    with _TIMER_LOCK:
        if _NEXT_TIMER is not None and _NEXT_TIMER.is_alive() and _NEXT_DUE_TS is not None and _NEXT_DUE_TS <= target_ts:
            return
        if _NEXT_TIMER is not None:
            _NEXT_TIMER.cancel()

        def _fire():
            global _NEXT_TIMER, _NEXT_DUE_TS
            with _TIMER_LOCK:
                _NEXT_TIMER = None
                _NEXT_DUE_TS = None
            try:
                sweep_due_reminders()
            except Exception as exc:
                log.warning("[call_reminders] timer sweep error: %s", exc)

        timer = threading.Timer(delay, _fire)
        timer.daemon = True
        timer.name = "call-reminder-oneshot"
        _NEXT_TIMER = timer
        _NEXT_DUE_TS = target_ts
        timer.start()


def _format_event_time(dt: Optional[datetime], tenant_id: Optional[int]) -> str:
    utc_dt = as_utc(dt)
    if not utc_dt:
        return "shortly"
    tz_name = tenant_settings.get_setting(tenant_id, "timezone") or "Asia/Kolkata"
    try:
        local_dt = utc_dt.astimezone(ZoneInfo(str(tz_name)))
    except Exception:
        local_dt = utc_dt.astimezone(timezone(timedelta(hours=5, minutes=30)))
    return local_dt.strftime("%I:%M %p").lstrip("0")


def _normalize_phone(raw: Optional[str], tenant_id: Optional[int]) -> str:
    number = va.normalize_phone(raw or "")
    if number and not number.startswith("+") and tenant_id:
        dial_code = str(tenant_settings.get_setting(tenant_id, "default_dial_code") or "+91").strip().lstrip("+")
        dial_digits = re.sub(r"\D", "", dial_code)
        digits = re.sub(r"\D", "", number)
        if dial_digits and (len(digits) == 10 or (len(digits) == 11 and digits.startswith("0"))):
            number = f"+{dial_digits}{digits[-10:]}"
    return number


def reminder_dict(row: CallReminder) -> Dict[str, Any]:
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "source_type": row.source_type,
        "source_id": row.source_id,
        "entity_type": row.entity_type,
        "entity_id": row.entity_id,
        "lead_id": row.lead_id,
        "title": row.title,
        "event_at": as_utc(row.event_at).isoformat() if row.event_at else None,
        "remind_at": as_utc(row.remind_at).isoformat() if row.remind_at else None,
        "offset_minutes": row.offset_minutes,
        "auto_call": bool(row.auto_call),
        "to_number": row.to_number,
        "meeting_url": row.meeting_url,
        "location": row.location,
        "notes": row.notes,
        "status": row.status,
        "ai_call_id": row.ai_call_id,
        "notified_at": as_utc(row.notified_at).isoformat() if row.notified_at else None,
        "called_at": as_utc(row.called_at).isoformat() if row.called_at else None,
        "error": row.error,
        "created_at": as_utc(row.created_at).isoformat() if row.created_at else None,
    }


def upsert_reminder(
    session: Session,
    *,
    tenant_id: Optional[int],
    source_type: str,
    source_id: Optional[int] = None,
    entity_type: str = "lead",
    entity_id: Optional[int] = None,
    lead_id: Optional[int] = None,
    title: str,
    event_at: Optional[datetime] = None,
    remind_at: Optional[datetime] = None,
    offset_minutes: int = DEFAULT_OFFSET_MINUTES,
    auto_call: bool = True,
    enabled: bool = True,
    to_number: Optional[str] = None,
    meeting_url: Optional[str] = None,
    location: Optional[str] = None,
    notes: Optional[str] = None,
    created_by: Optional[int] = None,
    commit: bool = False,
) -> Optional[CallReminder]:
    """Create or update a calling reminder for a meeting, demo, webinar, walk-in, scheduled call, or manual reminder."""
    if not tenant_id or int(tenant_id) < 1:
        return None
    tid = int(tenant_id)
    offset = max(0, int(offset_minutes if offset_minutes is not None else DEFAULT_OFFSET_MINUTES))
    ev_utc = as_utc(event_at)
    rem_utc = as_utc(remind_at)
    if rem_utc is None and ev_utc is not None:
        rem_utc = ev_utc - timedelta(minutes=offset)
    if rem_utc is None:
        return None
    if entity_type == "lead" and entity_id and not lead_id:
        lead_id = int(entity_id)

    existing: Optional[CallReminder] = None
    if source_type != "manual" and source_id is not None:
        existing = session.exec(
            select(CallReminder)
            .where(
                CallReminder.tenant_id == tid,
                CallReminder.source_type == source_type,
                CallReminder.source_id == int(source_id),
            )
            .execution_options(skip_tenant=True)
        ).first()

    if not enabled:
        if existing and existing.status in ("pending", "processing"):
            existing.status = "cancelled"
            existing.updated_at = utcnow()
            session.add(existing)
            if commit:
                session.commit()
        else:
            # Record an explicit cancelled marker so backfill never re-arms a user-disabled reminder.
            if existing is None and source_type != "manual" and source_id is not None:
                marker = CallReminder(
                    tenant_id=tid,
                    source_type=source_type,
                    source_id=int(source_id),
                    entity_type=entity_type,
                    entity_id=entity_id,
                    lead_id=lead_id,
                    title=(title or "Reminder")[:500],
                    event_at=ev_utc,
                    remind_at=rem_utc,
                    offset_minutes=offset,
                    auto_call=False,
                    status="cancelled",
                    created_by=created_by,
                )
                session.add(marker)
                if commit:
                    session.commit()
        return None

    now = utcnow()
    if existing is not None:
        prev_event = as_utc(existing.event_at)
        prev_remind = as_utc(existing.remind_at)
        existing.entity_type = entity_type
        existing.entity_id = entity_id
        existing.lead_id = lead_id
        existing.title = (title or existing.title or "Calling Reminder")[:500]
        existing.event_at = ev_utc
        existing.remind_at = rem_utc
        existing.offset_minutes = offset
        existing.auto_call = bool(auto_call)
        if to_number is not None:
            existing.to_number = to_number
        existing.meeting_url = meeting_url
        existing.location = location
        existing.notes = notes
        existing.updated_at = now
        # Re-arm if rescheduled or re-enabled for an upcoming event
        schedule_changed = (prev_event != ev_utc) or (prev_remind != rem_utc)
        still_upcoming = (ev_utc and ev_utc > now) or (ev_utc is None and rem_utc > now - timedelta(minutes=2))
        if still_upcoming and (schedule_changed or existing.status == "cancelled"):
            existing.status = "pending"
            existing.notified_at = None
            existing.called_at = None
            existing.error = None
        session.add(existing)
        row = existing
    else:
        row = CallReminder(
            tenant_id=tid,
            source_type=source_type,
            source_id=int(source_id) if source_id is not None else None,
            entity_type=entity_type,
            entity_id=entity_id,
            lead_id=lead_id,
            title=(title or "Calling Reminder")[:500],
            event_at=ev_utc,
            remind_at=rem_utc,
            offset_minutes=offset,
            auto_call=bool(auto_call),
            to_number=to_number,
            meeting_url=meeting_url,
            location=location,
            notes=notes,
            status="pending",
            created_by=created_by,
        )
        session.add(row)

    if commit:
        session.commit()
        session.refresh(row)
    else:
        session.flush()

    if row.status == "pending":
        _arm_exact_timer(row.remind_at, session.get_bind())
    return row


def cancel_source_reminders(
    session: Session,
    *,
    tenant_id: Optional[int],
    source_type: str,
    source_id: Optional[int],
    commit: bool = False,
) -> int:
    if not source_id:
        return 0
    stmt = select(CallReminder).where(
        CallReminder.source_type == source_type,
        CallReminder.source_id == int(source_id),
        CallReminder.status.in_(("pending", "processing")),
    ).execution_options(skip_tenant=True)
    if tenant_id:
        stmt = stmt.where(CallReminder.tenant_id == int(tenant_id))
    rows = session.exec(stmt).all()
    now = utcnow()
    for r in rows:
        r.status = "cancelled"
        r.updated_at = now
        session.add(r)
    if commit and rows:
        session.commit()
    return len(rows)


def upsert_for_meeting(
    session: Session,
    meeting: Meeting,
    *,
    enabled: bool = True,
    offset_minutes: int = DEFAULT_OFFSET_MINUTES,
    auto_call: bool = True,
    commit: bool = False,
) -> Optional[CallReminder]:
    if not meeting or not meeting.id or not meeting.scheduled_at:
        return None
    status_low = (meeting.status or "").strip().lower()
    if status_low and status_low != "scheduled":
        cancel_source_reminders(
            session, tenant_id=meeting.tenant_id, source_type="meeting", source_id=meeting.id, commit=commit
        )
        return None
    if meeting.lead_id:
        etype, eid = "lead", meeting.lead_id
    elif meeting.client_id:
        etype, eid = "client", meeting.client_id
    elif meeting.contact_id:
        etype, eid = "contact", meeting.contact_id
    else:
        return None
    return upsert_reminder(
        session,
        tenant_id=meeting.tenant_id,
        source_type="meeting",
        source_id=meeting.id,
        entity_type=etype,
        entity_id=eid,
        lead_id=meeting.lead_id,
        title=meeting.title or "Scheduled Meeting",
        event_at=meeting.scheduled_at,
        offset_minutes=offset_minutes,
        auto_call=auto_call,
        enabled=enabled,
        meeting_url=meeting.meeting_link or (meeting.location if (meeting.location or "").startswith("http") else None),
        location=meeting.location,
        notes=meeting.notes or meeting.description,
        created_by=meeting.host_id or meeting.created_by,
        commit=commit,
    )


def upsert_for_institute_session(
    session: Session,
    *,
    source_type: str,  # "demo_session" | "webinar" | "walk_in"
    record: Any,
    lead: Optional[Lead] = None,
    enabled: bool = True,
    offset_minutes: int = DEFAULT_OFFSET_MINUTES,
    auto_call: bool = True,
    commit: bool = False,
) -> Optional[CallReminder]:
    if not record or not getattr(record, "id", None) or not getattr(record, "scheduled_at", None):
        return None
    tid = getattr(record, "tenant_id", None) or (lead.tenant_id if lead else None)
    status_low = (getattr(record, "status", None) or "Scheduled").strip().lower()
    if status_low != "scheduled":
        cancel_source_reminders(
            session, tenant_id=tid, source_type=source_type, source_id=record.id, commit=commit
        )
        return None
    lead_id = getattr(record, "lead_id", None) or (lead.id if lead else None)
    if not lead_id:
        return None
    if lead is None:
        lead = session.get(Lead, lead_id)
    label_map = {
        "demo_session": "Demo Session",
        "webinar": "Live Webinar / Demo",
        "walk_in": "Campus Walk-in Counselling",
    }
    kind_label = label_map.get(source_type, "Demo Session")
    lead_label = (lead.company_name if lead else None) or f"Lead #{lead_id}"
    return upsert_reminder(
        session,
        tenant_id=tid,
        source_type=source_type,
        source_id=record.id,
        entity_type="lead",
        entity_id=lead_id,
        lead_id=lead_id,
        title=f"{kind_label} with {lead_label}",
        event_at=record.scheduled_at,
        offset_minutes=offset_minutes,
        auto_call=auto_call,
        enabled=enabled,
        meeting_url=getattr(record, "meeting_url", None),
        location=getattr(record, "location", None),
        notes=getattr(record, "notes", None),
        created_by=getattr(record, "created_by", None) or (lead.owner_id if lead else None),
        commit=commit,
    )


def upsert_for_scheduled_call(
    session: Session,
    sc: ScheduledCall,
    *,
    enabled: bool = True,
    offset_minutes: int = DEFAULT_OFFSET_MINUTES,
    auto_call: bool = True,
    commit: bool = False,
) -> Optional[CallReminder]:
    if not sc or not sc.id or not sc.scheduled_at or not sc.entity_id:
        return None
    status_low = (sc.status or "Scheduled").strip().lower()
    if status_low != "scheduled":
        cancel_source_reminders(
            session, tenant_id=sc.tenant_id, source_type="scheduled_call", source_id=sc.id, commit=commit
        )
        return None
    created_uid = int(sc.assigned_to) if (sc.assigned_to and str(sc.assigned_to).isdigit()) else sc.created_by
    return upsert_reminder(
        session,
        tenant_id=sc.tenant_id,
        source_type="scheduled_call",
        source_id=sc.id,
        entity_type=sc.entity_type or "lead",
        entity_id=sc.entity_id,
        lead_id=sc.entity_id if sc.entity_type == "lead" else None,
        title=sc.title or f"Scheduled Call with {sc.entity_name or 'prospect'}",
        event_at=sc.scheduled_at,
        offset_minutes=offset_minutes,
        auto_call=auto_call,
        enabled=enabled,
        notes=sc.notes or sc.pitch,
        created_by=created_uid,
        commit=commit,
    )


def _backfill_upcoming_events(session: Session, now: datetime, tenant_id: Optional[int] = None) -> None:
    """Ensure any pre-existing upcoming B2B meetings and B2C demos within the next 60 minutes have a 15-min reminder row."""
    horizon = now + timedelta(minutes=60)
    floor = now - timedelta(minutes=2)

    # 1. Upcoming B2B Meetings linked to a lead/client/contact
    mq = (
        select(Meeting)
        .where(
            Meeting.scheduled_at >= floor,
            Meeting.scheduled_at <= horizon,
            or_(Meeting.lead_id.is_not(None), Meeting.client_id.is_not(None), Meeting.contact_id.is_not(None)),
        )
        .execution_options(skip_tenant=True)
    )
    if tenant_id:
        mq = mq.where(Meeting.tenant_id == tenant_id)
    for m in session.exec(mq).all():
        if (m.status or "").strip().lower() != "scheduled" or not m.tenant_id:
            continue
        exists_row = session.exec(
            select(CallReminder.id)
            .where(
                CallReminder.tenant_id == m.tenant_id,
                CallReminder.source_type == "meeting",
                CallReminder.source_id == m.id,
            )
            .execution_options(skip_tenant=True)
            .limit(1)
        ).first()
        if exists_row is None:
            upsert_for_meeting(session, m, enabled=True, offset_minutes=DEFAULT_OFFSET_MINUTES, auto_call=True)

    # 2. Upcoming B2C Institute Demo Sessions, Webinars & Walk-ins
    try:
        from addons.institute.models import LeadDemoSession, LeadWalkIn, LeadWebinar

        for stype, model in (
            ("demo_session", LeadDemoSession),
            ("webinar", LeadWebinar),
            ("walk_in", LeadWalkIn),
        ):
            dq = (
                select(model)
                .where(model.scheduled_at >= floor, model.scheduled_at <= horizon)
                .execution_options(skip_tenant=True)
            )
            if tenant_id:
                dq = dq.where(model.tenant_id == tenant_id)
            for rec in session.exec(dq).all():
                if (getattr(rec, "status", "") or "").strip().lower() != "scheduled" or not rec.tenant_id:
                    continue
                exists_row = session.exec(
                    select(CallReminder.id)
                    .where(
                        CallReminder.tenant_id == rec.tenant_id,
                        CallReminder.source_type == stype,
                        CallReminder.source_id == rec.id,
                    )
                    .execution_options(skip_tenant=True)
                    .limit(1)
                ).first()
                if exists_row is None:
                    upsert_for_institute_session(
                        session, source_type=stype, record=rec, enabled=True, offset_minutes=DEFAULT_OFFSET_MINUTES
                    )
    except Exception as exc:
        log.debug("[call_reminders] institute backfill skipped: %s", exc)

    session.commit()


def _resolve_calling_user(session: Session, tenant_id: int, preferred_user_id: Optional[int]) -> Optional[User]:
    if preferred_user_id:
        u = session.exec(
            select(User)
            .where(User.id == preferred_user_id, User.tenant_id == tenant_id, User.is_active == True)  # noqa: E712
            .execution_options(skip_tenant=True)
        ).first()
        if u:
            return u
    candidates = session.exec(
        select(User)
        .where(User.tenant_id == tenant_id, User.is_active == True)  # noqa: E712
        .execution_options(skip_tenant=True)
    ).all()
    for role in ("admin", "salesmanager", "employee", "admissions", "demo"):
        for cand in candidates:
            if (cand.role or "").lower() == role:
                return cand
    return candidates[0] if candidates else None


def _resolve_target(session: Session, rem: CallReminder) -> Dict[str, Any]:
    """Return `{name, phone, owner_id, do_not_call, link, course_name}` for the reminder's target entity."""
    tid = rem.tenant_id
    out: Dict[str, Any] = {
        "name": rem.title,
        "phone": rem.to_number,
        "owner_id": rem.created_by,
        "do_not_call": False,
        "link": "/calls",
        "course_name": None,
    }
    lead: Optional[Lead] = None
    if rem.lead_id or (rem.entity_type == "lead" and rem.entity_id):
        lid = rem.lead_id or rem.entity_id
        lead = session.exec(
            select(Lead).where(Lead.id == lid).execution_options(skip_tenant=True)
        ).first()
        if lead:
            out["name"] = lead.company_name or out["name"]
            out["phone"] = out["phone"] or lead.phone
            out["owner_id"] = lead.owner_id or out["owner_id"]
            out["do_not_call"] = bool(getattr(lead, "do_not_call", False))
            out["link"] = f"/leads/{lead.id}"
            if getattr(lead, "course_interest_id", None):
                try:
                    from addons.institute.models import Course
                    c = session.exec(
                        select(Course).where(Course.id == lead.course_interest_id).execution_options(skip_tenant=True)
                    ).first()
                    if c:
                        out["course_name"] = c.title
                except Exception:
                    pass
    elif rem.entity_type == "client" and rem.entity_id:
        cp = session.exec(
            select(ClientProfile).where(ClientProfile.id == rem.entity_id).execution_options(skip_tenant=True)
        ).first()
        if cp:
            out["name"] = cp.companyName or cp.projectName or out["name"]
            out["owner_id"] = cp.assignedEmployeeId or out["owner_id"]
            out["link"] = f"/admin/clients/{cp.id}"
            ct = session.exec(
                select(Contact).where(Contact.client_id == cp.id).execution_options(skip_tenant=True)
            ).first()
            if ct:
                out["phone"] = out["phone"] or ct.mobile_number or ct.alternate_number
            if not out["phone"] and cp.userId:
                cu = session.exec(select(User).where(User.id == cp.userId).execution_options(skip_tenant=True)).first()
                if cu:
                    out["phone"] = cu.phone
    elif rem.entity_type == "contact" and rem.entity_id:
        ct = session.exec(
            select(Contact).where(Contact.id == rem.entity_id).execution_options(skip_tenant=True)
        ).first()
        if ct:
            out["name"] = ct.full_name or " ".join(filter(None, [ct.first_name, ct.last_name])) or out["name"]
            out["phone"] = out["phone"] or ct.mobile_number or ct.alternate_number
            out["owner_id"] = ct.owner_id or out["owner_id"]
            out["link"] = "/contacts"
    out["phone"] = _normalize_phone(out["phone"], tid)
    return out


def _build_reminder_pitch(
    rem: CallReminder,
    target: Dict[str, Any],
    profile: tenant_voice.TenantVoiceProfile,
    time_label: str,
    minutes_until: int,
    is_b2c_demo: bool,
) -> str:
    agent = profile.agent_name if (profile.agent_name and "ai " not in profile.agent_name.lower()) else "Neha"
    company = profile.company_name or "our team"
    prospect_name = target.get("name") or "there"
    mins_phrase = f"in about {minutes_until} minutes" if minutes_until > 2 else "in just a few minutes"
    if is_b2c_demo:
        course_part = f" for {target['course_name']}" if target.get("course_name") else ""
        session_word = (
            "campus counselling visit"
            if rem.source_type == "walk_in"
            else ("live webinar session" if rem.source_type == "webinar" else "live demo session")
        )
        return (
            f"Hi {prospect_name}! This is {agent} calling from {company}. "
            f"Just giving you a quick friendly reminder that your {session_word}{course_part} is starting {mins_phrase} at {time_label}. "
            "Are you all set to join, or would you like our counsellor to resend the joining details?"
        )
    if rem.source_type == "meeting":
        return (
            f"Hi! This is {agent} calling from {company}. "
            f"Just a quick reminder that our scheduled meeting, {rem.title}, starts {mins_phrase} at {time_label}. "
            "Are you good to join as planned, or do you need the meeting link resent?"
        )
    return (
        f"Hi! This is {agent} calling from {company}. "
        f"I'm calling as scheduled regarding {rem.title}. Do you have a quick minute to connect right now?"
    )


def _notify_crm_team(
    session: Session,
    rem: CallReminder,
    target: Dict[str, Any],
    time_label: str,
    is_b2c_demo: bool,
    call_started: bool,
) -> None:
    tid = rem.tenant_id
    if not tid:
        return
    badge = "Demo Reminder" if is_b2c_demo else ("Meeting Reminder" if rem.source_type == "meeting" else "Calling Reminder")
    call_note = " · AI reminder call dialed to prospect." if call_started else " · Please call/confirm with prospect."
    notif_title = f"⏰ 15-Min {badge}: {target.get('name') or rem.title}"[:250]
    notif_msg = f"'{rem.title}' is scheduled for {time_label}{call_note}"[:900]
    link = target.get("link") or "/calls"

    recipients: set[int] = set()
    if target.get("owner_id"):
        recipients.add(int(target["owner_id"]))
    if rem.created_by:
        recipients.add(int(rem.created_by))
    admins = session.exec(
        select(User.id)
        .where(User.tenant_id == tid, User.is_active == True, User.role.in_(("Admin", "admin")))  # noqa: E712
        .execution_options(skip_tenant=True)
    ).all()
    for aid in admins:
        if aid:
            recipients.add(int(aid))

    for uid in recipients:
        session.add(
            Notification(
                user_id=uid,
                title=notif_title,
                message=notif_msg,
                type="warning",
                link=link,
            )
        )

    try:
        from modules.notification_dispatcher import dispatch_event_notification

        dispatch_event_notification(
            event_key="followup_reminder",
            subject=notif_title,
            headline=notif_title,
            details={
                "Event": rem.title,
                "Prospect": target.get("name") or "—",
                "Phone": target.get("phone") or "—",
                "Scheduled Time": time_label,
                "AI Reminder Call": "Dialed automatically" if call_started else "Notification only",
                "Link / Location": rem.meeting_url or rem.location or "—",
            },
            tenant_id=tid,
            action_url=link,
            action_label="Open Record",
            advance_minutes=rem.offset_minutes or 15,
        )
    except Exception as exc:
        log.debug("[call_reminders] email dispatch skipped: %s", exc)


def _execute_one_reminder(rem_id: int, eng=None) -> Dict[str, Any]:
    target_engine = eng or database.engine
    now = utcnow()
    with Session(target_engine) as session:
        rem = session.exec(
            select(CallReminder).where(CallReminder.id == rem_id).execution_options(skip_tenant=True)
        ).first()
        if not rem or not rem.tenant_id:
            return {"id": rem_id, "status": "missing"}
        tid = int(rem.tenant_id)
        ev_utc = as_utc(rem.event_at)
        if ev_utc and ev_utc < now - timedelta(minutes=10):
            rem.status = "skipped"
            rem.error = "Scheduled event time already passed"
            rem.updated_at = now
            session.add(rem)
            session.commit()
            return {"id": rem_id, "status": "skipped"}

        # Verify source record wasn't cancelled directly
        if rem.source_type == "meeting" and rem.source_id:
            m = session.exec(select(Meeting).where(Meeting.id == rem.source_id).execution_options(skip_tenant=True)).first()
            if not m or (m.status or "").strip().lower() != "scheduled":
                rem.status = "cancelled"
                rem.updated_at = now
                session.add(rem)
                session.commit()
                return {"id": rem_id, "status": "cancelled"}
        elif rem.source_type in ("demo_session", "webinar", "walk_in") and rem.source_id:
            from addons.institute.models import LeadDemoSession, LeadWalkIn, LeadWebinar
            model = {"demo_session": LeadDemoSession, "webinar": LeadWebinar, "walk_in": LeadWalkIn}[rem.source_type]
            rec = session.exec(select(model).where(model.id == rem.source_id).execution_options(skip_tenant=True)).first()
            if not rec or (getattr(rec, "status", "") or "").strip().lower() != "scheduled":
                rem.status = "cancelled"
                rem.updated_at = now
                session.add(rem)
                session.commit()
                return {"id": rem_id, "status": "cancelled"}

        flags = features.effective_features(tid)
        is_b2c_demo = rem.source_type in ("demo_session", "webinar", "walk_in") or (
            bool(flags.get("institute")) and "demo" in (rem.title or "").lower()
        )
        target = _resolve_target(session, rem)
        time_label = _format_event_time(ev_utc or rem.remind_at, tid)
        minutes_until = max(1, round((ev_utc - now).total_seconds() / 60)) if ev_utc else (rem.offset_minutes or 15)

        can_auto_call = (
            bool(rem.auto_call)
            and bool(flags.get(PARENT_FEATURE_KEY))
            and bool(flags.get(FEATURE_KEY, True))
        )

        ai_call_id: Optional[int] = None
        call_err: Optional[str] = None

        if can_auto_call:
            phone = target.get("phone") or ""
            if target.get("do_not_call"):
                call_err = "Prospect is marked Do Not Call"
            elif not va.is_e164(phone):
                call_err = f"Missing or invalid E.164 phone number ({phone!r})"
            else:
                # Skip dialing if an active call to this exact phone is already ringing/live
                key = lead_calls.phone_key(phone)
                active_nums = session.exec(
                    select(AICall.to_number)
                    .where(AICall.tenant_id == tid, AICall.status.in_(_ACTIVE_CALL_STATUSES))
                    .execution_options(skip_tenant=True)
                ).all()
                if key and any(lead_calls.phone_key(n) == key for n in active_nums):
                    call_err = "An active AI call to this number is already in progress"
                else:
                    caller = _resolve_calling_user(session, tid, target.get("owner_id"))
                    if not caller:
                        call_err = "No active calling user in workspace"
                    else:
                        token = _scope(tid)
                        try:
                            from modules import demo_usage
                            from routers import voice_agent as voice_router

                            restricted = demo_usage.background_restricted(session, tid, caller.id)
                            demo_usage.demo_context.set(tid if restricted else demo_usage.UNRESTRICTED)
                            profile = tenant_voice.profile_for_call(tid)
                            pitch_text = _build_reminder_pitch(
                                rem, target, profile, time_label, minutes_until, is_b2c_demo
                            )
                            reminder_info = {
                                "is_reminder": True,
                                "kind": rem.source_type,
                                "is_b2c_demo": is_b2c_demo,
                                "title": rem.title,
                                "time_label": time_label,
                                "minutes_until": minutes_until,
                                "course_name": target.get("course_name"),
                                "meeting_url": rem.meeting_url,
                                "location": rem.location,
                                "notes": rem.notes,
                            }
                            etype = rem.entity_type if rem.entity_type in ("lead", "client", "contact") else "lead"
                            eid = rem.entity_id or rem.lead_id
                            if eid:
                                _, call = voice_router.start_quick_call(
                                    session,
                                    caller,
                                    entity_type=etype,
                                    entity_id=int(eid),
                                    to_number=phone,
                                    voice=profile.voice,
                                    language=profile.language,
                                    accent=profile.accent,
                                    style="friendly",
                                    pitch_text=pitch_text,
                                    pitch_title=f"15-min reminder: {rem.title}"[:200],
                                    allow_pitch_fallback=True,
                                    reminder_info=reminder_info,
                                )
                                ai_call_id = call.id
                                session.add(
                                    ActivityLog(
                                        tenant_id=tid,
                                        lead_id=rem.lead_id,
                                        client_id=rem.entity_id if etype == "client" else None,
                                        userId=caller.id,
                                        action="15-min AI reminder call started",
                                        method="AI Voice Call",
                                        content=f"Reminder call #{call.id} to {phone} for '{rem.title}' ({time_label})",
                                    )
                                )
                            else:
                                call_err = "No linked CRM entity on reminder"
                        except Exception as exc:
                            session.rollback()
                            call_err = str(exc)[:500]
                            log.warning("[call_reminders] auto-dial failed for reminder %s: %s", rem_id, exc)
                        finally:
                            _reset_scope(token)

        # Re-load reminder cleanly in case start_quick_call committed/rolled back
        rem = session.exec(
            select(CallReminder).where(CallReminder.id == rem_id).execution_options(skip_tenant=True)
        ).first()
        if not rem:
            return {"id": rem_id, "status": "missing"}

        token = _scope(tid)
        try:
            _notify_crm_team(session, rem, target, time_label, is_b2c_demo, call_started=bool(ai_call_id))
            rem.notified_at = utcnow()
            if ai_call_id:
                rem.ai_call_id = ai_call_id
                rem.called_at = utcnow()
                rem.status = "completed"
                rem.error = None
            elif not rem.auto_call:
                rem.status = "completed"
                rem.error = None
            else:
                # Notification succeeded; record why the phone dial was skipped/failed
                rem.status = "completed" if not can_auto_call else "skipped"
                rem.error = call_err
            rem.updated_at = utcnow()
            session.add(rem)
            session.commit()
        finally:
            _reset_scope(token)

        # Re-arm next pending reminder timer if any exist
        _rearm_earliest_pending(session)
        return {
            "id": rem_id,
            "status": rem.status,
            "ai_call_id": ai_call_id,
            "notified": True,
            "error": rem.error,
        }


def _rearm_earliest_pending(session: Session) -> None:
    if _is_ephemeral_test_engine(session.get_bind()):
        return
    nxt = session.exec(
        select(CallReminder.remind_at)
        .where(CallReminder.status == "pending")
        .order_by(CallReminder.remind_at.asc())
        .execution_options(skip_tenant=True)
        .limit(1)
    ).first()
    if nxt:
        _arm_exact_timer(nxt, session.get_bind())


def sweep_due_reminders(*, engine=None, tenant_id: Optional[int] = None) -> Dict[str, Any]:
    """Backfill pre-existing upcoming meetings/demos, then atomically claim and fire all due 15-min reminders."""
    target_engine = engine or database.engine
    now = utcnow()
    claimed_ids: List[int] = []

    with Session(target_engine) as session:
        try:
            _backfill_upcoming_events(session, now, tenant_id=tenant_id)
        except Exception as exc:
            session.rollback()
            log.debug("[call_reminders] backfill error: %s", exc)

        q = (
            select(CallReminder.id)
            .where(CallReminder.status == "pending", CallReminder.remind_at <= now)
            .order_by(CallReminder.remind_at.asc())
            .execution_options(skip_tenant=True)
            .limit(25)
        )
        if tenant_id:
            q = q.where(CallReminder.tenant_id == int(tenant_id))
        candidate_ids = list(session.exec(q).all())

        for cid in candidate_ids:
            res = session.execute(
                update(CallReminder)
                .where(CallReminder.id == cid, CallReminder.status == "pending")
                .values(status="processing", updated_at=now)
            )
            if res.rowcount == 1:
                claimed_ids.append(int(cid))
        if claimed_ids:
            session.commit()
        else:
            _rearm_earliest_pending(session)

    results = [_execute_one_reminder(cid, eng=target_engine) for cid in claimed_ids]
    return {
        "ok": True,
        "processed": len(results),
        "calls_placed": sum(1 for r in results if r.get("ai_call_id")),
        "results": results,
    }


_SWEEPER_STARTED = False
SWEEP_INTERVAL_SECONDS = 30.0


def start_background_sweeper(interval: float = SWEEP_INTERVAL_SECONDS) -> None:
    """Start one daemon thread that sweeps due reminders every ``interval`` seconds (idempotent)."""
    global _SWEEPER_STARTED
    if _SWEEPER_STARTED or _is_ephemeral_test_engine():
        return
    _SWEEPER_STARTED = True

    def _loop() -> None:
        import time as _time
        _time.sleep(10)  # let startup/migrations finish
        while True:
            try:
                sweep_due_reminders()
            except Exception as exc:
                log.warning("[call_reminders] background sweep error: %s", exc)
            _time.sleep(interval)

    t = threading.Thread(target=_loop, name="call-reminder-sweeper", daemon=True)
    t.start()
    log.info("[call_reminders] background sweeper started (every %ss)", interval)
