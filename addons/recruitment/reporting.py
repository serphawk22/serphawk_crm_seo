"""Permission-aware candidate search, histories and recruitment reports."""
import csv
import io
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import String, cast, func, literal_column, or_
from sqlmodel import select

import database

from .access import application_scope, candidate_scope, event, interview_scope, job_scope, one, require, scope
from .files import available_documents
from .models import Activity, Application, Candidate, CandidateDocument, Feedback, Interview, InterviewPanel, Offer, Requisition, utcnow
from .routes import Actor, DB, candidate_data, job_data, router
from .workflow import as_utc, effective_offer_status, interview_data, offer_data, tenant_day


class Filters(BaseModel):
    q: str = Field(default="", max_length=160)
    job_id: int | None = None
    recruiter_id: int | None = None
    department: str = Field(default="", max_length=160)
    source: str = Field(default="", max_length=160)
    status: str = Field(default="", max_length=100)
    location: str = Field(default="", max_length=160)
    skill: str = Field(default="", max_length=160)
    company: str = Field(default="", max_length=160)
    designation: str = Field(default="", max_length=160)
    education: str = Field(default="", max_length=160)
    availability: str = Field(default="", max_length=160)
    min_experience: float | None = Field(default=None, ge=0, le=80)
    max_experience: float | None = Field(default=None, ge=0, le=80)
    max_notice: int | None = Field(default=None, ge=0, le=730)
    max_expected_ctc: float | None = Field(default=None, ge=0, le=10**12)
    start: date | None = None
    end: date | None = None


Selection = Annotated[Filters, Depends()]


def contains(value, search):
    return func.lower(value).contains(search.casefold(), autoescape=True)


def date_filter(query, field, filters):
    if filters.start and filters.end and filters.start > filters.end:
        raise HTTPException(422, "Start date must be on or before end date")
    if filters.start:
        query = query.where(field >= datetime.combine(filters.start, time.min, tzinfo=timezone.utc))
    if filters.end and filters.end != date.max:
        query = query.where(field < datetime.combine(filters.end + timedelta(days=1), time.min, tzinfo=timezone.utc))
    return query


def filtered_jobs(v, filters):
    query = job_scope(v)
    if filters.job_id is not None:
        query = query.where(Requisition.id == filters.job_id)
    if filters.department:
        query = query.where(contains(Requisition.department, filters.department))
    return query


def filtered_applications(v, filters, for_report=False):
    job_ids = filtered_jobs(v, filters).with_only_columns(Requisition.id)
    query = application_scope(v).where(Application.requisition_id.in_(job_ids))
    if filters.status:
        query = query.where(Application.stage == filters.status)
    if filters.recruiter_id is not None:
        query = query.where(Application.recruiter_id == filters.recruiter_id)
    if for_report:
        query = date_filter(query, Application.created_at, filters)
    return query


def matching_queries(v, needle):
    apps = application_scope(v).with_only_columns(Application.id)
    interviews = scope(Interview, v).where(Interview.application_id.in_(apps)).with_only_columns(Interview.id)
    if database.engine.dialect.name == "postgresql":
        parser = literal_column("'simple'")
        resume_match = func.to_tsvector(parser, CandidateDocument.resume_text).op("@@")(func.plainto_tsquery(parser, needle))
    else:
        resume_match = contains(CandidateDocument.resume_text, needle)
    docs = scope(CandidateDocument, v).where(resume_match,
                                           (CandidateDocument.application_id == None) | CandidateDocument.application_id.in_(apps))  # noqa: E711
    notes = scope(Activity, v).where(Activity.action == "screening_note", Activity.application_id.in_(apps), contains(Activity.reason, needle))
    feedback = scope(Feedback, v).where(Feedback.interview_id.in_(interviews),
                                        contains(cast(Feedback.evaluation, String), needle))
    return docs, notes, feedback


def candidate_query(v, filters):
    query = date_filter(candidate_scope(v), Candidate.created_at, filters)
    if filters.source:
        query = query.where(Candidate.source == filters.source)
    if filters.recruiter_id is not None:
        owned = filtered_applications(v, filters).with_only_columns(Application.candidate_id)
        query = query.where(or_(Candidate.recruiter_id == filters.recruiter_id, Candidate.id.in_(owned)))
    if filters.job_id is not None or filters.department or filters.status:
        linked = filtered_applications(v, filters).with_only_columns(Application.candidate_id)
        query = query.where(Candidate.id.in_(linked))
    for key, value in (("location", filters.location), ("current_company", filters.company), ("designation", filters.designation),
                       ("education", filters.education), ("availability", filters.availability)):
        if value:
            query = query.where(contains(Candidate.profile[key].as_string(), value))
    if filters.skill:
        query = query.where(contains(cast(Candidate.profile["skills"], String), filters.skill))
    for key, value, lower in (("experience", filters.min_experience, True), ("experience", filters.max_experience, False),
                              ("notice_period", filters.max_notice, False), ("expected_ctc", filters.max_expected_ctc, False)):
        if value is not None:
            if key == "expected_ctc":
                require(v.can("compensation"))
            number = Candidate.profile[key].as_float()
            query = query.where(number >= value if lower else number <= value)
    if not filters.q.strip():
        return query
    needle = filters.q.strip()
    columns = [Candidate.name, Candidate.email, Candidate.phone, Candidate.source,
               *(Candidate.profile[key].as_string() for key in ("location", "current_company", "designation", "education", "availability")),
               cast(Candidate.profile["experience"], String), cast(Candidate.profile["skills"], String)]
    by_job = job_scope(v).where(or_(contains(Requisition.title, needle), contains(Requisition.department, needle),
                                   contains(Requisition.code, needle))).with_only_columns(Requisition.id)
    linked = application_scope(v).where(Application.requisition_id.in_(by_job)).with_only_columns(Application.candidate_id)
    matches = [contains(column, needle) for column in columns]
    matches.append(Candidate.id.in_(linked))
    docs, notes, feedback = matching_queries(v, needle)
    matches.append(Candidate.id.in_(notes.with_only_columns(Activity.candidate_id)))
    if v.can("documents"):
        matches.append(Candidate.id.in_(docs.with_only_columns(CandidateDocument.candidate_id)))
    if v.can("confidential_feedback"):
        related = scope(Interview, v).where(Interview.id.in_(feedback.with_only_columns(Feedback.interview_id))).with_only_columns(Interview.application_id)
        matches.append(Candidate.id.in_(application_scope(v).where(Application.id.in_(related)).with_only_columns(Application.candidate_id)))
    return query.where(or_(*matches))


def snippet(value, needle):
    index = value.casefold().find(needle.casefold())
    if index < 0:
        return ""
    return value[max(0, index - 48): index + len(needle) + 64].strip()


@router.get("/candidates")
def candidates(session: DB, v: Actor, filters: Selection, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    query = candidate_query(v, filters)
    rows = session.exec(query.order_by(Candidate.created_at.desc(), Candidate.id.desc()).offset(offset).limit(limit)).all()
    results = [candidate_data(row, v) for row in rows]
    ids = [row.id for row in rows]
    if ids and filters.q.strip():
        needle = filters.q.strip()
        docs, notes, feedback = matching_queries(v, needle)
        values = defaultdict(list)
        if v.can("documents"):
            for row in session.exec(docs.where(CandidateDocument.candidate_id.in_(ids)).limit(200)):
                values[row.candidate_id].append(row.resume_text)
        for row in session.exec(notes.where(Activity.candidate_id.in_(ids)).limit(200)):
            values[row.candidate_id].append(row.reason)
        if v.can("confidential_feedback"):
            related = session.exec(select(Feedback.evaluation, Application.candidate_id).join(
                Interview, Interview.id == Feedback.interview_id,
            ).join(Application, Application.id == Interview.application_id).where(
                Feedback.id.in_(feedback.with_only_columns(Feedback.id)), Application.candidate_id.in_(ids),
                Feedback.tenant_id == v.tenant_id, Interview.tenant_id == v.tenant_id, Application.tenant_id == v.tenant_id,
            ).limit(200))
            for evaluation, candidate_id in related:
                values[candidate_id].extend(str(value) for key, value in evaluation.items() if key in {"comments", "strengths", "concerns"})
        for row, data in zip(rows, results):
            profile_text = " ".join(str(data.get(key, "")) for key in (
                "name", "email", "phone", "location", "current_company", "designation", "experience", "education", "skills",
            ))
            data["snippet"] = next((match for text in [profile_text, *values[row.id]] if (match := snippet(text, needle))), "")
        if values:
            event(session, v, "search", v.tenant_id, "sensitive_search", changes={"count": len(values)})
    if ids and v.can("compensation"):
        event(session, v, "search", v.tenant_id, "candidate_compensation_list_viewed", changes={"count": len(ids)})
    session.commit()
    return results


@router.get("/candidates/{candidate_id}")
def candidate_profile(candidate_id: int, session: DB, v: Actor):
    candidate = one(session, candidate_scope(v), Candidate, candidate_id)
    apps = session.exec(application_scope(v).where(Application.candidate_id == candidate.id)
                        .order_by(Application.created_at.desc())).all()
    ids = [row.id for row in apps]
    job_ids = {row.requisition_id for row in apps}
    jobs = {row.id: job_data(row, v) for row in session.exec(job_scope(v).where(Requisition.id.in_(job_ids)))}
    interviews = session.exec(interview_scope(v).where(Interview.application_id.in_(ids)).order_by(Interview.starts_at)).all()
    feedback = scope(Feedback, v).where(Feedback.interview_id.in_([row.id for row in interviews]))
    if not v.can("confidential_feedback"):
        feedback = feedback.where(Feedback.interviewer_id == v.user_id)
    offers = session.exec(scope(Offer, v).where(Offer.application_id.in_(ids)).order_by(Offer.revision.desc())).all()
    timeline = scope(Activity, v).where(Activity.candidate_id == candidate.id, Activity.action.in_({
        "stage_changed", "screening_note", "interview_scheduled", "interview_rescheduled", "interview_status", "owner_changed",
        "offer_created", "offer_status", "candidate_saved",
    }), or_(Activity.application_id.in_(ids), Activity.application_id == None))  # noqa: E711
    today = tenant_day(v)
    result = {**candidate_data(candidate, v),
              "applications": [{**row.model_dump(exclude={"tenant_id"}), "job": jobs.get(row.requisition_id)} for row in apps],
              "documents": available_documents(session, v, candidate),
              "interviews": [interview_data(session, v, row) for row in interviews],
              "feedback": [row.model_dump(exclude={"tenant_id"}) for row in session.exec(feedback)],
              "offers": [{**offer_data(row, v), "status": effective_offer_status(row, today)} for row in offers],
              "timeline": [row.model_dump(exclude={"tenant_id"}) for row in session.exec(timeline.order_by(Activity.id.desc()).limit(500))]}
    event(session, v, "candidate", candidate.id, "profile_viewed", candidate_id=candidate.id,
          changes={"documents": bool(result["documents"]), "compensation": v.can("compensation"),
                   "confidential_feedback": bool(result["feedback"])})
    session.commit()
    return result


REPORT_LIMIT = 20000
EXPORT_LIMIT = 10000


def bounded_rows(session, query, limit=REPORT_LIMIT):
    rows = session.exec(query.limit(limit + 1)).all()
    if len(rows) > limit:
        raise HTTPException(422, "Narrow the filters to reduce the requested report range")
    return rows


@router.get("/dashboard")
def dashboard(session: DB, v: Actor, filters: Selection):
    query = filtered_applications(v, filters, for_report=True)
    candidate_ids = candidate_scope(v).with_only_columns(Candidate.id)
    if filters.source or filters.q or filters.location or filters.skill or filters.company or filters.designation or filters.education or filters.availability or any(
        value is not None for value in (filters.min_experience, filters.max_experience, filters.max_notice, filters.max_expected_ctc)
    ):
        candidate_ids = candidate_query(v, filters.model_copy(update={"start": None, "end": None})).with_only_columns(Candidate.id)
    apps = bounded_rows(session, query.where(Application.candidate_id.in_(candidate_ids)))
    visible_jobs = bounded_rows(session, filtered_jobs(v, filters))
    people = {
        row.id: row for row in bounded_rows(session, scope(Candidate, v).where(
            Candidate.id.in_(set(app.candidate_id for app in apps)),
        ))
    }
    ids = [row.id for row in apps]
    interviews = bounded_rows(session, interview_scope(v).where(Interview.application_id.in_(ids)).order_by(Interview.starts_at))
    offer_rows = bounded_rows(session, scope(Offer, v).where(Offer.application_id.in_(ids)))
    actor_ids = {row.recruiter_id for row in apps}
    history = bounded_rows(session, scope(Activity, v).where(Activity.application_id.in_(ids), Activity.action == "stage_changed"))
    actions = bounded_rows(session, scope(Activity, v).where(
        Activity.application_id.in_(ids), Activity.action.in_(["screening_note", "interview_scheduled", "interview_rescheduled"]),
    ))
    recruiter = defaultdict(Counter)
    stages_by_job = defaultdict(Counter)
    by_source = defaultdict(Counter)
    for app in apps:
        stages_by_job[app.requisition_id][app.stage] += 1
        recruiter[app.recruiter_id][app.stage] += 1
        by_source[people[app.candidate_id].source][app.stage] += 1
    for action in actions:
        if action.actor_id in actor_ids or v.leads_recruitment:
            recruiter[action.actor_id][action.action] += 1
    count_people = candidate_query(v, filters.model_copy(update={"start": None, "end": None})).with_only_columns(Candidate.id)
    total = session.exec(select(func.count()).select_from(count_people.subquery())).one()
    new_people = candidate_query(v, filters).with_only_columns(Candidate.id)
    new_count = session.exec(select(func.count()).select_from(new_people.subquery())).one()
    conversions = defaultdict(set)
    for item in history:
        stage = item.changes.get("to")
        if stage:
            conversions[stage].add(item.application_id)
    filled = {row.id: (as_utc(row.filled_at) - as_utc(row.opened_at)).days
              for row in visible_jobs if row.filled_at and row.opened_at
              and (not filters.start or row.filled_at.date() >= filters.start)
              and (not filters.end or row.filled_at.date() <= filters.end)}
    jobs = [{"id": row.id, "title": row.title, "status": row.status, "vacancies": row.vacancies,
             "funnel": stages_by_job[row.id], "time_to_fill_days": filled.get(row.id)}
            for row in visible_jobs if row.id in stages_by_job or not (filters.status or filters.recruiter_id or filters.source)]
    released = sum(row.released_at is not None for row in offer_rows)
    accepted = sum(row.accepted_at is not None for row in offer_rows)
    recruiter_sources = bounded_rows(session, scope(Candidate, v).where(Candidate.id.in_(new_people)))
    for candidate in recruiter_sources:
        recruiter[candidate.recruiter_id]["sourced"] += 1
    return {"total_candidates": total, "new_candidates": new_count, "stages": Counter(row.stage for row in apps), "jobs": jobs,
            "recruiters": recruiter, "sources": by_source,
            "interview_outcomes": Counter(row.status for row in interviews),
            "stage_conversion": {stage: len(found) for stage, found in conversions.items()},
            "rejection_reasons": Counter(row.reason for row in history if row.changes.get("to") == "Rejected" and row.reason),
            "offers_released": released, "offers_accepted": accepted,
            "offer_acceptance_rate": round(100 * accepted / released, 1) if released else None,
            "upcoming_interviews": [interview_data(session, v, row) for row in interviews
                                    if row.status in {"Scheduled", "Rescheduled"} and as_utc(row.starts_at) > utcnow()][:20]}


@router.get("/reminders")
def reminders(session: DB, v: Actor):
    now = utcnow()
    query = interview_scope(v).where(Interview.ends_at <= now)
    reminder_rows = bounded_rows(session, query.order_by(Interview.ends_at.desc()))
    ids = [row.id for row in reminder_rows]
    assignees = defaultdict(set)
    completed = defaultdict(set)
    for item in session.exec(scope(InterviewPanel, v).where(InterviewPanel.interview_id.in_(ids))):
        assignees[item.interview_id].add(item.user_id)
    for item in session.exec(scope(Feedback, v).where(Feedback.interview_id.in_(ids),
                                                     Feedback.recommendation != "Pending Feedback")):
        completed[item.interview_id].add(item.interviewer_id)
    results = []
    for row in reminder_rows:
        if row.status in {"Scheduled", "Rescheduled"}:
            results.append({"kind": "Overdue interview", "interview_id": row.id, "application_id": row.application_id})
        due = as_utc(row.ends_at) + timedelta(days=v.settings.feedback_due_days)
        missing = assignees[row.id] - completed[row.id]
        if row.status == "Completed" and now >= due and (missing if v.role != "Interviewer" else v.user_id in missing):
            results.append({"kind": "Pending feedback", "interview_id": row.id, "application_id": row.application_id})
    stale = application_scope(v).where(Application.stage.notin_(["Rejected", "Joined", "Offer Declined"]),
                                       Application.updated_at < now - timedelta(days=v.settings.stale_days))
    results.extend({"kind": "Stale application", "application_id": row.id} for row in session.exec(stale.limit(100)))
    cutoff = now - timedelta(days=v.settings.approval_escalation_days)
    pending = scope(Activity, v).where(Activity.action.in_(["job_status", "offer_status", "job_approval", "offer_approval"])).order_by(Activity.id.desc())
    is_escalation_recipient = v.settings.approval_escalation_user_id == v.user_id
    if v.role in {"Admin", "HR Manager", "Hiring Manager"}:
        jobs = job_scope(v).where(Requisition.status == "Pending Approval")
        if is_escalation_recipient and v.role == "HR Manager":
            jobs = scope(Requisition, v).where(Requisition.status == "Pending Approval")
            if v.department:
                jobs = jobs.where(Requisition.department == v.department)
        for job in session.exec(jobs.limit(100)):
            action = session.exec(pending.where(Activity.entity == "job", Activity.record_id == job.id)).first()
            approver = job.approval_queue[job.approval_step] if job.approval_step < len(job.approval_queue) else job.manager_id
            if action and (approver == v.user_id or is_escalation_recipient or v.role == "Admin"):
                escalated = as_utc(action.created_at) <= cutoff
                if not is_escalation_recipient or escalated or approver == v.user_id or v.role == "Admin":
                    results.append({"kind": "Escalated requisition approval" if escalated else "Pending requisition approval", "job_id": job.id})
        visible = application_scope(v).with_only_columns(Application.id)
        for offer in session.exec(scope(Offer, v).where(Offer.status == "Pending Approval", Offer.application_id.in_(visible)).limit(100)):
            action = session.exec(pending.where(Activity.entity == "offer", Activity.record_id == offer.id)).first()
            approver = offer.approval_queue[offer.approval_step] if offer.approval_step < len(offer.approval_queue) else offer.approver_id
            if action and (v.role == "Admin" or approver == v.user_id or (is_escalation_recipient and as_utc(action.created_at) <= cutoff)):
                results.append({"kind": "Pending offer approval", "application_id": offer.application_id})
    return results[:300]


def safe_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


@router.get("/reports/export")
def export_report(session: DB, v: Actor, filters: Selection, format: Literal["csv", "xlsx"] = "csv",
                  report: Literal["candidates", "recruitment"] = "recruitment"):
    require(v.can("exports"))
    if report == "candidates":
        records = bounded_rows(session, candidate_query(v, filters).order_by(Candidate.id), EXPORT_LIMIT)
        columns = ["id", "name", "email", "phone", "source", "first_source_date", "location", "designation",
                   "current_company", "education", "experience", "skills", "availability", "notice_period"]
        if v.can("compensation"):
            columns += ["current_ctc", "expected_ctc", "currency"]
        rows = [columns]
        for record in records:
            detail = candidate_data(record, v)
            rows.append(["; ".join(detail[key]) if isinstance(detail.get(key), list) else detail.get(key) for key in columns])
    else:
        data = dashboard(session, v, filters)
        rows = [["Metric", "Group", "Value"], ["Candidates", "Total", data["total_candidates"]],
                ["Candidates", "New", data["new_candidates"]], ["Offers", "Released", data["offers_released"]],
                ["Offers", "Accepted", data["offers_accepted"]], ["Offers", "Acceptance %", data["offer_acceptance_rate"]]]
        for key in ("stages", "stage_conversion", "interview_outcomes", "rejection_reasons"):
            rows.extend([key.replace("_", " ").title(), label, value] for label, value in data[key].items())
        for key in ("recruiters", "sources"):
            for group, counts in data[key].items():
                rows.extend([f"{key.title()} {label}", group, value] for label, value in counts.items())
        for job in data["jobs"]:
            rows.extend([f"Job {label}", job["title"], value] for label, value in job["funnel"].items())
            rows.append(["Vacancies", job["title"], job["vacancies"]])
            rows.append(["Time to fill (days)", job["title"], job["time_to_fill_days"]])
    if format == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerows([safe_cell(cell) for cell in row] for row in rows)
        payload, content_type = output.getvalue().encode("utf-8-sig"), "text/csv"
    else:
        from openpyxl import Workbook
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet("Recruitment")
        for row in rows:
            sheet.append([safe_cell(cell) for cell in row])
        output = io.BytesIO()
        workbook.save(output)
        payload, content_type = output.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if len(payload) > 4 * 1024 * 1024:
        raise HTTPException(422, "Use narrower filters to export less than 4 MB")
    event(session, v, "export", v.tenant_id, "report_exported", changes={"report": report, "format": format, "rows": len(rows) - 1})
    session.commit()
    return Response(payload, media_type=content_type,
                    headers={"Content-Disposition": f'attachment; filename="{report}.{format}"', "Cache-Control": "no-store"})
