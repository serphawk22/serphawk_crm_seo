"""Public RSVP endpoints: /public/rsvp/{token} - no CRM login, token-authenticated (TS PublicRsvpController).

Guests open ``<CRM frontend>/api/backend/facilitator/api/v1/public/rsvp/<token>`` (the link in invitation
emails); the CRM's Next.js proxy signs the call and passes HTML and form posts through.

  GET  /public/rsvp/{token}        JSON PublicRsvpDto (SDK, Accept: application/json) or the HTML page when
                                   the browser asks for text/html (?response=accept|decline only preselects)
  GET  /public/rsvp/{token}/page   always the HTML page
  POST /public/rsvp/{token}        JSON {response} -> PublicRsvpDto; form response=ACCEPTED|DECLINED -> HTML
  POST /public/rsvp/{token}/page   form post -> HTML
Answers are only ever recorded on POST.
"""
import json
import os
from typing import Optional
from urllib.parse import parse_qs

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from ..emails.templates_rsvp import page_html
from ..errors import FacError
from ..services import rsvp as service
from .base import fac_router

router = fac_router()

_HTML_HEADERS = {
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


def get_client_ip(request: Request) -> str:
    raw = (request.headers.get("x-company-ip") or "").strip()
    if raw and raw != "unknown":
        try:
            import ipaddress
            ipaddress.ip_address(raw)
            return raw
        except ValueError:
            pass
    return request.client.host if request.client and request.client.host else "unknown"


def _check_rate_limit(request: Request, token: Optional[str] = None, is_post: bool = False) -> None:
    from modules import ratelimit
    ip = get_client_ip(request)
    window = int(os.getenv("FAC_RSVP_RATE_WINDOW", "60"))
    if is_post:
        post_ip_limit = int(os.getenv("FAC_RSVP_POST_RATE_LIMIT", "10"))
        ratelimit.hit(f"fac-rsvp-post-ip:{ip}", post_ip_limit, window, "Too many submission attempts. Please try again later.")
        if token:
            token_limit = int(os.getenv("FAC_RSVP_TOKEN_RATE_LIMIT", "5"))
            ratelimit.hit(f"fac-rsvp-post-tok:{token}", token_limit, window, "Too many submissions for this invitation. Please try again later.")
    else:
        get_ip_limit = int(os.getenv("FAC_RSVP_GET_RATE_LIMIT", "60"))
        ratelimit.hit(f"fac-rsvp-get-ip:{ip}", get_ip_limit, window, "Too many views. Please try again later.")


def _wants_html(request: Request) -> bool:
    if (request.query_params.get("format") or "").lower() == "html":
        return True
    accept = (request.headers.get("accept") or "").lower()
    if "text/html" not in accept:
        return False
    json_at = accept.find("application/json")
    return json_at < 0 or accept.find("text/html") < json_at


def _html(dto: Optional[dict], status: int = 200, headers: Optional[dict] = None, **kw) -> HTMLResponse:
    h = dict(_HTML_HEADERS)
    if headers:
        h.update(headers)
    return HTMLResponse(page_html(dto, **kw), status_code=status, headers=h)


async def _page(token: str, preselect: Optional[str]) -> HTMLResponse:
    try:
        dto = await run_in_threadpool(service.view, token)
    except FacError as exc:
        if exc.status == 404:
            return _html(None, 404, error="This invitation link is not valid.")
        raise
    return _html(dto, preselect=service.normalize_response(preselect))


async def _respond_form(request: Request, token: str) -> HTMLResponse:
    _check_rate_limit(request, token=token, is_post=True)
    raw = (await request.body()).decode("utf-8", errors="replace")
    response = service.normalize_response((parse_qs(raw).get("response") or [None])[0])
    if response is None:
        dto = await run_in_threadpool(service.view, token) if service.looks_valid(token) else None
        return _html(dto, 400, error="Choose Accept or Decline.")
    try:
        dto = await run_in_threadpool(service.respond, token, response)
    except FacError as exc:
        if exc.status == 404:
            return _html(None, 404, error="This invitation link is not valid.")
        if exc.status == 410:
            return _html(await run_in_threadpool(service.view, token), 410)
        raise
    msg = "Thanks — you accepted. See you there!" if response == "ACCEPTED" else "Thanks — you declined. The organizer has been told."
    return _html(dto, message=msg)


@router.get("/public/rsvp/{token}")
async def public_rsvp(token: str, request: Request):
    try:
        _check_rate_limit(request, token=token, is_post=False)
    except HTTPException as exc:
        if exc.status_code == 429 and _wants_html(request):
            return _html(None, 429, headers=exc.headers, error="Too many attempts. Please try again later.")
        raise
    if _wants_html(request):
        return await _page(token, request.query_params.get("response"))
    return JSONResponse(await run_in_threadpool(service.view, token))


@router.get("/public/rsvp/{token}/page")
async def public_rsvp_page(token: str, request: Request):
    try:
        _check_rate_limit(request, token=token, is_post=False)
    except HTTPException as exc:
        if exc.status_code == 429:
            return _html(None, 429, headers=exc.headers, error="Too many attempts. Please try again later.")
        raise
    return await _page(token, request.query_params.get("response"))


@router.post("/public/rsvp/{token}")
async def public_rsvp_respond(token: str, request: Request):
    ctype = (request.headers.get("content-type") or "").lower()
    if "application/x-www-form-urlencoded" in ctype:
        try:
            return await _respond_form(request, token)
        except HTTPException as exc:
            if exc.status_code == 429:
                return _html(None, 429, headers=exc.headers, error="Too many submission attempts. Please try again later.")
            raise
    _check_rate_limit(request, token=token, is_post=True)
    raw = await request.body()
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise FacError.bad_request("Validation failed", [{"path": "", "message": "Invalid JSON body"}])
    value = body.get("response") if isinstance(body, dict) else None
    if value not in service.RESPONSES:
        raise FacError.bad_request("Validation failed",
                                   [{"path": "response", "message": "Invalid option: expected one of \"ACCEPTED\"|\"DECLINED\""}])
    return JSONResponse(await run_in_threadpool(service.respond, token, value))


@router.post("/public/rsvp/{token}/page")
async def public_rsvp_respond_page(token: str, request: Request):
    try:
        return await _respond_form(request, token)
    except HTTPException as exc:
        if exc.status_code == 429:
            return _html(None, 429, headers=exc.headers, error="Too many submission attempts. Please try again later.")
        raise
