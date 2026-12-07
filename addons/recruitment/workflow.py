"""Interview, evaluation, offer and joining actions."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Query, Response
from sqlmodel import func, select

from .access import application_scope, event, interview_scope, job_scope, one, require, scope, staff
from .models import Activity, Application, Candidate, Feedback, Interview, InterviewPanel, JoiningHandoff, Offer, Requisition, utcnow
from .routes import Actor, DB, MANAGERS, RECRUITERS, router, set_stage
from .schemas import Decision, FeedbackInput, InterviewInput, JoiningInput, OfferInput

FINAL_INTERVIEWS = {"Completed", "Cancelled", "No-show"}
ACTIVE_INTERVIEW_STAGES = {"Shortlisted", "Interview Scheduled", "Interview in Progress", "Next Round", "On Hold"}


def as_utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def panel(session, v, interview_id):
    return session.exec(scope(InterviewPanel, v).where(InterviewPanel.interview_id == interview_id)).all()


def interview_data(session, v, row):
    data = row.model_dump(exclude={"tenant_id"})
    data.update(starts_at=as_utc(row.starts_at), ends_at=as_utc(row.ends_at),
                panel_ids=[member.user_id for member in panel(session, v, row.id)])
    person = session.exec(select(Candidate.name).join(Application, Application.candidate_id == Candidate.id).where(
        Candidate.tenant_id == v.tenant_id, Application.tenant_id == v.tenant_id, Application.id == row.application_id,
    )).first()
    data["candidate_name"] = person
    if v.role == "Interviewer":
        data.pop("notes", None)
    return data


def application_for(session, v, application_id, lock=False):
    return one(session, application_scope(v), Application, application_id, lock=lock)


@router.get("/interviews")
def interviews(session: DB, v: Actor, application_id: int | None = None, start: datetime | None = None,
               end: datetime | None = None, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200)):
    query = interview_scope(v)
    if application_id is not None:
        query = query.where(Interview.application_id == application_id)
    if start is not None:
        query = query.where(Interview.ends_at >= as_utc(start))
    if end is not None:
        query = query.where(Interview.starts_at <= as_utc(end))
    rows = session.exec(query.order_by(Interview.starts_at, Interview.id).offset(offset).limit(limit)).all()
    return [interview_data(session, v, row) for row in rows]


def save_interview(session, v, app, body, row=None):
    job = one(session, job_scope(v), Requisition, app.requisition_id)
    rounds = (job.requirements.get("interview_rounds") or v.settings.department_rounds.get(job.department)
              or v.settings.interview_rounds)
    if body.round_name not in rounds:
        raise HTTPException(422, "Select a configured interview round for this requisition")
    if app.stage not in ACTIVE_INTERVIEW_STAGES:
        raise HTTPException(409, "Shortlist the application or move it to Next Round before scheduling")
    if row and (row.status in FINAL_INTERVIEWS or not body.reason):
        raise HTTPException(409, "Reschedule an active interview and enter a reason")
    panel_ids = set(body.panel_ids)
    for user_id in panel_ids:
        staff(session, v, user_id, MANAGERS | {"Interviewer", "Recruiter"})
    before = interview_data(session, v, row) if row else {}
    values = body.model_dump(exclude={"panel_ids", "reason"})
    values.update(starts_at=as_utc(body.starts_at), ends_at=as_utc(body.ends_at),
                  status="Rescheduled" if row else "Scheduled")
    if row is None:
        rubric = (v.settings.role_rubrics.get(job.title) or v.settings.department_rubrics.get(job.department)
                  or v.settings.rubric)
        row = Interview(tenant_id=v.tenant_id, application_id=app.id, rubric=rubric, **values)
        session.add(row)
        session.flush()
    else:
        row.sqlmodel_update(values)
    active = {member.user_id: member for member in panel(session, v, row.id)}
    for removed in active.keys() - panel_ids:
        session.delete(active[removed])
    for added in panel_ids - active.keys():
        session.add(InterviewPanel(tenant_id=v.tenant_id, interview_id=row.id, user_id=added))
    session.flush()
    after = interview_data(session, v, row)
    schedule_keys = ("round_name", "starts_at", "ends_at", "timezone", "mode", "status", "panel_ids")
    from fastapi.encoders import jsonable_encoder
    event(session, v, "interview", row.id, "interview_scheduled" if not before else "interview_rescheduled",
          candidate_id=app.candidate_id, application_id=app.id, reason=body.reason,
          changes=jsonable_encoder({"before": {key: before.get(key) for key in schedule_keys},
                                    "after": {key: after.get(key) for key in schedule_keys}}))
    set_stage(session, v, app, "Interview Scheduled")
    session.commit()
    return after


@router.post("/applications/{application_id}/interviews", status_code=201)
def schedule(application_id: int, body: InterviewInput, session: DB, v: Actor):
    require(v.role in RECRUITERS)
    return save_interview(session, v, application_for(session, v, application_id, lock=True), body)


@router.patch("/interviews/{interview_id}")
def reschedule(interview_id: int, body: InterviewInput, session: DB, v: Actor):
    require(v.role in RECRUITERS)
    row = one(session, interview_scope(v), Interview, interview_id)
    app = application_for(session, v, row.application_id, lock=True)
    session.refresh(row, with_for_update=True)
    return save_interview(session, v, app, body, row)


@router.post("/interviews/{interview_id}/decision")
def interview_decision(interview_id: int, body: Decision, session: DB, v: Actor):
    require(v.role in RECRUITERS)
    row = one(session, interview_scope(v), Interview, interview_id)
    app = application_for(session, v, row.application_id, lock=True)
    session.refresh(row, with_for_update=True)
    if row.status in FINAL_INTERVIEWS or body.status not in FINAL_INTERVIEWS:
        raise HTTPException(409, "Invalid interview transition")
    if body.status in {"Cancelled", "No-show"} and not body.reason:
        raise HTTPException(422, "Enter a reason")
    old = row.status
    row.status = body.status
    event(session, v, "interview", row.id, "interview_status", candidate_id=app.candidate_id, application_id=app.id,
          reason=body.reason, changes={"from": old, "to": row.status})
    if app.stage == "Interview Scheduled":
        pending = session.exec(scope(Interview, v).where(Interview.application_id == app.id, Interview.id != row.id,
                                                        Interview.status.in_({"Scheduled", "Rescheduled"}))).first()
        if not pending:
            set_stage(session, v, app, "Interview in Progress" if row.status == "Completed" else "On Hold", body.reason)
    session.commit()
    session.refresh(row)
    return interview_data(session, v, row)


@router.get("/interviews/{interview_id}/calendar.ics")
def calendar_file(interview_id: int, session: DB, v: Actor):
    row = one(session, interview_scope(v), Interview, interview_id)
    if row.status == "Cancelled":
        raise HTTPException(409, "This interview is cancelled")
    def escape_ics(value):
        return value.replace("\\", "\\\\").replace("\r", "").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")
    def stamp(value):
        return as_utc(value).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SerpHawk//Recruitment//EN", "BEGIN:VEVENT",
             f"UID:interview-{v.tenant_id}-{row.id}@serphawk", f"DTSTAMP:{stamp(utcnow())}",
             f"DTSTART:{stamp(row.starts_at)}", f"DTEND:{stamp(row.ends_at)}", f"SUMMARY:{escape_ics(row.round_name)}",
             f"LOCATION:{escape_ics(row.destination)}", f"DESCRIPTION:{escape_ics(row.instructions)}", "END:VEVENT", "END:VCALENDAR", ""]
    return Response("\r\n".join(lines), media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="interview.ics"', "Cache-Control": "no-store"})


@router.get("/interviews/{interview_id}/feedback")
def interview_feedback(interview_id: int, session: DB, v: Actor):
    row = one(session, interview_scope(v), Interview, interview_id)
    query = scope(Feedback, v).where(Feedback.interview_id == row.id)
    if not v.can("confidential_feedback"):
        query = query.where(Feedback.interviewer_id == v.user_id)
    records = session.exec(query).all()
    if records:
        app = one(session, scope(Application, v), Application, row.application_id)
        event(session, v, "interview", row.id, "feedback_viewed", candidate_id=app.candidate_id, application_id=app.id)
        result = [item.model_dump(exclude={"tenant_id"}) for item in records]
        session.commit()
        return result
    return []


@router.put("/interviews/{interview_id}/feedback")
def submit_feedback(interview_id: int, body: FeedbackInput, session: DB, v: Actor):
    row = one(session, interview_scope(v), Interview, interview_id, lock=True)
    require(any(item.user_id == v.user_id for item in panel(session, v, row.id)), "Only an assigned interviewer can submit feedback")
    if row.status != "Completed" and body.recommendation != "Pending Feedback":
        raise HTTPException(409, "Mark the interview complete before submitting an evaluation")
    if set(body.ratings) - set(row.rubric):
        raise HTTPException(422, "Ratings must match the interview evaluation form")
    if body.recommendation != "Pending Feedback" and (body.overall is None or set(body.ratings) != set(row.rubric)):
        raise HTTPException(422, "Enter the overall rating and a rating for each competency")
    old = session.exec(scope(Feedback, v).where(Feedback.interview_id == row.id, Feedback.interviewer_id == v.user_id)).first()
    record = old or Feedback(tenant_id=v.tenant_id, interview_id=row.id, interviewer_id=v.user_id)
    previous = record.recommendation if old else None
    record.sqlmodel_update({"recommendation": body.recommendation, "evaluation": body.model_dump(), "updated_at": utcnow()})
    session.add(record)
    app = one(session, scope(Application, v), Application, row.application_id)
    event(session, v, "interview", row.id, "feedback_saved", candidate_id=app.candidate_id, application_id=app.id,
          changes={"from": previous, "to": body.recommendation})
    session.commit()
    session.refresh(record)
    return record.model_dump(exclude={"tenant_id"})


def offer_data(row, v):
    data = row.model_dump(exclude={"tenant_id", "terms"})
    terms = dict(row.terms)
    if not v.can("compensation"):
        for key in ("proposed_ctc", "components"):
            terms.pop(key, None)
    return {**data, **terms}


def local_day(timezone_name):
    return utcnow().astimezone(ZoneInfo(timezone_name)).date()


def tenant_timezone(v):
    from modules.tenant_settings import get_setting
    return get_setting(v.tenant_id, "timezone", "UTC") or "UTC"


def tenant_day(v):
    return local_day(tenant_timezone(v))


def effective_offer_status(row, today):
    if row.status in {"Released", "Approved"} and row.expires_on < today:
        return "Expired"
    return row.status


@router.get("/applications/{application_id}/offers")
def offers(application_id: int, session: DB, v: Actor):
    app = application_for(session, v, application_id)
    today = tenant_day(v)
    rows = session.exec(scope(Offer, v).where(Offer.application_id == app.id).order_by(Offer.revision.desc())).all()
    result = [{**offer_data(row, v), "status": effective_offer_status(row, today)} for row in rows]
    if rows and v.can("compensation"):
        event(session, v, "application", app.id, "offer_terms_viewed", candidate_id=app.candidate_id, application_id=app.id)
        session.commit()
    return result


@router.post("/applications/{application_id}/offers", status_code=201)
def create_offer(application_id: int, body: OfferInput, session: DB, v: Actor):
    require(v.role in RECRUITERS and v.can("compensation"))
    app = application_for(session, v, application_id, lock=True)
    if app.stage not in {"Selected", "Offer Released", "Offer Declined"}:
        raise HTTPException(409, "Select the application before recording an offer")
    job = one(session, job_scope(v), Requisition, app.requisition_id)
    previous = session.exec(scope(Offer, v).where(Offer.application_id == app.id).order_by(Offer.revision.desc())).first()
    if previous and (not body.revision_reason or previous.status == "Accepted"):
        raise HTTPException(422, "Enter a revision reason for an offer that has not been accepted")
    if body.approver_id:
        staff(session, v, body.approver_id, MANAGERS)
        require(body.approver_id == job.manager_id or v.leads_recruitment)
    if previous and effective_offer_status(previous, tenant_day(v)) not in {"Declined", "Withdrawn", "Expired"}:
        event(session, v, "offer", previous.id, "offer_status", candidate_id=app.candidate_id,
              application_id=app.id, reason=body.revision_reason, changes={"from": previous.status, "to": "Withdrawn"})
        previous.status = "Withdrawn"
    if app.stage != "Selected":
        set_stage(session, v, app, "Selected", body.revision_reason)
    row = Offer(tenant_id=v.tenant_id, application_id=app.id, revision=1 if previous is None else previous.revision + 1,
                terms=body.model_dump(mode="json", exclude={"revision_reason", "approver_id", "expires_on"}),
                approver_id=body.approver_id or job.manager_id, expires_on=body.expires_on)
    session.add(row)
    session.flush()
    event(session, v, "offer", row.id, "offer_created", candidate_id=app.candidate_id,
          application_id=app.id, reason=body.revision_reason, changes={"revision": row.revision})
    session.commit()
    session.refresh(row)
    return offer_data(row, v)


OFFER_TRANSITIONS = {
    "Draft": {"Pending Approval", "Released", "Withdrawn"},
    "Pending Approval": {"Approved", "Withdrawn"},
    "Approved": {"Released", "Withdrawn"},
    "Released": {"Accepted", "Declined", "Withdrawn"},
    "Accepted": {"Withdrawn"},
}


@router.post("/applications/{application_id}/offers/{offer_id}/decision")
def offer_decision(application_id: int, offer_id: int, body: Decision, session: DB, v: Actor):
    require(v.can("compensation"))
    app = application_for(session, v, application_id, lock=True)
    row = one(session, scope(Offer, v).where(Offer.application_id == app.id), Offer, offer_id)
    today = tenant_day(v)
    old = effective_offer_status(row, today)
    if body.status == "Approved":
        approver = row.approval_queue[row.approval_step] if row.approval_step < len(row.approval_queue) else row.approver_id
        require(v.role == "Admin" or approver == v.user_id)
    else:
        require(v.role in RECRUITERS)
    if body.status not in OFFER_TRANSITIONS.get(old, set()):
        raise HTTPException(409, "Invalid offer transition")
    if body.status == "Released" and (row.expires_on < today or (v.settings.offer_approval and old != "Approved")):
        raise HTTPException(409, "Release only an unexpired offer after any required approval")
    if old == "Accepted" and app.stage == "Joined":
        raise HTTPException(409, "A joined application retains its accepted offer")
    if body.status in {"Declined", "Withdrawn"} and not body.reason:
        raise HTTPException(422, "Enter the response or withdrawal reason")
    if body.status in {"Released", "Accepted", "Declined"} and app.stage not in {"Selected", "Offer Released"}:
        raise HTTPException(409, "The application is no longer in the offer process")
    if body.status == "Pending Approval":
        row.approval_queue = list(dict.fromkeys([row.approver_id, *v.settings.additional_offer_approvers]))
        row.approval_step = 0
    if body.status == "Approved" and row.approval_queue:
        row.approval_step += 1
        event(session, v, "offer", row.id, "offer_approval", candidate_id=app.candidate_id, application_id=app.id,
              reason=body.reason, changes={"level": row.approval_step})
        if row.approval_step < len(row.approval_queue):
            session.commit()
            session.refresh(row)
            return offer_data(row, v)
    row.status = body.status
    if body.status == "Released":
        row.released_at = utcnow()
        set_stage(session, v, app, "Offer Released")
    elif body.status in {"Accepted", "Declined"}:
        row.response = body.reason
        row.accepted_at = utcnow() if body.status == "Accepted" else None
        set_stage(session, v, app, "Offer " + body.status, body.reason)
    elif body.status == "Withdrawn" and app.stage in {"Offer Released", "Offer Accepted"}:
        set_stage(session, v, app, "Selected", body.reason)
    event(session, v, "offer", row.id, "offer_status", candidate_id=app.candidate_id, application_id=app.id,
          reason=body.reason, changes={"from": old, "to": row.status})
    session.commit()
    session.refresh(row)
    return offer_data(row, v)


@router.post("/applications/{application_id}/joining")
def join_candidate(application_id: int, body: JoiningInput, session: DB, v: Actor):
    require(v.role in RECRUITERS)
    visible = application_for(session, v, application_id)
    job = one(session, job_scope(v), Requisition, visible.requisition_id, lock=True)
    app = application_for(session, v, application_id, lock=True)
    prior = session.exec(scope(JoiningHandoff, v).where(JoiningHandoff.application_id == app.id)).first()
    if prior:
        if prior.joined_on != body.joined_on:
            raise HTTPException(409, "A different joining date is already recorded")
        return prior.model_dump(exclude={"tenant_id"})
    offer = session.exec(scope(Offer, v).where(Offer.application_id == app.id, Offer.status == "Accepted")
                         .order_by(Offer.revision.desc())).first()
    today = tenant_day(v)
    if app.stage != "Offer Accepted" or not offer or not offer.accepted_at:
        raise HTTPException(409, "An accepted offer is required")
    accepted_day = as_utc(offer.accepted_at).astimezone(ZoneInfo(tenant_timezone(v))).date()
    if not accepted_day <= body.joined_on <= today:
        raise HTTPException(422, "Joining must be on or after offer acceptance and cannot be in the future")
    count = session.exec(select(func.count(JoiningHandoff.id)).where(
        JoiningHandoff.tenant_id == v.tenant_id, JoiningHandoff.requisition_id == job.id,
    )).one()
    if count >= job.vacancies:
        raise HTTPException(409, "All requisition vacancies have already been filled")
    row = JoiningHandoff(tenant_id=v.tenant_id, application_id=app.id, candidate_id=app.candidate_id,
                         requisition_id=job.id, offer_id=offer.id, joined_on=body.joined_on)
    session.add(row)
    set_stage(session, v, app, "Joined", body.notes)
    if count + 1 == job.vacancies and job.status != "Closed":
        event(session, v, "job", job.id, "job_status", changes={"from": job.status, "to": "Filled"})
        job.status, job.filled_at = "Filled", utcnow()
    session.commit()
    session.refresh(row)
    return row.model_dump(exclude={"tenant_id"})
