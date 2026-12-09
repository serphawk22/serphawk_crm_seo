"""Employee change approvals and effective-dated history."""
from datetime import date
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from addons.recruitment.schemas import Name, Notes, Short

from .access import Actor, DB, audit, employee_visible, employees_visible, get_record, internal_user, lock_company, require, scoped
from .models import Employee, EmployeeChange, HRMember
from .routes import EmploymentStatus, dump, router, today, validate_employee


class Patch(BaseModel):
    name: Name | None = None
    email: Short | None = None
    phone: Short | None = None
    emergency_contact: Short | None = None
    status: EmploymentStatus | None = None
    probation_ends_on: date | None = None
    department_id: int | None = None
    designation_id: int | None = None
    location_id: int | None = None
    employment_type_id: int | None = None
    legal_entity_id: int | None = None
    cost_centre_id: int | None = None
    manager_id: int | None = None
    account_id: int | None = None


class ChangeRequest(BaseModel):
    kind: Literal["Profile update", "Promotion", "Transfer", "Reporting change", "Employment change"]
    effective_on: date
    reason: Name
    notes: Notes = ""
    changes: Patch
    approvers: list[int] = Field(default_factory=list, max_length=8)


class Approval(BaseModel):
    decision: Literal["Approve", "Reject"]
    remarks: Notes = ""


PERSONAL = {"name", "email", "phone", "emergency_contact"}
NULLABLE = {"probation_ends_on", "legal_entity_id", "cost_centre_id", "manager_id", "account_id"}


def may_review(session, v, employee, account_id):
    account = internal_user(session, v, account_id)
    if account.role == "Admin":
        return True
    member = session.exec(scoped(HRMember, v).where(HRMember.user_id == account_id)).first()
    manager = session.get(Employee, employee.manager_id) if employee.manager_id else None
    return (member and member.role == "HR Manager") or (
        manager and manager.tenant_id == v.tenant_id and manager.account_id == account_id and manager.status != "Exited"
    )


@router.get("/changes")
def changes(session: DB, v: Actor):
    people = employees_visible(v).with_only_columns(Employee.id)
    query = scoped(EmployeeChange, v).where(EmployeeChange.employee_id.in_(people))
    result = []
    for row in session.exec(query.order_by(EmployeeChange.id.desc()).limit(100)):
        if v.hr or row.requested_by == v.user_id or v.user_id in row.approvers or row.employee_id == v.employee_id:
            if "account_id" not in row.proposed or v.role == "Admin":
                result.append(dump(row))
    return result


@router.post("/employees/{employee_id}/changes", status_code=201)
def request_change(employee_id: int, body: ChangeRequest, session: DB, v: Actor):
    lock_company(session, v)
    employee = employee_visible(session, v, employee_id)
    values = body.changes.model_dump(exclude_unset=True)
    if not values or any(value is None and key not in NULLABLE for key, value in values.items()):
        raise HTTPException(422, "Enter valid values for at least one change")
    if not v.hr:
        require(employee.id == v.employee_id and values.keys() <= PERSONAL and body.kind == "Profile update")
    if "account_id" in values:
        require(v.role == "Admin")
    if values.get("status") == "Exited":
        raise HTTPException(422, "Use the separation workflow to record an exit")
    validate_employee(session, v, values, employee_id)
    approvers = list(dict.fromkeys(body.approvers))
    if not v.hr:
        require(not approvers, "Your company assigns profile reviewers")
        manager = get_record(session, v, Employee, employee.manager_id) if employee.manager_id else None
        if manager and manager.account_id and manager.account_id != v.user_id:
            approvers = [manager.account_id]
    if not approvers:
        from database import User
        approvers = list(session.exec(select(User.id).where(
            User.tenant_id == v.tenant_id, User.role == "Admin", User.is_active == True, User.id != v.user_id,  # noqa: E712
        ).order_by(User.id).limit(1)))
    if not approvers or v.user_id in approvers or any(not may_review(session, v, employee, reviewer) for reviewer in approvers):
        raise HTTPException(422, "Assign active approvers who did not submit the request")
    row = EmployeeChange(tenant_id=v.tenant_id, employee_id=employee_id, requested_by=v.user_id,
                         reason=body.reason, kind=body.kind, effective_on=body.effective_on,
                         proposed=body.changes.model_dump(exclude_unset=True, mode="json"),
                         previous={key: employee.model_dump(mode="json")[key] for key in values}, approvers=approvers)
    session.add(row)
    session.flush()
    audit(session, v, "change_requested", row.id, employee_id, notes=body.notes, effective_on=body.effective_on)
    result = dump(row)
    session.commit()
    return result


@router.post("/changes/{change_id}/decision")
def decide(change_id: int, body: Approval, session: DB, v: Actor):
    row = get_record(session, v, EmployeeChange, change_id, lock=True)
    if row.status != "Pending":
        raise HTTPException(409, "This request is no longer pending")
    employee = get_record(session, v, Employee, row.employee_id)
    require(row.approvers[row.approval_step] == v.user_id and may_review(session, v, employee, v.user_id))
    if body.decision == "Reject":
        if not body.remarks:
            raise HTTPException(422, "Enter a rejection reason")
        row.status = "Rejected"
    else:
        row.approval_step += 1
        if row.approval_step == len(row.approvers):
            row.status = "Approved"
    audit(session, v, "change_decision", row.id, employee.id, decision=body.decision,
          remarks=body.remarks, level=row.approval_step)
    result = dump(row)
    session.commit()
    return result


@router.post("/changes/{change_id}/apply")
def apply(change_id: int, session: DB, v: Actor):
    require(v.hr)
    lock_company(session, v)
    row = get_record(session, v, EmployeeChange, change_id, lock=True)
    if row.status == "Applied":
        return dump(row)
    if row.status != "Approved" or row.effective_on > today(v):
        raise HTTPException(409, "The approved change must be effective before it can be applied")
    employee = get_record(session, v, Employee, row.employee_id, lock=True)
    if employee.status == "Exited":
        raise HTTPException(409, "An exited employee cannot be updated")
    current = employee.model_dump(mode="json")
    if any(current[key] != value for key, value in row.previous.items()):
        raise HTTPException(409, "The employee record changed since approval. Submit a new request.")
    values = Patch.model_validate(row.proposed).model_dump(exclude_unset=True)
    if "account_id" in values:
        require(v.role == "Admin")
    validate_employee(session, v, values, employee.id)
    employee.sqlmodel_update(values)
    row.status = "Applied"
    audit(session, v, "change_applied", row.id, employee.id, fields=list(values))
    result = dump(row)
    session.commit()
    return result
