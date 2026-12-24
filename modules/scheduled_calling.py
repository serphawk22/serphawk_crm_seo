"""Scheduled AI calling dispatcher.

Places due :class:`~database.ScheduledCall` rows through the existing
``routers.voice_agent.start_quick_call`` stack (pitch generation/TTS + Twilio/Vapi + AI webhooks).
No call logic is duplicated here.
"""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import or_, update
from sqlmodel import Session, select

import database
from database import AICall, ClientProfile, Contact, Lead, Meeting, ScheduledCall, User
from modules import features, tenant_settings, voice_agent as va
from modules.tenant_scope import current_tenant_id

log = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 15.0
_WORKERS = ThreadPoolExecutor(max_workers=2, thread_name_prefix="scheduled-ai-call")
_STARTED = False
_START_LOCK = threading.Lock()
_STOP_EVENT = threading.Event()
_DISPATCHED_REMINDERS: set[tuple[str, int]] = set()
_REMINDER_LOCK = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _scope(tenant_id: Optional[int]):
    return current_tenant_id.set(tenant_id) if tenant_id is not None else None


def _reset_scope(token) -> None:
    if token is not None:
        current_tenant_id.reset(token)


def resolve_entity_phone(session: Session, entity_type: Optional[str], entity_id: Optional[int]) -> Optional[str]:
    if not entity_type or not entity_id:
        return None
    etype = entity_type.lower()
    if etype == "lead":
        lead = session.get(Lead, entity_id)
        return (lead.phone or "").strip() or None if lead else None
    if etype == "client":
        client = session.get(ClientProfile, entity_id)
        return (client.phone or "").strip() or None if client else None
    if etype == "contact":
        contact = session.get(Contact, entity_id)
        return (getattr(contact, "phone", None) or "").strip() or None if contact else None
    return None


def _calling_user(session: Session, tenant_id: Optional[int], sc: ScheduledCall) -> Optional[User]:
    """Prefer assigned_to, then created_by, otherwise any active calling-capable user in the tenant."""
    if sc.assigned_to and str(sc.assigned_to).isdigit():
        u = session.get(User, int(sc.assigned_to))
        if u and u.is_active and (tenant_id is None or u.tenant_id == tenant_id):
            return u
    created_by = getattr(sc, "created_by", None)
    if created_by:
        u = session.get(User, created_by)
        if u and u.is_active and (tenant_id is None or u.tenant_id == tenant_id):
            return u
    stmt = select(User).where(User.is_active == True)  # noqa: E712
    if tenant_id is not None:
        stmt = stmt.where(User.tenant_id == tenant_id)
    candidates = session.exec(stmt).all()
    for role in ("admin", "salesmanager", "employee", "superadmin", "demo"):
        for user in candidates:
            if (user.role or "").lower() == role:
                return user
    return candidates[0] if candidates else None


def _set_status(
    sc_id: int,
    tenant_id: Optional[int],
    *,
    ai_call_status: str,
    ai_call_id: Optional[int] = None,
    ai_call_error: Optional[str] = None,
    initiated_at: Optional[datetime] = None,
    completed_at: Optional[datetime] = None,
) -> None:
    values = {"ai_call_status": ai_call_status, "ai_call_error": (ai_call_error or "")[:2000] or None}
    if ai_call_id is not None:
        values["ai_call_id"] = ai_call_id
    if initiated_at is not None:
        values["ai_call_initiated_at"] = initiated_at
    if completed_at is not None:
        values["ai_call_completed_at"] = completed_at
    token = _scope(tenant_id)
    try:
        with Session(database.engine) as session:
            stmt = update(ScheduledCall).where(ScheduledCall.id == sc_id)
            if tenant_id is not None:
                stmt = stmt.where(ScheduledCall.tenant_id == tenant_id)
            session.execute(stmt.values(**values))
            session.commit()
    except Exception as exc:
        log.warning("[scheduled_call] could not update status for %s: %s", sc_id, exc)
    finally:
        _reset_scope(token)


def dispatch_scheduled_call(sc_id: int, tenant_id: Optional[int] = None, *, force: bool = False) -> bool:
    """Claim and place a single ScheduledCall via the AI Voice Agent. Returns True if dialed."""
    token = _scope(tenant_id)
    try:
        with Session(database.engine) as session:
            stmt = select(ScheduledCall).where(ScheduledCall.id == sc_id)
            if tenant_id is None:
                stmt = stmt.execution_options(skip_tenant=True)
            sc = session.exec(stmt).first()
            if not sc:
                return False
            actual_tenant_id = sc.tenant_id
            if tenant_id is None and actual_tenant_id is not None:
                _reset_scope(token)
                token = _scope(actual_tenant_id)
            if not force:
                if sc.status != "Scheduled":
                    return False
                if sc.ai_call_status != "scheduled":
                    return False
                due_at = _as_utc(sc.scheduled_at)
                if due_at is not None and due_at > _now():
                    return False

            # Atomically claim the row so concurrent polls/requests never double-dial.
            claim_stmt = (
                update(ScheduledCall)
                .where(ScheduledCall.id == sc_id)
                .values(ai_call_status="pending", ai_call_initiated_at=_now(), ai_call_error=None)
            )
            if not force:
                claim_stmt = claim_stmt.where(
                    ScheduledCall.status == "Scheduled",
                    ScheduledCall.ai_call_status == "scheduled",
                )
            claimed = session.execute(claim_stmt)
            if claimed.rowcount != 1:
                return False
            session.commit()
            session.refresh(sc)

            if actual_tenant_id is not None:
                flags = features.effective_features(actual_tenant_id, use_cache=False)
                if not flags.get("calls", True) or not flags.get("ai_calling", True):
                    _set_status(
                        sc_id, actual_tenant_id,
                        ai_call_status="failed",
                        ai_call_error="AI Calling is disabled for this workspace by SuperAdmin.",
                    )
                    return False

            if not sc.entity_id or (sc.entity_type or "").lower() not in ("client", "lead", "contact"):
                _set_status(
                    sc_id, actual_tenant_id,
                    ai_call_status="failed",
                    ai_call_error="Select a client, lead, or contact before placing an AI call.",
                )
                return False

            raw_phone = (sc.phone_number or "").strip() or resolve_entity_phone(session, sc.entity_type, sc.entity_id)
            if not raw_phone:
                _set_status(
                    sc_id, actual_tenant_id,
                    ai_call_status="failed",
                    ai_call_error="No phone number found for this scheduled call.",
                )
                return False

            to_number = va.normalize_phone(raw_phone)
            if not to_number:
                _set_status(
                    sc_id, actual_tenant_id,
                    ai_call_status="failed",
                    ai_call_error=f"Invalid phone number: {raw_phone}",
                )
                return False

            user = _calling_user(session, actual_tenant_id, sc)
            if not user:
                _set_status(
                    sc_id, actual_tenant_id,
                    ai_call_status="failed",
                    ai_call_error="No active user available to place the AI call.",
                )
                return False

            from routers import voice_agent as va_router

            context_parts = [p for p in [sc.title, sc.notes] if p]
            context = "\n".join(context_parts) or None
            print(f"[scheduled_call] dialing scheduled_call={sc_id} tenant={actual_tenant_id} to={to_number}", flush=True)
            try:
                _pitch, call = va_router.start_quick_call(
                    session,
                    user,
                    entity_type=sc.entity_type.lower(),
                    entity_id=sc.entity_id,
                    to_number=to_number,
                    context=context,
                    pitch_text=(sc.pitch or "").strip() or None,
                    pitch_title=sc.title or None,
                    allow_pitch_fallback=True,
                )
            except Exception as exc:
                session.rollback()
                msg = getattr(exc, "detail", None) or str(exc)
                print(f"[scheduled_call] failed scheduled_call={sc_id}: {msg}", flush=True)
                _set_status(sc_id, actual_tenant_id, ai_call_status="failed", ai_call_error=str(msg))
                return False

            _set_status(
                sc_id, actual_tenant_id,
                ai_call_status="dialed",
                ai_call_id=call.id,
                ai_call_error=None,
            )
            print(f"[scheduled_call] started scheduled_call={sc_id} ai_call_id={call.id} to={to_number}", flush=True)
            return True
    except Exception as exc:
        log.exception("[scheduled_call] worker error for scheduled_call %s: %s", sc_id, exc)
        return False
    finally:
        _reset_scope(token)


def enqueue_immediate(sc_id: int, tenant_id: Optional[int] = None, *, force: bool = False) -> None:
    """Dispatch a scheduled call asynchronously on the worker pool."""
    try:
        _WORKERS.submit(dispatch_scheduled_call, sc_id, tenant_id, force=force)
    except Exception as exc:
        log.warning("[scheduled_call] could not enqueue %s: %s", sc_id, exc)


def sync_ai_call_status(session: Session, sc: ScheduledCall) -> str | None:
    """Reflect live AICall status onto ScheduledCall when an AI call is linked."""
    if not sc.ai_call_id or sc.ai_call_status not in ("pending", "dialed"):
        return sc.ai_call_status
    ai_call = session.get(AICall, sc.ai_call_id)
    if not ai_call or not ai_call.status:
        return sc.ai_call_status
    status = ai_call.status.lower()
    mapped: Optional[str] = None
    if status in ("queued", "initiated", "ringing", "in-progress"):
        mapped = "pending"
    elif status == "completed":
        mapped = "completed"
    elif status in ("failed", "canceled", "cancelled"):
        mapped = "failed"
    elif status in ("no-answer", "busy"):
        mapped = "no-answer"
    if mapped and mapped != sc.ai_call_status:
        sc.ai_call_status = mapped
        if mapped in ("completed", "failed", "no-answer") and not sc.ai_call_completed_at:
            sc.ai_call_completed_at = _now()
        try:
            session.add(sc)
            session.commit()
        except Exception:
            session.rollback()
    return sc.ai_call_status


def _has_reminder_record(session: Session, tag: str) -> bool:
    existing = session.exec(
        select(ScheduledCall.id)
        .where(ScheduledCall.notes.contains(tag))
        .execution_options(skip_tenant=True)
        .limit(1)
    ).first()
    return existing is not None


def _queue_reminder_call(
    session: Session,
    *,
    kind: str,
    item_id: int,
    tenant_id: Optional[int],
    entity_type: str,
    entity_id: int,
    title: str,
    event_time: datetime,
    notes_detail: str = "",
) -> None:
    key = (kind, item_id)
    with _REMINDER_LOCK:
        if key in _DISPATCHED_REMINDERS:
            return
    tag = f"[reminder:{kind}:{item_id}]"
    if _has_reminder_record(session, tag):
        with _REMINDER_LOCK:
            _DISPATCHED_REMINDERS.add(key)
        return
    phone = resolve_entity_phone(session, entity_type, entity_id)
    if not phone:
        return
    entity_name = None
    entity_email = None
    if entity_type == "lead":
        ent = session.get(Lead, entity_id)
        if ent:
            entity_name = getattr(ent, "company_name", None) or getattr(ent, "contact_name", None) or ent.email
            entity_email = ent.email
    elif entity_type == "client":
        ent = session.get(ClientProfile, entity_id)
        if ent:
            entity_name = getattr(ent, "companyName", None) or getattr(ent, "projectName", None) or ent.email
            entity_email = ent.email
    elif entity_type == "contact":
        ent = session.get(Contact, entity_id)
        if ent:
            entity_name = f"{getattr(ent, 'first_name', '')} {getattr(ent, 'last_name', '') or ''}".strip() or ent.email
            entity_email = ent.email
    with _REMINDER_LOCK:
        _DISPATCHED_REMINDERS.add(key)
    when_str = _as_utc(event_time).strftime("%Y-%m-%d %H:%M UTC")
    note_body = f"Automated reminder AI call before {kind} scheduled for {when_str}."
    if notes_detail:
        note_body = f"{note_body}\n{notes_detail}"
    note_body = f"{note_body}\n{tag}"
    sc = ScheduledCall(
        title=title[:500],
        scheduled_at=_now(),
        entity_type=entity_type,
        entity_id=entity_id,
        entity_name=entity_name,
        entity_email=entity_email,
        phone_number=phone,
        notes=note_body,
        ai_call_status="scheduled",
        tenant_id=tenant_id,
    )
    session.add(sc)
    session.commit()
    session.refresh(sc)
    print(f"[scheduled_call] queued {kind} reminder call={sc.id} for {kind}={item_id} tenant={tenant_id}", flush=True)
    enqueue_immediate(sc.id, tenant_id)


def _poll_event_reminders() -> None:
    now = _now()
    # Look ahead up to 24h; per-tenant minute windows narrow the actual trigger time.
    horizon = now + timedelta(minutes=1440)
    settings_cache: dict[int, dict] = {}

    def _cfg(tid: Optional[int]) -> dict:
        if not tid:
            return {}
        if tid not in settings_cache:
            try:
                settings_cache[tid] = tenant_settings.get_settings(tid, use_cache=True) or {}
            except Exception:
                settings_cache[tid] = {}
        return settings_cache[tid]

    # 1. Meeting reminders
    try:
        with Session(database.engine) as session:
            meetings = session.exec(
                select(Meeting)
                .where(
                    Meeting.status == "Scheduled",
                    Meeting.scheduled_at.is_not(None),
                    Meeting.scheduled_at >= now,
                    Meeting.scheduled_at <= horizon,
                )
                .execution_options(skip_tenant=True)
            ).all()
            for m in meetings:
                if m.tenant_id is not None:
                    flags = features.effective_features(m.tenant_id, use_cache=True)
                    if not flags.get("calls", True) or not flags.get("ai_calling", True):
                        continue
                cfg = _cfg(m.tenant_id)
                if not cfg.get("reminder_call_before_meeting"):
                    continue
                lead_mins = int(cfg.get("reminder_call_meeting_minutes") or 30)
                due_at = _as_utc(m.scheduled_at)
                if due_at is None or due_at > now + timedelta(minutes=lead_mins):
                    continue
                if m.lead_id:
                    etype, eid = "lead", m.lead_id
                elif m.client_id:
                    etype, eid = "client", m.client_id
                elif m.contact_id:
                    etype, eid = "contact", m.contact_id
                else:
                    continue
                token = _scope(m.tenant_id)
                try:
                    _queue_reminder_call(
                        session,
                        kind="meeting",
                        item_id=m.id,
                        tenant_id=m.tenant_id,
                        entity_type=etype,
                        entity_id=eid,
                        title=f"Reminder: {m.title}",
                        event_time=due_at,
                        notes_detail=(m.meeting_link or m.location or ""),
                    )
                finally:
                    _reset_scope(token)
    except Exception as exc:
        log.warning("[scheduled_call] meeting reminder poll error: %s", exc)

    # 2. Webinar reminders (LeadWebinar in institute addon)
    try:
        from addons.institute.models import LeadWebinar
    except Exception:
        LeadWebinar = None
    if LeadWebinar is not None:
        try:
            with Session(database.engine) as session:
                webinars = session.exec(
                    select(LeadWebinar)
                    .where(
                        LeadWebinar.status == "Scheduled",
                        LeadWebinar.scheduled_at >= now,
                        LeadWebinar.scheduled_at <= horizon,
                    )
                    .execution_options(skip_tenant=True)
                ).all()
                for w in webinars:
                    if w.tenant_id is not None:
                        flags = features.effective_features(w.tenant_id, use_cache=True)
                        if not flags.get("calls", True) or not flags.get("ai_calling", True):
                            continue
                    cfg = _cfg(w.tenant_id)
                    if not cfg.get("reminder_call_before_webinar"):
                        continue
                    lead_mins = int(cfg.get("reminder_call_webinar_minutes") or 30)
                    due_at = _as_utc(w.scheduled_at)
                    if due_at is None or due_at > now + timedelta(minutes=lead_mins):
                        continue
                    token = _scope(w.tenant_id)
                    try:
                        _queue_reminder_call(
                            session,
                            kind="webinar",
                            item_id=w.id,
                            tenant_id=w.tenant_id,
                            entity_type="lead",
                            entity_id=w.lead_id,
                            title="Reminder: Upcoming Webinar",
                            event_time=due_at,
                            notes_detail=(w.meeting_url or w.notes or ""),
                        )
                    finally:
                        _reset_scope(token)
        except Exception as exc:
            log.warning("[scheduled_call] webinar reminder poll error: %s", exc)


def _poll_due_once() -> None:
    now = _now()
    with Session(database.engine) as session:
        rows = session.exec(
            select(ScheduledCall.id, ScheduledCall.tenant_id, ScheduledCall.scheduled_at)
            .where(
                ScheduledCall.status == "Scheduled",
                ScheduledCall.ai_call_status == "scheduled",
            )
            .execution_options(skip_tenant=True)
        ).all()
    for sc_id, tenant_id, scheduled_at in rows:
        due_at = _as_utc(scheduled_at)
        if due_at is None or due_at <= now:
            enqueue_immediate(sc_id, tenant_id)
    _poll_event_reminders()


def _scheduler_loop() -> None:
    while not _STOP_EVENT.is_set():
        try:
            _poll_due_once()
        except Exception as exc:
            log.warning("[scheduled_call] poll error: %s", exc)
        _STOP_EVENT.wait(POLL_INTERVAL_SECONDS)


def start_scheduler() -> None:
    """Start the background daemon thread that triggers due scheduled AI calls."""
    global _STARTED
    with _START_LOCK:
        if _STARTED:
            return
        _STARTED = True
    t = threading.Thread(target=_scheduler_loop, name="scheduled-ai-call-poll", daemon=True)
    t.start()
    print("[scheduled_call] background AI call scheduler started (interval=15s)", flush=True)
