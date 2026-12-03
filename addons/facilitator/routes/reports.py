"""Reports, CSV/XLSX exports and customer timelines (phase 5) - TS routes/reports.ts:

  GET /reports/summary | /reports/trend | /reports/by-employee | /reports/by-customer | /reports/follow-ups
  GET /reports/{name}/export?format=csv|xlsx      file download, or 202 {queued, rows, message} (> 5000 rows)
  GET /companies/{id}/timeline   (id = client:N | lead:N)
  GET /contacts/{id}/timeline    (id = CRM contact id)
"""
import hashlib
import os

from fastapi import Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from ..context import Principal, current_principal, request_meta
from ..db import get_fac_session
from ..errors import FacError
from ..permissions import can_read_reports
from ..services import exports as X
from ..services import reports as R
from ..services import reports_timeline as T
from .base import fac_router
from .rsvp import get_client_ip

router = fac_router()


def _report_query(request: Request, p: Principal) -> R.ReportQuery:
    if not can_read_reports(p):
        raise FacError.forbidden()
    return R.parse_report_query(request.query_params)


@router.get("/reports/summary")
def report_summary(request: Request, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return R.summary(session, _report_query(request, p), p)


@router.get("/reports/trend")
def report_trend(request: Request, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return R.trend(session, _report_query(request, p), p)


@router.get("/reports/by-employee")
def report_by_employee(request: Request, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return {"rows": R.by_employee(session, _report_query(request, p), p)}


@router.get("/reports/by-customer")
def report_by_customer(request: Request, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return {"rows": R.by_customer(session, _report_query(request, p), p)}


@router.get("/reports/follow-ups")
def report_follow_ups(request: Request, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return R.follow_ups(session, _report_query(request, p), p)


@router.get("/reports/{name}/export")
def report_export(name: str, request: Request, p: Principal = Depends(current_principal),
                  session=Depends(get_fac_session)):
    q = _report_query(request, p)
    fmt = request.query_params.get("format") or "csv"
    if fmt not in X.FORMATS:
        raise FacError.bad_request("Validation failed", [{"path": "format", "message": "Invalid option: expected one of csv|xlsx"}])
    if name not in R.REPORT_NAMES:
        raise FacError.not_found("Report")
    result = X.export(session, name, fmt, q, p, meta=request_meta(request))
    if "queued_rows" in result:
        return JSONResponse(status_code=202, content={
            "queued": True, "rows": result["queued_rows"],
            "message": "This export is large. We'll email you a download link shortly."})
    f = result["file"]
    return Response(content=f.body, status_code=200, media_type=f.content_type,
                    headers={"Content-Disposition": f'attachment; filename="{f.filename}"'})


@router.get("/companies/{company_id}/timeline")
def company_timeline(company_id: str, request: Request, p: Principal = Depends(current_principal),
                     session=Depends(get_fac_session)):
    ref = T.parse_customer("company", company_id)
    before, limit = T.parse_timeline_query(request.query_params)
    return T.timeline(session, ref, before, limit, p)


@router.get("/contacts/{contact_id}/timeline")
def contact_timeline(contact_id: str, request: Request, p: Principal = Depends(current_principal),
                     session=Depends(get_fac_session)):
    ref = T.parse_customer("contact", contact_id)
    before, limit = T.parse_timeline_query(request.query_params)
    return T.timeline(session, ref, before, limit, p)


@router.get("/public/exports/{token}")
async def public_export_download(token: str, request: Request):
    """7-day capability download endpoint: validates token hash & mints a 5-min signed storage redirect."""
    from modules import ratelimit
    ip = get_client_ip(request)
    window = int(os.getenv("FAC_EXPORT_RATE_WINDOW", "60"))
    ip_limit = int(os.getenv("FAC_EXPORT_IP_RATE_LIMIT", "30"))
    tok_limit = int(os.getenv("FAC_EXPORT_TOKEN_RATE_LIMIT", "10"))
    tok_prefix = hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]
    ratelimit.hit(f"fac-export-ip:{ip}", ip_limit, window, "Too many download attempts. Please try again later.")
    ratelimit.hit(f"fac-export-tok:{tok_prefix}", tok_limit, window, "Too many download attempts for this export.")
    signed_url = await run_in_threadpool(X.resolve_export_download, token)
    return RedirectResponse(
        url=signed_url,
        status_code=302,
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Robots-Tag": "noindex, nofollow",
        },
    )
