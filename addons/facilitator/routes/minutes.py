"""Notes, minutes items and action items of a meeting (port of the TS routes/minutes.ts, MinutesController):

  GET    /meetings/{id}/notes                         MeetingNotesDto
  PUT    /meetings/{id}/notes                         save (optimistic version; VERSION_CONFLICT 409)
  GET    /meetings/{id}/minutes                       MinutesDto (points, decisions, action items, outcome)
  POST   /meetings/{id}/minutes-items                 201 MinutesItemDto
  PUT    /meetings/{id}/minutes-items/order           MinutesItemDto[]
  PATCH  /meetings/{id}/minutes-items/{itemId}        MinutesItemDto
  DELETE /meetings/{id}/minutes-items/{itemId}        204
  POST   /meetings/{id}/action-items                  201 ActionItemDto
  PUT    /meetings/{id}/action-items/order            ActionItemDto[]
  POST   /meetings/{id}/action-items/convert          201 {created: TaskDto[], skipped: string[]}
  PATCH  /meetings/{id}/action-items/{itemId}         ActionItemDto
  DELETE /meetings/{id}/action-items/{itemId}         204
  POST   /meetings/{id}/action-items/{itemId}/convert 201 TaskDto
"""
from fastapi import Depends, Request, Response

from ..context import Principal, current_principal, request_meta
from ..db import get_fac_session
from ..services import minutes as service
from ..services import tasks as tasks_service
from .base import fac_router

router = fac_router()

BASE = "/meetings/{meeting_id}"


@router.get(BASE + "/notes")
def get_notes(meeting_id: str, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.get_notes(session, meeting_id, p)


@router.put(BASE + "/notes")
def save_notes(meeting_id: str, body: service.SaveNotesInput, request: Request,
               p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.save_notes(session, meeting_id, body, p, meta=request_meta(request))


@router.get(BASE + "/minutes")
def get_minutes(meeting_id: str, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.get_minutes(session, meeting_id, p)


@router.post(BASE + "/minutes-items", status_code=201)
def add_minutes_item(meeting_id: str, body: service.CreateMinutesItemInput, request: Request,
                     p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.add_item(session, meeting_id, body, p, meta=request_meta(request))


@router.put(BASE + "/minutes-items/order")
def reorder_minutes_items(meeting_id: str, body: service.ReorderMinutesInput, request: Request,
                          p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.reorder_items(session, meeting_id, body.type, body.ids, p, meta=request_meta(request))


@router.patch(BASE + "/minutes-items/{item_id}")
def update_minutes_item(meeting_id: str, item_id: str, body: service.UpdateMinutesItemInput, request: Request,
                        p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.update_item(session, meeting_id, item_id, body.text, p, meta=request_meta(request))


@router.delete(BASE + "/minutes-items/{item_id}", status_code=204)
def remove_minutes_item(meeting_id: str, item_id: str, request: Request,
                        p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    service.remove_item(session, meeting_id, item_id, p, meta=request_meta(request))
    return Response(status_code=204)


@router.post(BASE + "/action-items", status_code=201)
def add_action_item(meeting_id: str, body: service.CreateActionItemInput, request: Request,
                    p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.add_action_item(session, meeting_id, body, p, meta=request_meta(request))


@router.put(BASE + "/action-items/order")
def reorder_action_items(meeting_id: str, body: service.ReorderInput, request: Request,
                         p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.reorder_action_items(session, meeting_id, body.ids, p, meta=request_meta(request))


@router.post(BASE + "/action-items/convert", status_code=201)
def bulk_convert_action_items(meeting_id: str, body: tasks_service.BulkConvertInput, request: Request,
                              p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return tasks_service.bulk_convert(session, meeting_id, body, p, meta=request_meta(request))


@router.patch(BASE + "/action-items/{item_id}")
def update_action_item(meeting_id: str, item_id: str, body: service.UpdateActionItemInput, request: Request,
                       p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.update_action_item(session, meeting_id, item_id, body, p, meta=request_meta(request))


@router.delete(BASE + "/action-items/{item_id}", status_code=204)
def remove_action_item(meeting_id: str, item_id: str, request: Request,
                       p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    service.remove_action_item(session, meeting_id, item_id, p, meta=request_meta(request))
    return Response(status_code=204)


@router.post(BASE + "/action-items/{item_id}/convert", status_code=201)
def convert_action_item(meeting_id: str, item_id: str, request: Request,
                        body: tasks_service.ConvertActionItemInput = None,
                        p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    body = body or tasks_service.ConvertActionItemInput()
    return tasks_service.convert(session, meeting_id, item_id, body, p, meta=request_meta(request))
