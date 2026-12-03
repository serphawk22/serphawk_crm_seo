"""
Notifications (TS server/notifications: dispatcher + planner + workers) on the fac_jobs queue.

Flow
  domain event --(events.subscribe)--> ``notifications.plan`` job --> planner decides who gets which email
  --> one ``notifications.email`` job per recipient (dedupe key = keys.ts scheme) --> sender (exactly-once
  through fac_notification_logs.dedupe_key, rendered at send time, mailer = Mailpit/fake/live).

Other areas: publish events with ``events.publish({...})`` (snake_case keys) or call ``notify(event_type,
**payload)`` - the same thing without going through other subscribers. Handled event types:

  meeting.created      {meeting_id}                      reminders + owner CONFIRMATION + INVITEs to every
                                                           participant not yet invited (same keys as
                                                           participant.added, so publishing both is safe)
  meeting.updated      {meeting_id, changed: [fields], previous_start_at?, invite_relevant?}
                       timing change -> reminders rescheduled; invite-relevant change -> debounced UPDATE
                       (one per participant per quiet period, FAC_NOTIFY_UPDATE_DEBOUNCE_MS, default 60 s;
                       needs the meetings area to bump ``sequence`` on invite-relevant edits)
  meeting.cancelled    {meeting_id, reason}              CANCELLATION (.ics CANCEL) to everyone invited
  meeting.deleted      {meeting_id}                      same (soft-deleted row still loadable)
  meeting.completed    {meeting_id}                      reminders removed
  meeting.reinstated   {meeting_id}                      reminders + INVITE (mode reinstated)
  participant.added    {meeting_id, participant_id}      INVITE (.ics REQUEST + RSVP links)
  participant.reinvite {meeting_id, participant_id}      INVITE again (max once a minute)
  participant.removed  {meeting_id, participant_id, email, name, notify}   removal notice (.ics CANCEL)
  participant.responded {meeting_id, participant_id, response}             RSVP_RESPONSE to the owner
  task.assigned        {task_id, meeting_id?}            TASK_ASSIGNED to the assignee
  minutes.auto_filled  {meeting_id, summary_id, counts, notes_filled}      MINUTES_READY to the owner
  export.ready         {user_id, export_id, report_name, url, rows}        EXPORT_READY

Every event also carries ``tenant_id`` (defaults to the current tenant in ``notify``) and ``actor_id`` /
``actor_user_id``. camelCase keys (meetingId, participantId, ...) are accepted too.
"""
import logging
import os
from datetime import date, datetime
from typing import Optional

from sqlmodel import select

from .. import audit, directory, events, jobs
from ..db import FacSession, optional_tenant
from ..models import FacNotificationLog, FacTask
from . import notifications_core as core
from . import notifications_digest as digest
from . import notifications_sender as sender
from . import reminders

log = logging.getLogger("facilitator.notifications")

PLAN_JOB = "notifications.plan"
UPDATE_NOTIFY_JOB = "notifications.update_notify"
SWEEP_JOB = "notifications.reminder_sweep"
DIGEST_JOB = "notifications.outcome_digest"

EVENT_TYPES = ("meeting.created", "meeting.updated", "meeting.deleted", "meeting.completed", "meeting.cancelled",
               "meeting.reinstated", "participant.added", "participant.removed", "participant.responded",
               "participant.reinvite", "task.assigned", "minutes.auto_filled", "export.ready",
               "ai.processing_failed")

TIMING_FIELDS = {"startAt", "endAt", "durationMin", "reminderOffsets", "start_at", "end_at", "duration_min",
                 "reminder_offsets"}
INVITE_FIELDS = {"title", "startAt", "endAt", "durationMin", "locationType", "location", "meetingUrl", "platform",
                 "start_at", "end_at", "duration_min", "location_type", "meeting_url", "passcode", "timezone"}

_ALIASES = {"meetingId": "meeting_id", "participantId": "participant_id", "actorId": "actor_id", "tenantId": "tenant_id",
            "orgId": "tenant_id", "taskId": "task_id", "summaryId": "summary_id", "notesFilled": "notes_filled",
            "previousStartAt": "previous_start_at", "inviteRelevant": "invite_relevant", "userId": "user_id",
            "exportId": "export_id", "reportName": "report_name"}


def debounce_seconds() -> float:
    try:
        return max(0.0, int(os.getenv("FAC_NOTIFY_UPDATE_DEBOUNCE_MS", "60000")) / 1000.0)
    except ValueError:
        return 60.0


def _jsonable(value):
    if isinstance(value, (datetime, date)):
        return core.iso(value) if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    return value


def normalize(event: dict) -> dict:
    out = {}
    for k, v in (event or {}).items():
        out[_ALIASES.get(k, k)] = v
    if out.get("actor_id") is None and out.get("actor_user_id") is not None:
        out["actor_id"] = out["actor_user_id"]
    return _jsonable(out)


def _invite_relevant(e: dict) -> bool:
    if e.get("invite_relevant") is not None:
        return bool(e["invite_relevant"])
    changed = e.get("changed")
    return True if changed is None else bool(set(changed) & INVITE_FIELDS)


# ───────────────────────── dispatcher (events -> jobs) ─────────────────────────

def dispatch(event: dict) -> Optional[str]:
    """Queue planning for one event (TS NotificationDispatcher.forward). Never raises into the publisher."""
    e = normalize(event)
    if e.get("type") not in EVENT_TYPES:
        return None
    tid = e.get("tenant_id") or optional_tenant()
    if not tid:
        log.warning("notification event %s without tenant ignored", e.get("type"))
        return None
    e["tenant_id"] = int(tid)
    job_id = jobs.enqueue(PLAN_JOB, e, tenant_id=int(tid))
    if e["type"] == "meeting.updated" and e.get("meeting_id") and _invite_relevant(e):
        # Debounce: every invite-relevant edit moves the pending job, so a burst of edits produces one
        # "meeting changed" email per participant.
        jobs.enqueue(UPDATE_NOTIFY_JOB, {"meeting_id": e["meeting_id"], "actor_id": e.get("actor_id"),
                                         "tenant_id": int(tid)},
                     tenant_id=int(tid), delay_seconds=debounce_seconds(),
                     dedupe_key=f"update-notify:{e['meeting_id']}", replace=True)
    return job_id


def notify(event_type: str, **payload) -> Optional[str]:
    """API for other areas: ``notify("task.assigned", task_id=..., meeting_id=None)``,
    ``notify("minutes.auto_filled", meeting_id=..., summary_id=..., counts={...}, notes_filled=True)``,
    ``notify("export.ready", user_id=..., export_id=..., report_name=..., url=..., rows=...)``.
    Queues the planning job (call after your transaction committed). Returns the job id or None."""
    return dispatch({"type": event_type, **payload})


def _subscribe() -> None:
    for t in EVENT_TYPES:
        events.subscribe(t, dispatch)


# ───────────────────────── planner ─────────────────────────

def plan(e: dict) -> None:
    """Decide who gets which email for one event (runs in the event's tenant context)."""
    e = normalize(e)
    t = e.get("type")
    if t == "task.assigned":
        return _plan_task_assigned(e)
    if t == "export.ready":
        return _plan_export_ready(e)
    with FacSession() as s:
        nm = core.load_meeting(s, e.get("meeting_id"))
        if nm is None:
            return None
        m, live, future = nm.meeting, nm.live, nm.future
        actor = e.get("actor_id")
        actor_is_other = actor is not None and int(actor) != int(m.owner_user_id)

        if t == "meeting.created":
            core.save_snapshot(s, m)
            reminders.sync(m)
            if not (live and future):
                return None  # logging a past meeting after the fact sends nothing
            if nm.owner.get("email") and core.pref_enabled(s, nm.owner["id"], "CONFIRMATION"):
                core.enqueue_email(s, {"dedupe_key": core.dedupe.confirmation(m.id), "type": "CONFIRMATION",
                                       "meeting_id": m.id, "to": core.recipient(nm.owner["email"], nm.owner["name"],
                                                                                 nm.owner["id"], None)})
            recipients = [p for p in nm.participants if p.email and p.send_invite and p.invited_at is None
                          and p.role != "ORGANIZER"]
            _fan_out(s, nm, recipients, "INVITE", lambda p: core.dedupe.invite(m.id, p.id, m.sequence), mode="invite")
            return None

        if t == "meeting.updated":
            changed = e.get("changed")
            if changed is None or set(changed) & TIMING_FIELDS:
                reminders.sync(m)
            return None

        if t == "meeting.update-notify":
            if not (live and future):
                return None
            changes = core.describe_changes(m.notified_snapshot, core.invite_snapshot(m))
            if not changes:
                return None  # e.g. changed and changed back within the debounce window
            recipients = [p for p in nm.participants
                          if p.email and p.send_invite and p.invited_at is not None
                          and (p.last_notified_sequence if p.last_notified_sequence is not None else -1) < m.sequence
                          and (p.role != "ORGANIZER" or actor_is_other)]
            _fan_out(s, nm, recipients, "UPDATE", lambda p: core.dedupe.update(m.id, p.id, m.sequence),
                     changes=changes)
            core.save_snapshot(s, m)
            return None

        if t in ("meeting.cancelled", "meeting.deleted"):
            reminders.unschedule_all(m.id)
            if not future:
                return None
            recipients = [p for p in nm.participants
                          if p.email and p.invited_at is not None and (p.role != "ORGANIZER" or actor_is_other)]
            reason = (e.get("reason") or m.cancel_reason) if t == "meeting.cancelled" else None
            _fan_out(s, nm, recipients, "CANCELLATION", lambda p: core.dedupe.cancel(m.id, p.id, m.sequence),
                     mode="cancelled", reason=reason)
            return None

        if t == "meeting.completed":
            reminders.unschedule_all(m.id)
            return None

        if t == "meeting.reinstated":
            reminders.sync(m)
            if not (live and future):
                return None
            recipients = [p for p in nm.participants if p.email and p.send_invite and p.role != "ORGANIZER"]
            _fan_out(s, nm, recipients, "INVITE", lambda p: core.dedupe.invite(m.id, p.id, m.sequence),
                     mode="reinstated")
            core.save_snapshot(s, m)
            return None

        if t in ("participant.added", "participant.reinvite"):
            p = nm.participant(e.get("participant_id"))
            if p is None or not p.email or not live or not future:
                return None
            if t == "participant.added" and (not p.send_invite or
                                             (p.role == "ORGANIZER" and p.user_id == m.owner_user_id)):
                return None
            key = (core.dedupe.resend(m.id, p.id, m.sequence) if t == "participant.reinvite"
                   else core.dedupe.invite(m.id, p.id, m.sequence))
            _fan_out(s, nm, [p], "INVITE", lambda _p: key, mode="invite")
            return None

        if t == "participant.removed":
            email = e.get("email")
            if not e.get("notify") or not email or not future or m.deleted_at is not None:
                return None
            core.enqueue_email(s, {"dedupe_key": core.dedupe.removed(m.id, email, m.sequence), "type": "CANCELLATION",
                                   "meeting_id": m.id, "mode": "removed",
                                   "to": core.recipient(email, e.get("name") or email, None, None)})
            return None

        if t == "minutes.auto_filled":
            if m.deleted_at is not None or not nm.owner.get("email"):
                return None
            if not core.pref_enabled(s, nm.owner["id"], "MINUTES_READY"):
                return None
            core.enqueue_email(s, {
                "dedupe_key": core.dedupe.minutes_ready(e.get("summary_id") or "", nm.owner["id"]),
                "type": "MINUTES_READY", "meeting_id": m.id,
                "to": core.recipient(nm.owner["email"], nm.owner["name"], nm.owner["id"], None),
                "minutes": {"counts": e.get("counts") or {}, "notes_filled": bool(e.get("notes_filled"))}})
            return None

        if t == "ai.processing_failed":
            if m.deleted_at is not None or not nm.owner.get("email"):
                return None
            stage = e.get("stage") or "processing"
            error = e.get("error") or "Unknown error"
            key = f"AI_FAIL:{m.id}:{stage}"
            core.enqueue_email(s, {
                "dedupe_key": key,
                "type": "AI_FAILURE",
                "meeting_id": m.id,
                "to": core.recipient(nm.owner["email"], nm.owner["name"], nm.owner["id"], None),
                "failure": {"stage": stage, "error": error},
            })
            return None

        if t == "participant.responded":
            p = nm.participant(e.get("participant_id"))
            response = e.get("response") or (p.invite_status if p else None)
            if p is None or p.responded_at is None or p.user_id == m.owner_user_id or response not in ("ACCEPTED", "DECLINED"):
                return None
            if not nm.owner.get("email") or not core.pref_enabled(s, nm.owner["id"], "RSVP_RESPONSE"):
                return None
            core.enqueue_email(s, {
                "dedupe_key": core.dedupe.rsvp_response(m.id, p.id, response, p.responded_at),
                "type": "RSVP_RESPONSE", "meeting_id": m.id,
                "to": core.recipient(nm.owner["email"], nm.owner["name"], nm.owner["id"], None),
                "responder_name": p.name, "response": response})
            return None
    return None


def _fan_out(s, nm: core.NotifyMeeting, recipients, notification_type: str, key, **extra) -> int:
    """One email per recipient, skipping internal users who turned this email type off."""
    out = core.opted_out(s, [p.user_id for p in recipients if p.user_id], notification_type)
    n = 0
    for p in recipients:
        if p.user_id and int(p.user_id) in out:
            continue
        job = {"dedupe_key": key(p), "type": notification_type, "meeting_id": nm.meeting.id,
               "to": core.recipient(p.email, p.name, p.user_id, p.id)}
        job.update({k: v for k, v in extra.items() if v is not None})
        core.enqueue_email(s, job)
        n += 1
    return n


def _plan_task_assigned(e: dict) -> None:
    task_id = e.get("task_id")
    if not task_id:
        return
    with FacSession() as s:
        task = s.exec(select(FacTask).where(FacTask.id == task_id, FacTask.deleted_at == None)).first()  # noqa: E711
        if task is None or not task.assignee_user_id:
            return
        a = directory.get_user(task.assignee_user_id)
        if not a or not a.get("isActive") or not a.get("email"):
            return
        if not core.pref_enabled(s, task.assignee_user_id, "TASK_ASSIGNED"):
            return
        core.enqueue_email(s, {"dedupe_key": core.dedupe.task(task.id, task.assignee_user_id), "type": "TASK_ASSIGNED",
                               "task_id": task.id, "meeting_id": e.get("meeting_id") or task.meeting_id,
                               "to": core.recipient(a["email"], a.get("name"), task.assignee_user_id, None)})


def _plan_export_ready(e: dict) -> None:
    uid = e.get("user_id")
    if not uid or not e.get("url"):
        return
    u = directory.get_user(int(uid))
    if not u or not u.get("email"):
        return
    with FacSession() as s:
        if not core.pref_enabled(s, uid, "EXPORT_READY"):
            return
        core.enqueue_email(s, {"dedupe_key": core.dedupe.export_ready(e.get("export_id") or e["url"], uid),
                               "type": "EXPORT_READY", "to": core.recipient(u["email"], u.get("name"), uid, None),
                               "export": {"reportName": e.get("report_name") or "report", "url": e["url"],
                                          "rows": int(e.get("rows") or 0)}})


# ───────────────────────── preferences / delivery log (routes) ─────────────────────────

def get_prefs(session, user_id: int) -> list:
    return core.list_prefs(session, user_id)


def update_prefs(session, user_id: int, prefs: list, *, actor=None, meta=None) -> list:
    before = core.list_prefs(session, user_id)
    core.set_prefs(session, user_id, prefs)
    after = core.list_prefs(session, user_id)
    audit.record(session, entity_type="User", entity_id=str(user_id), action="user.notification_prefs_updated",
                 actor=actor, before={p["type"]: p["email"] for p in before},
                 after={p["type"]: p["email"] for p in after}, meta=meta)
    session.commit()
    return after


def delivery_log(session, meeting_id: str, limit: int = 200) -> list:
    rows = session.exec(select(FacNotificationLog).where(FacNotificationLog.meeting_id == meeting_id)
                        .order_by(FacNotificationLog.created_at.desc()).limit(limit)).all()
    return [{"id": r.id, "type": r.type, "status": r.status, "recipientEmail": r.recipient_email,
             "subject": r.subject, "error": r.error, "sentAt": core.iso(r.sent_at), "createdAt": core.iso(r.created_at)}
            for r in rows]


# ───────────────────────── job handlers / schedules ─────────────────────────

def _plan_job(payload: dict, job) -> None:
    plan(payload)


def _update_notify_job(payload: dict, job) -> None:
    plan({**payload, "type": "meeting.update-notify"})


def _email_job(payload: dict, job) -> None:
    sender.process(payload, job.id, job.attempts)


def _reminder_job(payload: dict, job) -> None:
    reminders.fire(payload)


def _sweep_job(payload: dict, job) -> None:
    reminders.sweep()


def _digest_job(payload: dict, job) -> None:
    digest.run()


jobs.register(PLAN_JOB, _plan_job, max_attempts=5)
jobs.register(UPDATE_NOTIFY_JOB, _update_notify_job, max_attempts=5)
jobs.register(core.EMAIL_JOB, _email_job, max_attempts=5, backoff_base=30)
jobs.register(reminders.REMINDER_JOB, _reminder_job, max_attempts=5)
jobs.register(SWEEP_JOB, _sweep_job, max_attempts=1)
jobs.register(DIGEST_JOB, _digest_job, max_attempts=1)
jobs.schedule("notifications-reminder-sweep", SWEEP_JOB, every_seconds=60)
jobs.schedule("notifications-outcome-digest", DIGEST_JOB, every_seconds=15 * 60)
_subscribe()

__all__ = ["notify", "dispatch", "plan", "get_prefs", "update_prefs", "delivery_log", "EVENT_TYPES"]
