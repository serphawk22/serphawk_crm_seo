"""Recall.ai optional meeting-bot integration: API client, bot lifecycle, Svix webhook verification,
and asynchronous recording/transcript sync jobs.

Design invariants:
- Recall.ai is strictly optional; if disabled or unconfigured, browser recording and OpenAI transcription
  continue unchanged.
- Recording and transcript states on FacRecallBot are independent; never set FacRecording.status = TRANSCRIBED
  merely because a Recall transcript arrived, and handle both arrival orders safely.
- Webhook endpoints authenticate exclusively via Svix/Standard Webhooks HMAC-SHA256 signatures and resolve
  (tenant_id, meeting_id) strictly from FacRecallBot.recall_bot_id.
- Never log FAC_RECALL_API_KEY, FAC_RECALL_WEBHOOK_SECRET, raw transcripts, or full signed URLs.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx
from fastapi import Request
from pydantic import BaseModel
from sqlalchemy import and_
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from modules import features
from .. import config, db, jobs, storage
from ..errors import ErrorCode, FacError
from ..jobs.queue import PermanentJobError
from ..models import (
    FacAiSummary,
    FacMeeting,
    FacRecallBot,
    FacRecallWebhookEvent,
    FacRecording,
    FacTranscript,
)
from . import ai as ai_service
from .settings import get_settings

log = logging.getLogger("facilitator.recall")

JOB_RECALL_SYNC_RECORDING = "recall.sync_recording"
JOB_RECALL_SYNC_TRANSCRIPT = "recall.sync_transcript"
JOB_RECALL_TRANSCRIPT_FAILED = "recall.transcript_failed"

ACTIVE_BOT_STATUSES = ("STARTING", "JOINING", "RECORDING", "PROCESSING")
PENDING_BOT_RECOVERY_TTL_SECONDS = 90  # > 3x max Recall API request timeout (connect 5s + write 10s + read 15s)
WEBHOOK_TOLERANCE_SECONDS = 300
_DOWNLOAD_CHUNK_BYTES = 64 * 1024

_API_TIMEOUT = httpx.Timeout(connect=5.0, read=15.0, write=10.0, pool=5.0)
_STREAM_TIMEOUT = httpx.Timeout(connect=10.0, read=120.0, write=10.0, pool=5.0)

_MIME_EXT = {
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "m4a",
    "audio/x-m4a": "m4a",
    "audio/wav": "wav",
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "video/mp4": "mp4",
    "video/webm": "webm",
}


class LaunchBotInput(BaseModel):
    meetingUrl: Optional[str] = None
    botName: Optional[str] = None


def _bot_dto(bot: FacRecallBot) -> Dict[str, Any]:
    return {
        "id": bot.id,
        "meetingId": bot.meeting_id,
        "recallBotId": None if bot.recall_bot_id.startswith("pending:") else bot.recall_bot_id,
        "status": bot.status,
        "recordingStatus": bot.recording_status,
        "transcriptStatus": bot.transcript_status,
        "meetingUrl": bot.meeting_url,
        "recordingId": bot.recording_id,
        "transcriptId": bot.transcript_id,
        "error": bot.error,
        "createdByUserId": bot.created_by_user_id,
        "createdAt": bot.created_at.isoformat() if bot.created_at else None,
        "updatedAt": bot.updated_at.isoformat() if bot.updated_at else None,
    }


def _require_recall_enabled_for_tenant(tenant_id: int) -> None:
    if not features.is_enabled(tenant_id, "facilitator_recall"):
        raise FacError(403, ErrorCode.MODULE_DISABLED, "Recall.ai bot integration is not enabled for this workspace")
    if not config.recall_enabled() or not config.recall_api_key():
        raise FacError(503, ErrorCode.AI_NOT_CONFIGURED, "Recall.ai integration is not configured on the server")


def _api_base_url() -> str:
    region = config.recall_region() or "us-west-2"
    return f"https://{region}.recall.ai/api/v1"


def _api_headers() -> Dict[str, str]:
    key = config.recall_api_key()
    if not key:
        raise FacError(503, ErrorCode.AI_NOT_CONFIGURED, "Recall.ai API key is not configured")
    return {
        "Authorization": f"Token {key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _validate_meeting_url(raw_url: Optional[str]) -> str:
    url = (raw_url or "").strip()
    if not url:
        raise FacError(400, ErrorCode.VALIDATION_FAILED, "Meeting does not have an online meeting URL")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise FacError(400, ErrorCode.VALIDATION_FAILED, "Meeting URL must be a valid http(s) URL")
    return url


def _build_create_bot_payload(meeting_url: str, metadata: Dict[str, Any], bot_name: Optional[str] = None) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "meeting_url": meeting_url,
        "metadata": metadata,
        "recording_config": {
            "video_mixed_layout": "audio_only",
            "transcript": {
                "provider": {
                    "recallai_streaming": {
                        "mode": "prioritize_accuracy",
                        "language_code": "auto",
                    }
                }
            },
        },
    }
    if bot_name and bot_name.strip():
        payload["bot_name"] = bot_name.strip()[:80]
    return payload


# ---------------------------------------------------------------------------
# Recall HTTP client helpers (mockable in tests via httpx transport or monkeypatch)
# ---------------------------------------------------------------------------

def recall_create_bot(meeting_url: str, metadata: Dict[str, Any], bot_name: Optional[str] = None) -> Dict[str, Any]:
    payload = _build_create_bot_payload(meeting_url, metadata, bot_name=bot_name)
    with httpx.Client(timeout=_API_TIMEOUT) as client:
        resp = client.post(f"{_api_base_url()}/bot/", headers=_api_headers(), json=payload)
    if resp.status_code >= 400:
        raise RuntimeError(f"Recall create_bot failed with status {resp.status_code}")
    return resp.json()


def recall_cancel_bot(recall_bot_id: str, status: Optional[str] = None) -> None:
    """Cancel a scheduled bot or ask an in-call bot to leave."""
    base = _api_base_url()
    headers = _api_headers()
    with httpx.Client(timeout=_API_TIMEOUT) as client:
        if status in ("JOINING", "RECORDING", "PROCESSING"):
            resp = client.post(f"{base}/bot/{recall_bot_id}/leave_call/", headers=headers)
            if resp.status_code >= 400 and resp.status_code != 404:
                raise RuntimeError(f"Recall leave_call failed with status {resp.status_code}")
            return
        resp = client.delete(f"{base}/bot/{recall_bot_id}/", headers=headers)
        if resp.status_code in (400, 405, 409):
            resp2 = client.post(f"{base}/bot/{recall_bot_id}/leave_call/", headers=headers)
            if resp2.status_code >= 400 and resp2.status_code != 404:
                raise RuntimeError(f"Recall leave_call fallback failed with status {resp2.status_code}")
        elif resp.status_code >= 400 and resp.status_code != 404:
            raise RuntimeError(f"Recall delete_bot failed with status {resp.status_code}")


def recall_find_bot_by_metadata(fac_bot_id: str) -> Optional[Dict[str, Any]]:
    """Best-effort lookup of a remotely created Recall bot by custom metadata__fac_bot_id."""
    with httpx.Client(timeout=_API_TIMEOUT) as client:
        resp = client.get(
            f"{_api_base_url()}/bot/",
            headers=_api_headers(),
            params={"metadata__fac_bot_id": fac_bot_id},
        )
    if resp.status_code >= 400:
        return None
    data = resp.json()
    results = data.get("results") if isinstance(data, dict) else data
    if isinstance(results, list) and results:
        first = results[0]
        if isinstance(first, dict) and first.get("id"):
            return first
    return None


def recall_get_recording(recall_recording_id: str) -> Dict[str, Any]:
    with httpx.Client(timeout=_API_TIMEOUT) as client:
        resp = client.get(f"{_api_base_url()}/recording/{recall_recording_id}/", headers=_api_headers())
    if resp.status_code >= 400:
        raise RuntimeError(f"Recall get_recording failed with status {resp.status_code}")
    return resp.json()


def recall_get_transcript(recall_transcript_id: str) -> Dict[str, Any]:
    with httpx.Client(timeout=_API_TIMEOUT) as client:
        resp = client.get(f"{_api_base_url()}/transcript/{recall_transcript_id}/", headers=_api_headers())
    if resp.status_code >= 400:
        raise RuntimeError(f"Recall get_transcript failed with status {resp.status_code}")
    return resp.json()


def _stream_download_to_temp(download_url: str) -> Tuple[str, Optional[str], int]:
    """Stream a presigned Recall media URL (without Authorization header) to a temp file."""
    fd, tmp_path = tempfile.mkstemp(prefix="fac_recall_", suffix=".media")
    os.close(fd)
    size = 0
    content_type: Optional[str] = None
    try:
        with httpx.Client(timeout=_STREAM_TIMEOUT, follow_redirects=True) as client:
            with client.stream("GET", download_url) as resp:
                if resp.status_code >= 400:
                    raise RuntimeError(f"Recall media download failed with status {resp.status_code}")
                raw_ct = resp.headers.get("content-type", "")
                if raw_ct:
                    content_type = raw_ct.split(";", 1)[0].strip().lower() or None
                with open(tmp_path, "wb") as fh:
                    for chunk in resp.iter_bytes(_DOWNLOAD_CHUNK_BYTES):
                        if chunk:
                            fh.write(chunk)
                            size += len(chunk)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    return tmp_path, content_type, size


def _download_json(download_url: str) -> Any:
    """Download JSON from a presigned Recall URL without sending Recall Authorization headers."""
    with httpx.Client(timeout=_API_TIMEOUT, follow_redirects=True) as client:
        resp = client.get(download_url)
    if resp.status_code >= 400:
        raise RuntimeError(f"Recall transcript download failed with status {resp.status_code}")
    return resp.json()


# ---------------------------------------------------------------------------
# Bot lifecycle (authenticated meeting endpoints)
# ---------------------------------------------------------------------------

def _active_bot_for_meeting(session: Session, tenant_id: int, meeting_id: str) -> Optional[FacRecallBot]:
    return session.exec(
        select(FacRecallBot)
        .where(
            and_(
                FacRecallBot.tenant_id == tenant_id,
                FacRecallBot.meeting_id == meeting_id,
                FacRecallBot.status.in_(ACTIVE_BOT_STATUSES),
            )
        )
        .order_by(FacRecallBot.created_at.desc())
    ).first()


def _latest_bot_for_meeting(session: Session, tenant_id: int, meeting_id: str) -> Optional[FacRecallBot]:
    return session.exec(
        select(FacRecallBot)
        .where(and_(FacRecallBot.tenant_id == tenant_id, FacRecallBot.meeting_id == meeting_id))
        .order_by(FacRecallBot.created_at.desc())
    ).first()


def get_bot_status(session: Session, meeting_id: str, p: Any) -> Dict[str, Any]:
    ai_service.load_meeting(session, meeting_id, p)
    tenant_id = db.require_tenant()
    bot = _latest_bot_for_meeting(session, tenant_id, meeting_id)
    return {"bot": _bot_dto(bot) if bot else None}


def _as_utc(dt):
    from datetime import timezone
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _recover_stale_pending_bot(session: Session, tenant_id: int, meeting_id: str) -> None:
    """Safely expire abandoned STARTING pending:<uuid> reservations past PENDING_BOT_RECOVERY_TTL_SECONDS."""
    candidates = session.exec(
        select(FacRecallBot)
        .where(
            and_(
                FacRecallBot.tenant_id == tenant_id,
                FacRecallBot.meeting_id == meeting_id,
                FacRecallBot.status == "STARTING",
                FacRecallBot.recall_bot_id.like("pending:%"),
            )
        )
        .with_for_update()
    ).all()
    now = _as_utc(db.utcnow())
    for bot in candidates:
        created = _as_utc(bot.created_at)
        if created is None or (now - created).total_seconds() < PENDING_BOT_RECOVERY_TTL_SECONDS:
            continue
        # Best-effort remote lookup by metadata__fac_bot_id in case Recall created the bot right before crash.
        try:
            remote = recall_find_bot_by_metadata(bot.id)
            if remote and remote.get("id"):
                recall_cancel_bot(str(remote["id"]), status="STARTING")
        except Exception as exc:
            log.warning("Stale pending bot %s remote lookup/cancel failed: %s", bot.id, type(exc).__name__)
        bot.status = "FAILED"
        bot.error = "Recovered stale pending bot reservation after timeout"
        bot.updated_at = now
        session.flush()


def launch_bot(
    session: Session,
    meeting_id: str,
    p: Any,
    body: Optional[LaunchBotInput] = None,
    meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Manually launch a Recall.ai bot for a meeting with double-click, stale-reservation, and orphan safety."""
    tenant_id = db.require_tenant()
    _require_recall_enabled_for_tenant(tenant_id)
    meeting, _ = ai_service.editable(session, meeting_id, p, meta=meta)
    if meeting.status == "CANCELLED":
        raise FacError(409, ErrorCode.INVALID_STATE_TRANSITION, "Cannot send a bot to a cancelled meeting")

    target_url = _validate_meeting_url((body.meetingUrl if body else None) or meeting.meeting_url)
    bot_name = body.botName if body else None

    _recover_stale_pending_bot(session, tenant_id, meeting.id)

    existing = _active_bot_for_meeting(session, tenant_id, meeting_id)
    if existing is not None:
        return {"bot": _bot_dto(existing), "alreadyActive": True}

    pending_bot = FacRecallBot(
        id=db.new_id(),
        tenant_id=tenant_id,
        meeting_id=meeting.id,
        recall_bot_id=f"pending:{db.new_id()}",
        status="STARTING",
        recording_status="NONE",
        transcript_status="NONE",
        meeting_url=target_url,
        created_by_user_id=p.user_id,
    )
    try:
        with session.begin_nested():
            session.add(pending_bot)
            session.flush()
    except IntegrityError:
        existing = _active_bot_for_meeting(session, tenant_id, meeting_id)
        if existing is not None:
            return {"bot": _bot_dto(existing), "alreadyActive": True}
        raise

    # Commit the STARTING reservation before making the external HTTP call so concurrent requests
    # see the active row via fac_recall_bots_active_meeting_uidx without holding DB locks across HTTP.
    session.commit()

    try:
        remote = recall_create_bot(
            target_url,
            metadata={"fac_meeting_id": meeting.id, "fac_bot_id": pending_bot.id},
            bot_name=bot_name,
        )
        remote_bot_id = str(remote.get("id") or "").strip()
        if not remote_bot_id:
            raise RuntimeError("Recall create_bot response missing bot id")
    except Exception as exc:
        log.warning("Recall bot creation failed for meeting %s: %s", meeting.id, type(exc).__name__)
        try:
            row = session.exec(
                select(FacRecallBot).where(FacRecallBot.id == pending_bot.id).with_for_update()
            ).first()
            if row is not None and row.status == "STARTING" and row.recall_bot_id.startswith("pending:"):
                row.status = "FAILED"
                row.error = f"Recall API error: {type(exc).__name__}"
                row.updated_at = db.utcnow()
                session.commit()
        except Exception:
            session.rollback()
        raise FacError(502, ErrorCode.AI_FAILED, "Failed to start Recall.ai meeting bot") from exc

    try:
        row = session.exec(
            select(FacRecallBot)
            .where(FacRecallBot.id == pending_bot.id)
            .execution_options(populate_existing=True)
            .with_for_update()
        ).first()
        if row is None:
            raise RuntimeError("Pending FacRecallBot row disappeared before persisting Recall bot id")
        if row.status != "STARTING" or not row.recall_bot_id.startswith("pending:"):
            # Reservation was already expired/recovered by a concurrent request while Recall call was in flight.
            try:
                recall_cancel_bot(remote_bot_id, status="STARTING")
            except Exception as cancel_exc:
                log.warning("Late-response Recall bot cancel failed for %s: %s", remote_bot_id, type(cancel_exc).__name__)
            raise FacError(
                409,
                ErrorCode.CONFLICT,
                "Bot launch reservation expired before Recall response completed; please retry",
            )
        row.recall_bot_id = remote_bot_id
        row.updated_at = db.utcnow()
        session.commit()
        return {"bot": _bot_dto(row), "alreadyActive": False}
    except FacError:
        raise
    except Exception as exc:
        session.rollback()
        log.error("DB update failed after Recall bot %s created; attempting compensating cancel", remote_bot_id)
        try:
            recall_cancel_bot(remote_bot_id, status="STARTING")
        except Exception as cancel_exc:
            log.error("Compensating Recall bot cancel failed for %s: %s", remote_bot_id, type(cancel_exc).__name__)
        try:
            with db.tenant_context(tenant_id):
                with db.session_scope() as cleanup_sess:
                    row = cleanup_sess.get(FacRecallBot, pending_bot.id)
                    if row is not None:
                        row.status = "FAILED"
                        row.error = "Failed to persist Recall bot record; compensating cancel triggered"
                        row.updated_at = db.utcnow()
        except Exception:
            pass
        raise FacError(500, ErrorCode.INTERNAL, "Failed to save Recall.ai bot state") from exc


def cancel_bot(
    session: Session,
    meeting_id: str,
    p: Any,
    meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    tenant_id = db.require_tenant()
    _require_recall_enabled_for_tenant(tenant_id)
    ai_service.editable(session, meeting_id, p, meta=meta)
    bot = _active_bot_for_meeting(session, tenant_id, meeting_id)
    if bot is None:
        raise FacError(404, ErrorCode.NOT_FOUND, "No active Recall.ai bot found for this meeting")

    if not bot.recall_bot_id.startswith("pending:"):
        try:
            recall_cancel_bot(bot.recall_bot_id, status=bot.status)
        except Exception as exc:
            log.warning("Recall bot cancel error for %s: %s", bot.id, type(exc).__name__)
            raise FacError(502, ErrorCode.AI_FAILED, "Failed to cancel Recall.ai meeting bot") from exc

    bot.status = "CANCELLED"
    bot.updated_at = db.utcnow()
    session.commit()
    return {"bot": _bot_dto(bot)}


# ---------------------------------------------------------------------------
# Webhook verification and ingestion
# ---------------------------------------------------------------------------

def _header_ci(headers: Dict[str, str], *names: str) -> str:
    lowered = {k.lower(): v for k, v in headers.items()}
    for name in names:
        val = lowered.get(name.lower())
        if val:
            return val.strip()
    return ""


def _decode_webhook_secret(secret: str) -> bytes:
    raw = secret.strip()
    if raw.startswith("whsec_"):
        raw = raw[len("whsec_"):]
    return base64.b64decode(raw)


def verify_webhook_signature(
    raw_body: bytes,
    headers: Dict[str, str],
    secret: str,
    *,
    now: Optional[int] = None,
    tolerance_seconds: int = WEBHOOK_TOLERANCE_SECONDS,
) -> Tuple[str, int]:
    """Verify Svix / Standard Webhooks HMAC-SHA256 signature and replay window.

    Returns (msg_id, timestamp_int). Raises FacError(401) on any mismatch or expired timestamp.
    """
    if not secret:
        raise FacError(503, ErrorCode.AI_NOT_CONFIGURED, "Recall webhook secret is not configured")

    msg_id = _header_ci(headers, "webhook-id", "svix-id")
    ts_str = _header_ci(headers, "webhook-timestamp", "svix-timestamp")
    sig_header = _header_ci(headers, "webhook-signature", "svix-signature")
    if not msg_id or not ts_str or not sig_header:
        raise FacError(401, ErrorCode.TOKEN_INVALID, "Missing webhook signature headers")

    try:
        ts_int = int(ts_str)
    except ValueError as exc:
        raise FacError(401, ErrorCode.TOKEN_INVALID, "Invalid webhook timestamp") from exc

    current_ts = int(time.time()) if now is None else int(now)
    if abs(current_ts - ts_int) > tolerance_seconds:
        raise FacError(401, ErrorCode.TOKEN_INVALID, "Webhook timestamp outside tolerance window")

    try:
        secret_bytes = _decode_webhook_secret(secret)
    except Exception as exc:
        raise FacError(500, ErrorCode.INTERNAL, "Invalid configured webhook secret format") from exc

    signed_content = f"{msg_id}.{ts_str}.".encode("utf-8") + raw_body
    expected_b64 = base64.b64encode(hmac.new(secret_bytes, signed_content, hashlib.sha256).digest()).decode("ascii")

    matched = False
    for token in sig_header.split():
        parts = token.split(",", 1)
        if len(parts) == 2 and parts[0] == "v1":
            if hmac.compare_digest(parts[1], expected_b64):
                matched = True
                break
    if not matched:
        raise FacError(401, ErrorCode.TOKEN_INVALID, "Invalid webhook signature")
    return msg_id, ts_int


def _extract_recall_bot_id(data: Dict[str, Any]) -> Optional[str]:
    bot_obj = data.get("bot")
    if isinstance(bot_obj, dict) and bot_obj.get("id"):
        return str(bot_obj["id"]).strip()
    if data.get("bot_id"):
        return str(data["bot_id"]).strip()
    return None


def _extract_resource_id(data: Dict[str, Any], key: str) -> Optional[str]:
    obj = data.get(key)
    if isinstance(obj, dict) and obj.get("id"):
        return str(obj["id"]).strip()
    if data.get(f"{key}_id"):
        return str(data[f"{key}_id"]).strip()
    if data.get("id") and key in ("recording", "transcript"):
        return str(data["id"]).strip()
    return None


def handle_webhook(raw_body: bytes, headers: Dict[str, str], *, now: Optional[int] = None) -> Dict[str, Any]:
    """Authenticate, deduplicate, and enqueue async processing for a Recall.ai webhook."""
    if not config.recall_enabled():
        raise FacError(503, ErrorCode.AI_NOT_CONFIGURED, "Recall.ai integration is disabled")
    secret = config.recall_webhook_secret()
    if not secret:
        raise FacError(503, ErrorCode.AI_NOT_CONFIGURED, "Recall webhook secret is not configured")

    msg_id, _ = verify_webhook_signature(raw_body, headers, secret, now=now)

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise FacError(400, ErrorCode.VALIDATION_FAILED, "Invalid JSON webhook payload") from exc

    event_type = str(payload.get("event") or "").strip()
    if not event_type:
        raise FacError(400, ErrorCode.VALIDATION_FAILED, "Missing webhook event type")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    recall_bot_id = _extract_recall_bot_id(data)

    with db.system_context():
        with db.session_scope() as session:
            try:
                with session.begin_nested():
                    session.add(
                        FacRecallWebhookEvent(
                            event_id=msg_id,
                            event_type=event_type,
                            recall_bot_id=recall_bot_id,
                        )
                    )
                    session.flush()
            except IntegrityError:
                return {"ok": True, "duplicate": True}

            if not recall_bot_id:
                return {"ok": True, "ignored": True, "reason": "missing_bot_id"}

            bot = session.exec(
                select(FacRecallBot).where(FacRecallBot.recall_bot_id == recall_bot_id)
            ).first()
            if bot is None:
                log.warning("Ignoring Recall webhook %s for unknown bot", event_type)
                return {"ok": True, "ignored": True, "reason": "unknown_bot"}

            if not features.is_enabled(bot.tenant_id, "facilitator_recall"):
                return {"ok": True, "ignored": True, "reason": "feature_disabled"}

            _apply_bot_event_and_enqueue(session, bot, event_type, data)
            return {"ok": True, "event": event_type, "botId": bot.id}


def _apply_bot_event_and_enqueue(
    session: Session,
    bot: FacRecallBot,
    event_type: str,
    data: Dict[str, Any],
) -> None:
    now = db.utcnow()
    bot.updated_at = now

    if event_type in ("bot.joining_call", "bot.in_waiting_room") and bot.status == "STARTING":
        bot.status = "JOINING"
    elif event_type in ("bot.in_call_not_recording", "bot.in_call_recording", "bot.recording_permission_allowed"):
        if bot.status in ("STARTING", "JOINING"):
            bot.status = "RECORDING"
    elif event_type == "bot.call_ended":
        if bot.status in ("STARTING", "JOINING", "RECORDING"):
            bot.status = "PROCESSING"
    elif event_type == "bot.done":
        if bot.status != "CANCELLED":
            bot.status = "COMPLETED"
    elif event_type == "bot.fatal":
        bot.status = "FAILED"
        sub = ((data.get("data") or {}).get("sub_code") if isinstance(data.get("data"), dict) else None) or data.get("sub_code")
        bot.error = f"Recall bot fatal: {sub}" if sub else "Recall bot fatal error"
    elif event_type == "recording.processing":
        if bot.recording_status == "NONE":
            bot.recording_status = "PROCESSING"
    elif event_type == "recording.done":
        rec_id = _extract_resource_id(data, "recording")
        if rec_id:
            bot.recall_recording_id = rec_id
        if bot.recording_status != "DONE":
            bot.recording_status = "PROCESSING"
        if rec_id:
            jobs.enqueue(
                JOB_RECALL_SYNC_RECORDING,
                {"botId": bot.id, "tenantId": bot.tenant_id, "recallRecordingId": rec_id},
                tenant_id=bot.tenant_id,
                dedupe_key=f"recall:rec:{bot.id}:{rec_id}",
                max_attempts=4,
                session=session,
            )
    elif event_type == "recording.failed":
        if bot.recording_status != "DONE":
            bot.recording_status = "FAILED"
    elif event_type == "transcript.processing":
        if bot.transcript_status == "NONE":
            bot.transcript_status = "PROCESSING"
    elif event_type == "transcript.done":
        tx_id = _extract_resource_id(data, "transcript")
        if tx_id:
            bot.recall_transcript_id = tx_id
        if bot.transcript_status != "DONE":
            bot.transcript_status = "PROCESSING"
        if tx_id:
            jobs.enqueue(
                JOB_RECALL_SYNC_TRANSCRIPT,
                {"botId": bot.id, "tenantId": bot.tenant_id, "recallTranscriptId": tx_id},
                tenant_id=bot.tenant_id,
                dedupe_key=f"recall:tx:{bot.id}:{tx_id}",
                max_attempts=4,
                session=session,
            )
    elif event_type == "transcript.failed":
        if bot.transcript_status not in ("DONE", "FALLBACK_OPENAI"):
            bot.transcript_status = "FAILED"
            jobs.enqueue(
                JOB_RECALL_TRANSCRIPT_FAILED,
                {"botId": bot.id, "tenantId": bot.tenant_id},
                tenant_id=bot.tenant_id,
                dedupe_key=f"recall:txfail:{bot.id}",
                max_attempts=1,
                session=session,
            )


# ---------------------------------------------------------------------------
# Transcript normalization (English, Hindi, Hinglish, Spanish, mixed speech)
# ---------------------------------------------------------------------------

def _word_ts(word: Dict[str, Any], key: str) -> Optional[float]:
    val = word.get(key)
    if isinstance(val, dict):
        rel = val.get("relative")
        if isinstance(rel, (int, float)):
            return float(rel)
    if isinstance(val, (int, float)):
        return float(val)
    return None


def normalize_recall_transcript(raw_items: Any) -> Tuple[str, List[Dict[str, Any]], str]:
    """Convert Recall transcript utterances into FacTranscript (text, segments, language).

    Preserves original language (English, Hindi, Hinglish, Spanish, mixed speech) without translation.
    """
    if not isinstance(raw_items, list):
        return "", [], "auto"

    lines: List[str] = []
    segments: List[Dict[str, Any]] = []
    lang_counts: Dict[str, int] = {}

    for item in raw_items:
        if not isinstance(item, dict):
            continue
        participant = item.get("participant") if isinstance(item.get("participant"), dict) else {}
        speaker = str(participant.get("name") or item.get("speaker") or "").strip() or None

        words = item.get("words") if isinstance(item.get("words"), list) else []
        if words:
            text = " ".join(str(w.get("text") or "").strip() for w in words if isinstance(w, dict) and str(w.get("text") or "").strip()).strip()
            starts = [t for w in words if isinstance(w, dict) and (t := _word_ts(w, "start_timestamp")) is not None]
            ends = [t for w in words if isinstance(w, dict) and (t := _word_ts(w, "end_timestamp")) is not None]
            start_sec = int(min(starts)) if starts else 0
            end_sec = int(max(ends)) if ends else start_sec
        else:
            text = str(item.get("text") or "").strip()
            start_sec = int(item.get("startSec") or 0)
            end_sec = int(item.get("endSec") or start_sec)

        if not text:
            continue

        lang = str(item.get("language_code") or "").strip().lower()
        if lang and lang != "auto":
            lang_counts[lang] = lang_counts.get(lang, 0) + 1

        line = f"{speaker}: {text}" if speaker else text
        lines.append(line)
        seg: Dict[str, Any] = {"startSec": start_sec, "endSec": max(end_sec, start_sec), "text": text}
        if speaker:
            seg["speaker"] = speaker
        segments.append(seg)

    dominant_lang = max(lang_counts, key=lambda k: lang_counts[k]) if lang_counts else "auto"
    return "\n".join(lines).strip(), segments, dominant_lang


# ---------------------------------------------------------------------------
# Background job handlers (recording-first and transcript-first race-safe)
# ---------------------------------------------------------------------------

def _pick_media_shortcut(recording_meta: Dict[str, Any]) -> Tuple[str, str]:
    shortcuts = recording_meta.get("media_shortcuts") if isinstance(recording_meta.get("media_shortcuts"), dict) else {}
    for key, default_mime in (("audio_mixed", "audio/mpeg"), ("video_mixed", "video/mp4")):
        entry = shortcuts.get(key)
        if isinstance(entry, dict):
            data = entry.get("data") if isinstance(entry.get("data"), dict) else {}
            url = data.get("download_url")
            if url:
                return str(url), default_mime
    raise PermanentJobError("Recall recording has no downloadable audio_mixed or video_mixed URL")


def _extract_transcript_download_url(tx_meta: Dict[str, Any]) -> str:
    data = tx_meta.get("data") if isinstance(tx_meta.get("data"), dict) else {}
    url = data.get("download_url") or tx_meta.get("download_url")
    if not url:
        raise PermanentJobError("Recall transcript has no download_url")
    return str(url)


def _guess_extension(mime_type: str, download_url: str) -> str:
    if mime_type in _MIME_EXT:
        return _MIME_EXT[mime_type]
    path = urlparse(download_url).path.lower()
    for ext in ("mp3", "m4a", "mp4", "wav", "webm", "ogg"):
        if path.endswith(f".{ext}"):
            return ext
    return "mp3"


def sync_recording(payload: Dict[str, Any]) -> None:
    """Download Recall recording via streaming temp file -> GCS/RustFS -> create FacRecording(source='BOT')."""
    bot_id = str(payload["botId"])
    tenant_id = int(payload["tenantId"])
    recall_recording_id = str(payload["recallRecordingId"])

    with db.tenant_context(tenant_id):
        with db.session_scope() as session:
            bot = session.exec(
                select(FacRecallBot).where(FacRecallBot.id == bot_id).with_for_update()
            ).first()
            if bot is None:
                return
            if bot.recording_id:
                existing = session.get(FacRecording, bot.recording_id)
                if existing is not None:
                    return

        rec_meta = recall_get_recording(recall_recording_id)
        download_url, fallback_mime = _pick_media_shortcut(rec_meta)

        tmp_path, detected_mime, size_bytes = _stream_download_to_temp(download_url)
        mime_type = detected_mime or fallback_mime
        ext = _guess_extension(mime_type, download_url)
        recording_id = db.new_id()

        try:
            with db.session_scope() as session:
                bot = session.exec(
                    select(FacRecallBot).where(FacRecallBot.id == bot_id).with_for_update()
                ).first()
                if bot is None:
                    return
                if bot.recording_id and session.get(FacRecording, bot.recording_id) is not None:
                    return

                storage_key = f"tenants/{tenant_id}/meetings/{bot.meeting_id}/recordings/{recording_id}.{ext}"
                backend_name = storage.optional_backend_name()
                try:
                    if backend_name:
                        storage.upload_file(storage_key, tmp_path, mime_type, backend=backend_name)
                    else:
                        storage.upload_file(storage_key, tmp_path, mime_type)
                except storage.StorageNotConfigured as exc:
                    raise PermanentJobError("Recording storage is not configured") from exc

                retention_days = int(get_settings(session)["recordingRetentionDays"])
                from datetime import timedelta
                now = db.utcnow()
                expires_at = now + timedelta(days=retention_days)

                recording = FacRecording(
                    id=recording_id,
                    tenant_id=tenant_id,
                    meeting_id=bot.meeting_id,
                    source="BOT",
                    status="UPLOADED",  # Independent from transcript state; never forced to TRANSCRIBED
                    storage_key=storage_key,
                    storage_backend=backend_name,
                    filename=f"recall-{recording_id}.{ext}",
                    mime_type=mime_type,
                    size_bytes=size_bytes,
                    consent_confirmed_by_user_id=bot.created_by_user_id,
                    consent_confirmed_at=now,
                    uploaded_by_user_id=bot.created_by_user_id,
                    expires_at=expires_at,
                )
                session.add(recording)
                session.flush()

                bot.recording_id = recording.id
                bot.recording_status = "DONE"
                bot.updated_at = db.utcnow()

                # Race-safe linking: if transcript arrived first, attach recording_id to it now.
                if bot.transcript_id:
                    tx = session.exec(
                        select(FacTranscript).where(FacTranscript.id == bot.transcript_id).with_for_update()
                    ).first()
                    if tx is not None and tx.recording_id is None:
                        tx.recording_id = recording.id
                elif bot.transcript_status == "FAILED":
                    # Out-of-order fallback: transcript failed before recording finished storing.
                    ai_service.queue_transcription(session, recording.id)
                    bot.transcript_status = "FALLBACK_OPENAI"
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def sync_transcript(payload: Dict[str, Any]) -> None:
    """Download & normalize Recall transcript -> create FacTranscript -> trigger auto summary."""
    bot_id = str(payload["botId"])
    tenant_id = int(payload["tenantId"])
    recall_transcript_id = str(payload["recallTranscriptId"])

    with db.tenant_context(tenant_id):
        with db.session_scope() as session:
            bot = session.exec(
                select(FacRecallBot).where(FacRecallBot.id == bot_id).with_for_update()
            ).first()
            if bot is None:
                return
            if bot.transcript_id and session.get(FacTranscript, bot.transcript_id) is not None:
                return

        tx_meta = recall_get_transcript(recall_transcript_id)
        download_url = _extract_transcript_download_url(tx_meta)
        raw_items = _download_json(download_url)
        text, segments, language = normalize_recall_transcript(raw_items)
        if not text:
            raise PermanentJobError("Recall transcript downloaded empty text")

        with db.session_scope() as session:
            bot = session.exec(
                select(FacRecallBot).where(FacRecallBot.id == bot_id).with_for_update()
            ).first()
            if bot is None:
                return
            if bot.transcript_id and session.get(FacTranscript, bot.transcript_id) is not None:
                return

            tx = FacTranscript(
                id=db.new_id(),
                tenant_id=tenant_id,
                meeting_id=bot.meeting_id,
                recording_id=bot.recording_id,  # May be None if transcript arrived before recording
                source="RECORDING",
                language=language,
                text=text,
                segments_json=segments,
            )
            session.add(tx)
            session.flush()

            bot.transcript_id = tx.id
            bot.transcript_status = "DONE"
            bot.updated_at = db.utcnow()

            settings = get_settings(session)
            if settings.get("aiEnabled") and settings.get("aiAutoSummarize"):
                ai_service.enqueue_summary(
                    session,
                    bot.meeting_id,
                    ["RECORDING"],
                    tx.id,
                    bot.created_by_user_id,
                    auto=True,
                )


def handle_transcript_failed(payload: Dict[str, Any]) -> None:
    """Fallback to existing OpenAI transcription only after Recall transcript permanently failed."""
    bot_id = str(payload["botId"])
    tenant_id = int(payload["tenantId"])

    with db.tenant_context(tenant_id):
        with db.session_scope() as session:
            bot = session.exec(
                select(FacRecallBot).where(FacRecallBot.id == bot_id).with_for_update()
            ).first()
            if bot is None or bot.transcript_id is not None:
                return
            if bot.transcript_status in ("DONE", "FALLBACK_OPENAI"):
                return
            if bot.recording_id:
                rec = session.get(FacRecording, bot.recording_id)
                if rec is not None and rec.storage_key and rec.status in ("UPLOADED", "FAILED"):
                    ai_service.queue_transcription(session, rec.id)
                    bot.transcript_status = "FALLBACK_OPENAI"
                    bot.updated_at = db.utcnow()
