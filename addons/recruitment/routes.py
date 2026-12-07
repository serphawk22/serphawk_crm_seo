"""Requisition, candidate and application workspace."""
import re
from collections import Counter
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlmodel import Session, select

from database import User, get_session

from .access import (
    Viewer, application_scope, candidate_scope, event, info, job_scope, lock_tenant,
    one, require, scope, staff, viewer,
)
from .models import (
    Activity, Application, Candidate, CandidateDocument, JoiningHandoff, RecruitmentMember,
    RecruitmentSettings, Requisition, utcnow,
)
from .schemas import (
    ApplicationInput, CandidateInput, Decision, MemberInput, NoteInput,
    OwnerInput, RequisitionInput, SettingsInput,
)

router = APIRouter(prefix="/recruitment", tags=["recruitment"])
DB = Annotated[Session, Depends(get_session)]
Actor = Annotated[Viewer, Depends(viewer)]
RECRUITERS = {"Recruiter", "HR Manager", "Admin"}
MANAGERS = {"Hiring Manager", "HR Manager", "Admin"}
APP_TRANSITIONS = {
    "New": {"Screening", "Shortlisted", "Rejected", "On Hold"},
    "Screening": {"Shortlisted", "Rejected", "On Hold"},
    "Shortlisted": {"Screening", "Selected", "Rejected", "On Hold"},
    "Interview Scheduled": {"Interview in Progress", "Rejected", "On Hold"},
    "Interview in Progress": {"Next Round", "Selected", "Rejected", "On Hold"},
    "Next Round": {"Selected", "Rejected", "On Hold"},
    "On Hold": {"Screening", "Shortlisted", "Selected", "Rejected"},
    "Rejected": {"Screening"},
    "Selected": {"Rejected", "On Hold"},
    "Offer Declined": {"Selected", "Rejected", "On Hold"},
}
JOB_TRANSITIONS = {
    "Draft": {"Pending Approval", "Open", "Closed"},
    "Pending Approval": {"Draft", "Open", "Closed"},
    "Open": {"On Hold", "Closed"},
    "On Hold": {"Open", "Closed"},
    "Filled": {"Closed"},
}
CTC_FIELDS = {"current_ctc", "expected_ctc"}
JOB_FIELDS = {"code", "title", "department", "recruiter_id", "manager_id", "vacancies", "description"}


@router.get("/me")
def me(v: Actor):
    return info(v)


@router.get("/staff")
def staff_list(session: DB, v: Actor):
    require(v.role != "Interviewer")
    members = {row.user_id: row for row in session.exec(scope(RecruitmentMember, v))}
    users = session.exec(select(User).where(User.tenant_id == v.tenant_id, User.is_active == True)  # noqa: E712
                         .order_by(User.name, User.id))
    return [
        {"id": user.id, "name": user.name or user.email, "role": "Admin" if user.role == "Admin" else members[user.id].role,
         "department": members[user.id].department if user.id in members else ""}
        for user in users if user.role not in {"Demo", "SuperAdmin", "Client", "Supplier", "Student", "Instructor"}
        and (v.role == "Admin" or user.id in members or user.role == "Admin")
    ]


@router.put("/staff/{user_id}")
def set_member(user_id: int, body: MemberInput, session: DB, v: Actor):
    require(v.role == "Admin")
    lock_tenant(session, v)
    user = session.exec(select(User).where(User.id == user_id, User.tenant_id == v.tenant_id)).first()
    if not user or not user.is_active or user.role in {"Admin", "SuperAdmin", "Demo", "Client", "Supplier", "Student", "Instructor"}:
        raise HTTPException(422, "Select an active internal non-admin employee account")
    row = session.exec(scope(RecruitmentMember, v).where(RecruitmentMember.user_id == user_id)).first()
    old = {"role": row.role, "department": row.department} if row else {}
    row = row or RecruitmentMember(tenant_id=v.tenant_id, user_id=user_id)
    row.role, row.department = body.role, body.department
    session.add(row)
    event(session, v, "staff", user_id, "membership_changed", changes={"before": old, "after": body.model_dump()})
    session.commit()
    return body


@router.delete("/staff/{user_id}", status_code=204)
def revoke_member(user_id: int, session: DB, v: Actor):
    require(v.role == "Admin")
    lock_tenant(session, v)
    row = session.exec(scope(RecruitmentMember, v).where(RecruitmentMember.user_id == user_id)).first()
    if row:
        session.delete(row)
        event(session, v, "staff", user_id, "membership_revoked", changes={"before": {"role": row.role, "department": row.department}})
        session.commit()


@router.put("/settings")
def update_settings(body: SettingsInput, session: DB, v: Actor):
    require(v.role == "Admin")
    lock_tenant(session, v)
    if body.approval_escalation_user_id:
        staff(session, v, body.approval_escalation_user_id, {"Admin", "HR Manager"})
    approver_ids = set(body.additional_job_approvers + body.additional_offer_approvers)
    for user_id in approver_ids:
        user = staff(session, v, user_id, {"Admin", "HR Manager"})
        member = session.exec(scope(RecruitmentMember, v).where(RecruitmentMember.user_id == user_id)).first()
        if user.role != "Admin" and member.department:
            raise HTTPException(422, "Additional approval levels require a company-wide HR Manager or Admin")
    row = session.exec(scope(RecruitmentSettings, v)).first()
    old = row.config if row else {}
    row = row or RecruitmentSettings(tenant_id=v.tenant_id)
    row.config = body.model_dump()
    session.add(row)
    event(session, v, "settings", v.tenant_id, "settings_changed", changes={"before": old, "after": row.config})
    session.commit()
    return body


def job_data(row: Requisition, v: Viewer) -> dict:
    data = row.model_dump(exclude={"tenant_id", "requirements"})
    requirements = dict(row.requirements)
    if not v.can("compensation"):
        requirements.pop("salary_budget", None)
    return {**data, **requirements}


def candidate_data(row: Candidate, v: Viewer) -> dict:
    profile = {key: value for key, value in row.profile.items() if key not in CTC_FIELDS or v.can("compensation")}
    return {**row.model_dump(exclude={"tenant_id", "phone_key", "profile"}), **profile}


@router.get("/jobs")
def jobs(session: DB, v: Actor, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    rows = session.exec(job_scope(v).order_by(Requisition.created_at.desc()).offset(offset).limit(limit)).all()
    job_ids = [row.id for row in rows]
    allowed = application_scope(v).with_only_columns(Application.id)
    counts = session.exec(select(Application.requisition_id, Application.stage, func.count(Application.id))
                          .where(Application.id.in_(allowed), Application.requisition_id.in_(job_ids))
                          .group_by(Application.requisition_id, Application.stage))
    funnel = {key: Counter() for key in job_ids}
    for job_id, stage, count in counts:
        funnel[job_id][stage] = count
    return [{**job_data(row, v), "funnel": funnel[row.id]} for row in rows]


def write_job(session, v, body, row=None):
    require(v.leads_recruitment and (not v.department or body.department == v.department))
    staff(session, v, body.recruiter_id, RECRUITERS)
    staff(session, v, body.manager_id, MANAGERS)
    lock_tenant(session, v)
    existing = session.exec(scope(Requisition, v).where(Requisition.code == body.code)).first()
    if existing and (row is None or existing.id != row.id):
        raise HTTPException(409, "That requisition code is already in use")
    previous = job_data(row, v) if row else {}
    if row and row.status not in {"Draft", "Open", "On Hold"}:
        raise HTTPException(409, "Edit the requisition while it is draft, open or on hold")
    values = body.model_dump(mode="json")
    if not v.can("compensation"):
        values["salary_budget"] = row.requirements.get("salary_budget", "") if row else ""
    fields = {name: values.pop(name) for name in JOB_FIELDS}
    row = row or Requisition(tenant_id=v.tenant_id, **fields)
    row.sqlmodel_update({**fields, "requirements": values})
    session.add(row)
    session.flush()
    event(session, v, "job", row.id, "job_saved", changes={"before": previous, "after": job_data(row, v)})
    session.commit()
    session.refresh(row)
    return job_data(row, v)


@router.post("/jobs", status_code=201)
def create_job(body: RequisitionInput, session: DB, v: Actor):
    return write_job(session, v, body)


@router.patch("/jobs/{job_id}")
def update_job(job_id: int, body: RequisitionInput, session: DB, v: Actor):
    return write_job(session, v, body, one(session, job_scope(v), Requisition, job_id, lock=True))


@router.post("/jobs/{job_id}/decision")
def job_decision(job_id: int, body: Decision, session: DB, v: Actor):
    job = one(session, job_scope(v), Requisition, job_id, lock=True)
    old = job.status
    approver = job.approval_queue[job.approval_step] if old == "Pending Approval" and job.approval_queue else job.manager_id
    if old == "Pending Approval" and body.status in {"Open", "Draft"}:
        require(v.role == "Admin" or v.user_id == approver, "This level belongs to another approver")
    else:
        require(v.leads_recruitment)
    if body.status not in JOB_TRANSITIONS.get(old, set()):
        raise HTTPException(409, "Invalid requisition transition")
    if v.settings.job_approval and old == "Draft" and body.status == "Open":
        raise HTTPException(409, "Submit the requisition for approval first")
    if body.status in {"Draft", "On Hold", "Closed"} and not body.reason:
        raise HTTPException(422, "Enter a reason")
    if body.status == "Pending Approval":
        job.approval_queue = list(dict.fromkeys([job.manager_id, *v.settings.additional_job_approvers]))
        job.approval_step = 0
    if old == "Pending Approval" and body.status == "Open" and job.approval_queue:
        job.approval_step += 1
        event(session, v, "job", job.id, "job_approval", reason=body.reason, changes={"level": job.approval_step})
        if job.approval_step < len(job.approval_queue):
            session.commit()
            session.refresh(job)
            return job_data(job, v)
    if body.status == "Open" and not job.opened_at:
        job.opened_at = utcnow()
    job.status = body.status
    event(session, v, "job", job.id, "job_status", reason=body.reason, changes={"from": old, "to": job.status})
    session.commit()
    session.refresh(job)
    return job_data(job, v)


def phone_key(value: str | None) -> str | None:
    if not value:
        return None
    digits = re.sub(r"\D", "", value)
    if digits.startswith("00"):
        digits = digits[2:]
    if not 7 <= len(digits) <= 15:
        raise HTTPException(422, "Enter a valid phone number with 7 to 15 digits")
    return digits


def duplicates(session, v, body, exclude_id=None):
    criteria = []
    if body.email:
        criteria.append(Candidate.email == body.email)
    key = phone_key(body.phone)
    if key:
        criteria.append(Candidate.phone_key == key)
    if not criteria:
        return []
    query = scope(Candidate, v).where(or_(*criteria))
    if exclude_id:
        query = query.where(Candidate.id != exclude_id)
    return session.exec(query.limit(20)).all()


def duplicate_details(session, v, matches):
    ids = [row.id for row in matches]
    visible = session.exec(candidate_scope(v).where(Candidate.id.in_(ids))).all()
    return {"message": "Potential duplicate. Reuse a visible profile or ask HR to review.",
            "matches": [{"id": row.id, "name": row.name} for row in visible], "hidden_matches": len(matches) - len(visible)}


@router.post("/candidates/duplicates")
def candidate_duplicates(body: CandidateInput, session: DB, v: Actor):
    require(v.role in RECRUITERS)
    return duplicate_details(session, v, duplicates(session, v, body))


def write_candidate(session, v, body, row=None, *, locked=False):
    require(v.role in RECRUITERS and (row is None or v.leads_recruitment or row.recruiter_id == v.user_id))
    if not locked:
        lock_tenant(session, v)
    matches = duplicates(session, v, body, row.id if row else None)
    old_email, old_phone = (row.email, row.phone_key) if row else (None, None)
    changed_identity = body.email != old_email or phone_key(body.phone) != old_phone
    if matches and changed_identity and not (v.can("duplicates") and body.duplicate_reason):
        raise HTTPException(409, duplicate_details(session, v, matches))
    owner = body.recruiter_id or (row.recruiter_id if row else v.user_id)
    require(v.leads_recruitment or owner == v.user_id)
    staff(session, v, owner, RECRUITERS)
    values = body.model_dump(mode="json", exclude={"name", "email", "phone", "recruiter_id", "source",
                                                   "first_source_date", "duplicate_reason"})
    if not v.can("compensation"):
        values.update({key: row.profile.get(key) if row else None for key in CTC_FIELDS})
    previous = candidate_data(row, v) if row else {}
    row = row or Candidate(tenant_id=v.tenant_id)
    row.sqlmodel_update({
        "name": body.name, "email": body.email, "phone": body.phone, "phone_key": phone_key(body.phone),
        "recruiter_id": owner, "source": body.source,
        "first_source_date": body.first_source_date or row.first_source_date or utcnow().date(),
        "profile": values, "updated_at": utcnow(),
    })
    session.add(row)
    session.flush()
    # Audit changed field names and ownership without duplicating candidate PII.
    after = candidate_data(row, v)
    event(session, v, "candidate", row.id, "candidate_saved", candidate_id=row.id, reason=body.duplicate_reason,
          changes={"fields": [key for key in after if previous.get(key) != after[key]],
                   "owner_before": previous.get("recruiter_id"), "owner_after": owner})
    return row


@router.post("/candidates", status_code=201)
def create_candidate(body: CandidateInput, session: DB, v: Actor):
    row = write_candidate(session, v, body)
    session.commit()
    session.refresh(row)
    return candidate_data(row, v)


@router.patch("/candidates/{candidate_id}")
def update_candidate(candidate_id: int, body: CandidateInput, session: DB, v: Actor):
    lock_tenant(session, v)
    row = one(session, candidate_scope(v), Candidate, candidate_id, lock=True)
    updated = write_candidate(session, v, body, row, locked=True)
    session.commit()
    session.refresh(updated)
    return candidate_data(updated, v)


@router.get("/applications")
def applications(session: DB, v: Actor, job_id: int | None = None, candidate_id: int | None = None,
                 application_id: int | None = None,
                 offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
    query = application_scope(v)
    if application_id is not None:
        query = query.where(Application.id == application_id)
    if job_id is not None:
        query = query.where(Application.requisition_id == job_id)
    if candidate_id is not None:
        query = query.where(Application.candidate_id == candidate_id)
    rows = session.exec(query.order_by(Application.updated_at.desc(), Application.id).offset(offset).limit(limit)).all()
    names = dict(session.exec(select(Candidate.id, Candidate.name).where(
        Candidate.tenant_id == v.tenant_id, Candidate.id.in_({row.candidate_id for row in rows}),
    )).all())
    titles = dict(session.exec(select(Requisition.id, Requisition.title).where(
        Requisition.tenant_id == v.tenant_id, Requisition.id.in_({row.requisition_id for row in rows}),
    )).all())
    return [{**row.model_dump(exclude={"tenant_id"}), "candidate_name": names.get(row.candidate_id),
             "job_title": titles.get(row.requisition_id)} for row in rows]


@router.post("/applications", status_code=201)
def apply_candidate(body: ApplicationInput, session: DB, v: Actor):
    require(v.role in RECRUITERS)
    job = one(session, job_scope(v), Requisition, body.requisition_id, lock=True)
    if job.status != "Open":
        raise HTTPException(409, "Only open requisitions accept applications")
    candidate = one(session, candidate_scope(v), Candidate, body.candidate_id, lock=True)
    if session.exec(scope(Application, v).where(Application.requisition_id == job.id,
                                                Application.candidate_id == candidate.id)).first():
        raise HTTPException(409, "This candidate already has an application for this requisition")
    owner = body.recruiter_id or (v.user_id if v.role == "Recruiter" else job.recruiter_id)
    require(v.leads_recruitment or (owner == v.user_id and job.recruiter_id == v.user_id))
    staff(session, v, owner, RECRUITERS)
    row = Application(tenant_id=v.tenant_id, requisition_id=job.id, candidate_id=candidate.id, recruiter_id=owner)
    session.add(row)
    session.flush()
    event(session, v, "application", row.id, "stage_changed", candidate_id=row.candidate_id,
          application_id=row.id, changes={"from": None, "to": "New"})
    session.commit()
    session.refresh(row)
    return row.model_dump(exclude={"tenant_id"})


def set_stage(session, v, row, stage, reason=""):
    old = row.stage
    row.stage, row.updated_at = stage, utcnow()
    if old != stage:
        event(session, v, "application", row.id, "stage_changed", candidate_id=row.candidate_id, application_id=row.id,
              reason=reason, changes={"from": old, "to": stage})


@router.post("/applications/{application_id}/stage")
def change_stage(application_id: int, body: Decision, session: DB, v: Actor):
    require(v.role in RECRUITERS or v.role == "Hiring Manager")
    row = one(session, application_scope(v), Application, application_id, lock=True)
    if body.status not in APP_TRANSITIONS.get(row.stage, set()):
        raise HTTPException(409, "Invalid application stage. Use the interview, offer or joining action where applicable.")
    if body.status in {"Rejected", "On Hold"} and not body.reason:
        raise HTTPException(422, "Enter an outcome reason")
    set_stage(session, v, row, body.status, body.reason)
    session.commit()
    session.refresh(row)
    return row.model_dump(exclude={"tenant_id"})


@router.post("/applications/{application_id}/owner")
def assign_application(application_id: int, body: OwnerInput, session: DB, v: Actor):
    require(v.leads_recruitment)
    row = one(session, application_scope(v), Application, application_id, lock=True)
    staff(session, v, body.recruiter_id, RECRUITERS)
    event(session, v, "application", row.id, "owner_changed", reason=body.reason, candidate_id=row.candidate_id,
          application_id=row.id, changes={"from": row.recruiter_id, "to": body.recruiter_id})
    row.recruiter_id, row.updated_at = body.recruiter_id, utcnow()
    session.commit()
    session.refresh(row)
    return row.model_dump(exclude={"tenant_id"})


@router.post("/applications/{application_id}/notes", status_code=201)
def note(application_id: int, body: NoteInput, session: DB, v: Actor):
    require(v.role in RECRUITERS or v.role == "Hiring Manager")
    row = one(session, application_scope(v), Application, application_id, lock=True)
    row.updated_at = utcnow()
    event(session, v, "application", row.id, "screening_note", candidate_id=row.candidate_id,
          application_id=row.id, reason=body.text)
    session.commit()
    return {"saved": True}


@router.get("/audit")
def audit(session: DB, v: Actor, offset: int = Query(0, ge=0)):
    require(v.role == "Admin")
    return [row.model_dump(exclude={"tenant_id"}) for row in session.exec(
        scope(Activity, v).order_by(Activity.id.desc()).offset(offset).limit(100)
    )]
