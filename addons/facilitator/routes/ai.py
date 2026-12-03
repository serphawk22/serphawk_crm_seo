"""Recordings, transcripts and AI summaries (TS routes/ai.ts, AiController): /meetings/{meetingId}/ai/...

Access derives from the meeting (unreadable -> 404, not allowed to edit minutes -> 403). Summary requests and
upload URLs are rate-limited per tenant (services/ai.py)."""
from fastapi import Depends, Request

from ..ai.schemas import (CreateSummaryInput, CreateTranscriptInput, RecordingUploadInput, UpdateSummaryDraftInput,
                          UpdateTranscriptInput)
from ..context import Principal, current_principal, request_meta
from ..db import get_fac_session
from ..services import ai as service
from ..services import ai_jobs  # noqa: F401  (registers the AI job handlers and schedules)
from .base import fac_router

router = fac_router()
BASE = "/meetings/{meeting_id}/ai"


@router.get(BASE)
def ai_overview(meeting_id: str, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.overview(session, meeting_id, p)


@router.post(BASE + "/summaries", status_code=201)
def request_summary(meeting_id: str, body: CreateSummaryInput, request: Request,
                    p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.request_summary(session, meeting_id, body, p, meta=request_meta(request))


@router.get(BASE + "/summaries/{summary_id}")
def get_summary(meeting_id: str, summary_id: str, p: Principal = Depends(current_principal),
                session=Depends(get_fac_session)):
    return service.get_summary(session, meeting_id, summary_id, p)


@router.patch(BASE + "/summaries/{summary_id}")
def update_summary_draft(meeting_id: str, summary_id: str, body: UpdateSummaryDraftInput, request: Request,
                         p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.update_draft(session, meeting_id, summary_id, body.draft, p, meta=request_meta(request))


@router.post(BASE + "/summaries/{summary_id}/save", status_code=200)
def save_summary(meeting_id: str, summary_id: str, request: Request, p: Principal = Depends(current_principal),
                 session=Depends(get_fac_session)):
    return service.save_into_minutes(session, meeting_id, summary_id, p, meta=request_meta(request))


@router.post(BASE + "/transcripts", status_code=201)
def add_transcript(meeting_id: str, body: CreateTranscriptInput, request: Request,
                   p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.add_transcript(session, meeting_id, body, p, meta=request_meta(request))


@router.patch(BASE + "/transcripts/{transcript_id}")
def edit_transcript(meeting_id: str, transcript_id: str, body: UpdateTranscriptInput, request: Request,
                    p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.edit_transcript(session, meeting_id, transcript_id, body.editedText, p, meta=request_meta(request))


@router.delete(BASE + "/transcripts/{transcript_id}")
def delete_transcript(meeting_id: str, transcript_id: str, request: Request,
                      p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.delete_transcript(session, meeting_id, transcript_id, p, meta=request_meta(request))


@router.post(BASE + "/recordings/upload-url", status_code=201)
def recording_upload_url(meeting_id: str, body: RecordingUploadInput, request: Request,
                         p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.create_upload(session, meeting_id, body, p, meta=request_meta(request))


@router.post(BASE + "/recordings/{recording_id}/confirm", status_code=200)
def confirm_recording(meeting_id: str, recording_id: str, request: Request,
                      p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.confirm_upload(session, meeting_id, recording_id, p, meta=request_meta(request))


@router.get(BASE + "/recordings/{recording_id}/download-url", status_code=200)
def get_recording_download_url(meeting_id: str, recording_id: str, request: Request,
                               p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.get_download_url(session, meeting_id, recording_id, p, meta=request_meta(request))

