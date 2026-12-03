"""Notification preferences and the per-meeting delivery log (TS routes/notifications.ts, NotificationsController).

  GET /me/notification-preferences        [{type, email}] for every NotificationType (default on)
  PUT /me/notification-preferences        {prefs: [{type, email}]} -> the full list
  GET /meetings/{id}/notifications        NotificationLogDto[] (editors of the meeting only)
"""
from typing import List, Literal

from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import select

from ..context import Principal, current_principal, request_meta
from ..db import get_fac_session
from ..errors import FacError
from ..models import NOTIFICATION_TYPES, FacMeeting, FacParticipant
from ..permissions import can_edit_meeting, can_read_meeting
from ..services import notifications as service
from .base import fac_router

router = fac_router()


class PrefIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    type: Literal[NOTIFICATION_TYPES]  # type: ignore[valid-type]
    email: bool = Field(strict=True)


class UpdatePrefsIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    prefs: List[PrefIn] = Field(min_length=1, max_length=len(NOTIFICATION_TYPES))


@router.get("/me/notification-preferences")
def get_preferences(p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.get_prefs(session, p.user_id)


@router.put("/me/notification-preferences")
def put_preferences(body: UpdatePrefsIn, request: Request, p: Principal = Depends(current_principal),
                    session=Depends(get_fac_session)):
    return service.update_prefs(session, p.user_id, [x.model_dump() for x in body.prefs], actor=p,
                                meta=request_meta(request))


@router.get("/meetings/{meeting_id}/notifications")
def meeting_notifications(meeting_id: str, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    m = session.exec(select(FacMeeting).where(FacMeeting.id == meeting_id, FacMeeting.deleted_at == None)).first()  # noqa: E711
    if m is None:
        raise FacError.not_found("Meeting")
    attendees = session.exec(select(FacParticipant.user_id).where(FacParticipant.meeting_id == m.id,
                                                                  FacParticipant.user_id != None)).all()  # noqa: E711
    if not can_read_meeting(p, m, [u for u in attendees if u is not None]):
        raise FacError.not_found("Meeting")
    if not can_edit_meeting(p, m):
        raise FacError.forbidden()
    return service.delivery_log(session, m.id)
