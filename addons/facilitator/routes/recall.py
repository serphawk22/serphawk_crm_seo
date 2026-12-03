"""Recall.ai meeting-bot endpoints and public webhook receiver.

Authenticated endpoints (require facilitator + facilitator_recall + meeting edit permission):
  GET    /meetings/{meeting_id}/ai/bot
  POST   /meetings/{meeting_id}/ai/bot
  DELETE /meetings/{meeting_id}/ai/bot
  POST   /meetings/{meeting_id}/ai/bot/cancel

Public webhook endpoint (no CRM auth; Svix/Standard Webhooks HMAC-SHA256 verified):
  POST   /public/webhooks/recall
"""
from typing import Optional

from fastapi import Body, Depends, Request
from starlette.concurrency import run_in_threadpool

from ..context import Principal, current_principal, request_meta
from ..db import get_fac_session
from ..services import ai_jobs  # noqa: F401  (ensures Recall & AI job handlers are registered)
from ..services import recall as service
from .base import fac_router

router = fac_router()
BASE = "/meetings/{meeting_id}/ai/bot"


@router.get(BASE)
def get_recall_bot(
    meeting_id: str,
    p: Principal = Depends(current_principal),
    session=Depends(get_fac_session),
):
    return service.get_bot_status(session, meeting_id, p)


@router.post(BASE, status_code=201)
def launch_recall_bot(
    meeting_id: str,
    request: Request,
    body: Optional[service.LaunchBotInput] = Body(default=None),
    p: Principal = Depends(current_principal),
    session=Depends(get_fac_session),
):
    return service.launch_bot(session, meeting_id, p, body=body, meta=request_meta(request))


@router.delete(BASE, status_code=200)
def delete_recall_bot(
    meeting_id: str,
    request: Request,
    p: Principal = Depends(current_principal),
    session=Depends(get_fac_session),
):
    return service.cancel_bot(session, meeting_id, p, meta=request_meta(request))


@router.post(BASE + "/cancel", status_code=200)
def cancel_recall_bot(
    meeting_id: str,
    request: Request,
    p: Principal = Depends(current_principal),
    session=Depends(get_fac_session),
):
    return service.cancel_bot(session, meeting_id, p, meta=request_meta(request))


@router.post("/public/webhooks/recall", status_code=200)
async def recall_webhook(request: Request):
    from modules import ratelimit
    from .rsvp import get_client_ip

    ratelimit.hit(f"fac:recall-wh:{get_client_ip(request)}", 120, 60)
    raw_body = await request.body()
    headers = dict(request.headers)
    return await run_in_threadpool(service.handle_webhook, raw_body, headers)
