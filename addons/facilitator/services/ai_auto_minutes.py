"""
Automatic notes & minutes (TS auto-minutes.service.ts + ended-meetings.sweep.ts).

  * write_draft: discussion points, decisions and ticked action items -> fac_minutes_items / fac_action_items
    (source AI), rows inserted directly through the caller's FacSession (the minutes area owns the endpoints).
    Action items only - never tasks.
  * apply_automatic: an automatic summary that became READY fills the minutes once per meeting, and the notes
    only when nobody wrote any (marker fac_notes.ai_summary_id). Publishes ``minutes.auto_filled`` (the
    notifications area emails the owner "Minutes ready to review").
  * ended_meetings_sweep: meetings that ended 30+ minutes ago (within 24 h) with notes but no audio/summary get
    an automatic summary from the notes.
"""
import logging
from datetime import date, datetime, timedelta
from typing import Iterable, Optional

from sqlalchemy import func, text, update
from sqlmodel import select

from .. import audit, directory, events
from ..ai import get_provider
from ..ai.schemas import SummaryDraft
from ..ai.text import tiptap_to_text
from ..db import add, require_tenant, session_scope, system_context, tenant_context, utcnow
from ..models import FacActionItem, FacAiSummary, FacMeeting, FacMeetingCompany, FacMinutesItem, FacNote, FacTask
from . import settings as settings_service

log = logging.getLogger("facilitator.ai")

AFTER_END_SECONDS = 30 * 60      # wait so a recording made in the meeting can arrive first
LOOKBACK_SECONDS = 24 * 3600     # a first deploy must not summarize old history
MIN_NOTES_CHARS = 40
SWEEP_BATCH = 50


# ───────────────────────── notes document ─────────────────────────

def _text(t: str) -> dict:
    return {"type": "text", "text": t}


def _para(t: str) -> dict:
    return {"type": "paragraph", "content": [_text(t)] if t.strip() else []}


def _heading(t: str) -> dict:
    return {"type": "heading", "attrs": {"level": 3}, "content": [_text(t)]}


def notes_doc_from_draft(draft: SummaryDraft) -> dict:
    """The notes written when a meeting had none: overview + open questions."""
    import re
    content = [
        {"type": "paragraph", "content": [{**_text("AI summary, written automatically after the meeting. Edit freely."),
                                           "marks": [{"type": "italic"}]}]},
        _heading("Summary"),
        *[_para(p) for p in re.split(r"\n{2,}", draft.summary) if p.strip()],
    ]
    if draft.openQuestions:
        content += [_heading("Open questions"),
                    {"type": "bulletList", "content": [{"type": "listItem", "content": [_para(q)]}
                                                       for q in draft.openQuestions]}]
    return {"type": "doc", "content": content}


# ───────────────────────── write into minutes ─────────────────────────

def _next_position(session, model, meeting_id: str, *where) -> int:
    last = session.exec(select(func.max(model.position)).where(model.meeting_id == meeting_id, *where)).one()
    return -1 if last is None else int(last)


def write_draft(session, meeting_id: str, draft: SummaryDraft, actor_id: Optional[int], actor=None, meta=None) -> dict:
    """Insert the draft's minutes rows (source AI) in ``session`` (not committed). Assignees must still be
    active users of the tenant; otherwise the owner name is kept as free text."""
    wanted = [a for a in draft.actionItems if a.include]
    ids = {int(a.assigneeUserId) for a in wanted if a.assigneeUserId}
    active = {uid for uid, u in directory.users_by_ids(ids).items() if u.get("isActive")} if ids else set()
    for kind, texts in (("DISCUSSION_POINT", draft.keyDiscussionPoints), ("DECISION", draft.decisions)):
        pos = _next_position(session, FacMinutesItem, meeting_id, FacMinutesItem.type == kind)
        for t in texts:
            pos += 1
            item = FacMinutesItem(meeting_id=meeting_id, type=kind, text=t[:2000], position=pos, source="AI",
                                  created_by_user_id=actor_id)
            add(session, item)
            session.flush()
            audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.minutes_item_added",
                         actor=actor, meta=meta, metadata={"itemId": item.id, "type": kind})
    pos = _next_position(session, FacActionItem, meeting_id)
    tid = require_tenant()
    meeting = session.exec(select(FacMeeting).where(FacMeeting.id == meeting_id)).first()
    owner_fallback = actor_id or (meeting.owner_user_id if meeting else None)
    company_row = session.exec(
        select(FacMeetingCompany).where(FacMeetingCompany.meeting_id == meeting_id).order_by(FacMeetingCompany.created_at)
    ).first()
    client_id = company_row.client_id if company_row else None
    lead_id = company_row.lead_id if company_row else None

    try:
        from . import settings as settings_service
        sync_enabled = bool(settings_service.get_settings(session).get("syncCrmTasks", True))
    except Exception:
        sync_enabled = True

    for a in wanted:
        pos += 1
        assignee = int(a.assigneeUserId) if a.assigneeUserId and int(a.assigneeUserId) in active else None
        row = FacActionItem(meeting_id=meeting_id, title=a.title[:300], description=a.description,
                            assignee_user_id=assignee, assignee_name=None if assignee else a.ownerName,
                            due_date=date.fromisoformat(a.dueDate) if a.dueDate else None,
                            priority=a.priority or "MEDIUM", position=pos, source="AI", created_by_user_id=owner_fallback)
        add(session, row)
        session.flush()

        # Always mirror AI action item into Facilitator -> Tasks (FacTask)
        fac_task = session.exec(select(FacTask).where(
            FacTask.tenant_id == tid,
            FacTask.action_item_id == row.id,
            FacTask.deleted_at.is_(None),
        )).first()
        if not fac_task:
            fac_task = FacTask(
                tenant_id=tid,
                title=row.title,
                description=row.description,
                status="TODO",
                priority=(row.priority or "MEDIUM").upper(),
                due_date=row.due_date,
                assignee_user_id=row.assignee_user_id,
                created_by_user_id=owner_fallback,
                meeting_id=meeting_id,
                action_item_id=row.id,
                client_id=client_id,
                lead_id=lead_id,
            )
            add(session, fac_task)
            session.flush()

        # If sync_crm_tasks is enabled in settings, auto-sync to CRM Task & Task Sheet (/task-sheet)
        if sync_enabled:
            try:
                from modules.crm_tasks import create_crm_task
                priority_map = {"LOW": "Low", "MEDIUM": "Medium", "HIGH": "High", "URGENT": "Urgent"}
                crm_res = create_crm_task({
                    "title": row.title,
                    "description": row.description,
                    "status": "Todo",
                    "priority": priority_map.get((row.priority or "MEDIUM").upper(), "Medium"),
                    "due_date": row.due_date.isoformat() if row.due_date else None,
                    "assigned_to": row.assignee_user_id or owner_fallback,
                    "client_id": client_id,
                    "lead_id": lead_id,
                    "created_by": owner_fallback,
                    "meeting_id": meeting_id,
                    "action_item_id": row.id,
                    "fac_task_id": fac_task.id,
                }, tenant_id=tid, actor_user_id=owner_fallback)
                if crm_res and crm_res.get("task"):
                    now = utcnow()
                    crm_tid = crm_res["task"]["id"]
                    row.crm_task_id = crm_tid
                    row.crm_sync_status = "SYNCED"
                    row.crm_synced_at = now
                    fac_task.crm_task_id = crm_tid
                    fac_task.crm_sync_status = "SYNCED"
                    fac_task.crm_synced_at = now
                    session.add(row)
                    session.add(fac_task)
                    session.flush()
            except Exception as exc:
                log.warning("Could not auto-sync AI action item to CRM task: %s", exc)

        audit.record(session, entity_type="Meeting", entity_id=meeting_id, action="meeting.action_item_added",
                     actor=actor, meta=meta, metadata={"actionItemId": row.id, "title": row.title})
    return {"discussionPoints": len(draft.keyDiscussionPoints), "decisions": len(draft.decisions),
            "actionItems": len(wanted)}


def _fill_empty_notes(session, meeting_id: str, summary_id: str, draft: SummaryDraft) -> bool:
    """Write the summary into the notes only when nobody wrote any; never overwrite."""
    if not draft.summary.strip():
        return False
    doc = notes_doc_from_draft(draft)
    content_text = tiptap_to_text(doc)
    existing = session.exec(select(FacNote).where(FacNote.meeting_id == meeting_id)).first()
    if existing is None:
        add(session, FacNote(meeting_id=meeting_id, content=doc, content_text=content_text, updated_by_user_id=None,
                            ai_summary_id=summary_id))
        session.flush()
        return True
    if (existing.content_text or "").strip():
        return False
    # Version check: if someone starts typing at this moment, their notes win.
    n = session.execute(update(FacNote).where(FacNote.id == existing.id, FacNote.version == existing.version)
                        .values(content=doc, content_text=content_text, updated_by_user_id=None,
                                ai_summary_id=summary_id, version=existing.version + 1, updated_at=utcnow())
                        .execution_options(synchronize_session=False)).rowcount
    return bool(n)


def apply_automatic(summary_id: str) -> bool:
    """Inside the tenant: fill the minutes from a READY automatic summary, once per meeting. When the minutes
    already hold AI content, or a summary was saved, the new summary stays a draft (no duplicates)."""
    with session_scope() as session:
        s = session.exec(select(FacAiSummary).where(FacAiSummary.id == summary_id)).first()
        if s is None or s.status != "READY" or not s.auto or s.is_saved:
            return False
        st = settings_service.get_settings(session)
        if not st["aiEnabled"] or not st["aiAutoApplyMinutes"]:
            return False
        mid = s.meeting_id
        saved = session.exec(select(func.count()).select_from(FacAiSummary)
                             .where(FacAiSummary.meeting_id == mid, FacAiSummary.is_saved == True)).one()  # noqa: E712
        ai_items = session.exec(select(func.count()).select_from(FacMinutesItem)
                                .where(FacMinutesItem.meeting_id == mid, FacMinutesItem.source == "AI")).one()
        ai_actions = session.exec(select(func.count()).select_from(FacActionItem)
                                  .where(FacActionItem.meeting_id == mid, FacActionItem.source == "AI")).one()
        if saved or ai_items or ai_actions:
            return False
        draft = SummaryDraft.model_validate(s.output)
        # Nothing concrete (e.g. the recording wasn't a business meeting): leave it as a draft.
        if not draft.keyDiscussionPoints and not draft.decisions and not draft.actionItems:
            return False
        claimed = session.execute(update(FacAiSummary).where(FacAiSummary.id == s.id, FacAiSummary.is_saved == False)  # noqa: E712
                                  .values(is_saved=True, auto_applied=True, saved_at=utcnow(), updated_at=utcnow())
                                  .execution_options(synchronize_session=False)).rowcount
        if not claimed:
            return False
        counts = write_draft(session, mid, draft, None)
        try:
            with session.begin_nested():
                notes_filled = _fill_empty_notes(session, mid, s.id, draft)
        except Exception as exc:  # noqa: BLE001 - e.g. a concurrent first note: the user's notes win
            log.warning("Could not fill notes for meeting %s: %s", mid, type(exc).__name__)
            notes_filled = False
        audit.record(session, entity_type="Meeting", entity_id=mid, action="meeting.ai_minutes_auto_filled",
                     metadata={"summaryId": s.id, "version": s.version, **counts, "notesFilled": notes_filled})
        tenant_id, version = s.tenant_id, s.version
    # camelCase per events.py; tenant_id too (the notifications planner reads it, else the current tenant)
    events.publish({"type": "minutes.auto_filled", "tenantId": tenant_id, "tenant_id": tenant_id, "actorId": None,
                    "meetingId": mid,
                    "summaryId": summary_id, "version": version, "counts": counts, "notesFilled": notes_filled})
    return True


# ───────────────────────── ended-meetings sweep ─────────────────────────

def run_as_tenant(tenant_id: int, fn, *args, **kwargs):
    """Run ``fn`` as one tenant from a cross-tenant (system) job: a fresh contextvars Context drops the
    system-context flag, then tenant_context scopes every query and insert to that tenant."""
    import contextvars

    def _inner():
        with tenant_context(int(tenant_id)):
            return fn(*args, **kwargs)
    return contextvars.Context().run(_inner)


_DUE_SQL = """
SELECT m.id, m.tenant_id, n.content_text
FROM fac_meetings m
JOIN fac_notes n ON n.meeting_id = m.id AND n.content_text <> '' AND n.ai_summary_id IS NULL
LEFT JOIN fac_settings s ON s.tenant_id = m.tenant_id
WHERE m.deleted_at IS NULL
  AND m.status IN ('SCHEDULED', 'COMPLETED')
  AND m.end_at <= :latest AND m.end_at >= :earliest
  AND COALESCE(s.ai_enabled, TRUE) AND COALESCE(s.ai_auto_summarize, TRUE)
  AND NOT EXISTS (SELECT 1 FROM fac_recordings r WHERE r.meeting_id = m.id)
  AND NOT EXISTS (SELECT 1 FROM fac_transcripts t WHERE t.meeting_id = m.id)
  AND NOT EXISTS (SELECT 1 FROM fac_ai_summaries a WHERE a.meeting_id = m.id)
  {tenant_filter}
ORDER BY m.end_at ASC
LIMIT :batch
"""


def ended_meetings_sweep(now: Optional[datetime] = None, only_tenant_ids: Optional[Iterable[int]] = None) -> int:
    """Cross-tenant scan; starts one automatic notes summary per due meeting. Returns how many started."""
    from .ai import enqueue_summary
    if not get_provider().configured:
        return 0
    now = now or utcnow()
    params = {"latest": now - timedelta(seconds=AFTER_END_SECONDS), "earliest": now - timedelta(seconds=LOOKBACK_SECONDS),
              "batch": SWEEP_BATCH}
    tenant_filter = ""
    if only_tenant_ids is not None:
        ids = [int(t) for t in only_tenant_ids]
        if not ids:
            return 0
        tenant_filter = "AND m.tenant_id IN (" + ", ".join(str(i) for i in ids) + ")"
    with system_context(), session_scope() as session:
        due = session.execute(text(_DUE_SQL.format(tenant_filter=tenant_filter)), params).all()
    started = 0
    for meeting_id, tenant_id, content_text in due:
        if len((content_text or "").strip()) < MIN_NOTES_CHARS:
            continue
        def start(mid=meeting_id):
            with session_scope() as session:
                enqueue_summary(session, mid, ["NOTES"], None, None, auto=True)
        try:
            run_as_tenant(tenant_id, start)
            started += 1
        except Exception as exc:  # noqa: BLE001
            log.warning("Auto summary for meeting %s failed to start: %s", meeting_id, type(exc).__name__)
    return started
