"""Employee identities, organisation records and lifecycle approvals."""
from datetime import date, datetime
from uuid import uuid4

from sqlalchemy import Column, JSON, UniqueConstraint
from sqlmodel import Field

from addons.recruitment.models import TenantRecord, utcnow


class OrganizationUnit(TenantRecord, table=True):
    __tablename__ = "hrms_organization_units"
    __table_args__ = (UniqueConstraint("tenant_id", "kind", "name"),)

    kind: str = Field(index=True)
    name: str


class Employee(TenantRecord, table=True):
    __tablename__ = "hrms_employees"
    __table_args__ = (
        UniqueConstraint("tenant_id", "employee_code"),
        UniqueConstraint("tenant_id", "candidate_id"),
        UniqueConstraint("tenant_id", "account_id"),
    )

    employee_code: str = Field(default_factory=lambda: "EMP-" + uuid4().hex[:16].upper())
    candidate_id: int | None = Field(default=None, foreign_key="recruitment_candidates.id")
    account_id: int | None = Field(default=None, index=True)
    manager_id: int | None = Field(default=None, foreign_key="hrms_employees.id", index=True)
    name: str
    email: str = ""
    phone: str = ""
    emergency_contact: str = ""
    joined_on: date
    status: str = Field(default="Active", index=True)
    probation_ends_on: date | None = None
    department_id: int = Field(foreign_key="hrms_organization_units.id", index=True)
    designation_id: int = Field(foreign_key="hrms_organization_units.id")
    location_id: int = Field(foreign_key="hrms_organization_units.id")
    employment_type_id: int = Field(foreign_key="hrms_organization_units.id")
    legal_entity_id: int | None = Field(default=None, foreign_key="hrms_organization_units.id")
    cost_centre_id: int | None = Field(default=None, foreign_key="hrms_organization_units.id")
    created_at: datetime = Field(default_factory=utcnow)


class RecruitmentLink(TenantRecord, table=True):
    __tablename__ = "hrms_recruitment_links"
    __table_args__ = (UniqueConstraint("tenant_id", "handoff_id"),)

    handoff_id: int = Field(foreign_key="recruitment_joining_handoffs.id")
    employee_id: int = Field(foreign_key="hrms_employees.id", index=True)


class OnboardingTask(TenantRecord, table=True):
    __tablename__ = "hrms_onboarding_tasks"

    employee_id: int = Field(foreign_key="hrms_employees.id", index=True)
    owner_id: int = Field(index=True)
    title: str
    kind: str
    due_on: date
    completed_at: datetime | None = None
    completed_by: int | None = None
    remarks: str = ""


class EmployeeChange(TenantRecord, table=True):
    __tablename__ = "hrms_employee_changes"

    employee_id: int = Field(foreign_key="hrms_employees.id", index=True)
    requested_by: int
    reason: str
    kind: str
    effective_on: date = Field(index=True)
    proposed: dict = Field(sa_column=Column(JSON, nullable=False))
    previous: dict = Field(sa_column=Column(JSON, nullable=False))
    approvers: list = Field(sa_column=Column(JSON, nullable=False))
    approval_step: int = 0
    status: str = Field(default="Pending", index=True)


class HRAudit(TenantRecord, table=True):
    __tablename__ = "hrms_audit"

    actor_id: int
    employee_id: int | None = Field(default=None, index=True)
    action: str
    record_id: int
    details: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)


class HRMember(TenantRecord, table=True):
    __tablename__ = "hrms_members"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id"),)

    user_id: int = Field(index=True)
    role: str


class EmployeeDocument(TenantRecord, table=True):
    __tablename__ = "hrms_documents"

    employee_id: int = Field(foreign_key="hrms_employees.id", index=True)
    category: str
    filename: str
    object_key: str
    expires_on: date | None = Field(default=None, index=True)
    verification: str = "Pending"
    verified_by: int | None = None
    verified_at: datetime | None = None
