"""
Shared notification pieces (TS server/notifications/{keys,email-queue,notification-prefs,meeting-context}.ts):

  * ``dedupe``         deterministic dedupe keys - same scheme as keys.ts; fac_notification_logs.dedupe_key is
                       UNIQUE, so one logical email can never go out twice;
  * prefs              per-user opt-outs (fac_notification_prefs; a missing row = enabled);
  * ``enqueue_email``  queue one ``notifications.email`` job, skipping types the org switched off
                       (fac_settings.disabled_notifications);
  * meeting context    load a meeting with participants/owner/companies and format it for one recipient.

Everything runs inside the caller's tenant context (request or job).
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Set
from zoneinfo import ZoneInfo

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlmodel import select

from .. import config, directory
from ..db import FacSession, require_tenant, utcnow
from ..models import (NOTIFICATION_TYPES, PARTICIPANT_ROLES, FacMeeting, FacMeetingCompany, FacNotificationPref,
                      FacParticipant, FacSettings)

log = logging.getLogger("facilitator.notifications")

EMAIL_JOB = "notifications.email"

PLATFORM_LABELS = {"GOOGLE_MEET": "Google Meet", "ZOOM": "Zoom", "TEAMS": "Microsoft Teams", "CUSTOM": "Custom link"}
LOCATION_TYPE_LABELS = {"IN_PERSON": "In person", "ONLINE": "Online", "PHONE": "Phone call"}


def _ms(dt: datetime) -> int:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def iso(dt: Optional[datetime]) -> Optional[str]:
    """JS toISOString(): UTC with milliseconds and a Z."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def parse_iso(value) -> Optional[datetime]:
    if value is None or isinstance(value, datetime):
        return value
    text = str(value).strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ───────────────────────── dedupe keys (keys.ts) ─────────────────────────

class dedupe:  # noqa: N801 - mirrors the TS `dedupe` object
    @staticmethod
    def invite(meeting_id: str, participant_id: str, sequence: int) -> str:
        return f"INVITE:{meeting_id}:{participant_id}:{sequence}"

    @staticmethod
    def resend(meeting_id: str, participant_id: str, sequence: int, at: Optional[datetime] = None) -> str:
        """Manual "resend invite": at most one per participant per minute."""
        return f"INVITE:{meeting_id}:{participant_id}:{sequence}:r{_ms(at or utcnow()) // 60000}"

    @staticmethod
    def update(meeting_id: str, participant_id: str, sequence: int) -> str:
        return f"UPDATE:{meeting_id}:{participant_id}:{sequence}"

    @staticmethod
    def cancel(meeting_id: str, participant_id: str, sequence: int) -> str:
        return f"CANCEL:{meeting_id}:{participant_id}:{sequence}"

    @staticmethod
    def removed(meeting_id: str, email: str, sequence: int) -> str:
        return f"REMOVED:{meeting_id}:{email}:{sequence}"

    @staticmethod
    def confirmation(meeting_id: str) -> str:
        return f"CONFIRMATION:{meeting_id}"

    @staticmethod
    def reminder(meeting_id: str, participant_id: str, offset_min: int, start_at: datetime) -> str:
        return f"REMINDER:{meeting_id}:{participant_id}:{offset_min}:{_ms(start_at)}"

    @staticmethod
    def rsvp_response(meeting_id: str, participant_id: str, response: str, responded_at: datetime) -> str:
        return f"RSVP:{meeting_id}:{participant_id}:{response}:{_ms(responded_at)}"

    @staticmethod
    def digest(user_id, local_date: str) -> str:
        return f"DIGEST:{user_id}:{local_date}"

    @staticmethod
    def minutes_ready(summary_id: str, user_id) -> str:
        return f"MINUTES:{summary_id}:{user_id}"

    @staticmethod
    def task(task_id: str, user_id, at: Optional[datetime] = None) -> str:
        """One email per assignment (per minute): reassigning to the same person later sends again."""
        ms = _ms(at or utcnow())
        return f"TASK:{task_id}:{user_id}:{ms - ms % 60000}"

    @staticmethod
    def export_ready(export_id: str, user_id) -> str:
        return f"EXPORT:{export_id}:{user_id}"


def reminder_job_key(meeting_id: str, offset_min: int, start_at: datetime) -> str:
    """fac_jobs.dedupe_key of a scheduled reminder (TS reminderJobId): unique per meeting, offset and start."""
    return f"reminder:{meeting_id}:{offset_min}:{_ms(start_at)}"


# ───────────────────────── preferences ─────────────────────────

def list_prefs(session, user_id: int) -> List[dict]:
    rows = session.exec(select(FacNotificationPref).where(FacNotificationPref.user_id == int(user_id))).all()
    off = {r.type: r.email for r in rows}
    return [{"type": t, "email": off.get(t, True)} for t in NOTIFICATION_TYPES]


def set_prefs(session, user_id: int, prefs: Iterable[dict]) -> None:
    tid = require_tenant()
    for p in prefs:
        stmt = pg_insert(FacNotificationPref.__table__).values(
            tenant_id=tid, user_id=int(user_id), type=p["type"], email=bool(p["email"]), updated_at=utcnow())
        stmt = stmt.on_conflict_do_update(index_elements=["tenant_id", "user_id", "type"],
                                          set_={"email": stmt.excluded.email, "updated_at": stmt.excluded.updated_at})
        session.execute(stmt)


def opted_out(session, user_ids: Iterable, notification_type: str) -> Set[int]:
    """Which of these users turned ``notification_type`` email OFF."""
    ids = sorted({int(u) for u in user_ids if u is not None})
    if not ids:
        return set()
    rows = session.exec(select(FacNotificationPref.user_id).where(
        FacNotificationPref.user_id.in_(ids), FacNotificationPref.type == notification_type,
        FacNotificationPref.email == False)).all()  # noqa: E712
    return {int(r) for r in rows}


def pref_enabled(session, user_id, notification_type: str) -> bool:
    return user_id is not None and int(user_id) not in opted_out(session, [user_id], notification_type)


# ───────────────────────── org settings / branding ─────────────────────────

def settings_row(session) -> Optional[FacSettings]:
    return session.exec(select(FacSettings).where(FacSettings.tenant_id == require_tenant())).first()


def org_disabled(session, notification_type: str) -> bool:
    row = settings_row(session)
    return bool(row and notification_type in (row.disabled_notifications or []))


@dataclass
class OrgContext:
    org_name: str
    brand: dict
    reply_to: Optional[str]
    sender_name: str


def org_context(session) -> OrgContext:
    from .settings import DEFAULT_BRANDING
    row = settings_row(session)
    branding = dict(DEFAULT_BRANDING)
    if row is not None and isinstance(row.branding, dict):
        branding.update({k: v for k, v in row.branding.items() if k in DEFAULT_BRANDING})
    org_name = directory.tenant_info(require_tenant())["name"] or "Facilitator"
    brand = {"orgName": org_name, "logoUrl": branding.get("logoUrl"),
             "primaryColor": branding.get("primaryColor") or "#2563eb",
             "accentColor": branding.get("accentColor") or "#0f172a", "footer": branding.get("emailFooter")}
    return OrgContext(org_name=org_name, brand=brand, reply_to=branding.get("replyTo"),
                      sender_name=(branding.get("emailSenderName") or org_name).replace('"', ""))


def app_url(path: str) -> str:
    """Link into the CRM frontend (Facilitator pages live under /facilitator)."""
    return f"{config.app_public_url()}/facilitator{path}"


# ───────────────────────── email queue (email-queue.ts) ─────────────────────────

def recipient(email: str, name: Optional[str] = None, user_id=None, participant_id=None) -> dict:
    return {"email": email, "name": name or email, "user_id": int(user_id) if user_id is not None else None,
            "participant_id": participant_id}


def enqueue_email(session, job: dict, *, delay_seconds: Optional[float] = None) -> Optional[str]:
    """Queue one email job (payload = TS EmailJob, snake_case). Skips types an admin turned off for the whole
    organization. The job's dedupe key is derived from the notification key, so re-planning the same email
    while it is still queued is a no-op; the log row's UNIQUE key covers everything after that."""
    from .. import jobs
    if org_disabled(session, job["type"]):
        return None
    return jobs.enqueue(EMAIL_JOB, job, dedupe_key="email:" + job["dedupe_key"], delay_seconds=delay_seconds)


# ───────────────────────── meeting context (meeting-context.ts) ─────────────────────────

@dataclass
class NotifyMeeting:
    meeting: FacMeeting
    participants: List[FacParticipant]
    owner: dict                       # {id, name, email, timezone, isActive}
    user_timezones: Dict[int, Optional[str]] = field(default_factory=dict)
    companies: List[str] = field(default_factory=list)

    def __getattr__(self, item):      # m.title, m.start_at ... straight from the meeting row
        return getattr(self.__dict__["meeting"], item)

    @property
    def live(self) -> bool:
        return self.meeting.status == "SCHEDULED" and self.meeting.deleted_at is None

    @property
    def future(self) -> bool:
        return _aware(self.meeting.end_at) > utcnow()

    def participant(self, participant_id) -> Optional[FacParticipant]:
        return next((p for p in self.participants if p.id == participant_id), None)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _role_rank(p: FacParticipant):
    return (PARTICIPANT_ROLES.index(p.role) if p.role in PARTICIPANT_ROLES else 99, _aware(p.created_at), p.id)


def load_meeting(session, meeting_id: Optional[str]) -> Optional[NotifyMeeting]:
    """Tenant-scoped. Includes soft-deleted meetings (cancellation emails need them)."""
    if not meeting_id:
        return None
    m = session.exec(select(FacMeeting).where(FacMeeting.id == meeting_id)).first()
    if m is None:
        return None
    parts = sorted(session.exec(select(FacParticipant).where(FacParticipant.meeting_id == m.id)).all(), key=_role_rank)
    tid = require_tenant()
    user_ids = {p.user_id for p in parts if p.user_id} | {m.owner_user_id}
    users = directory.users_by_ids(user_ids, tid)
    tenant_tz = directory.tenant_info(tid)["timezone"]
    o = users.get(m.owner_user_id) or {}
    owner = {"id": m.owner_user_id, "name": o.get("name") or o.get("email") or "Organizer", "email": o.get("email"),
             "timezone": o.get("timezone") or tenant_tz, "isActive": bool(o.get("isActive", False))}
    comp_rows = session.exec(select(FacMeetingCompany).where(FacMeetingCompany.meeting_id == m.id)
                             .order_by(FacMeetingCompany.created_at)).all()
    refs = [f"client:{c.client_id}" if c.client_id else f"lead:{c.lead_id}" for c in comp_rows]
    found = directory.companies_by_refs(refs, tid) if refs else {}
    companies = [found[r]["name"] for r in refs if r in found]
    return NotifyMeeting(meeting=m, participants=parts, owner=owner,
                         user_timezones={uid: u.get("timezone") for uid, u in users.items()}, companies=companies)


def timezone_for(nm: NotifyMeeting, p: Optional[FacParticipant]) -> str:
    """The timezone a participant sees times in: their own (internal users) or the meeting's."""
    if p is not None and p.user_id and nm.user_timezones.get(p.user_id):
        return nm.user_timezones[p.user_id]
    return nm.meeting.timezone or "UTC"


_US_ABBR = {"EST", "EDT", "CST", "CDT", "MST", "MDT", "PST", "PDT", "AKST", "AKDT", "HST", "HDT"}


def zone_label(dt: datetime, tz: str) -> str:
    """en-US Intl timeZoneName 'short': UTC, US abbreviations, else GMT+5:30 style offsets."""
    if tz in ("UTC", "Etc/UTC", "Etc/GMT", "GMT"):
        return "UTC"
    local = _aware(dt).astimezone(_zone(tz))
    abbr = local.tzname() or ""
    if abbr in _US_ABBR:
        return abbr
    off = local.utcoffset() or timedelta(0)
    minutes = int(off.total_seconds() // 60)
    if minutes == 0:
        return "GMT"
    sign = "+" if minutes > 0 else "-"
    h, mnt = divmod(abs(minutes), 60)
    return f"GMT{sign}{h}" + (f":{mnt:02d}" if mnt else "")


def _zone(tz: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz or "UTC")
    except Exception:
        return ZoneInfo("UTC")


def _time(dt: datetime) -> str:
    return dt.strftime("%I:%M %p").lstrip("0")


def fmt_date_long(dt: datetime, tz: str) -> str:
    """Thursday, November 26, 2026"""
    local = _aware(dt).astimezone(_zone(tz))
    return f"{local.strftime('%A, %B')} {local.day}, {local.year}"


def fmt_short(dt: datetime, tz: str) -> str:
    """Mon, Nov 23, 10:00 AM (digests)"""
    local = _aware(dt).astimezone(_zone(tz))
    return f"{local.strftime('%a, %b')} {local.day}, {_time(local)}"


def duration_label(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} min"
    h, m = divmod(minutes, 60)
    return f"{h} h {m} min" if m else f"{h} h"


def summary(nm: NotifyMeeting, tz: str, internal: bool) -> dict:
    """MeetingSummary for one recipient (their timezone; app link only for internal recipients)."""
    m = nm.meeting
    zone = _zone(tz)
    start, end = _aware(m.start_at).astimezone(zone), _aware(m.end_at).astimezone(zone)
    online = m.location_type == "ONLINE"
    platform = (PLATFORM_LABELS.get(m.platform, m.platform) if m.platform else "Online meeting") if online else None
    if online:
        where = platform
    elif m.location:
        where = f"Phone: {m.location}" if m.location_type == "PHONE" else m.location
    else:
        where = LOCATION_TYPE_LABELS.get(m.location_type, m.location_type)
    return {
        "title": m.title,
        "when": fmt_date_long(m.start_at, tz),
        "time": f"{_time(start)} – {_time(end)} {zone_label(m.start_at, tz)}",
        "duration": duration_label(int(m.duration_min)),
        "where": where,
        "platform": platform,
        "joinUrl": m.meeting_url if online else None,
        "passcode": m.passcode if online else None,
        "organizer": nm.owner["name"],
        "companies": list(nm.companies),
        "description": m.description,
        "appUrl": app_url(f"/meetings/{m.id}") if internal else None,
    }


# ───────────────────────── invite snapshot ─────────────────────────

def invite_snapshot(m: FacMeeting) -> dict:
    return {"title": m.title, "startAt": iso(m.start_at), "durationMin": m.duration_min,
            "locationType": m.location_type, "location": m.location, "meetingUrl": m.meeting_url}


def describe_changes(before: Optional[dict], after: dict) -> List[str]:
    """Human-readable list of what changed between two snapshots."""
    if not before:
        return []
    out = []
    if before.get("startAt") != after.get("startAt"):
        out.append("time")
    if before.get("durationMin") != after.get("durationMin"):
        out.append("duration")
    if before.get("locationType") != after.get("locationType") or before.get("location") != after.get("location"):
        out.append("location")
    if before.get("meetingUrl") != after.get("meetingUrl"):
        out.append("meeting link")
    if before.get("title") != after.get("title"):
        out.append("title")
    return out


def save_snapshot(session, m: FacMeeting) -> None:
    """Bookkeeping, not an edit: a Core UPDATE (no updated_at/version bump, no ORM flush hooks)."""
    t = FacMeeting.__table__
    session.execute(update(t).where(t.c.id == m.id, t.c.tenant_id == require_tenant())
                    .values(notified_snapshot=invite_snapshot(m)))
    session.commit()


def update_participant(session, participant_id: str, **values) -> None:
    """Notification bookkeeping on a participant (token hash, invited_at, last_notified_sequence)."""
    t = FacParticipant.__table__
    session.execute(update(t).where(t.c.id == participant_id, t.c.tenant_id == require_tenant()).values(**values))
    session.commit()


def new_session() -> FacSession:
    return FacSession()
