from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import or_
from sqlmodel import Session, select

from database import Notification, Tenant, User, get_session
from modules import auth_tokens, features, sales_access
from modules.tenant_scope import current_tenant_id

from .models import Employee, HRAudit, HRMember


@dataclass(frozen=True)
class Viewer:
    tenant_id: int
    user_id: int
    role: str
    employee_id: int | None

    @property
    def hr(self):
        return self.role in {"Admin", "HR Manager"}

    @property
    def payroll(self):
        return self.role in {"Admin", "Payroll"}


def scoped(model, v):
    return select(model).where(model.tenant_id == v.tenant_id)


def viewer(request: Request, session: Session = Depends(get_session)):
    identity = sales_access.actor.get()
    tenant_id = current_tenant_id.get()
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    claims = auth_tokens.verify_token(token) if scheme.lower() == "bearer" else None
    if not tenant_id or tenant_id < 1 or not identity or not claims or claims["uid"] != identity[0]:
        raise HTTPException(401, "A signed company session is required")
    if not features.effective_features(tenant_id).get("hrms"):
        raise HTTPException(403, "HRMS is disabled for this company")
    tenant = session.get(Tenant, tenant_id)
    if not tenant or tenant.is_trial or tenant.demo_of_tenant_id or identity[1] in {"Demo", "SuperAdmin"}:
        raise HTTPException(403, "HRMS requires an internal company workspace")
    member = session.exec(select(HRMember).where(
        HRMember.tenant_id == tenant_id, HRMember.user_id == identity[0],
    )).first()
    employee = session.exec(select(Employee).where(
        Employee.tenant_id == tenant_id, Employee.account_id == identity[0],
    )).first()
    role = "Admin" if identity[1] == "Admin" else member.role if member else "Employee"
    if employee and employee.status == "Exited":
        raise HTTPException(403, "Ask your company Admin for HRMS access")
    if role == "Employee" and not employee:
        from .lifecycle import Clearance
        from .models import OnboardingTask
        viewer_data = Viewer(tenant_id, identity[0], role, None)
        assigned = any(session.exec(scoped(table, viewer_data).where(table.owner_id == identity[0])).first()
                       for table in (OnboardingTask, Clearance))
        if not assigned:
            raise HTTPException(403, "Ask your company Admin for HRMS access")
        role = "Task assignee"
    return Viewer(tenant_id, identity[0], role, employee.id if employee else None)


Actor = Annotated[Viewer, Depends(viewer)]
DB = Annotated[Session, Depends(get_session)]


def require(condition, detail="You do not have permission for this HRMS action"):
    if not condition:
        raise HTTPException(403, detail)


def get_record(session, v, model, record_id, *, lock=False):
    stmt = scoped(model, v).where(model.id == record_id)
    record = session.exec(stmt.with_for_update() if lock else stmt).first()
    if not record:
        raise HTTPException(404, "HRMS record not found")
    return record


def employees_visible(v):
    query = scoped(Employee, v)
    if v.hr:
        return query
    if v.employee_id:
        return query.where(or_(Employee.id == v.employee_id, Employee.manager_id == v.employee_id))
    return query.where(Employee.id == -1)


def employee_visible(session, v, employee_id):
    row = session.exec(employees_visible(v).where(Employee.id == employee_id)).first()
    if not row:
        raise HTTPException(404, "Employee not found")
    return row


def internal_user(session, v, user_id):
    user = session.exec(select(User).where(User.tenant_id == v.tenant_id, User.id == user_id)).first()
    if not user or not user.is_active or user.role in {"Client", "Supplier", "Student", "Instructor", "Demo", "SuperAdmin"}:
        raise HTTPException(422, "Select an active internal company user")
    return user


def notify(session, v, user_id, title, message, view):
    if user_id and user_id != v.user_id:
        user = session.exec(select(User).where(User.tenant_id == v.tenant_id, User.id == user_id)).first()
        if user and user.is_active:
            session.add(Notification(tenant_id=v.tenant_id, user_id=user.id, title=title, message=message,
                                     link=f"/hrms?view={view}", type="info"))


def lock_company(session, v):
    session.exec(select(Tenant.id).where(Tenant.id == v.tenant_id).with_for_update()).one()


def audit(session, v, action, record_id, employee_id=None, **details):
    session.add(HRAudit(tenant_id=v.tenant_id, actor_id=v.user_id, action=action, record_id=record_id,
                        employee_id=employee_id, details=jsonable_encoder(details)))
