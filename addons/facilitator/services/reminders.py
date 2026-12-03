"""
Meeting reminders (TS notifications/reminders.service.ts) on the fac_jobs queue.

  * ``sync(meeting, stale_start_ats)`` - removes reminders scheduled for the given/current start times and
    schedules one ``notifications.reminder`` job per future offset with ``run_at = start - offset``
    (dedupe key ``reminder:<meeting>:<offset>:<startMs>``, so a reschedule makes new keys);
  * ``unschedule(meeting_id, start_ats)`` - deletes those pending jobs (cancel / delete / complete);
  * ``fire(payload)`` - a reminder came due: re-validate, then one REMINDER email per recipient;
  * ``sweep(now)`` - safety net every minute: reminders that should have fired in the last 10 minutes
    (worker down, job lost). Exactly-once still holds through the email dedupe keys.
"""
from datetime import datetime, timedelta
from typing import Iterable, List, Optional

from sqlalchemy import text
from sqlmodel import select

from .. import jobs
from ..db import FacSession, get_engine, system_context, tenant_context, utcnow
from ..models import FacMeeting
from ..services.settings import REMINDER_OFFSETS
from . import notifications_core as core

REMINDER_JOB = "notifications.reminder"
SWEEP_WINDOW = timedelta(minutes=10)


def _offsets(values) -> List[int]:
    out = []
    for v in values or []:
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            continue
    return sorted(set(out))


def unschedule(meeting_id: str, start_ats: Iterable[datetime]) -> int:
    keys = sorted({core.reminder_job_key(meeting_id, o, s) for s in start_ats if s is not None
                   for o in set(REMINDER_OFFSETS)})
    if not keys:
        return 0
    with get_engine().begin() as conn:
        return conn.execute(text("DELETE FROM fac_jobs WHERE status = 'QUEUED' AND type = :t AND dedupe_key = ANY(:k)"),
                            {"t": REMINDER_JOB, "k": keys}).rowcount or 0


def unschedule_all(meeting_id: str) -> int:
    """Every pending reminder of a meeting, whatever start time it was scheduled for."""
    with get_engine().begin() as conn:
        return conn.execute(text("DELETE FROM fac_jobs WHERE status = 'QUEUED' AND type = :t AND dedupe_key LIKE :p"),
                            {"t": REMINDER_JOB, "p": f"reminder:{meeting_id}:%"}).rowcount or 0


def sync(m: FacMeeting, stale_start_ats: Iterable[Optional[datetime]] = ()) -> int:
    """Remove stale reminders and (re)schedule the meeting's current ones. Returns how many were scheduled."""
    unschedule_all(m.id)
    if m.status != "SCHEDULED" or m.deleted_at is not None:
        return 0
    now = utcnow()
    start = core._aware(m.start_at)
    n = 0
    for offset in _offsets(m.reminder_offsets):
        fire_at = start - timedelta(minutes=offset)
        if fire_at <= now:
            continue  # already past (e.g. created 10 min before start)
        jobs.enqueue(REMINDER_JOB, {"meeting_id": m.id, "offset_min": offset, "start_at": core.iso(start)},
                     tenant_id=m.tenant_id, run_at=fire_at, dedupe_key=core.reminder_job_key(m.id, offset, start),
                     replace=True)
        n += 1
    return n


def scheduled(meeting_id: str) -> List[dict]:
    """Pending reminder jobs of a meeting (tests / diagnostics)."""
    with get_engine().connect() as conn:
        rows = conn.execute(text("SELECT dedupe_key, run_at, payload FROM fac_jobs WHERE status = 'QUEUED' AND type = :t "
                                 "AND dedupe_key LIKE :p ORDER BY run_at"),
                            {"t": REMINDER_JOB, "p": f"reminder:{meeting_id}:%"}).all()
    return [{"key": r.dedupe_key, "run_at": r.run_at, "payload": r.payload} for r in rows]


def fire(payload: dict) -> int:
    """A reminder came due (current tenant context): re-validate, then enqueue one email per recipient."""
    offset = int(payload.get("offset_min") or 0)
    with FacSession() as s:
        nm = core.load_meeting(s, payload.get("meeting_id"))
        if nm is None or not nm.live:
            return 0
        m = nm.meeting
        if core.iso(m.start_at) != payload.get("start_at") or offset not in _offsets(m.reminder_offsets):
            return 0
        recipients = [p for p in nm.participants
                      if p.email and p.invite_status != "DECLINED" and (p.send_invite or p.role == "ORGANIZER")]
        out = core.opted_out(s, [p.user_id for p in recipients if p.user_id], "REMINDER")
        n = 0
        for p in recipients:
            if p.user_id and int(p.user_id) in out:
                continue
            core.enqueue_email(s, {
                "dedupe_key": core.dedupe.reminder(m.id, p.id, offset, m.start_at), "type": "REMINDER",
                "meeting_id": m.id, "to": core.recipient(p.email, p.name, p.user_id, p.id),
                "offset_min": offset, "start_at": payload.get("start_at")})
            n += 1
        return n


def sweep(now: Optional[datetime] = None) -> int:
    """Cross-tenant: find reminders due in the last SWEEP_WINDOW, then fire them per tenant."""
    now = now or utcnow()
    max_offset = max(REMINDER_OFFSETS)
    with system_context(), FacSession() as s:
        rows = s.exec(select(FacMeeting.id, FacMeeting.tenant_id, FacMeeting.start_at, FacMeeting.reminder_offsets).where(
            FacMeeting.status == "SCHEDULED", FacMeeting.deleted_at == None,  # noqa: E711
            FacMeeting.start_at > now - SWEEP_WINDOW, FacMeeting.start_at <= now + timedelta(minutes=max_offset))
            .limit(1000)).all()
    fired = 0
    for mid, tid, start_at, offsets in rows:
        start = core._aware(start_at)
        for offset in _offsets(offsets):
            due = start - timedelta(minutes=offset)
            if now - SWEEP_WINDOW < due <= now:
                with tenant_context(tid):
                    fired += fire({"meeting_id": mid, "offset_min": offset, "start_at": core.iso(start)})
    return fired
