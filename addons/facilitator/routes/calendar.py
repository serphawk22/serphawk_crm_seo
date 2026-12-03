"""Calendar feed: GET /meetings/calendar (TS routes/meetings.ts -> CalendarService.calendar).

The endpoint function lives here; routes/meetings.py registers it on its router BEFORE
``/meetings/{meeting_id}`` so the static path segment wins (FastAPI matches routes in order)."""
from fastapi import Depends, Request

from ..context import Principal, current_principal
from ..db import get_fac_session
from ..errors import FacError
from ..permissions import can_read_settings
from ..services import calendar as service
from ..services.meetings_schemas import CalendarQuery, fail, parse_query
from .base import fac_router

router = fac_router()


def get_calendar(request: Request, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    if not can_read_settings(p):
        raise FacError.forbidden()
    query = parse_query(CalendarQuery, request.query_params)
    issues = query.range_issues()
    if issues:
        fail(issues)
    return service.calendar(session, p, query)
