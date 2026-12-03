"""Dashboard (TS meetings/calendar.service.ts dashboard()): today, upcoming, needs-outcome and week KPIs in
the caller's timezone (CRM user timezone, else the company's, else UTC)."""
from datetime import timedelta

from sqlalchemy import and_, func, or_
from sqlmodel import select

from ..models import FacMeeting
from .calendar import start_of_zoned_day, zoned_week_range
from .meetings import editable_clause, mine_clause, visible_meetings
from .meetings_mapper import iso, list_items
from .meetings_schemas import DashboardQuery
from ..db import utcnow

DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
LIST_LIMIT = 10
NO_OUTCOME_LOOKBACK_DAYS = 30


def dashboard(session, p, query: DashboardQuery) -> dict:
    now = utcnow()
    tz = p.timezone or "UTC"
    today_start = start_of_zoned_day(now, tz)
    tomorrow_start = start_of_zoned_day(today_start + DAY + HOUR, tz)
    horizon = start_of_zoned_day(tomorrow_start + 7 * DAY + HOUR, tz)
    week_start, week_end = zoned_week_range(now, tz)

    visible = [visible_meetings(p).whereclause]
    if query.scope == "mine":
        visible.append(mine_clause(p.user_id))

    def where(*extra):
        return and_(*visible, *extra)

    def rows(cond, order, limit):
        return session.exec(select(FacMeeting).where(cond).order_by(*order).limit(limit)).all()

    def count(cond) -> int:
        return int(session.exec(select(func.count(FacMeeting.id)).where(cond)).one())

    asc = (FacMeeting.start_at.asc(), FacMeeting.id.asc())
    desc = (FacMeeting.start_at.desc(), FacMeeting.id.desc())
    needs_where = where(editable_clause(p), or_(
        and_(FacMeeting.status == "SCHEDULED", FacMeeting.end_at < now),
        and_(FacMeeting.status == "COMPLETED", FacMeeting.outcome.is_(None),
             FacMeeting.completed_at >= now - NO_OUTCOME_LOOKBACK_DAYS * DAY)))
    upcoming_where = where(FacMeeting.status == "SCHEDULED", FacMeeting.start_at >= tomorrow_start,
                           FacMeeting.start_at < horizon)
    week_where = where(FacMeeting.start_at >= week_start, FacMeeting.start_at < week_end)

    today = rows(where(FacMeeting.start_at < tomorrow_start, FacMeeting.end_at > today_start,
                       FacMeeting.status != "CANCELLED"), asc, 50)
    upcoming = rows(upcoming_where, asc, LIST_LIMIT)
    needs = rows(needs_where, desc, LIST_LIMIT)
    groups = dict(session.exec(select(FacMeeting.status, func.count(FacMeeting.id)).where(week_where)
                               .group_by(FacMeeting.status)).all())
    week_overdue = count(and_(week_where, FacMeeting.status == "SCHEDULED", FacMeeting.end_at < now))

    scheduled = int(groups.get("SCHEDULED", 0))
    completed = int(groups.get("COMPLETED", 0))
    cancelled = int(groups.get("CANCELLED", 0))
    finished = completed + cancelled + week_overdue
    needs_items = list_items(session, needs)
    for item, m in zip(needs_items, needs):
        item["reason"] = "NOT_CLOSED" if m.status == "SCHEDULED" else "NO_OUTCOME"
    return {
        "timezone": tz,
        "scope": query.scope,
        "generatedAt": iso(now),
        "today": list_items(session, today),
        "upcoming": list_items(session, upcoming),
        "upcomingCount": count(upcoming_where),
        "needsOutcome": needs_items,
        "needsOutcomeCount": count(needs_where),
        "week": {"from": iso(week_start), "to": iso(week_end), "total": scheduled + completed + cancelled,
                 "scheduled": scheduled, "completed": completed, "cancelled": cancelled,
                 "completionRate": int(completed * 100 / finished + 0.5) if finished else None},
        "followUps": {"enabled": False, "open": 0, "overdue": 0},
    }
