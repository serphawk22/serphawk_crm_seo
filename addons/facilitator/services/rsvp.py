"""
No-login RSVP from invitation emails (TS notifications/rsvp-tokens.ts + rsvp.service.ts).

Tokens: token = base64url(HMAC-SHA256(key, "<participantId>.<nonce>")) (43 chars), key = HMAC(secret,
"facilitator:rsvp:v1"). Deterministic, so every email carries the same working link, while only
sha256(token) is stored (fac_participants.rsvp_token_hash). Rotating the participant's rsvp_nonce revokes old
links. Secret: FAC_RSVP_SECRET, else the CRM's SESSION_SECRET (domain-separated), else a stable value derived
from FAC_DATABASE_URL (dev/test only; API and worker processes agree on it).

Guests reach the page through the CRM frontend's existing proxy (no CRM file changes):
    <FAC_APP_PUBLIC_URL>/api/backend/facilitator/api/v1/public/rsvp/<token>
(override the base with FAC_RSVP_PUBLIC_BASE). GET shows the meeting (JSON for the SDK, HTML for browsers);
only POST records an answer.
"""
import base64
import hashlib
import hmac
import os
import re
from typing import Optional

from sqlmodel import select

from .. import audit, config, directory, events
from ..db import FacSession, system_context, tenant_context, utcnow
from ..errors import ErrorCode, FacError
from ..models import FacMeeting, FacParticipant, FacSettings
from . import notifications_core as core

RESPONSES = ("ACCEPTED", "DECLINED")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")


# ───────────────────────── tokens ─────────────────────────

def _secret() -> bytes:
    for name in ("FAC_RSVP_SECRET", "SESSION_SECRET"):
        value = (os.getenv(name) or "").strip()
        if value:
            return value.encode()
    from modules.runtime_env import is_deployment
    if is_deployment():
        from ..db import FacConfigError
        raise FacConfigError("FAC_RSVP_SECRET or SESSION_SECRET must be configured in production")
    seed = config.database_url() or "facilitator-dev"
    return hashlib.sha256(("facilitator-rsvp-dev:" + seed).encode()).digest()


def _key() -> bytes:
    return hmac.new(_secret(), b"facilitator:rsvp:v1", hashlib.sha256).digest()


def token_for(participant_id: str, nonce: str) -> str:
    digest = hmac.new(_key(), f"{participant_id}.{nonce}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def looks_valid(token: str) -> bool:
    return bool(token) and bool(_TOKEN_RE.match(token))


def verify(token: str, participant_id: str, nonce: str) -> bool:
    return hmac.compare_digest(token_for(participant_id, nonce).encode(), token.encode())


def public_base() -> str:
    base = (os.getenv("FAC_RSVP_PUBLIC_BASE") or "").strip().rstrip("/")
    return base or f"{config.app_public_url()}/api/backend/facilitator/api/v1/public/rsvp"


def public_url(token: str) -> str:
    return f"{public_base()}/{token}"


def ensure_token(session, participant: FacParticipant) -> str:
    """The participant's link token; stores its hash first so the link works the moment the email arrives."""
    token = token_for(participant.id, participant.rsvp_nonce)
    token_hash = hash_token(token)
    if participant.rsvp_token_hash != token_hash:
        core.update_participant(session, participant.id, rsvp_token_hash=token_hash)
        participant.rsvp_token_hash = token_hash
    return token


def revoke_token(session, participant_id: str) -> None:
    """Revoke an active RSVP token by rotating nonce and clearing token hash."""
    from ..db import new_id
    row = session.exec(select(FacParticipant).where(FacParticipant.id == participant_id).with_for_update()).first()
    if row is not None:
        row.rsvp_nonce = new_id()
        row.rsvp_token_hash = None
        session.add(row)


def reinvite_token(session, participant: FacParticipant) -> str:
    """Rotate nonce and generate a brand-new token for reinviting a participant."""
    from ..db import new_id
    participant.rsvp_nonce = new_id()
    participant.rsvp_token_hash = None
    return ensure_token(session, participant)


# ───────────────────────── public view / respond ─────────────────────────

def _state(m: FacMeeting) -> str:
    if m.status == "CANCELLED":
        return "cancelled"
    if m.status == "COMPLETED" or core._aware(m.end_at) < utcnow():
        return "expired"
    return "open"


def _feature_on(tenant_id: int) -> bool:
    try:
        from modules import features
        return bool(features.is_enabled(tenant_id, "facilitator"))
    except Exception:
        return True


def _resolve(token: str):
    """Cross-tenant lookup by token hash (no session yet), then verified against the current nonce."""
    if not looks_valid(token or ""):
        raise FacError.not_found("Invitation")
    with system_context(), FacSession() as s:
        p = s.exec(select(FacParticipant).where(FacParticipant.rsvp_token_hash == hash_token(token))).first()
        m = s.exec(select(FacMeeting).where(FacMeeting.id == p.meeting_id)).first() if p else None
    if (p is None or m is None or m.deleted_at is not None or m.tenant_id != p.tenant_id
            or not verify(token, p.id, p.rsvp_nonce) or not _feature_on(m.tenant_id)):
        raise FacError.not_found("Invitation")
    return p, m


def view(token: str) -> dict:
    """PublicRsvpDto (packages/shared schemas/notifications.ts)."""
    p, m = _resolve(token)
    with tenant_context(m.tenant_id), FacSession() as s:
        row = s.exec(select(FacSettings).where(FacSettings.tenant_id == m.tenant_id)).first()
        owner = directory.get_user(m.owner_user_id, m.tenant_id) or {}
        org_name = directory.tenant_info(m.tenant_id)["name"]
    branding = (row.branding if row is not None and isinstance(row.branding, dict) else {}) or {}
    state = _state(m)
    return {
        "state": state,
        "participant": {"name": p.name, "inviteStatus": p.invite_status, "respondedAt": core.iso(p.responded_at)},
        "meeting": {
            "title": m.title,
            "status": m.status,
            "startAt": core.iso(m.start_at),
            "endAt": core.iso(m.end_at),
            "timezone": m.timezone,
            "locationType": m.location_type,
            "location": m.location,
            "platform": m.platform,
            "meetingUrl": m.meeting_url if state == "open" else None,
            "organizer": owner.get("name") or owner.get("email") or "",
        },
        "org": {"name": org_name, "logoUrl": branding.get("logoUrl"),
                "primaryColor": branding.get("primaryColor") or "#2563eb"},
    }


def normalize_response(value) -> Optional[str]:
    v = str(value or "").strip().upper()
    v = {"ACCEPT": "ACCEPTED", "YES": "ACCEPTED", "DECLINE": "DECLINED", "NO": "DECLINED"}.get(v, v)
    return v if v in RESPONSES else None


def respond(token: str, response: str) -> dict:
    """Record the guest's answer (never called on GET). Same answer again is a no-op."""
    if response not in RESPONSES:
        raise FacError.bad_request("Validation failed", [{"path": "response", "message": "Must be ACCEPTED or DECLINED"}])
    p, m = _resolve(token)
    state = _state(m)
    if state != "open":
        raise FacError(410, ErrorCode.RSVP_EXPIRED,
                       "This meeting was cancelled." if state == "cancelled" else "This meeting has already taken place.")
    event_payload = None
    with tenant_context(m.tenant_id), FacSession() as s:
        # Acquire exclusive row lock on the participant record
        row = s.exec(select(FacParticipant).where(FacParticipant.id == p.id).with_for_update()).first()
        if row is None:
            raise FacError.not_found("Invitation")

        # Also verify meeting row state inside transaction under lock
        m_row = s.exec(select(FacMeeting).where(FacMeeting.id == m.id)).first()
        if m_row is None or m_row.deleted_at is not None or _state(m_row) != "open":
            raise FacError(410, ErrorCode.RSVP_EXPIRED,
                           "This meeting was cancelled." if (m_row and m_row.status == "CANCELLED") else "This meeting has already taken place.")

        # Re-check inside row lock to guarantee idempotency and avoid duplicate transitions
        if row.invite_status != response:
            before = row.invite_status
            row.invite_status = response
            row.responded_at = utcnow()
            s.add(row)
            audit.record(s, entity_type="Meeting", entity_id=m.id, action="meeting.rsvp", actor=None,
                         before={"inviteStatus": before}, after={"inviteStatus": response},
                         metadata={"participantId": p.id, "name": p.name, "via": "email-link"})
            s.commit()
            event_payload = {"type": "participant.responded", "tenant_id": m.tenant_id, "actor_id": None,
                            "actor_user_id": None, "meeting_id": m.id, "participant_id": p.id, "response": response}
    if event_payload is not None:
        events.publish(event_payload)
    return view(token)
