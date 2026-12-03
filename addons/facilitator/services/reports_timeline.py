"""
Customer timelines (TS server/reports/timeline.service.ts): a CRM company's (client:N / lead:N) or CRM
contact's meeting history - upcoming meetings (first page only), then past meetings with a snippet (saved/
ready AI summary, else notes), action-item counts and follow-up tasks, interleaved with standalone tasks
(no meeting) for the same customer, newest first, paged backwards with ``before``.

Only meetings and tasks the caller may read are included (meeting_scope_filter / task_scope_filter).
"""
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Tuple

from sqlalchemy import exists
from sqlmodel import select

from .. import directory
from ..errors import FacError
from ..models import FacActionItem, FacAiSummary, FacMeeting, FacMeetingCompany, FacNote, FacParticipant, FacTask
from .reports import (OPEN_TASK, caller_timezone, company_column, date_only, iso_z, parse_iso_datetime, task_scope,
                      today_in, visible_meetings)

SNIPPET_CHARS = 280
_ROLE_ORDER = {"ORGANIZER": 0, "REQUIRED": 1, "OPTIONAL": 2}


def parse_timeline_query(params: Mapping[str, Any]) -> Tuple[Optional[datetime], int]:
    """TimelineQuerySchema: before (ISO date-time with offset, optional), limit 1..50 (default 15)."""
    issues = []
    before = None
    raw_before = params.get("before")
    if raw_before not in (None, ""):
        before = parse_iso_datetime(raw_before)
        if before is None:
            issues.append({"path": "before", "message": "Invalid ISO datetime"})
    limit = 15
    raw_limit = params.get("limit")
    if raw_limit not in (None, ""):
        if re.fullmatch(r"\d+", str(raw_limit).strip()) and 1 <= int(raw_limit) <= 50:
            limit = int(raw_limit)
        else:
            issues.append({"path": "limit", "message": "Expected an integer between 1 and 50"})
    if issues:
        raise FacError.bad_request("Validation failed", issues)
    return before, limit


def parse_customer(kind: str, raw_id: str) -> Tuple[str, int]:
    """("company", "client:12") -> ("client", 12); ("contact", "7") -> ("contact", 7). 400 when malformed."""
    if kind == "company":
        try:
            return directory.parse_company_ref(raw_id)
        except ValueError:
            raise FacError.bad_request("Validation failed (company id is expected)")
    if not str(raw_id).isdigit() or int(raw_id) < 1:
        raise FacError.bad_request("Validation failed (contact id is expected)")
    return "contact", int(raw_id)


def _truncate(s: str) -> str:
    one = re.sub(r"\s+", " ", s or "").strip()
    return f"{one[:SNIPPET_CHARS - 1].rstrip()}…" if len(one) > SNIPPET_CHARS else one


def timeline(session, ref: Tuple[str, int], before: Optional[datetime], limit: int, principal) -> dict:
    kind, cid = ref
    tid = principal.tenant_id
    _assert_customer(kind, cid, tid)
    now = datetime.now(timezone.utc)
    first = before is None
    before = before or now

    if kind == "contact":
        customer = exists(select(FacParticipant.id).where(
            FacParticipant.meeting_id == FacMeeting.id, FacParticipant.tenant_id == tid,
            FacParticipant.contact_id == cid))
        task_customer = FacTask.contact_id == cid
    else:
        customer = exists(select(FacMeetingCompany.id).where(
            FacMeetingCompany.meeting_id == FacMeeting.id, FacMeetingCompany.tenant_id == tid,
            company_column(FacMeetingCompany, kind) == cid))
        task_customer = company_column(FacTask, kind) == cid
    meeting_scope = [*visible_meetings(principal), customer]
    tscope = task_scope(principal)

    upcoming: List[FacMeeting] = []
    if first:
        upcoming = list(session.exec(select(FacMeeting).where(
            *meeting_scope, FacMeeting.status == "SCHEDULED", FacMeeting.start_at >= now)
            .order_by(FacMeeting.start_at.asc(), FacMeeting.id.asc()).limit(5)).all())
    past = list(session.exec(select(FacMeeting).where(*meeting_scope, FacMeeting.start_at < min(before, now))
                             .order_by(FacMeeting.start_at.desc(), FacMeeting.id.desc()).limit(limit + 1)).all())
    standalone = list(session.exec(select(FacTask).where(
        *tscope, FacTask.meeting_id.is_(None), FacTask.created_at < before, task_customer)
        .order_by(FacTask.created_at.desc(), FacTask.id.desc()).limit(limit + 1)).all())

    meetings = upcoming + past
    meeting_ids = [m.id for m in meetings]
    linked = list(session.exec(select(FacTask).where(*tscope, FacTask.meeting_id.in_(meeting_ids))
                               .order_by(FacTask.created_at.asc(), FacTask.id.asc())).all()) if meeting_ids else []
    users = directory.users_by_ids({m.owner_user_id for m in meetings}
                                   | {t.assignee_user_id for t in linked + standalone if t.assignee_user_id}, tid)
    today = today_in(caller_timezone(principal)).isoformat()

    def task_dto(t: FacTask) -> dict:
        due = date_only(t.due_date)
        u = users.get(t.assignee_user_id) if t.assignee_user_id else None
        return {"id": t.id, "title": t.title, "status": t.status, "dueDate": due,
                "overdue": bool(due and due < today and t.status in OPEN_TASK),
                "assignee": {"id": str(t.assignee_user_id), "name": u.get("name") or u.get("email") or ""} if u else None}

    tasks_by_meeting: Dict[str, List[dict]] = {}
    for t in linked:
        tasks_by_meeting.setdefault(t.meeting_id, []).append(task_dto(t))
    details = _meeting_details(session, tid, meeting_ids)

    def meeting_dto(m: FacMeeting) -> dict:
        d = details.get(m.id, {})
        owner = users.get(m.owner_user_id)
        summary = d.get("summary")
        draft = None
        if summary is not None:
            draft = summary.edited_output if summary.edited_output is not None else summary.output
        notes = (d.get("notes") or "").strip()
        draft_summary = draft.get("summary") if isinstance(draft, dict) else None
        if draft_summary:
            snippet = {"source": "AI_SUMMARY", "text": _truncate(str(draft_summary))}
        elif notes:
            snippet = {"source": "NOTES", "text": _truncate(notes)}
        else:
            snippet = None
        statuses = d.get("action_items", [])
        return {
            "id": m.id, "title": m.title, "status": m.status,
            "startAt": iso_z(m.start_at), "endAt": iso_z(m.end_at), "timezone": m.timezone,
            "owner": {"id": str(m.owner_user_id),
                      "name": (owner.get("name") or owner.get("email") or "") if owner else "Unknown user"},
            "participants": [{"name": p.name, "internal": p.kind == "INTERNAL",
                              "inviteStatus": "ACCEPTED" if p.role == "ORGANIZER" else p.invite_status}
                             for p in d.get("participants", [])],
            "outcome": m.outcome, "outcomeNotes": m.outcome_notes, "snippet": snippet,
            "actionItems": {"open": statuses.count("OPEN"), "done": statuses.count("DONE")},
            "tasks": tasks_by_meeting.get(m.id, []),
        }

    entries = ([{"kind": "MEETING", "at": iso_z(m.start_at), "meeting": meeting_dto(m)} for m in past]
               + [{"kind": "TASK", "at": iso_z(t.created_at), "task": task_dto(t)} for t in standalone])
    entries.sort(key=lambda e: e["at"], reverse=True)   # stable, like the TS sort
    items = entries[:limit]
    more = len(entries) > limit or len(past) > limit or len(standalone) > limit
    return {"upcoming": [meeting_dto(m) for m in upcoming], "items": items,
            "nextBefore": items[-1]["at"] if more and items else None}


def _assert_customer(kind: str, cid: int, tenant_id: int) -> None:
    if kind == "contact":
        if not directory.contacts_by_ids([cid], tenant_id):
            raise FacError.not_found("Contact")
    elif not directory.companies_by_refs([directory.company_ref(kind, cid)], tenant_id):
        raise FacError.not_found("Company")


def _meeting_details(session, tenant_id: int, meeting_ids: List[str]) -> Dict[str, dict]:
    out: Dict[str, dict] = {mid: {"participants": [], "action_items": []} for mid in meeting_ids}
    if not meeting_ids:
        return out
    parts = session.exec(select(FacParticipant).where(FacParticipant.tenant_id == tenant_id,
                                                      FacParticipant.meeting_id.in_(meeting_ids))).all()
    for p in sorted(parts, key=lambda p: (_ROLE_ORDER.get(p.role, 9), p.created_at, p.id)):
        out[p.meeting_id]["participants"].append(p)
    for mid, text in session.exec(select(FacNote.meeting_id, FacNote.content_text).where(
            FacNote.tenant_id == tenant_id, FacNote.meeting_id.in_(meeting_ids))).all():
        out[mid]["notes"] = text
    summaries = session.exec(select(FacAiSummary).where(
        FacAiSummary.tenant_id == tenant_id, FacAiSummary.meeting_id.in_(meeting_ids), FacAiSummary.status == "READY")
        .order_by(FacAiSummary.is_saved.desc(), FacAiSummary.version.desc())).all()
    for s in summaries:
        out[s.meeting_id].setdefault("summary", s)        # first = saved first, then newest version
    for mid, status in session.exec(select(FacActionItem.meeting_id, FacActionItem.status).where(
            FacActionItem.tenant_id == tenant_id, FacActionItem.meeting_id.in_(meeting_ids))).all():
        out[mid]["action_items"].append(status)
    return out
