"""Meetings CRUD and lifecycle (TS routes/meetings.ts): /meetings, /meetings/{id}, complete / cancel /
reinstate / outcome, ICS download. ``GET /meetings/calendar`` (routes/calendar.py) is registered here first
so the static segment wins over ``/meetings/{id}``."""
from typing import Any

from fastapi import Body, Depends, Request, Response

from ..context import Principal, current_principal, request_meta
from ..db import get_fac_session
from ..errors import FacError
from ..permissions import can_read_settings
from ..services import meetings as service
from ..services.meetings_schemas import (CancelMeetingInput, CompleteMeetingInput, CreateMeetingInput,
                                         MeetingListQuery, UpdateMeetingInput, UpdateOutcomeInput, VersionInput,
                                         parse_body, parse_query, require_uuid)
from . import calendar as calendar_routes
from .base import fac_router

router = fac_router()

# static segment before /meetings/{meeting_id}
router.add_api_route("/meetings/calendar", calendar_routes.get_calendar, methods=["GET"])


def _can_read(p: Principal) -> None:
    if not can_read_settings(p):     # every Facilitator role can read meetings (CASL read Meeting)
        raise FacError.forbidden()


@router.get("/meetings")
def list_meetings(request: Request, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    _can_read(p)
    return service.list_meetings(session, p, parse_query(MeetingListQuery, request.query_params))


@router.post("/meetings", status_code=201)
def create_meeting(request: Request, body: Any = Body(None), p: Principal = Depends(current_principal),
                   session=Depends(get_fac_session)):
    return service.create_meeting(session, p, parse_body(CreateMeetingInput, body), request_meta(request))


@router.get("/meetings/{meeting_id}")
def get_meeting(meeting_id: str, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    require_uuid(meeting_id)
    return service.get_meeting(session, p, meeting_id)


@router.patch("/meetings/{meeting_id}")
def update_meeting(meeting_id: str, request: Request, body: Any = Body(None),
                   p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    require_uuid(meeting_id)
    return service.update_meeting(session, p, meeting_id, parse_body(UpdateMeetingInput, body), request_meta(request))


@router.delete("/meetings/{meeting_id}", status_code=204)
def delete_meeting(meeting_id: str, request: Request, p: Principal = Depends(current_principal),
                   session=Depends(get_fac_session)):
    require_uuid(meeting_id)
    service.delete_meeting(session, p, meeting_id, request_meta(request))
    return Response(status_code=204)


@router.post("/meetings/{meeting_id}/complete")
def complete_meeting(meeting_id: str, request: Request, body: Any = Body(None),
                     p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    require_uuid(meeting_id)
    return service.complete_meeting(session, p, meeting_id, parse_body(CompleteMeetingInput, body),
                                    request_meta(request))


@router.post("/meetings/{meeting_id}/cancel")
def cancel_meeting(meeting_id: str, request: Request, body: Any = Body(None),
                   p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    require_uuid(meeting_id)
    return service.cancel_meeting(session, p, meeting_id, parse_body(CancelMeetingInput, body), request_meta(request))


@router.post("/meetings/{meeting_id}/reinstate")
def reinstate_meeting(meeting_id: str, request: Request, body: Any = Body(None),
                      p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    require_uuid(meeting_id)
    data = parse_body(VersionInput, body)
    return service.reinstate_meeting(session, p, meeting_id, data.version, request_meta(request))


@router.patch("/meetings/{meeting_id}/outcome")
def update_outcome(meeting_id: str, request: Request, body: Any = Body(None),
                   p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    require_uuid(meeting_id)
    return service.update_outcome(session, p, meeting_id, parse_body(UpdateOutcomeInput, body), request_meta(request))


@router.get("/meetings/{meeting_id}/ics")
def download_ics(meeting_id: str, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    require_uuid(meeting_id)
    filename, content = service.meeting_ics(session, p, meeting_id)
    return Response(content=content, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
