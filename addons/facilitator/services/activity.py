"""Activity feed (port of AuditService.list): GET /activity -> Paginated<ActivityDto>.

Rules (same as the TS CASL rules): ORG_ADMIN reads every entry of the tenant; everyone else reads only
entries they made themselves. Filters: entityType, entityId (exact), actorId, action (prefix match, so
"meeting." lists every meeting action), from/to (ISO datetimes), cursor (an entry id), limit (1-100, 50).
Rows never hold notes/transcript/summary content, so they are safe to return as stored.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import and_, or_
from sqlmodel import select

from .. import directory
from ..errors import FacError
from ..models import FacActivityLog
from ..permissions import is_admin
from .meetings_mapper import iso


def _int(value: Optional[str], name: str, default: Optional[int] = None) -> Optional[int]:
    if value in (None, ""):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        raise FacError.bad_request("Validation failed", [{"path": [name], "message": "Expected a number"}])


def _dt(value: Optional[str], name: str) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise FacError.bad_request("Validation failed", [{"path": [name], "message": "Expected an ISO datetime"}])
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def list_activity(session, params, p) -> dict:
    limit = _int(params.get("limit"), "limit", 50)
    if not 1 <= limit <= 100:
        raise FacError.bad_request("Validation failed", [{"path": ["limit"], "message": "Must be 1-100"}])
    actor_id = _int(params.get("actorId"), "actorId")
    since, until = _dt(params.get("from"), "from"), _dt(params.get("to"), "to")

    A = FacActivityLog
    stmt = select(A)
    if not is_admin(p):
        stmt = stmt.where(A.actor_user_id == p.user_id)
    if params.get("entityType"):
        stmt = stmt.where(A.entity_type == params["entityType"])
    if params.get("entityId"):
        stmt = stmt.where(A.entity_id == params["entityId"])
    if actor_id is not None:
        stmt = stmt.where(A.actor_user_id == actor_id)
    if params.get("action"):
        stmt = stmt.where(A.action.startswith(params["action"], autoescape=True))
    if since:
        stmt = stmt.where(A.created_at >= since)
    if until:
        stmt = stmt.where(A.created_at <= until)
    cursor = params.get("cursor")
    if cursor:
        anchor = session.exec(select(A).where(A.id == cursor)).first()
        if anchor is not None:
            stmt = stmt.where(or_(A.created_at < anchor.created_at,
                                  and_(A.created_at == anchor.created_at, A.id < anchor.id)))
    rows = session.exec(stmt.order_by(A.created_at.desc(), A.id.desc()).limit(limit + 1)).all()
    has_more = len(rows) > limit
    rows = rows[:limit]

    names = directory.users_by_ids([r.actor_user_id for r in rows if r.actor_user_id], p.tenant_id)
    items = [{
        "id": r.id,
        "actorId": str(r.actor_user_id) if r.actor_user_id is not None else None,
        "actorName": (names.get(r.actor_user_id) or {}).get("name"),
        "actorType": r.actor_type,
        "entityType": r.entity_type,
        "entityId": r.entity_id,
        "action": r.action,
        "changes": r.changes,
        "metadata": r.meta,
        "createdAt": iso(r.created_at),
    } for r in rows]
    return {"items": items, "nextCursor": rows[-1].id if has_more and rows else None}
