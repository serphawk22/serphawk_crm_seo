"""
Summary job (TS summarizer.service.ts), run inside the summary's tenant.

Builds the context (meeting, participants, companies, outcome options, human notes, transcript), refuses to
summarize (almost) nothing (MIN_SUMMARY_INPUT_CHARS - the model would invent a meeting), uses a single pass up
to SINGLE_PASS_MAX_CHARS and map-reduce above, converts the output into the editable draft, then publishes
``summary.ready`` and - for automatic summaries - fills the minutes. Errors are stored without upstream
details or content.
"""
import json
import logging
from typing import List, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import case
from sqlmodel import select

from .. import audit, directory, events
from ..ai import get_provider
from ..ai.assignee import Candidate
from ..ai.prompt import (MAP_CHUNK_CHARS, SINGLE_PASS_MAX_CHARS, Participant, SummaryContext, system_prompt, to_draft,
                         user_prompt)
from ..ai.schemas import MIN_SUMMARY_INPUT_CHARS
from ..ai.text import chunk_text
from ..db import session_scope
from ..models import FacAiSummary, FacMeeting, FacMeetingCompany, FacNote, FacParticipant, FacTranscript
from . import settings as settings_service

log = logging.getLogger("facilitator.ai")

NOT_ENOUGH_INPUT = ("There is not enough speech or notes to summarize. Check that the recording has audible speech, "
                    "or add notes.")
GENERATION_FAILED = "The AI summary could not be generated. Try again in a moment."

_ROLE_ORDER = case({"ORGANIZER": 0, "REQUIRED": 1, "OPTIONAL": 2}, value=FacParticipant.role, else_=3)


def _fmt_time(dt, tz: ZoneInfo) -> str:
    local = dt.astimezone(tz)
    return f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


def build_context(session, s: FacAiSummary) -> Tuple[SummaryContext, List[Candidate]]:
    m = session.exec(select(FacMeeting).where(FacMeeting.id == s.meeting_id)).one()
    parts = session.exec(select(FacParticipant).where(FacParticipant.meeting_id == m.id)
                         .order_by(_ROLE_ORDER, FacParticipant.created_at)).all()
    company_rows = session.exec(select(FacMeetingCompany).where(FacMeetingCompany.meeting_id == m.id)).all()
    refs = [f"client:{c.client_id}" if c.client_id else f"lead:{c.lead_id}" for c in company_rows
            if c.client_id or c.lead_id]
    contacts = directory.contacts_by_ids([p.contact_id for p in parts if p.contact_id])
    contact_refs = [c["companyId"] for c in contacts.values() if c.get("companyId")]
    companies = directory.companies_by_refs(list(dict.fromkeys(refs + contact_refs))) if (refs or contact_refs) else {}

    sources = list(s.input_sources or [])
    notes = None
    if "NOTES" in sources:
        note = session.exec(select(FacNote).where(FacNote.meeting_id == m.id, FacNote.ai_summary_id.is_(None))).first()
        notes = ((note.content_text or "").strip() or None) if note else None
    transcript = None
    if "TRANSCRIPT" in sources and s.transcript_id:
        t = session.exec(select(FacTranscript).where(FacTranscript.id == s.transcript_id)).first()
        if t is not None:
            transcript = ((t.edited_text if t.edited_text is not None else t.text) or "").strip() or None
    settings = settings_service.get_settings(session)

    try:
        tz = ZoneInfo(m.timezone)
        tz_name = m.timezone
    except Exception:  # noqa: BLE001
        tz, tz_name = ZoneInfo("UTC"), "UTC"
    start = m.start_at.astimezone(tz)
    when = (f"{start.strftime('%A')}, {start.strftime('%B')} {start.day}, {start.year}, "
            f"{_fmt_time(m.start_at, tz)} – {_fmt_time(m.end_at, tz)} ({tz_name})")

    def company_of(p: FacParticipant) -> Optional[str]:
        ref = (contacts.get(p.contact_id) or {}).get("companyId") if p.contact_id else None
        return (companies.get(ref) or {}).get("name") if ref else None

    ctx = SummaryContext(
        title=m.title, when=when, meeting_date=start.date().isoformat(), timezone=tz_name,
        participants=[Participant(p.name, p.role, p.kind == "INTERNAL", company_of(p)) for p in parts],
        companies=[(companies.get(r) or {}).get("name") for r in refs if (companies.get(r) or {}).get("name")],
        outcomes=[{"key": o["key"], "label": o["label"]} for o in settings["outcomeOptions"]],
        notes=notes, transcript=transcript)
    internal = {p.user_id for p in parts if p.user_id}
    users = directory.search_users("", limit=100)
    candidates = [Candidate(id=str(u["id"]), name=u["name"] or "", email=u["email"] or "", participant=u["id"] in internal)
                  for u in users if u.get("isActive")]
    return ctx, candidates


def _set(summary_id: str, **values) -> None:
    with session_scope() as session:
        row = session.exec(select(FacAiSummary).where(FacAiSummary.id == summary_id)).one()
        for k, v in values.items():
            setattr(row, k, v)
        session.add(row)


def run_summary(summary_id: str) -> None:
    provider = get_provider()
    with session_scope() as session:
        s = session.exec(select(FacAiSummary).where(FacAiSummary.id == summary_id)).first()
        if s is None or s.status == "READY":
            return
        s.status, s.error = "PROCESSING", None
        session.add(s)
        session.flush()
        session.expunge(s)
    try:
        with session_scope() as session:
            ctx, candidates = build_context(session, s)
        system = system_prompt(ctx.outcomes)
        total = len(ctx.notes or "") + len(ctx.transcript or "")
        # Never ask the model to summarize nothing: it would invent a plausible meeting.
        if total < MIN_SUMMARY_INPUT_CHARS:
            _set(s.id, status="FAILED", error=NOT_ENOUGH_INPUT)
            return
        usage_in = usage_out = 0
        model = provider.summary_model or ""
        if total <= SINGLE_PASS_MAX_CHARS:
            r = provider.summarize(system, user_prompt(ctx, notes=ctx.notes, transcript=ctx.transcript))
            usage_in, usage_out, output, model = r.usage.input_tokens, r.usage.output_tokens, r.output, r.model
        else:
            # Map: summarize transcript parts; reduce: merge the partials (plus notes) into one.
            pieces = chunk_text(ctx.transcript or "", MAP_CHUNK_CHARS)
            partials = []
            for i, piece in enumerate(pieces):
                r = provider.summarize(system, user_prompt(ctx, transcript=f"(part {i + 1} of {len(pieces)})\n{piece}"))
                usage_in += r.usage.input_tokens
                usage_out += r.usage.output_tokens
                partials.append(r.output)
                model = r.model
            r = provider.summarize(system, user_prompt(ctx, notes=ctx.notes, partials=json.dumps(partials, ensure_ascii=False)))
            usage_in += r.usage.input_tokens
            usage_out += r.usage.output_tokens
            output = r.output
        draft = to_draft(output, ctx.meeting_date, [o["key"] for o in ctx.outcomes], candidates)
        with session_scope() as session:
            row = session.exec(select(FacAiSummary).where(FacAiSummary.id == s.id)).one()
            row.status, row.output, row.model = "READY", draft, model
            row.input_tokens, row.output_tokens = usage_in, usage_out
            session.add(row)
            audit.record(session, entity_type="Meeting", entity_id=s.meeting_id, action="meeting.ai_summary_generated",
                         metadata={"summaryId": s.id, "version": s.version, "model": model, "inputTokens": usage_in,
                                   "outputTokens": usage_out, "actionItems": len(draft["actionItems"])})
        events.publish({"type": "summary.ready", "tenantId": s.tenant_id, "tenant_id": s.tenant_id, "actorId": s.requested_by_user_id,
                        "meetingId": s.meeting_id, "summaryId": s.id})
    except Exception as exc:  # noqa: BLE001 - stored without upstream details or content
        log.warning("Summary %s failed: %s", s.id, type(exc).__name__)
        _set(s.id, status="FAILED", error=GENERATION_FAILED)
        events.publish({
            "type": "ai.processing_failed",
            "tenant_id": s.tenant_id,
            "meeting_id": s.meeting_id,
            "stage": "summarization",
            "error": GENERATION_FAILED,
        })
        return
    # Automatic summaries go straight into the notes/minutes. Kept apart: a failure here keeps the draft.
    if s.auto:
        try:
            from .ai_auto_minutes import apply_automatic
            apply_automatic(s.id)
        except Exception as exc:  # noqa: BLE001
            log.warning("Auto-filling minutes from summary %s failed: %s", s.id, type(exc).__name__)
