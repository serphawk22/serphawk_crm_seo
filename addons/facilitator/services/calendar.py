"""
Calendar feed (TS meetings/calendar.service.ts calendar()) and the zoned-time helpers of
packages/shared/src/time.ts used by the calendar and the dashboard.
"""
from datetime import date, datetime, time, timedelta, timezone
from typing import Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import false
from sqlmodel import select

from ..models import FacMeeting
from ..permissions import can_edit_meeting
from .meetings import company_clause, mine_clause, search_clause, visible_meetings
from .meetings_mapper import iso, list_context
from .meetings_schemas import CALENDAR_MAX_EVENTS, CalendarQuery

DAY = timedelta(days=1)


# ───────────────────────── zoned time ─────────────────────────

def _zone(tz: str):
    try:
        return ZoneInfo(tz)
    except Exception:
        return timezone.utc


def local_date(instant: datetime, tz: str) -> date:
    return instant.astimezone(_zone(tz)).date()


def zoned_midnight(day: date, tz: str) -> datetime:
    """UTC instant of local midnight starting ``day`` (a nonexistent midnight resolves forward)."""
    local = datetime.combine(day, time(0, 0), tzinfo=_zone(tz))
    utc = local.astimezone(timezone.utc)
    # a wall time inside a DST gap: astimezone() round-trip lands after the gap, which is the TS behaviour
    return utc


def start_of_zoned_day(instant: datetime, tz: str) -> datetime:
    return zoned_midnight(local_date(instant, tz), tz)


def zoned_week_range(instant: datetime, tz: str) -> Tuple[datetime, datetime]:
    """[Monday 00:00, next Monday 00:00) of the local week containing ``instant``, as UTC instants."""
    today = local_date(instant, tz)
    monday = today - timedelta(days=today.isoweekday() - 1)
    return zoned_midnight(monday, tz), zoned_midnight(monday + timedelta(days=7), tz)


# ───────────────────────── calendar ─────────────────────────

def calendar(session, p, query: CalendarQuery) -> dict:
    stmt = visible_meetings(p).where(
        # overlap test, so boundary-spanning meetings still show; meetings last at most 24 h
        FacMeeting.start_at < query.to, FacMeeting.start_at > query.from_ - DAY, FacMeeting.end_at > query.from_)
    if query.status:
        stmt = stmt.where(FacMeeting.status.in_(query.status))
    if query.ownerId:
        stmt = stmt.where(FacMeeting.owner_user_id == query.ownerId)
    if query.teamId:
        stmt = stmt.where(false())      # the CRM has no teams
    if query.companyId:
        stmt = stmt.where(company_clause(query.companyId))
    if query.mine:
        stmt = stmt.where(mine_clause(p.user_id))
    if query.q:
        stmt = stmt.where(search_clause(query.q))
    rows = session.exec(stmt.order_by(FacMeeting.start_at.asc(), FacMeeting.id.asc())
                        .limit(CALENDAR_MAX_EVENTS + 1)).all()
    page = rows[:CALENDAR_MAX_EVENTS]
    users, by_meeting, names, counts = list_context(session, page)
    events = []
    for m in page:
        owner = users.get(m.owner_user_id) or {}
        events.append({
            "id": m.id, "title": m.title, "status": m.status, "startAt": iso(m.start_at), "endAt": iso(m.end_at),
            "durationMin": m.duration_min, "timezone": m.timezone, "locationType": m.location_type,
            "location": m.location, "platform": m.platform, "meetingUrl": m.meeting_url,
            "owner": {"id": str(m.owner_user_id), "name": owner.get("name") or f"User #{m.owner_user_id}"},
            "companies": [(names.get(ref) or {}).get("name", ref) for ref in
                          (f"client:{r.client_id}" if r.client_id else f"lead:{r.lead_id}"
                           for r in by_meeting.get(m.id, []))],
            "participantCount": int(counts.get(m.id, 0)),
            "version": m.version,
            "canEdit": m.status == "SCHEDULED" and can_edit_meeting(p, m),
        })
    return {"events": events, "truncated": len(rows) > CALENDAR_MAX_EVENTS}
