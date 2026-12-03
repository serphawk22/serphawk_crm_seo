"""
Recording transcription job and audio retention (TS transcriber.service.ts).

  * run_transcription: download the audio from S3, split it with ffmpeg into 10-minute 16 kHz mono chunks,
    transcribe each with name/company keyword hints (plus the previous chunk's tail as prompt), store the
    transcript with per-chunk segments, then auto-queue a summary (aiAutoSummarize). Finished chunks are kept
    in the job's payload (``progress``) so a retried attempt resumes instead of paying twice. Silence -> the
    recording is FAILED with "No clear speech was detected" and nothing is summarized. A missing ffmpeg fails
    the recording at once with a clear message (no retries).
  * enforce_retention: daily, cross-tenant - delete audio past the tenant's retention; the transcript stays.
"""
import logging
import os
import shutil
import tempfile
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import text
from sqlmodel import select

from .. import audit, db, storage
from ..ai import audio, get_provider
from ..db import session_scope, system_context, utcnow
from ..models import FacMeeting, FacMeetingCompany, FacNote, FacParticipant, FacRecording, FacTranscript
from . import settings as settings_service

log = logging.getLogger("facilitator.ai")

NO_SPEECH = ('No clear speech was detected. Speak close to the microphone, or for online calls choose "Online call" '
             'and turn on "Share tab audio".')
FAILED = "Transcription failed. Check the file has an audio track and try again."
NO_FFMPEG = ("Transcription is not available on this server yet (the audio tool ffmpeg is not installed). "
             "Ask your administrator to install it, then upload the recording again.")
NO_AUDIO = "No audio track was found in the recording."


def _hints(session, meeting_id: str):
    """Names and companies help speech-to-text spell them right."""
    from .. import directory
    m = session.exec(select(FacMeeting).where(FacMeeting.id == meeting_id)).one()
    names = [p.name for p in session.exec(select(FacParticipant).where(FacParticipant.meeting_id == meeting_id)).all()]
    rows = session.exec(select(FacMeetingCompany).where(FacMeetingCompany.meeting_id == meeting_id)).all()
    refs = [f"client:{c.client_id}" if c.client_id else f"lead:{c.lead_id}" for c in rows if c.client_id or c.lead_id]
    companies = []
    if refs:
        try:
            found = directory.companies_by_refs(refs)
            companies = [found[r]["name"] for r in refs if r in found]
        except Exception:  # noqa: BLE001 - hints are best effort
            companies = []
    keywords = list(dict.fromkeys(n for n in names + companies if n))
    return keywords, f'Business meeting "{m.title}". People and companies: {", ".join(keywords)}.'


def _save_progress(job_id: Optional[str], index: int, chunk_text: str) -> None:
    if not job_id:
        return
    with db.get_engine().begin() as conn:
        conn.execute(text(
            "UPDATE fac_jobs SET payload = payload || jsonb_build_object('progress', "
            "COALESCE(payload->'progress', '{}'::jsonb) || jsonb_build_object(CAST(:i AS TEXT), CAST(:t AS TEXT))), "
            "updated_at = now() WHERE id = :id"), {"id": job_id, "i": str(index), "t": chunk_text})


def _clear_progress(job_id: Optional[str]) -> None:
    if not job_id:
        return
    with db.get_engine().begin() as conn:
        conn.execute(text("UPDATE fac_jobs SET payload = payload - 'progress', updated_at = now() WHERE id = :id"),
                     {"id": job_id})


def _update(recording_id: str, **values) -> None:
    with session_scope() as session:
        rec = session.exec(select(FacRecording).where(FacRecording.id == recording_id)).one()
        for k, v in values.items():
            setattr(rec, k, v)
        session.add(rec)


def _fail_now(rec: FacRecording, error: str, action: str, metadata: dict) -> None:
    with session_scope() as session:
        row = session.exec(select(FacRecording).where(FacRecording.id == rec.id)).one()
        row.status, row.error = "FAILED", error
        session.add(row)
        audit.record(session, entity_type="Meeting", entity_id=rec.meeting_id, action=action, metadata=metadata)
    from .. import events
    events.publish({
        "type": "ai.processing_failed",
        "tenant_id": rec.tenant_id,
        "meeting_id": rec.meeting_id,
        "stage": "transcription",
        "error": error,
    })


def run_transcription(recording_id: str, attempt: int = 1, max_attempts: int = 1, job_id: Optional[str] = None,
                      progress: Optional[dict] = None) -> None:
    provider = get_provider()
    with session_scope() as session:
        rec = session.exec(select(FacRecording).where(FacRecording.id == recording_id)).first()
        if rec is None or rec.status == "TRANSCRIBED" or rec.audio_deleted_at is not None:
            return
        rec.status, rec.error = "PROCESSING", None
        session.add(rec)
        session.flush()
        session.expunge(rec)
    done = {str(k): v for k, v in (progress or {}).items()}
    workdir = tempfile.mkdtemp(prefix="fac-rec-")
    try:
        if not audio.ffmpeg_available():
            raise audio.FfmpegMissing()
        source = os.path.join(workdir, "input")
        if rec.storage_backend:
            storage.download_to(rec.storage_key, source, backend=rec.storage_backend)
        else:
            storage.download_to(rec.storage_key, source)
        duration = audio.probe_duration(source)
        chunks = audio.split_audio(source, workdir)
        with session_scope() as session:
            keywords, hint = _hints(session, rec.meeting_id)
        texts, language = [], None
        for i, name in enumerate(chunks):
            if str(i) in done:
                texts.append(done[str(i)])
                continue
            tail = texts[-1][-300:] if texts and texts[-1] else ""
            prompt = "\n".join(x for x in (hint, f"Previously: …{tail}" if tail else None) if x)
            r = provider.transcribe(os.path.join(workdir, name), name, prompt=prompt, keywords=keywords)
            chunk = (r.text or "").strip()
            texts.append(chunk)
            language = language or r.language
            done[str(i)] = chunk
            _save_progress(job_id, i, chunk)
        dur = round(duration) if duration else rec.duration_sec   # recorder webm: keep the recorder's value
        segments = [{"startSec": i * audio.CHUNK_SECONDS,
                     "endSec": min((i + 1) * audio.CHUNK_SECONDS, round(duration)) if duration else (i + 1) * audio.CHUNK_SECONDS,
                     "text": t} for i, t in enumerate(texts)]
        full = "\n\n".join(t for t in texts if t).strip()
        if len(full) < 20:
            # Silence / no speech: no empty transcript, nothing to summarize.
            with session_scope() as session:
                row = session.exec(select(FacRecording).where(FacRecording.id == rec.id)).one()
                row.status, row.duration_sec, row.error = "FAILED", dur, NO_SPEECH
                session.add(row)
                audit.record(session, entity_type="Meeting", entity_id=rec.meeting_id,
                             action="meeting.recording_no_speech", metadata={"recordingId": rec.id, "chunks": len(chunks)})
            _clear_progress(job_id)
            return
        with session_scope() as session:
            transcript = FacTranscript(meeting_id=rec.meeting_id, recording_id=rec.id, source="RECORDING", text=full,
                                       segments=segments, language=language, model=provider.transcribe_model,
                                       created_by_user_id=rec.uploaded_by_user_id)
            session.add(transcript)
            row = session.exec(select(FacRecording).where(FacRecording.id == rec.id)).one()
            row.status, row.duration_sec, row.error = "TRANSCRIBED", dur, None
            session.add(row)
            session.flush()
            audit.record(session, entity_type="Meeting", entity_id=rec.meeting_id, action="meeting.recording_transcribed",
                         metadata={"recordingId": rec.id, "transcriptId": transcript.id, "chunks": len(chunks),
                                   "durationSec": dur})
            transcript_id = transcript.id
        _clear_progress(job_id)
    except audio.FfmpegMissing:
        log.warning("Recording %s: ffmpeg is not installed; transcription unavailable", rec.id)
        _fail_now(rec, NO_FFMPEG, "meeting.recording_failed", {"recordingId": rec.id, "reason": "ffmpeg_missing"})
        _clear_progress(job_id)
        return
    except audio.NoAudioTrack:
        _fail_now(rec, NO_AUDIO, "meeting.recording_failed", {"recordingId": rec.id, "reason": "no_audio_track"})
        _clear_progress(job_id)
        return
    except Exception as exc:  # noqa: BLE001
        final = attempt >= max_attempts
        log.warning("Recording %s transcription failed (attempt %s/%s): %s", rec.id, attempt, max_attempts,
                    type(exc).__name__)
        _update(rec.id, status="FAILED" if final else "UPLOADED", error=FAILED if final else None)
        if final:
            _clear_progress(job_id)
            from .. import events
            events.publish({
                "type": "ai.processing_failed",
                "tenant_id": rec.tenant_id,
                "meeting_id": rec.meeting_id,
                "stage": "transcription",
                "error": FAILED,
            })
            return
        raise   # retried by the job queue; finished chunks are reused
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    # Auto-summarize the new transcript (aiAutoSummarize, default on).
    from .ai import enqueue_summary
    with session_scope() as session:
        s = settings_service.get_settings(session)
        if s["aiEnabled"] and s["aiAutoSummarize"] and provider.configured:
            note = session.exec(select(FacNote).where(FacNote.meeting_id == rec.meeting_id,
                                                      FacNote.ai_summary_id.is_(None))).first()
            has_notes = bool(note and (note.content_text or "").strip())
            enqueue_summary(session, rec.meeting_id, ["TRANSCRIPT", "NOTES"] if has_notes else ["TRANSCRIPT"],
                            transcript_id, rec.uploaded_by_user_id, auto=True)


ABANDONED_UPLOAD_GRACE_HOURS = 24


def cleanup_abandoned_uploads(now: Optional[datetime] = None) -> int:
    """Clean up PENDING_UPLOAD recordings older than 24h (well past the 15-min upload URL expiry).

    Never deletes UPLOADED, PROCESSING, TRANSCRIBED, or FAILED recordings. Storage deletion failures
    leave the row as PENDING_UPLOAD so the next run can retry.
    """
    from .ai_auto_minutes import run_as_tenant
    now = now or utcnow()
    cutoff = now - timedelta(hours=ABANDONED_UPLOAD_GRACE_HOURS)
    with system_context(), session_scope() as session:
        due = session.exec(
            select(FacRecording.id, FacRecording.tenant_id, FacRecording.storage_key,
                   FacRecording.storage_backend, FacRecording.meeting_id)
            .where(
                FacRecording.status == "PENDING_UPLOAD",
                FacRecording.audio_deleted_at.is_(None),
                FacRecording.created_at < cutoff,
            )
            .limit(500)
        ).all()
    cleaned = 0
    for rid, tid, key, backend, meeting_id in due:
        def _clean(rid=rid, tid=tid, key=key, backend=backend, meeting_id=meeting_id) -> bool:
            with session_scope() as session:
                row = session.exec(
                    select(FacRecording)
                    .where(
                        FacRecording.id == rid,
                        FacRecording.status == "PENDING_UPLOAD",
                        FacRecording.audio_deleted_at.is_(None),
                    )
                    .with_for_update(skip_locked=True)
                ).first()
                if row is None:
                    return False
                if not key or not key.startswith(f"tenants/{tid}/"):
                    log.warning("Skipping cross-tenant abandoned recording %s", rid)
                    return False
                try:
                    effective_backend = row.storage_backend or backend
                    if effective_backend:
                        storage.delete(key, backend=effective_backend)
                    else:
                        storage.delete(key)
                except Exception as exc:  # noqa: BLE001 - keep PENDING_UPLOAD so next run retries
                    log.warning("Could not delete abandoned upload %s: %s", rid, type(exc).__name__)
                    return False
                row.audio_deleted_at = now
                row.status = "EXPIRED"
                session.add(row)
                audit.record(
                    session,
                    entity_type="Meeting",
                    entity_id=meeting_id,
                    action="meeting.recording_abandoned_cleaned",
                    metadata={"recordingId": rid},
                )
                return True

        if run_as_tenant(tid, _clean):
            cleaned += 1
    return cleaned


def enforce_retention(now: Optional[datetime] = None) -> int:
    """Delete audio past retention and clean up abandoned PENDING_UPLOAD objects (cross-tenant)."""
    from .ai_auto_minutes import run_as_tenant
    now = now or utcnow()
    with system_context(), session_scope() as session:
        due = session.exec(select(FacRecording.id, FacRecording.tenant_id, FacRecording.storage_key,
                                  FacRecording.storage_backend, FacRecording.meeting_id)
                           .where(FacRecording.expires_at < now, FacRecording.audio_deleted_at.is_(None))
                           .limit(500)).all()
    for rid, tid, key, backend, meeting_id in due:
        try:
            if backend:
                storage.delete(key, backend=backend)
            else:
                storage.delete(key)
        except Exception as exc:  # noqa: BLE001 - already gone / storage hiccup: still mark it
            log.warning("Could not delete audio of recording %s: %s", rid, type(exc).__name__)

        def mark(rid=rid, meeting_id=meeting_id):
            with session_scope() as session:
                row = session.exec(select(FacRecording).where(FacRecording.id == rid)).one()
                row.audio_deleted_at, row.status = now, "EXPIRED"
                session.add(row)
                audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.recording_expired",
                             metadata={"recordingId": rid})
        run_as_tenant(tid, mark)
    abandoned = cleanup_abandoned_uploads(now)
    return len(due) + abandoned
