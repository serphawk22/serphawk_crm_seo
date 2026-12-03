"""
CSV / XLSX report exports (TS server/reports/report-export.ts + exports.service.ts).

  * Same tables, headers and filenames as the TS app: ``facilitator-<report>-<from:10>-to-<to:10>.csv|xlsx``.
  * ``safe_cell``: strings starting with = + - @ TAB CR are prefixed with ' (CSV/formula injection guard).
  * CSV: UTF-8 with BOM, CRLF lines, RFC-4180 quoting. XLSX (openpyxl): one sheet named after the report,
    bold frozen header row.
  * More than EXPORT_SYNC_MAX_ROWS (5000) rows: answered 202 and built by the background job
    ``reports.export`` (fac_jobs) - it rebuilds the requester's permissions, stores the file in S3
    (storage.py) under ``exports/<tenant>/<uuid>/<filename>``, presigns a 7-day link and publishes
    ``{'type': 'export.ready', user_id, export_id, report_name, url, rows, ...}`` (events.py); the
    notifications area (services/notifications.py) subscribes and emails EXPORT_READY. When nothing is
    subscribed to ``export.ready`` the job sends a plain EXPORT_READY email itself (fake/Mailpit/live mailer).
  * Audit: ``report.exported`` / ``report.export_queued`` on entity ``Report`` (id = tenant id), metadata
    only (report, format, rows, range).
"""
import hashlib
import html
import io
import logging
import re
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Union

from sqlmodel import select

from .. import audit, config, directory, events, storage
from ..context import Principal, feature_enabled
from ..db import session_scope, system_context, utcnow
from ..errors import ErrorCode, FacError
from ..jobs import PermanentJobError, enqueue, register
from ..models import FacExportLink
from ..permissions import can_read_reports, map_crm_role
from . import reports as R

log = logging.getLogger("facilitator.exports")

EXPORT_SYNC_MAX_ROWS = 5000
LINK_TTL_SEC = 7 * 24 * 3600
DOWNLOAD_URL_TTL_SEC = 300
JOB_TYPE = "reports.export"
CSV_TYPE = "text/csv; charset=utf-8"
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FORMATS = ("csv", "xlsx")

TITLES = {"summary": "Summary", "trend": "Trend", "by-employee": "By employee", "by-customer": "By customer",
          "follow-ups": "Follow-ups"}

Cell = Union[str, int, float, None]


@dataclass
class Column:
    key: str
    header: str
    width: Optional[int] = None


@dataclass
class ExportTable:
    title: str
    columns: List[Column]
    rows: List[Dict[str, Cell]] = field(default_factory=list)


@dataclass
class ExportFile:
    filename: str
    content_type: str
    body: bytes


# ───────────────────────── writers ─────────────────────────

_FORMULA = re.compile(r"^[=+\-@\t\r]")


def safe_cell(value: Cell) -> Cell:
    """Cells starting with = + - @ (or tab/CR) are formulas to Excel/Sheets: prefix them with '."""
    if not isinstance(value, str):
        return value
    return f"'{value}" if _FORMULA.match(value) else value


def _text(value: Cell) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))            # JS String(75) == "75"
    return str(value)


def to_csv(t: ExportTable) -> str:
    def esc(v: Cell) -> str:
        if v is None:
            return ""
        s = _text(safe_cell(v))
        return '"' + s.replace('"', '""') + '"' if re.search(r'[",\n\r]', s) else s
    lines = [",".join(esc(c.header) for c in t.columns)]
    lines += [",".join(esc(r.get(c.key)) for c in t.columns) for r in t.rows]
    return "﻿" + "\r\n".join(lines) + "\r\n"     # BOM so Excel opens UTF-8 correctly


def to_xlsx(t: ExportTable) -> bytes:
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    def clean(v: Cell) -> Cell:
        v = safe_cell(v)
        return ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v

    wb = Workbook()
    ws = wb.active
    ws.title = t.title[:31]
    wb.properties.creator = "Facilitator"
    ws.append([c.header for c in t.columns])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for r in t.rows:
        ws.append([clean(r.get(c.key)) for c in t.columns])
    for i, c in enumerate(t.columns, start=1):
        ws.column_dimensions[get_column_letter(i)].width = c.width or max(12, len(c.header) + 2)
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_file(name: str, fmt: str, table: ExportTable, q: R.ReportQuery) -> ExportFile:
    base = f"facilitator-{name}-{q.from_raw[:10]}-to-{q.to_raw[:10]}"
    if fmt == "xlsx":
        return ExportFile(f"{base}.xlsx", XLSX_TYPE, to_xlsx(table))
    return ExportFile(f"{base}.csv", CSV_TYPE, to_csv(table).encode("utf-8"))


# ───────────────────────── tables ─────────────────────────

def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def build_table(session, name: str, q: R.ReportQuery, principal, limit: int = 100_000) -> ExportTable:
    title = TITLES[name]
    if name == "summary":
        s = R.summary(session, q, principal)
        f = s["followUps"]
        pairs = [("Meetings", s["total"]), ("Scheduled", s["scheduled"]), ("Completed", s["completed"]),
                 ("Cancelled", s["cancelled"]), ("Ended but not closed", s["overdue"]),
                 ("Completion rate (%)", s["completionRate"]), ("Cancellation rate (%)", s["cancellationRate"]),
                 ("Average duration (min)", s["avgDurationMin"]), ("Follow-ups created", f["created"]),
                 ("Follow-ups open", f["open"]), ("Follow-ups overdue", f["overdue"])]
        return ExportTable(title, [Column("metric", "Metric", 28), Column("value", "Value")],
                           [{"metric": m, "value": v} for m, v in pairs])
    if name == "trend":
        t = R.trend(session, q, principal)
        cols = [Column(k, f"Period ({t['granularity']}, {t['timezone']})" if k == "period" else _cap(k))
                for k in ("period", "total", "scheduled", "completed", "cancelled")]
        return ExportTable(title, cols, [dict(p) for p in t["points"]])
    if name == "by-employee":
        rows = R.by_employee(session, q, principal)[:limit]
        cols = [Column("name", "Employee", 24), Column("team", "Team"), Column("total", "Meetings"),
                Column("completed", "Completed"), Column("cancelled", "Cancelled"), Column("scheduled", "Scheduled"),
                Column("completionRate", "Completion %"), Column("followUpsCreated", "Follow-ups"),
                Column("followUpsOpen", "Open"), Column("followUpsOverdue", "Overdue")]
        return ExportTable(title, cols, [{**r, "name": r["user"]["name"], "user": None} for r in rows])
    if name == "by-customer":
        rows = R.by_customer(session, q, principal, min(limit, 100_000))
        cols = [Column("name", "Company", 28), Column("meetings", "Meetings"), Column("completed", "Completed"),
                Column("lastMeetingAt", "Last meeting"), Column("nextMeetingAt", "Next meeting"),
                Column("openFollowUps", "Open follow-ups")]
        return ExportTable(title, cols, [{
            "name": r["company"]["name"], "meetings": r["meetings"], "completed": r["completed"],
            "lastMeetingAt": (r["lastMeetingAt"] or "")[:10] or None,
            "nextMeetingAt": (r["nextMeetingAt"] or "")[:10] or None,
            "openFollowUps": r["openFollowUps"]} for r in rows])
    if name == "follow-ups":
        r = R.follow_ups(session, q, principal, limit)
        cols = [Column("title", "Task", 36), Column("status", "Status"), Column("priority", "Priority"),
                Column("dueDate", "Due"), Column("overdue", "Overdue"), Column("assignee", "Assignee", 20),
                Column("meeting", "Meeting", 30), Column("company", "Company", 24)]
        return ExportTable(title, cols, [{
            "title": t["title"], "status": t["status"], "priority": t["priority"], "dueDate": t["dueDate"],
            "overdue": "yes" if t["overdue"] else "", "assignee": (t["assignee"] or {}).get("name"),
            "meeting": (t["meeting"] or {}).get("title"), "company": (t["company"] or {}).get("name")}
            for t in r["items"]])
    raise ValueError(f"Unknown report {name}")


# ───────────────────────── export entry point ─────────────────────────

def export(session, name: str, fmt: str, q: R.ReportQuery, principal, meta=None) -> Dict[str, Any]:
    """Returns {'file': ExportFile} or {'queued_rows': n} (job queued). Commits the audit row (and job)."""
    table = build_table(session, name, q, principal, EXPORT_SYNC_MAX_ROWS + 1)
    if len(table.rows) > EXPORT_SYNC_MAX_ROWS:
        enqueue(JOB_TYPE, {"userId": principal.user_id, "name": name, "format": fmt, "query": q.to_payload()},
                tenant_id=principal.tenant_id, max_attempts=2, session=session)
        audit.record(session, entity_type="Report", entity_id=str(principal.tenant_id), action="report.export_queued",
                     actor=principal, meta=meta,
                     metadata={"report": name, "format": fmt, "from": q.from_raw, "to": q.to_raw})
        session.commit()
        return {"queued_rows": len(table.rows)}
    audit.record(session, entity_type="Report", entity_id=str(principal.tenant_id), action="report.exported",
                 actor=principal, meta=meta,
                 metadata={"report": name, "format": fmt, "rows": len(table.rows), "from": q.from_raw, "to": q.to_raw})
    session.commit()
    return {"file": build_file(name, fmt, table, q)}


# ───────────────────────── background export ─────────────────────────

def _principal_for(user_id: int, tenant_id: int) -> Optional[Principal]:
    """Rebuild the requester's permissions now (role/active/feature may have changed since the request)."""
    user = directory.get_user(int(user_id), tenant_id)
    if not user or not user.get("isActive", True):
        return None
    crm_role = user.get("role") or ""
    role = map_crm_role(crm_role)
    if not role or not feature_enabled(tenant_id, crm_role):
        return None
    tz = user.get("timezone") or directory.tenant_info(tenant_id)["timezone"]
    p = Principal(user_id=int(user_id), tenant_id=int(tenant_id), crm_role=crm_role, role=role,
                  name=user.get("name") or user.get("email") or "", email=user.get("email") or "", timezone=tz)
    return p if can_read_reports(p) else None


def _fallback_email(event: dict) -> None:
    """EXPORT_READY email when no notifications subscriber handles 'export.ready'."""
    from ..emails.mailer import MailMessage, get_mailer
    title, url, rows = event["report_name"], event["url"], event["rows"]
    name = event.get("name") or ""
    subject = f"Your {title} export is ready"
    text = (f"Hi {name},\n\nYour {title} export ({rows} rows) is ready. Download it here - the link works for "
            f"7 days:\n{url}\n")
    h = html.escape
    body = (f"<p>Hi {h(name)},</p><p>Your {h(title)} export ({rows} rows) is ready.</p>"
            f'<p><a href="{h(url, quote=True)}">Download the file</a> (the link works for 7 days).</p>')
    get_mailer().send(MailMessage(to=event["email"], subject=subject, html=body, text=text,
                                  headers={"X-Facilitator-Type": "EXPORT_READY"},
                                  tenant_id=event["tenant_id"], user_id=event["user_id"]))


def _has_subscriber(event_type: str) -> bool:
    handlers = getattr(events, "_handlers", {}) or {}
    return bool(handlers.get(event_type))


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def export_download_url(raw_token: str) -> str:
    base = config.app_public_url()
    if base:
        return f"{base}/api/backend/facilitator/api/v1/public/exports/{raw_token}"
    return f"/facilitator/api/v1/public/exports/{raw_token}"


def resolve_export_download(raw_token: str) -> str:
    """Validate a 7-day export capability token and return a fresh 5-minute storage signed URL."""
    token = (raw_token or "").strip()
    if not token:
        raise FacError.not_found("Export download link")
    token_hash = _hash_token(token)
    with system_context(), session_scope() as session:
        link = session.exec(
            select(FacExportLink).where(FacExportLink.token_hash == token_hash)
        ).first()
        if link is None:
            raise FacError.not_found("Export download link")
        expires_at = link.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        now = utcnow()
        if expires_at <= now:
            raise FacError(410, ErrorCode.INVALID_STATE_TRANSITION, "This export download link has expired.")
        if not link.storage_key or not link.storage_key.startswith(f"exports/{link.tenant_id}/"):
            raise FacError.forbidden("Cross-tenant storage access is denied")
        user = directory.get_user(int(link.user_id), int(link.tenant_id))
        if not user or not user.get("isActive", True):
            raise FacError.forbidden("This export download link is no longer active.")
        if not feature_enabled(int(link.tenant_id), user.get("role") or ""):
            raise FacError.forbidden("Facilitator is disabled for this organization.")
        try:
            if link.storage_backend:
                signed_url = storage.presigned_get(
                    link.storage_key,
                    expires=DOWNLOAD_URL_TTL_SEC,
                    filename=link.filename,
                    backend=link.storage_backend,
                )
            else:
                signed_url = storage.presigned_get(
                    link.storage_key,
                    expires=DOWNLOAD_URL_TTL_SEC,
                    filename=link.filename,
                )
        except storage.StorageNotConfigured:
            raise FacError(503, ErrorCode.AI_NOT_CONFIGURED, "Object storage is not set up on this server yet")
        link.download_count = int(link.download_count or 0) + 1
        link.last_accessed_at = now
        session.add(link)
    return signed_url


def run_export_job(payload: dict, job) -> Optional[str]:
    tenant_id = job.tenant_id
    if tenant_id is None:
        raise PermanentJobError("export job without a tenant")
    name, fmt = payload.get("name"), payload.get("format") or "csv"
    if name not in TITLES or fmt not in FORMATS:
        raise PermanentJobError("invalid export job payload")
    principal = _principal_for(payload.get("userId"), tenant_id)
    if principal is None:
        return None                                   # requester gone / lost access: skip
    q = R.parse_report_query(payload.get("query") or {})
    with session_scope() as session:
        table = build_table(session, name, q, principal)
        file = build_file(name, fmt, table, q)
        key = f"exports/{tenant_id}/{uuid.uuid4()}/{file.filename}"
        backend_name = storage.optional_backend_name()
        try:
            if backend_name:
                storage.put_bytes(key, file.body, file.content_type, backend=backend_name)
            else:
                storage.put_bytes(key, file.body, file.content_type)
        except storage.StorageNotConfigured:
            raise PermanentJobError("Large exports require object storage to be configured.")
        except Exception as exc:
            log.warning("Storage upload failed for export %s: %s", key, type(exc).__name__)
            raise
        raw_token = secrets.token_urlsafe(32)
        link = FacExportLink(
            tenant_id=tenant_id,
            user_id=principal.user_id,
            token_hash=_hash_token(raw_token),
            storage_key=key,
            storage_backend=backend_name,
            filename=file.filename,
            expires_at=utcnow() + timedelta(seconds=LINK_TTL_SEC),
        )
        session.add(link)
        url = export_download_url(raw_token)
        audit.record(session, entity_type="Report", entity_id=str(tenant_id), action="report.exported",
                     actor=principal, metadata={"report": name, "format": fmt, "rows": len(table.rows),
                                                "background": True})
    event = {"type": "export.ready", "tenant_id": tenant_id, "actor_id": principal.user_id,
             "user_id": principal.user_id, "email": principal.email, "name": principal.name,
             "report": name, "report_name": TITLES[name], "format": fmt, "rows": len(table.rows), "url": url,
             "export_id": key, "filename": file.filename, "storage_key": key, "dedupe_key": f"EXPORT:{key}",
             "app_url": config.app_public_url()}
    subscribed = _has_subscriber("export.ready")
    events.publish(event)
    if not subscribed:
        _fallback_email(event)
    return key


register(JOB_TYPE, run_export_job, max_attempts=2)
