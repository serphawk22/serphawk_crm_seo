"""Meeting participants (TS routes/meetings.ts): list / add / remove participants, the signed-in user's
in-app RSVP and "resend invite". Emails are sent by the notifications area, which subscribes to the
participant.* events published by services/meetings.py."""
from typing import Any

from fastapi import Body, Depends, Request
from fastapi.responses import JSONResponse

from ..context import Principal, current_principal, request_meta
from ..db import get_fac_session
from ..services import meetings as service
from ..services.meetings_schemas import ParticipantInput, RsvpInput, parse_body, require_uuid
from .base import fac_router

router = fac_router()


@router.get("/meetings/{meeting_id}/participants")
def list_participants(meeting_id: str, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    require_uuid(meeting_id)
    return service.list_participants(session, p, meeting_id)


@router.post("/meetings/{meeting_id}/participants", status_code=201)
def add_participant(meeting_id: str, request: Request, body: Any = Body(None),
                    p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    require_uuid(meeting_id)
    return service.add_participant(session, p, meeting_id, parse_body(ParticipantInput, body), request_meta(request))


@router.delete("/meetings/{meeting_id}/participants/{participant_id}")
def remove_participant(meeting_id: str, participant_id: str, request: Request,
                       p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    require_uuid(meeting_id, participant_id)
    return service.remove_participant(session, p, meeting_id, participant_id, request_meta(request))


@router.post("/meetings/{meeting_id}/participants/{participant_id}/resend-invite", status_code=202)
def resend_invite(meeting_id: str, participant_id: str, request: Request,
                  p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    require_uuid(meeting_id, participant_id)
    service.resend_invite(session, p, meeting_id, participant_id, request_meta(request))
    return JSONResponse(status_code=202, content={"queued": True})


@router.post("/meetings/{meeting_id}/participants/{participant_id}/revoke-invite", status_code=202)
def revoke_invite(meeting_id: str, participant_id: str, request: Request,
                  p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    require_uuid(meeting_id, participant_id)
    service.revoke_invite(session, p, meeting_id, participant_id, request_meta(request))
    return JSONResponse(status_code=202, content={"revoked": True})


@router.post("/meetings/{meeting_id}/rsvp")
def rsvp(meeting_id: str, request: Request, body: Any = Body(None), p: Principal = Depends(current_principal),
         session=Depends(get_fac_session)):
    require_uuid(meeting_id)
    data = parse_body(RsvpInput, body)
    return service.respond(session, p, meeting_id, data.response, request_meta(request))
