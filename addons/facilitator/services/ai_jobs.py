"""AI job handlers and recurring schedules (TS ai-workers.service.ts), registered on import (routes/ai.py
imports this module, and the add-on imports every route module).

  ai.summarize            {summaryId}     one attempt (a failed summary is stored as FAILED; users regenerate)
  ai.transcribe           {recordingId}   3 attempts, 30 s exponential back-off, chunk progress kept in payload
  ai.ended_meetings       (system)        every 5 minutes
  ai.recording_retention  (system)        daily 03:30 UTC
"""
from .. import jobs
from .ai import JOB_SUMMARIZE, JOB_TRANSCRIBE
from .recall import (
    JOB_RECALL_SYNC_RECORDING,
    JOB_RECALL_SYNC_TRANSCRIPT,
    JOB_RECALL_TRANSCRIPT_FAILED,
)

JOB_ENDED_MEETINGS = "ai.ended_meetings"
JOB_RETENTION = "ai.recording_retention"


def _summarize(payload: dict, job) -> None:
    from .ai_summarizer import run_summary
    run_summary(str(payload["summaryId"]))


def _transcribe(payload: dict, job) -> None:
    from .ai_transcriber import run_transcription
    run_transcription(str(payload["recordingId"]), attempt=job.attempts, max_attempts=job.max_attempts,
                      job_id=job.id, progress=payload.get("progress"))


def _ended_meetings(payload: dict, job) -> None:
    from .ai_auto_minutes import ended_meetings_sweep
    ended_meetings_sweep()


def _retention(payload: dict, job) -> None:
    from .ai_transcriber import enforce_retention
    enforce_retention()


def _recall_sync_recording(payload: dict, job) -> None:
    from .recall import sync_recording
    sync_recording(payload)


def _recall_sync_transcript(payload: dict, job) -> None:
    from .recall import sync_transcript
    sync_transcript(payload)


def _recall_transcript_failed(payload: dict, job) -> None:
    from .recall import handle_transcript_failed
    handle_transcript_failed(payload)


jobs.register(JOB_SUMMARIZE, _summarize, max_attempts=1)
jobs.register(JOB_TRANSCRIBE, _transcribe, max_attempts=3, backoff_base=30)
jobs.register(JOB_ENDED_MEETINGS, _ended_meetings, max_attempts=1)
jobs.register(JOB_RETENTION, _retention, max_attempts=3)
jobs.register(JOB_RECALL_SYNC_RECORDING, _recall_sync_recording, max_attempts=4, backoff_base=15)
jobs.register(JOB_RECALL_SYNC_TRANSCRIPT, _recall_sync_transcript, max_attempts=4, backoff_base=15)
jobs.register(JOB_RECALL_TRANSCRIPT_FAILED, _recall_transcript_failed, max_attempts=1)
jobs.schedule("ai-ended-meetings", JOB_ENDED_MEETINGS, every_seconds=5 * 60)
jobs.schedule("ai-recording-retention", JOB_RETENTION, daily_at="03:30")
