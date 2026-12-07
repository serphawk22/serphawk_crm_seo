"""Recruitment permissions use the CRM session without changing account roles."""
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import false, or_
from sqlmodel import Session, select

from database import Tenant, User, get_session
from modules import auth_tokens, features, sales_access
from modules.tenant_scope import current_tenant_id

from .models import Activity, Application, Candidate, Interview, InterviewPanel, RecruitmentMember, RecruitmentSettings, Requisition
from .schemas import PERMISSIONS, SettingsInput


@dataclass(frozen=True)
class Viewer:
    user_id: int
    tenant_id: int
    role: str
    department: str
    settings: SettingsInput

    @property
    def leads_recruitment(self) -> bool:
        return self.role in {"Admin", "HR Manager"}

    def can(self, permission: str) -> bool:
        return self.role == "Admin" or self.role in self.settings.permission_roles.get(permission, [])


def viewer(request: Request, session: Session = Depends(get_session)) -> Viewer:
    identity = sales_access.actor.get()
    tenant_id = current_tenant_id.get()
    authorization = request.headers.get("authorization", "")
    if not identity or not tenant_id or tenant_id < 1 or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "A signed company session is required")
    payload = auth_tokens.verify_token(authorization[7:].strip())
    if not payload or payload["uid"] != identity[0]:
        raise HTTPException(401, "A signed company session is required")
    if not features.effective_features(tenant_id).get("recruitment"):
        raise HTTPException(403, "Recruitment is disabled for this company")
    tenant = session.get(Tenant, tenant_id)
    if not tenant or tenant.is_trial or tenant.demo_of_tenant_id:
        raise HTTPException(403, "Recruitment requires a company workspace")
    member = session.exec(select(RecruitmentMember).where(
        RecruitmentMember.tenant_id == tenant_id, RecruitmentMember.user_id == identity[0],
    )).first()
    role = "Admin" if identity[1] == "Admin" else (member.role if member else "")
    if not role:
        raise HTTPException(403, "Ask your company Admin for recruitment access")
    settings = session.exec(select(RecruitmentSettings).where(RecruitmentSettings.tenant_id == tenant_id)).first()
    return Viewer(identity[0], tenant_id, role, member.department if member else "",
                  SettingsInput.model_validate(settings.config if settings else {}))


def require(condition: bool, message: str = "You do not have permission for this recruitment action") -> None:
    if not condition:
        raise HTTPException(403, message)


def scope(model, v: Viewer):
    return select(model).where(model.tenant_id == v.tenant_id)


def job_scope(v: Viewer):
    query = scope(Requisition, v)
    if v.role == "Admin":
        return query
    if v.role == "HR Manager":
        return query.where(Requisition.department == v.department) if v.department else query
    if v.role == "Recruiter":
        assigned = select(Application.requisition_id).where(
            Application.tenant_id == v.tenant_id, Application.recruiter_id == v.user_id,
        )
        return query.where(or_(Requisition.recruiter_id == v.user_id, Requisition.id.in_(assigned)))
    if v.role == "Hiring Manager":
        return query.where(Requisition.manager_id == v.user_id)
    return query.where(false())


def application_scope(v: Viewer):
    jobs = job_scope(v).with_only_columns(Requisition.id)
    deleting = scope(Candidate, v).where(Candidate.purge_pending == True).with_only_columns(Candidate.id)  # noqa: E712
    query = scope(Application, v).where(Application.requisition_id.in_(jobs), Application.candidate_id.notin_(deleting))
    if v.role == "Recruiter":
        return query.where(Application.recruiter_id == v.user_id)
    return query


def candidate_scope(v: Viewer):
    query = scope(Candidate, v).where(Candidate.purge_pending == False)  # noqa: E712
    if v.role == "Admin" or (v.role == "HR Manager" and not v.department):
        return query
    linked = application_scope(v).with_only_columns(Application.candidate_id)
    if v.role in {"Recruiter", "HR Manager"}:
        return query.where(or_(Candidate.recruiter_id == v.user_id, Candidate.id.in_(linked)))
    return query.where(Candidate.id.in_(linked))


def interview_scope(v: Viewer):
    assigned = scope(InterviewPanel, v).where(InterviewPanel.user_id == v.user_id).with_only_columns(InterviewPanel.interview_id)
    applications = application_scope(v).with_only_columns(Application.id)
    return scope(Interview, v).where(or_(Interview.application_id.in_(applications), Interview.id.in_(assigned)))


def one(session: Session, query, model, record_id: int, lock: bool = False):
    query = query.where(model.id == record_id)
    record = session.exec(query.with_for_update() if lock else query).first()
    if record is None:
        raise HTTPException(404, "Recruitment record not found")
    return record


def staff(session: Session, v: Viewer, user_id: int, roles: set[str]) -> User:
    user = session.exec(select(User).where(User.id == user_id, User.tenant_id == v.tenant_id, User.is_active == True)).first()  # noqa: E712
    membership = session.exec(scope(RecruitmentMember, v).where(RecruitmentMember.user_id == user_id)).first()
    exempt = user and user.role == "Admin" and "Admin" in roles
    if not user or not (exempt or (membership and membership.role in roles)):
        raise HTTPException(422, "Select an active company user with the appropriate recruitment role")
    return user


def lock_tenant(session: Session, v: Viewer) -> None:
    session.exec(select(Tenant.id).where(Tenant.id == v.tenant_id).with_for_update()).one()


def event(session, v, entity, record_id, action, *, candidate_id=None, application_id=None, reason="", changes=None):
    session.add(Activity(tenant_id=v.tenant_id, actor_id=v.user_id, entity=entity, record_id=record_id,
                         action=action, candidate_id=candidate_id, application_id=application_id,
                         reason=reason, changes=jsonable_encoder(changes or {})))


def info(v: Viewer) -> dict:
    return {"role": v.role, "user_id": v.user_id, "department": v.department,
            "permissions": {key: v.can(key) for key in PERMISSIONS}, "settings": v.settings}
