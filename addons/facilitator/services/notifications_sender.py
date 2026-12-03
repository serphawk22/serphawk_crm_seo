"""
Email sender (TS notifications/email-sender.service.ts): runs one ``notifications.email`` job.

Exactly-once: a QUEUED fac_notification_logs row is inserted first; its dedupe_key is UNIQUE, so a unique
violation means this notification was already handled - unless it is this same job retrying after a
failure. The email is rendered at send time from fresh data and skipped (status SKIPPED) when it went stale
(meeting cancelled/deleted/ended, participant removed, reminder for an old start time, ...).
"""
import logging
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Callable, Optional

from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from .. import directory
from ..db import FacSession, add, utcnow
from ..emails import MailMessage, get_mailer
from ..emails.ics import build_ics
from ..emails.mailer import FacMailAccountError, IcsPart
from ..emails.templates import render
from ..models import FacNotificationLog, FacTask
from . import notifications_core as core
from . import rsvp as rsvp_service

log = logging.getLogger("facilitator.notifications")


@dataclass
class Built:
    kind: str
    props: dict
    ics: Optional[IcsPart] = None
    reply_to: Optional[str] = None
    after: Optional[Callable[[], None]] = None
    is_internal: bool = False


# ───────────────────────── claim / log ─────────────────────────

def claim(job: dict, job_id: str) -> Optional[str]:
    """Insert the QUEUED log row and return its id, or None when the notification was already handled."""
    to = job["to"]
    with FacSession() as s:
        try:
            row = FacNotificationLog(dedupe_key=job["dedupe_key"], type=job["type"], meeting_id=job.get("meeting_id"),
                                     participant_id=to.get("participant_id"), user_id=to.get("user_id"),
                                     recipient_email=to["email"], job_id=job_id)
            add(s, row)
            s.commit()
            return row.id
        except IntegrityError:
            s.rollback()
            existing = s.exec(select(FacNotificationLog).where(FacNotificationLog.dedupe_key == job["dedupe_key"])).first()
            if existing is not None and existing.job_id == job_id and existing.status in ("FAILED", "QUEUED"):
                return existing.id
            return None


def _update_log(log_id: str, **values) -> None:
    with FacSession() as s:
        row = s.exec(select(FacNotificationLog).where(FacNotificationLog.id == log_id)).first()
        if row is None:
            return
        for k, v in values.items():
            setattr(row, k, v)
        s.add(row)
        s.commit()


def process(job: dict, job_id: str, attempt: int = 1) -> str:
    """Send one email. Returns 'sent' | 'duplicate' | 'skipped' | 'failed_no_retry'; raises on failure (the queue retries)."""
    log_id = claim(job, job_id)
    if not log_id:
        return "duplicate"
    try:
        with FacSession() as s:
            org = core.org_context(s)
            built = build(s, job, org)
        if built is None:
            _update_log(log_id, status="SKIPPED", attempts=attempt)
            return "skipped"
        rendered = render(built.kind, built.props)
        to = job["to"]
        result = get_mailer().send(MailMessage(
            to=to["email"], subject=rendered.subject, html=rendered.html, text=rendered.text,
            from_name=org.sender_name, reply_to=built.reply_to or None, ics=built.ics,
            headers={"X-Facilitator-Notification": job["type"]},
            tenant_id=core.require_tenant(), user_id=to.get("user_id"),
            is_internal=built.is_internal))
        _update_log(log_id, status="SENT", subject=rendered.subject, provider_message_id=result.message_id,
                    sent_at=utcnow(), attempts=attempt, error=None)
        if built.after:
            built.after()
        return "sent"
    except FacMailAccountError as exc:
        # Permanent sender authorization failure for external recipients without tenant SMTP:
        # Do not perform useless exponential backoff retries.
        err_msg = str(exc)[:500]
        try:
            _update_log(log_id, status="FAILED", error=err_msg, attempts=attempt)
        except Exception:
            pass
        log.warning("%s to %s failed permanently: %s", job.get("type"), job["to"].get("email"), err_msg)
        return "failed_no_retry"
    except Exception as exc:
        try:
            _update_log(log_id, status="FAILED", error=f"{type(exc).__name__}: {exc}"[:500], attempts=attempt)
        except Exception:  # noqa: BLE001
            pass
        log.warning("%s to participant/user %s failed (attempt %s): %s", job.get("type"),
                    job["to"].get("participant_id") or job["to"].get("user_id") or "-", attempt, type(exc).__name__)
        raise


# ───────────────────────── building ─────────────────────────

def _ics(nm: core.NotifyMeeting, method: str, attendees=None) -> str:
    return build_ics(nm.meeting, attendees if attendees is not None else nm.participants, method,
                     organizer={"name": nm.owner["name"], "email": nm.owner.get("email") or ""},
                     app_url=core.app_url(f"/meetings/{nm.meeting.id}"))


def build(session, job: dict, org: core.OrgContext) -> Optional[Built]:
    brand = org.brand
    to = job["to"]
    recipient_name = to.get("name") or to["email"]
    kind = job["type"]

    if kind == "OUTCOME_DIGEST":
        digest = job.get("digest") or {}
        if not digest.get("total"):
            return None
        return Built("outcomeDigest", {"brand": brand, "recipientName": recipient_name, "items": digest.get("items") or [],
                                       "total": digest["total"], "dashboardUrl": core.app_url("/dashboard")}, is_internal=True)
    if kind == "TASK_ASSIGNED":
        return _task_assigned(session, job, org)
    if kind == "EXPORT_READY":
        exp = job.get("export")
        if not exp:
            return None
        return Built("exportReady", {"brand": brand, "recipientName": recipient_name, "reportName": exp["reportName"],
                                     "url": exp["url"], "rows": exp.get("rows") or 0}, is_internal=True)

    nm = core.load_meeting(session, job.get("meeting_id"))
    if nm is None:
        return None
    m = nm.meeting
    live = nm.live
    participant = nm.participant(to.get("participant_id")) if to.get("participant_id") else None
    if participant is not None:
        internal = (participant.kind == "INTERNAL" and participant.user_id is not None)
    elif to.get("user_id"):
        user = directory.get_user(to["user_id"])
        internal = bool(user and user.get("isActive"))
    else:
        internal = False

    if participant is not None:
        tz = core.timezone_for(nm, participant)
    elif to.get("user_id") and int(to["user_id"]) == int(nm.owner["id"]):
        tz = nm.owner["timezone"]
    else:
        tz = m.timezone
    meeting = core.summary(nm, tz, internal)
    reply_to = org.reply_to or nm.owner.get("email")

    if kind in ("INVITE", "UPDATE"):
        if not live or not nm.future or participant is None or not participant.email:
            return None
        is_organizer = participant.role == "ORGANIZER"
        rsvp = None
        if not is_organizer:
            token = rsvp_service.ensure_token(session, participant)
            base = rsvp_service.public_url(token)
            rsvp = {"acceptUrl": f"{base}?response=accept", "declineUrl": f"{base}?response=decline"}
        mode = "update" if kind == "UPDATE" else ("reinstated" if job.get("mode") == "reinstated" else "invite")
        pid, invited_at, last_seq, seq = participant.id, participant.invited_at, participant.last_notified_sequence, m.sequence

        def after():
            with FacSession() as s2:
                core.update_participant(s2, pid, invited_at=invited_at or utcnow(),
                                        last_notified_sequence=max(last_seq if last_seq is not None else -1, seq))

        return Built("invite", {"brand": brand, "recipientName": recipient_name, "meeting": meeting, "mode": mode,
                                "changes": job.get("changes"), "rsvp": rsvp},
                     ics=IcsPart("REQUEST", _ics(nm, "REQUEST")), reply_to=reply_to, after=after, is_internal=internal)

    if kind == "CANCELLATION":
        removed = job.get("mode") == "removed"
        only = ([SimpleNamespace(name=recipient_name, email=to["email"], role="REQUIRED", invite_status="PENDING")]
                if removed else None)
        return Built("cancellation", {"brand": brand, "recipientName": recipient_name, "meeting": meeting,
                                      "mode": "removed" if removed else "cancelled", "reason": job.get("reason")},
                     ics=IcsPart("CANCEL", _ics(nm, "CANCEL", only), filename="cancel.ics"), reply_to=reply_to, is_internal=internal)

    if kind == "CONFIRMATION":
        if not live:
            return None
        invited = [p.name for p in nm.participants if p.role != "ORGANIZER" and p.send_invite and p.email]
        return Built("confirmation", {"brand": brand, "recipientName": recipient_name,
                                      "meeting": core.summary(nm, nm.owner["timezone"], True), "invited": invited},
                     ics=IcsPart("REQUEST", _ics(nm, "REQUEST")), is_internal=True)

    if kind == "REMINDER":
        offset = int(job.get("offset_min") or 0)
        valid = (live and job.get("start_at") == core.iso(m.start_at) and offset in (m.reminder_offsets or [])
                 and core._aware(m.start_at).timestamp() > utcnow().timestamp() - 300
                 and participant is not None and participant.invite_status != "DECLINED")
        if not valid:
            return None
        return Built("reminder", {"brand": brand, "recipientName": recipient_name, "meeting": meeting,
                                  "minutesBefore": offset}, reply_to=reply_to, is_internal=internal)

    if kind == "RSVP_RESPONSE":
        if not job.get("response") or not job.get("responder_name"):
            return None
        return Built("rsvpResponse", {"brand": brand, "recipientName": recipient_name,
                                      "meeting": core.summary(nm, nm.owner["timezone"], True),
                                      "responderName": job["responder_name"], "response": job["response"]}, is_internal=True)

    if kind == "MINUTES_READY":
        minutes = job.get("minutes")
        if not minutes or m.deleted_at is not None:
            return None
        return Built("minutesReady", {"brand": brand, "recipientName": recipient_name, "meetingTitle": m.title,
                                      "when": meeting["when"], "counts": minutes.get("counts") or {},
                                      "notesFilled": bool(minutes.get("notes_filled", minutes.get("notesFilled"))),
                                      "url": core.app_url(f"/meetings/{m.id}?tab=notes")}, is_internal=True)

    if kind == "AI_FAILURE":
        failure = job.get("failure") or {}
        if m.deleted_at is not None:
            return None
        return Built("aiFailure", {"brand": brand, "recipientName": recipient_name, "meetingTitle": m.title,
                                   "stage": failure.get("stage") or "Processing",
                                   "error": failure.get("error") or "AI meeting intelligence encountered an error.",
                                   "url": core.app_url(f"/meetings/{m.id}")}, is_internal=True)
    return None


def _task_assigned(session, job: dict, org: core.OrgContext) -> Optional[Built]:
    task_id = job.get("task_id")
    if not task_id:
        return None
    t = session.exec(select(FacTask).where(FacTask.id == task_id, FacTask.deleted_at == None)).first()  # noqa: E711
    to = job["to"]
    # Reassigned, finished or deleted before we got here.
    if (t is None or t.assignee_user_id is None or to.get("user_id") is None
            or int(t.assignee_user_id) != int(to["user_id"]) or t.status in ("DONE", "CANCELLED")):
        return None
    creator = directory.get_user(t.created_by_user_id) if t.created_by_user_id else None
    meeting_title = None
    if t.meeting_id:
        nm = core.load_meeting(session, t.meeting_id)
        meeting_title = nm.meeting.title if nm else None
    due = None
    if t.due_date:
        due = f"{t.due_date.strftime('%a, %b')} {t.due_date.day}"
    return Built("taskAssigned", {
        "brand": org.brand, "recipientName": to.get("name") or to["email"],
        "assignerName": (creator or {}).get("name") or org.org_name, "meetingTitle": meeting_title,
        "task": {"title": t.title, "description": t.description, "due": due,
                 "priority": (t.priority or "MEDIUM").capitalize(), "url": core.app_url(f"/tasks?task={t.id}")}},
        is_internal=True)


__all__ = ["process", "claim", "build"]
