"""
AI meeting intelligence (TS ai.service.ts): overview, transcripts, recordings (presigned S3 PUT + confirm),
summary requests, draft edits and "save into minutes".

Access derives from the meeting: unreadable -> 404; generating/editing needs minutes-edit rights (owner,
admin, or an internal participant - TS MeetingsService.canEditMinutes) -> else 403. Every mutation writes an
audit row without content. Background work (transcription, summaries) runs as fac_jobs, enqueued inside the
request transaction (outbox), see services/ai_jobs.py.
"""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Iterable, List, Optional, Sequence

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from .. import audit, directory, jobs, storage
from ..ai import get_provider
from ..ai.prompt import PROMPT_VERSION
from ..ai.schemas import (MAX_RECORDING_BYTES, CreateSummaryInput, CreateTranscriptInput, RecordingUploadInput,
                          SummaryDraft)
from ..ai.text import normalize_transcript
from ..db import add, require_tenant, utcnow
from ..errors import ErrorCode, FacError
from ..models import FacAiSummary, FacMeeting, FacNote, FacParticipant, FacRecording, FacTranscript
from ..permissions import MANAGER, MEMBER, ORG_ADMIN, can_edit_minutes, can_read_meeting
from . import settings as settings_service

JOB_SUMMARIZE = "ai.summarize"
JOB_TRANSCRIBE = "ai.transcribe"

EXT = {
    "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/m4a": "m4a",
    "audio/wav": "wav", "audio/x-wav": "wav", "audio/webm": "webm", "audio/ogg": "ogg", "audio/flac": "flac",
    "video/mp4": "mp4", "video/webm": "webm", "video/quicktime": "mov",
}


def iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def rate_limit_per_min() -> int:
    from .. import config
    return config.ai_rate_limit_per_min()


# ───────────────────────── DTOs ─────────────────────────

def transcript_dto(t: FacTranscript) -> dict:
    return {"id": t.id, "source": t.source, "text": t.edited_text if t.edited_text is not None else t.text,
            "edited": bool(t.edited_text), "recordingId": t.recording_id, "segments": t.segments,
            "language": t.language, "createdAt": iso(t.created_at)}


def recording_dto(r: FacRecording) -> dict:
    return {"id": r.id, "filename": r.filename, "mimeType": r.mime_type, "sizeBytes": int(r.size_bytes),
            "durationSec": r.duration_sec, "status": r.status, "source": r.source, "error": r.error,
            "expiresAt": iso(r.expires_at), "createdAt": iso(r.created_at)}


def summary_dtos(rows: Sequence[FacAiSummary]) -> List[dict]:
    saver_ids = {r.saved_by_user_id for r in rows if r.saved_by_user_id}
    savers = directory.users_by_ids(saver_ids) if saver_ids else {}
    out = []
    for r in rows:
        by = savers.get(r.saved_by_user_id) if r.saved_by_user_id else None
        out.append({
            "id": r.id, "version": r.version, "status": r.status, "inputSources": list(r.input_sources or []),
            "model": r.model, "promptVersion": r.prompt_version,
            "draft": r.edited_output if r.edited_output is not None else r.output,
            "edited": r.edited_output is not None, "isSaved": r.is_saved, "auto": r.auto,
            "autoApplied": r.auto_applied, "savedAt": iso(r.saved_at),
            "savedBy": {"id": str(by["id"]), "name": by["name"]} if by else None,
            "error": r.error, "createdAt": iso(r.created_at)})
    return out


# ───────────────────────── access ─────────────────────────

def load_meeting(session, meeting_id: str, principal):
    """(meeting, participants) when the principal may read it, else 404."""
    m = session.exec(select(FacMeeting).where(FacMeeting.id == str(meeting_id), FacMeeting.deleted_at.is_(None))).first()
    if m is None:
        raise FacError.not_found("Meeting")
    parts = session.exec(select(FacParticipant).where(FacParticipant.meeting_id == m.id)).all()
    if not can_read_meeting(principal, m, [p.user_id for p in parts if p.user_id]):
        raise FacError.not_found("Meeting")
    return m, parts


def can_generate(principal, meeting, participants: Iterable[FacParticipant]) -> bool:
    """TS canEditMinutes: who may edit the meeting, plus its internal participants."""
    if can_edit_minutes(principal, meeting):
        return True
    return principal.role in (ORG_ADMIN, MANAGER, MEMBER) and any(
        p.user_id == principal.user_id and p.kind == "INTERNAL" for p in participants)


def editable(session, meeting_id: str, principal, meta=None):
    m, parts = load_meeting(session, meeting_id, principal)
    if not can_generate(principal, m, parts):
        audit.record_denied(tenant_id=principal.tenant_id, actor=principal, entity_type="Meeting",
                            entity_id=m.id, attempted_action="meeting.ai_edit",
                            reason="User cannot edit minutes or generate AI content for this meeting", meta=meta)
        raise FacError.forbidden("You can't edit this meeting's notes")
    return m, parts


def get_download_url(session, meeting_id: str, recording_id: str, principal, meta=None) -> dict:
    """Secure, short-lived presigned GET URL for recording audio playback/download."""
    m, _ = load_meeting(session, meeting_id, principal)
    tid = require_tenant()
    rec = session.exec(select(FacRecording).where(
        FacRecording.id == str(recording_id),
        FacRecording.meeting_id == m.id,
        FacRecording.tenant_id == tid,
    )).first()
    if rec is None:
        raise FacError.not_found("Recording")
    if rec.status == "EXPIRED" or rec.audio_deleted_at is not None:
        raise FacError(410, ErrorCode.INVALID_STATE_TRANSITION,
                       "The audio recording has expired and was deleted according to retention policy.")
    if not rec.storage_key or not rec.storage_key.startswith(f"tenants/{tid}/"):
        raise FacError.forbidden("Cross-tenant storage access is denied")
    try:
        if rec.storage_backend:
            url = storage.presigned_get(rec.storage_key, expires=300, filename=rec.filename, backend=rec.storage_backend)
        else:
            url = storage.presigned_get(rec.storage_key, expires=300, filename=rec.filename)
    except storage.StorageNotConfigured:
        raise FacError(503, ErrorCode.AI_NOT_CONFIGURED, "Recording storage is not set up on this server yet")
    audit.record(session, entity_type="Meeting", entity_id=m.id, action="meeting.recording_accessed",
                 actor=principal, meta=meta,
                 metadata={"recordingId": rec.id, "filename": rec.filename, "sizeBytes": int(rec.size_bytes)})
    session.commit()
    return {"recordingId": rec.id, "downloadUrl": url, "expiresInSec": 300, "filename": rec.filename, "mimeType": rec.mime_type}



def assert_ai(session) -> dict:
    s = settings_service.get_settings(session)
    if not s["aiEnabled"]:
        raise FacError(403, ErrorCode.AI_DISABLED, "AI features are turned off for your organization")
    return s


def rate_limit(session) -> None:
    """Per-tenant cap on AI jobs started per minute (cost control): summaries requested by users and recording
    uploads created in the last 60 seconds (DB-backed, so it holds across processes)."""
    since = utcnow() - timedelta(seconds=60)
    n = session.exec(select(func.count()).select_from(FacAiSummary)
                     .where(FacAiSummary.auto == False, FacAiSummary.created_at >= since)).one()  # noqa: E712
    n += session.exec(select(func.count()).select_from(FacRecording).where(FacRecording.created_at >= since)).one()
    if n >= rate_limit_per_min():
        raise FacError(429, ErrorCode.RATE_LIMITED, "Too many AI requests right now. Try again in a minute.")


def human_notes(session, meeting_id: str) -> Optional[str]:
    """Notes people wrote (notes the AI wrote are never input)."""
    note = session.exec(select(FacNote).where(FacNote.meeting_id == meeting_id, FacNote.ai_summary_id.is_(None))).first()
    text = (note.content_text or "").strip() if note else ""
    return text or None


# ───────────────────────── overview ─────────────────────────

def overview(session, meeting_id: str, principal) -> dict:
    m, parts = load_meeting(session, meeting_id, principal)
    s = settings_service.get_settings(session)
    transcripts = session.exec(select(FacTranscript).where(FacTranscript.meeting_id == m.id)
                               .order_by(FacTranscript.created_at.desc()).limit(20)).all()
    recordings = session.exec(select(FacRecording).where(FacRecording.meeting_id == m.id,
                                                         FacRecording.status != "PENDING_UPLOAD")
                              .order_by(FacRecording.created_at.desc()).limit(20)).all()
    summaries = session.exec(select(FacAiSummary).where(FacAiSummary.meeting_id == m.id)
                             .order_by(FacAiSummary.version.desc()).limit(20)).all()
    recall_enabled = False
    recall_bot = None
    try:
        from modules import features as crm_features
        from .. import config as fac_config
        if (
            fac_config.recall_enabled()
            and bool(fac_config.recall_api_key())
            and crm_features.is_enabled(m.tenant_id, "facilitator_recall")
        ):
            recall_enabled = True
            from . import recall as recall_service
            recall_bot = recall_service.get_bot_status(session, m.id, principal)["bot"]
    except Exception:
        recall_enabled = False
        recall_bot = None
    return {
        "enabled": s["aiEnabled"], "configured": bool(get_provider().configured),
        "recordingEnabled": s["recordingEnabled"], "canGenerate": can_generate(principal, m, parts),
        "hasNotes": human_notes(session, m.id) is not None,
        "transcripts": [transcript_dto(t) for t in transcripts],
        "recordings": [recording_dto(r) for r in recordings],
        "summaries": summary_dtos(summaries),
        "recallEnabled": recall_enabled,
        "recallBot": recall_bot,
    }


# ───────────────────────── transcripts ─────────────────────────

def add_transcript(session, meeting_id: str, data: CreateTranscriptInput, principal, meta=None) -> dict:
    m, _ = editable(session, meeting_id, principal)
    text = normalize_transcript(data.text, data.filename)
    if not text:
        raise FacError.bad_request("The transcript is empty after removing timestamps")
    t = FacTranscript(meeting_id=m.id, source=data.source, text=text, created_by_user_id=principal.user_id)
    add(session, t)
    session.flush()
    audit.record(session, entity_type="Meeting", entity_id=m.id, action="meeting.transcript_added", actor=principal,
                 meta=meta, metadata={"transcriptId": t.id, "source": t.source, "characters": len(text)})
    session.commit()
    return transcript_dto(t)


def edit_transcript(session, meeting_id: str, transcript_id: str, edited_text: str, principal, meta=None) -> dict:
    m, _ = editable(session, meeting_id, principal)
    t = session.exec(select(FacTranscript).where(FacTranscript.id == str(transcript_id),
                                                 FacTranscript.meeting_id == m.id)).first()
    if t is None:
        raise FacError.not_found("Transcript")
    t.edited_text = edited_text
    session.add(t)
    audit.record(session, entity_type="Meeting", entity_id=m.id, action="meeting.transcript_edited", actor=principal,
                 meta=meta, metadata={"transcriptId": t.id})
    session.commit()
    return transcript_dto(t)


def delete_transcript(session, meeting_id: str, transcript_id: str, principal, meta=None) -> dict:
    m, _ = editable(session, meeting_id, principal)
    t = session.exec(select(FacTranscript).where(FacTranscript.id == str(transcript_id),
                                                 FacTranscript.meeting_id == m.id)).first()
    if t is None:
        raise FacError.not_found("Transcript")
    session.delete(t)
    audit.record(session, entity_type="Meeting", entity_id=m.id, action="meeting.transcript_deleted", actor=principal,
                 meta=meta, metadata={"transcriptId": str(transcript_id)})
    session.commit()
    return {"deleted": True, "id": str(transcript_id)}


# ───────────────────────── recordings ─────────────────────────

def _presigned_put(key: str, mime_type: str, size: int, backend: Optional[str] = None) -> str:
    try:
        if backend:
            return storage.presigned_put(key, mime_type, expires=15 * 60, content_length=int(size), backend=backend)
        return storage.presigned_put(key, mime_type, expires=15 * 60, content_length=int(size))
    except storage.StorageNotConfigured:
        raise FacError(503, ErrorCode.AI_NOT_CONFIGURED, "Recording storage is not set up on this server yet")


def create_upload(session, meeting_id: str, data: RecordingUploadInput, principal, meta=None) -> dict:
    m, _ = editable(session, meeting_id, principal)
    s = assert_ai(session)
    if not s["recordingEnabled"]:
        raise FacError(403, ErrorCode.AI_DISABLED, "Recording uploads are turned off for your organization")
    rate_limit(session)
    tid = require_tenant()
    key = f"tenants/{tid}/meetings/{m.id}/recordings/{uuid.uuid4()}.{EXT.get(data.mimeType, 'bin')}"
    backend_name = storage.optional_backend_name()
    upload_url = _presigned_put(key, data.mimeType, data.sizeBytes, backend=backend_name)
    now = utcnow()
    rec = FacRecording(meeting_id=m.id, storage_key=key, storage_backend=backend_name, filename=data.filename,
                       mime_type=data.mimeType, size_bytes=data.sizeBytes, source=data.source,
                       duration_sec=data.durationSec, consent_confirmed_by_user_id=principal.user_id,
                       consent_confirmed_at=now, uploaded_by_user_id=principal.user_id,
                       expires_at=now + timedelta(days=int(s["recordingRetentionDays"])))
    add(session, rec)
    session.flush()
    audit.record(session, entity_type="Meeting", entity_id=m.id, action="meeting.recording_upload_started",
                 actor=principal, meta=meta,
                 metadata={"recordingId": rec.id, "filename": data.filename, "sizeBytes": data.sizeBytes,
                           "source": data.source, "consent": True})
    session.commit()
    return {"recording": recording_dto(rec), "uploadUrl": upload_url, "headers": {"Content-Type": data.mimeType}}


def queue_transcription(session, recording_id: str) -> str:
    """The single entry point that starts transcription of an UPLOADED recording (upload, recorder, later a
    meeting bot). Enqueued in ``session``'s transaction."""
    return jobs.enqueue(JOB_TRANSCRIBE, {"recordingId": recording_id}, dedupe_key=f"transcribe:{recording_id}",
                        max_attempts=3, session=session)


def confirm_upload(session, meeting_id: str, recording_id: str, principal, meta=None) -> dict:
    m, _ = editable(session, meeting_id, principal)
    rec = session.exec(select(FacRecording).where(FacRecording.id == str(recording_id),
                                                  FacRecording.meeting_id == m.id)).first()
    if rec is None:
        raise FacError.not_found("Recording")
    if rec.status != "PENDING_UPLOAD":
        return recording_dto(rec)
    try:
        if rec.storage_backend:
            head = storage.head(rec.storage_key, backend=rec.storage_backend)
        else:
            head = storage.head(rec.storage_key)
    except storage.StorageNotConfigured:
        raise FacError(503, ErrorCode.AI_NOT_CONFIGURED, "Recording storage is not set up on this server yet")
    except Exception:  # noqa: BLE001 - unreachable storage = the upload can't be verified
        head = None
    if not head:
        raise FacError.bad_request("The upload did not finish. Please try again.")
    size = int(head.get("ContentLength") or 0)
    if not size or size > MAX_RECORDING_BYTES:
        raise FacError.bad_request("The uploaded file is empty or too large")
    rec.status = "UPLOADED"
    rec.size_bytes = size
    session.add(rec)
    queue_transcription(session, rec.id)
    audit.record(session, entity_type="Meeting", entity_id=m.id, action="meeting.recording_uploaded", actor=principal,
                 meta=meta, metadata={"recordingId": rec.id, "sizeBytes": size})
    session.commit()
    return recording_dto(rec)


# ───────────────────────── summaries ─────────────────────────

def request_summary(session, meeting_id: str, data: CreateSummaryInput, principal, meta=None) -> dict:
    m, _ = editable(session, meeting_id, principal)
    assert_ai(session)
    if not get_provider().configured:
        raise FacError(503, ErrorCode.AI_NOT_CONFIGURED, "AI summaries are not set up on this server yet")
    rate_limit(session)
    sources = list(dict.fromkeys(data.sources))
    transcript_id = None
    if "TRANSCRIPT" in sources:
        q = select(FacTranscript).where(FacTranscript.meeting_id == m.id)
        if data.transcriptId:
            q = q.where(FacTranscript.id == data.transcriptId)
        t = session.exec(q.order_by(FacTranscript.created_at.desc())).first()
        if t is None:
            raise FacError.bad_request("Add a transcript or upload a recording first")
        transcript_id = t.id
    if "NOTES" in sources and human_notes(session, m.id) is None:
        raise FacError.bad_request("This meeting has no notes yet")
    return enqueue_summary(session, m.id, sources, transcript_id, principal.user_id, auto=False,
                           actor=principal, meta=meta)


def enqueue_summary(session, meeting_id: str, sources: List[str], transcript_id: Optional[str],
                    requested_by: Optional[int], auto: bool = False, actor=None, meta=None) -> dict:
    """Create the next summary version and queue its job (also used by the transcriber and the sweep with
    auto=True). Auto-summaries are idempotent per ``transcript_id``; manual summaries always create a new
    version. Commits ``session``."""
    if auto and transcript_id:
        existing = session.exec(
            select(FacAiSummary).where(
                FacAiSummary.transcript_id == transcript_id,
                FacAiSummary.auto == True,  # noqa: E712
            )
        ).first()
        if existing is not None:
            return summary_dtos([existing])[0]
    for attempt in range(3):
        last = session.exec(select(func.max(FacAiSummary.version)).where(FacAiSummary.meeting_id == meeting_id)).one()
        summary = FacAiSummary(meeting_id=meeting_id, version=int(last or 0) + 1, input_sources=list(sources),
                               transcript_id=transcript_id, prompt_version=PROMPT_VERSION,
                               requested_by_user_id=requested_by, auto=bool(auto))
        add(session, summary)
        try:
            session.flush()
            break
        except IntegrityError:
            session.rollback()   # concurrent version number or auto-summary uniqueness hit
            if auto and transcript_id:
                existing = session.exec(
                    select(FacAiSummary).where(
                        FacAiSummary.transcript_id == transcript_id,
                        FacAiSummary.auto == True,  # noqa: E712
                    )
                ).first()
                if existing is not None:
                    return summary_dtos([existing])[0]
            if attempt == 2:
                raise
    jobs.enqueue(JOB_SUMMARIZE, {"summaryId": summary.id}, dedupe_key=f"summarize:{summary.id}", max_attempts=1,
                 session=session)
    audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.ai_summary_requested",
                 actor=actor, meta=meta,
                 metadata={"summaryId": summary.id, "version": summary.version, "sources": list(sources), "auto": bool(auto)})
    session.commit()
    return summary_dtos([summary])[0]


def _find_summary(session, meeting_id: str, summary_id: str) -> FacAiSummary:
    s = session.exec(select(FacAiSummary).where(FacAiSummary.id == str(summary_id),
                                                FacAiSummary.meeting_id == meeting_id)).first()
    if s is None:
        raise FacError.not_found("Summary")
    return s


def get_summary(session, meeting_id: str, summary_id: str, principal) -> dict:
    m, _ = load_meeting(session, meeting_id, principal)
    return summary_dtos([_find_summary(session, m.id, summary_id)])[0]


def update_draft(session, meeting_id: str, summary_id: str, draft: SummaryDraft, principal, meta=None) -> dict:
    m, _ = editable(session, meeting_id, principal)
    s = _find_summary(session, m.id, summary_id)
    if s.status != "READY":
        raise FacError.bad_request("This summary is not ready yet")
    s.edited_output = draft.model_dump()
    session.add(s)
    audit.record(session, entity_type="Meeting", entity_id=m.id, action="meeting.ai_summary_edited", actor=principal,
                 meta=meta, metadata={"summaryId": s.id})
    session.commit()
    return summary_dtos([s])[0]


def save_into_minutes(session, meeting_id: str, summary_id: str, principal, meta=None) -> dict:
    """Writes discussion points, decisions and the ticked action items (source AI) exactly once."""
    from .ai_auto_minutes import write_draft
    m, _ = editable(session, meeting_id, principal)
    s = _find_summary(session, m.id, summary_id)
    if s.status != "READY":
        raise FacError.bad_request("This summary is not ready yet")
    if s.is_saved:
        raise FacError.conflict("This summary was already saved into the minutes")
    draft = SummaryDraft.model_validate(s.edited_output if s.edited_output is not None else s.output)
    # Claim first so a double click can't save twice (the row lock serialises concurrent saves).
    claimed = session.execute(update(FacAiSummary).where(FacAiSummary.id == s.id, FacAiSummary.is_saved == False)  # noqa: E712
                              .values(is_saved=True, saved_by_user_id=principal.user_id, saved_at=utcnow(),
                                      updated_at=utcnow())
                              .execution_options(synchronize_session=False)).rowcount
    if not claimed:
        session.rollback()
        raise FacError.conflict("This summary was already saved into the minutes")
    counts = write_draft(session, m.id, draft, principal.user_id, actor=principal, meta=meta)
    audit.record(session, entity_type="Meeting", entity_id=m.id, action="meeting.ai_summary_saved", actor=principal,
                 meta=meta, metadata={"summaryId": s.id, **counts})
    session.commit()
    session.refresh(s)
    return summary_dtos([s])[0]
