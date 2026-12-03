"""
iCalendar (RFC 5545) writer for meetings - port of the TS notifications/ics.ts (ical-generator), without
extra dependencies. Shared by the meetings area (GET /meetings/{id}/ics, METHOD:PUBLISH) and notifications
(invites/updates = REQUEST, cancellations/removed attendees = CANCEL).

API
    build_ics(meeting, participants, method, *, organizer=None, app_url=None, now=None) -> str

  * ``meeting``: a FacMeeting (or any object / dict with ics_uid, sequence, title, description, start_at,
    end_at, location_type, location, meeting_url, id). For ONLINE meetings the join URL is used as
    location/URL; otherwise the address/dial-in is the location.
  * ``participants``: FacParticipant rows (or dicts) with name, email, role, invite_status. The ORGANIZER
    row and rows without email are not listed as attendees.
  * ``method``: "REQUEST" | "CANCEL" | "PUBLISH".
  * ``organizer``: {"name", "email"}; defaults to the ORGANIZER participant.
  * ``app_url``: link to the meeting in the CRM (added to the description); defaults to
    <FAC_APP_PUBLIC_URL>/facilitator/meetings/<id> when the meeting has an id. Pass "" to omit.

The UID never changes and SEQUENCE grows with every invite-relevant change, so calendar apps update the
existing event instead of adding a duplicate. Lines are CRLF-terminated and folded at 75 octets.
"""
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

METHODS = ("REQUEST", "CANCEL", "PUBLISH")
_PARTSTAT = {"PENDING": "NEEDS-ACTION", "ACCEPTED": "ACCEPTED", "DECLINED": "DECLINED"}


def _get(obj: Any, *names: str, default=None):
    for name in names:
        if isinstance(obj, dict):
            if name in obj:
                return obj[name]
        elif hasattr(obj, name):
            return getattr(obj, name)
    return default


def _utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def escape_text(value: str) -> str:
    """TEXT value escaping (RFC 5545 3.3.11)."""
    return (str(value).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n"))


def _param(value: str) -> str:
    """Parameter value: quoted, without characters that can't appear in a quoted-string."""
    clean = str(value).replace('"', "'").replace("\r", " ").replace("\n", " ")
    return f'"{clean}"'


def fold(line: str) -> str:
    """Fold a content line at 75 octets (continuation lines start with a space), never splitting UTF-8."""
    out, current, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        limit = 75 if not out else 74
        if size + n > limit:
            out.append(current)
            current, size = ch, n
        else:
            current += ch
            size += n
    out.append(current)
    return "\r\n ".join(out)


def build_ics(meeting: Any, participants: Iterable[Any], method: str, *, organizer: Optional[dict] = None,
              app_url: Optional[str] = None, now: Optional[datetime] = None) -> str:
    method = (method or "PUBLISH").upper()
    if method not in METHODS:
        raise ValueError(f"Unknown iCalendar method {method}")
    participants = list(participants or ())
    online = _get(meeting, "location_type", "locationType") == "ONLINE"
    location = None if online else _get(meeting, "location")
    meeting_url = _get(meeting, "meeting_url", "meetingUrl") if online else None
    if app_url is None:
        mid = _get(meeting, "id")
        if mid:
            from .. import config
            app_url = f"{config.app_public_url()}/facilitator/meetings/{mid}"
    if organizer is None:
        org = next((p for p in participants if _get(p, "role") == "ORGANIZER"), None)
        if org is not None and _get(org, "email"):
            organizer = {"name": _get(org, "name") or _get(org, "email"), "email": _get(org, "email")}

    description = "\n\n".join(x for x in (_get(meeting, "description"),
                                          f"Join: {meeting_url}" if meeting_url else None,
                                          f"Details: {app_url}" if app_url else None) if x)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Facilitator//Meetings//EN", f"METHOD:{method}",
             "CALSCALE:GREGORIAN", "BEGIN:VEVENT",
             f"UID:{_get(meeting, 'ics_uid', 'icsUid')}",
             f"SEQUENCE:{int(_get(meeting, 'sequence', default=0) or 0)}",
             f"DTSTAMP:{_utc(now or datetime.now(timezone.utc))}",
             f"DTSTART:{_utc(_get(meeting, 'start_at', 'startAt'))}",
             f"DTEND:{_utc(_get(meeting, 'end_at', 'endAt'))}",
             f"SUMMARY:{escape_text(_get(meeting, 'title') or '')}"]
    if description:
        lines.append(f"DESCRIPTION:{escape_text(description)}")
    where = location or meeting_url
    if where:
        lines.append(f"LOCATION:{escape_text(where)}")
    if meeting_url:
        lines.append(f"URL;VALUE=URI:{meeting_url}")
    lines.append("STATUS:CANCELLED" if method == "CANCEL" else "STATUS:CONFIRMED")
    if organizer and organizer.get("email"):
        lines.append(f"ORGANIZER;CN={_param(organizer.get('name') or organizer['email'])}:mailto:{organizer['email']}")
    for p in participants:
        email = _get(p, "email")
        if not email or _get(p, "role") == "ORGANIZER":
            continue
        role = "OPT-PARTICIPANT" if _get(p, "role") == "OPTIONAL" else "REQ-PARTICIPANT"
        status = _PARTSTAT.get(_get(p, "invite_status", "inviteStatus") or "PENDING", "NEEDS-ACTION")
        rsvp = "TRUE" if method == "REQUEST" else "FALSE"
        lines.append(f"ATTENDEE;ROLE={role};PARTSTAT={status};RSVP={rsvp};"
                     f"CN={_param(_get(p, 'name') or email)}:mailto:{email}")
    if method != "CANCEL":
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-PT15M",
                  f"DESCRIPTION:{escape_text(_get(meeting, 'title') or 'Meeting')}", "END:VALARM"]
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(fold(line) for line in lines) + "\r\n"


def ics_filename(title: str) -> str:
    """Download filename like the TS service: lower-case slug, max 60 chars, "meeting" fallback."""
    import re
    slug = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")[:60] or "meeting"
    return f"{slug}.ics"
