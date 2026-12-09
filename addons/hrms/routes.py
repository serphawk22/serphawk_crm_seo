"""Employee master data, recruitment conversion and onboarding."""
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlmodel import select

from addons.recruitment.models import Application, Candidate, JoiningHandoff, Offer, Requisition, utcnow
from addons.recruitment.schemas import Name, Notes, Short
from database import User
from modules.tenant_settings import get_setting
from zoneinfo import ZoneInfo

from .access import Actor, DB, audit, employee_visible, employees_visible, get_record, internal_user, lock_company, notify, require, scoped
from .models import Employee, EmployeeChange, HRAudit, HRMember, OnboardingTask, OrganizationUnit, RecruitmentLink

router = APIRouter(prefix="/hrms", tags=["hrms"])
KINDS = Literal["Department", "Designation", "Location", "Employment type", "Legal entity", "Cost centre"]
EmploymentStatus = Literal["Pre-joining", "Active", "Probation", "Notice Period", "On Leave", "Suspended", "Exited"]
UNIT_FIELDS = {"department_id": "Department", "designation_id": "Designation", "location_id": "Location",
               "employment_type_id": "Employment type", "legal_entity_id": "Legal entity", "cost_centre_id": "Cost centre"}


def today(v):
    return utcnow().astimezone(ZoneInfo(get_setting(v.tenant_id, "timezone", "UTC") or "UTC")).date()


def dump(row):
    return row.model_dump(mode="json", exclude={"tenant_id"})


class OrganizationInput(BaseModel):
    kind: KINDS
    name: Name


class MembershipInput(BaseModel):
    role: Literal["HR Manager", "Payroll"]


class EmployeeInput(BaseModel):
    name: Name
    email: Short = ""
    phone: Short = ""
    emergency_contact: Short = ""
    joined_on: date
    status: EmploymentStatus = "Active"
    probation_ends_on: date | None = None
    account_id: int | None = None
    manager_id: int | None = None
    department_id: int
    designation_id: int
    location_id: int
    employment_type_id: int
    legal_entity_id: int | None = None
    cost_centre_id: int | None = None


class ManagerInput(BaseModel):
    manager_id: int | None = None
    account_id: int | None = None


class TaskInput(BaseModel):
    owner_id: int
    title: Name
    kind: Literal["Task", "Verification", "Induction", "Policy acknowledgement"]
    due_on: date


class TaskUpdate(BaseModel):
    completed: bool
    remarks: Notes = ""


@router.get("/me")
def me(session: DB, v: Actor):
    team = session.exec(scoped(Employee, v).where(Employee.manager_id == v.employee_id)).first() if v.employee_id else None
    return {"employee_id": v.employee_id, "user_id": v.user_id, "role": v.role, "hr": v.hr,
            "payroll": v.payroll, "manages_team": bool(team)}


@router.get("/staff")
def staff_list(session: DB, v: Actor):
    require(v.hr)
    members = {row.user_id: row.role for row in session.exec(scoped(HRMember, v))}
    return [{"id": row.id, "name": row.name or row.email, "role": members.get(row.id, row.role)}
            for row in session.exec(select(User).where(User.tenant_id == v.tenant_id, User.is_active == True))  # noqa: E712
            if row.role not in {"Client", "Supplier", "Student", "Instructor", "Demo", "SuperAdmin"}]


@router.put("/staff/{user_id}")
def member(user_id: int, body: MembershipInput, session: DB, v: Actor):
    require(v.role == "Admin")
    lock_company(session, v)
    internal_user(session, v, user_id)
    row = session.exec(scoped(HRMember, v).where(HRMember.user_id == user_id)).first()
    if not row:
        row = HRMember(tenant_id=v.tenant_id, user_id=user_id)
    row.role = body.role
    session.add(row)
    audit(session, v, "membership_granted", user_id, role=body.role)
    session.commit()
    return body


@router.delete("/staff/{user_id}", status_code=204)
def revoke_member(user_id: int, session: DB, v: Actor):
    require(v.role == "Admin")
    lock_company(session, v)
    row = session.exec(scoped(HRMember, v).where(HRMember.user_id == user_id)).first()
    if row:
        session.delete(row)
        audit(session, v, "membership_revoked", user_id)
        session.commit()


def org_unit(session, v, kind, name):
    row = session.exec(scoped(OrganizationUnit, v).where(OrganizationUnit.kind == kind, OrganizationUnit.name == name)).first()
    if row is None:
        row = OrganizationUnit(tenant_id=v.tenant_id, kind=kind, name=name)
        session.add(row)
        session.flush()
    return row


@router.get("/organization")
def organization(session: DB, v: Actor):
    return [dump(row) for row in session.exec(scoped(OrganizationUnit, v).order_by(OrganizationUnit.kind, OrganizationUnit.name))]


@router.post("/organization", status_code=201)
def create_unit(body: OrganizationInput, session: DB, v: Actor):
    require(v.hr)
    lock_company(session, v)
    row = org_unit(session, v, body.kind, body.name)
    audit(session, v, "organization_saved", row.id)
    result = dump(row)
    session.commit()
    return result


@router.patch("/organization/{unit_id}")
def rename_unit(unit_id: int, body: OrganizationInput, session: DB, v: Actor):
    require(v.hr)
    lock_company(session, v)
    unit = get_record(session, v, OrganizationUnit, unit_id, lock=True)
    if body.kind != unit.kind:
        raise HTTPException(422, "An organizational unit keeps its assigned type")
    used = session.exec(scoped(OrganizationUnit, v).where(
        OrganizationUnit.kind == unit.kind, OrganizationUnit.name == body.name, OrganizationUnit.id != unit.id,
    )).first()
    if used:
        raise HTTPException(409, "That organizational unit already exists")
    previous = unit.name
    unit.name = body.name
    audit(session, v, "organization_renamed", unit.id, before=previous, after=unit.name)
    result = dump(unit)
    session.commit()
    return result


def validate_employee(session, v, values, employee_id=None):
    for key, kind in UNIT_FIELDS.items():
        unit_id = values.get(key)
        if unit_id is not None and get_record(session, v, OrganizationUnit, unit_id).kind != kind:
            raise HTTPException(422, f"Select a valid {kind.lower()}")
    if values.get("account_id"):
        require(v.role == "Admin", "Only a company Admin can link a login")
        user = internal_user(session, v, values["account_id"])
        existing = session.exec(scoped(Employee, v).where(Employee.account_id == user.id, Employee.id != employee_id)).first()
        if existing:
            raise HTTPException(409, "This account is already linked to an employee")
    manager_id = values.get("manager_id")
    seen = {employee_id}
    while manager_id is not None:
        if manager_id in seen:
            raise HTTPException(422, "The reporting hierarchy cannot contain a cycle")
        seen.add(manager_id)
        manager = get_record(session, v, Employee, manager_id)
        if manager.status == "Exited":
            raise HTTPException(422, "An exited employee cannot be a reporting manager")
        manager_id = manager.manager_id


def save_employee(session, v, values, candidate_id=None):
    validate_employee(session, v, values)
    row = Employee(tenant_id=v.tenant_id, candidate_id=candidate_id, **values)
    session.add(row)
    session.flush()
    audit(session, v, "employee_created", row.id, row.id, status=row.status)
    return row


def employee_data(row, v):
    data = dump(row)
    if not v.hr and v.employee_id != row.id:
        for field in ("email", "phone", "emergency_contact", "candidate_id", "account_id"):
            data.pop(field, None)
    return data


@router.get("/employees")
def list_employees(session: DB, v: Actor, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    return [employee_data(row, v) for row in session.exec(
        employees_visible(v).order_by(Employee.employee_code).offset(offset).limit(limit)
    )]


@router.get("/employees/{employee_id}")
def employee_profile(employee_id: int, session: DB, v: Actor):
    employee = employee_visible(session, v, employee_id)
    event_rows = session.exec(scoped(HRAudit, v).where(HRAudit.employee_id == employee_id)
                             .order_by(HRAudit.id.desc()).limit(100)).all() if v.hr else []
    history = session.exec(scoped(EmployeeChange, v).where(EmployeeChange.employee_id == employee_id,
                             EmployeeChange.status == "Applied").order_by(EmployeeChange.effective_on.desc()).limit(100)).all() if v.hr else []
    return {**employee_data(employee, v), "history": [dump(row) for row in history],
            "activity": [dump(row) for row in event_rows]}


@router.post("/employees", status_code=201)
def create_employee(body: EmployeeInput, session: DB, v: Actor):
    require(v.hr)
    lock_company(session, v)
    result = dump(save_employee(session, v, body.model_dump()))
    session.commit()
    return result


@router.get("/handoffs")
def pending_handoffs(session: DB, v: Actor):
    require(v.hr)
    imported_ids = scoped(RecruitmentLink, v).with_only_columns(RecruitmentLink.handoff_id)
    records = session.exec(select(JoiningHandoff.id, JoiningHandoff.joined_on, Candidate.name, Requisition.title)
        .join(Candidate, Candidate.id == JoiningHandoff.candidate_id)
        .join(Requisition, Requisition.id == JoiningHandoff.requisition_id)
        .where(JoiningHandoff.tenant_id == v.tenant_id, Candidate.tenant_id == v.tenant_id,
               Requisition.tenant_id == v.tenant_id, JoiningHandoff.id.notin_(imported_ids))
        .order_by(JoiningHandoff.joined_on.desc(), JoiningHandoff.id.desc()).limit(100))
    return [{"id": row[0], "joined_on": row[1], "candidate_name": row[2], "job_title": row[3]} for row in records]


@router.post("/handoffs/{handoff_id}/convert")
def convert(handoff_id: int, body: ManagerInput, session: DB, v: Actor):
    require(v.hr)
    lock_company(session, v)
    handoff = get_record(session, v, JoiningHandoff, handoff_id, lock=True)
    link = session.exec(scoped(RecruitmentLink, v).where(RecruitmentLink.handoff_id == handoff_id)).first()
    if link:
        return dump(get_record(session, v, Employee, link.employee_id))
    candidate = get_record(session, v, Candidate, handoff.candidate_id)
    offer = get_record(session, v, Offer, handoff.offer_id)
    application = get_record(session, v, Application, handoff.application_id)
    requisition = get_record(session, v, Requisition, handoff.requisition_id)
    if application.stage != "Joined" or offer.status != "Accepted" or offer.application_id != application.id:
        raise HTTPException(409, "This recruitment handoff has no accepted offer and confirmed joining")
    employee = session.exec(scoped(Employee, v).where(Employee.candidate_id == candidate.id)).first()
    if employee:
        raise HTTPException(409, "This candidate already has an employee record. Review their employment history before rehire.")
    terms = offer.terms
    units = {
        "department_id": ("Department", terms.get("department") or requisition.department),
        "designation_id": ("Designation", terms.get("designation") or requisition.title),
        "location_id": ("Location", terms.get("location") or "Unspecified"),
        "employment_type_id": ("Employment type", requisition.requirements.get("employment_type") or "Unspecified"),
    }
    data = EmployeeInput(name=candidate.name, email=candidate.email or "", phone=candidate.phone or "",
                         joined_on=handoff.joined_on, account_id=body.account_id, manager_id=body.manager_id,
                         **{field: org_unit(session, v, kind, name).id for field, (kind, name) in units.items()})
    employee = save_employee(session, v, data.model_dump(), candidate_id=candidate.id)
    session.add(RecruitmentLink(tenant_id=v.tenant_id, handoff_id=handoff.id, employee_id=employee.id))
    audit(session, v, "recruitment_handoff_linked", handoff.id, employee.id)
    result = dump(employee)
    session.commit()
    return result


@router.get("/onboarding")
def onboarding(session: DB, v: Actor, employee_id: int | None = None):
    query = scoped(OnboardingTask, v)
    if employee_id is not None:
        query = query.where(OnboardingTask.employee_id == employee_id)
    if not v.hr:
        from sqlalchemy import or_
        visible_ids = employees_visible(v).with_only_columns(Employee.id)
        query = query.where(or_(OnboardingTask.owner_id == v.user_id, OnboardingTask.employee_id.in_(visible_ids)))
    return [dump(row) for row in session.exec(query.order_by(OnboardingTask.due_on, OnboardingTask.id).limit(200))]


@router.get("/reminders")
def reminders(session: DB, v: Actor):
    day = today(v)
    task_query = scoped(OnboardingTask, v).where(OnboardingTask.completed_at.is_(None), OnboardingTask.due_on <= day)
    if not v.hr:
        task_query = task_query.where(OnboardingTask.owner_id == v.user_id)
    result = [{"kind": "Onboarding due", "employee_id": row.employee_id, "due_on": row.due_on,
               "view": "onboarding"} for row in session.exec(task_query.order_by(OnboardingTask.due_on).limit(75))]
    if v.employee_id or v.hr:
        from datetime import timedelta
        from .documents import can_access
        from .models import EmployeeDocument
        ids = employees_visible(v).with_only_columns(Employee.id)
        documents = session.exec(scoped(EmployeeDocument, v).where(
            EmployeeDocument.employee_id.in_(ids), EmployeeDocument.expires_on <= day + timedelta(days=30),
        ).order_by(EmployeeDocument.expires_on).limit(75))
        result.extend({"kind": "Document expiry", "employee_id": row.employee_id, "due_on": row.expires_on, "view": "employees"}
                      for row in documents if can_access(v, row))
    return result


@router.post("/employees/{employee_id}/onboarding", status_code=201)
def add_task(employee_id: int, body: TaskInput, session: DB, v: Actor):
    require(v.hr)
    get_record(session, v, Employee, employee_id)
    internal_user(session, v, body.owner_id)
    row = OnboardingTask(tenant_id=v.tenant_id, employee_id=employee_id, **body.model_dump())
    session.add(row)
    session.flush()
    audit(session, v, "onboarding_assigned", row.id, employee_id)
    notify(session, v, row.owner_id, "Onboarding item assigned", f"An onboarding item is due {row.due_on}.", "onboarding")
    result = dump(row)
    session.commit()
    return result


@router.patch("/onboarding/{task_id}")
def complete_task(task_id: int, body: TaskUpdate, session: DB, v: Actor):
    row = get_record(session, v, OnboardingTask, task_id, lock=True)
    require(v.hr or row.owner_id == v.user_id)
    row.completed_at = utcnow() if body.completed else None
    row.completed_by = v.user_id if body.completed else None
    row.remarks = body.remarks
    audit(session, v, "onboarding_updated", row.id, row.employee_id, completed=body.completed)
    result = dump(row)
    session.commit()
    return result
