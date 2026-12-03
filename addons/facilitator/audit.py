"""fac_activity_log writer (TS AuditService.record + diffRecords). Every mutation calls ``record``.
Content fields (notes, transcripts, summaries) are never written - only "[redacted]" markers."""
from datetime import date, datetime
from typing import Any, Dict, Optional

from .db import add
from .models import FacActivityLog

REDACTED = {"passwordHash", "tokenHash", "secret", "keyHash", "rsvp_token_hash", "rsvpTokenHash",
            "token", "rsvp_token", "rsvpToken", "rsvp_nonce", "rsvpNonce",
            # never audit meeting content
            "content", "contentText", "content_text", "text", "editedText", "edited_text", "output",
            "editedOutput", "edited_output", "segments", "transcript"}
IGNORED = {"updatedAt", "createdAt", "updated_at", "created_at"}


def _norm(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def diff_records(before: Optional[Dict[str, Any]], after: Optional[Dict[str, Any]]) -> Optional[dict]:
    keys = set((before or {}).keys()) | set((after or {}).keys())
    changes = {}
    for key in sorted(keys):
        if key in IGNORED:
            continue
        frm, to = (before or {}).get(key), (after or {}).get(key)
        if _norm(frm) == _norm(to):
            continue
        if key in REDACTED:
            changes[key] = {"from": None if frm is None else "[redacted]", "to": None if to is None else "[redacted]"}
        else:
            changes[key] = {"from": _norm(frm), "to": _norm(to)}
    return changes or None


def record(session, *, entity_type: str, entity_id: str, action: str, actor=None,
           before: Optional[dict] = None, after: Optional[dict] = None, metadata: Optional[dict] = None,
           meta=None) -> FacActivityLog:
    """Add an activity row to ``session`` (committed with the mutation). ``actor`` is a Principal or None
    (system); ``meta`` a context.RequestMeta."""
    row = FacActivityLog(
        actor_user_id=getattr(actor, "user_id", None),
        actor_type="USER" if actor is not None else "SYSTEM",
        entity_type=entity_type, entity_id=str(entity_id), action=action,
        changes=diff_records(before, after), meta=metadata,
        ip=getattr(meta, "ip", None), user_agent=getattr(meta, "user_agent", None),
        request_id=getattr(meta, "request_id", None))
    return add(session, row)


def record_denied(*, tenant_id: int, actor=None, entity_type: str, entity_id: str,
                  attempted_action: str, reason: str, meta=None) -> None:
    """Record an unauthorized access attempt in fac_activity_log without raising or affecting current transaction."""
    from .db import get_engine, new_id, utcnow
    try:
        from sqlalchemy import insert
        with get_engine().begin() as conn:
            stmt = insert(FacActivityLog).values(
                id=new_id(),
                tenant_id=int(tenant_id),
                actor_user_id=getattr(actor, "user_id", None),
                actor_type="USER" if actor is not None else "SYSTEM",
                entity_type=entity_type,
                entity_id=str(entity_id),
                action="security.access_denied",
                changes=None,
                meta={"attemptedAction": attempted_action, "reason": reason},
                ip=getattr(meta, "ip", None),
                user_agent=getattr(meta, "user_agent", None),
                request_id=getattr(meta, "request_id", None),
                created_at=utcnow(),
            )
            conn.execute(stmt)
    except Exception:
        # Audit logging failure must not mask or alter the security exception
        pass

