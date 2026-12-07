"""Recruitment tables. Personal data and application outcomes have separate lifecycles."""
from datetime import date, datetime, timezone

from sqlalchemy import Column, DateTime, Index, JSON, UniqueConstraint, text
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TenantRecord(SQLModel):
    id: int | None = Field(default=None, primary_key=True)
    tenant_id: int = Field(foreign_key="tenants.id", index=True)


class RecruitmentSettings(TenantRecord, table=True):
    __tablename__ = "recruitment_settings"
    __table_args__ = (UniqueConstraint("tenant_id"),)
    config: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))


class RecruitmentMember(TenantRecord, table=True):
    __tablename__ = "recruitment_members"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id"),)
    user_id: int = Field(index=True)
    role: str
    department: str = ""


class Requisition(TenantRecord, table=True):
    __tablename__ = "recruitment_requisitions"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)
    code: str
    title: str
    department: str = Field(index=True)
    recruiter_id: int = Field(index=True)
    manager_id: int = Field(index=True)
    vacancies: int
    status: str = Field(default="Draft", index=True)
    description: str = ""
    requirements: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)
    opened_at: datetime | None = None
    filled_at: datetime | None = None
    approval_queue: list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    approval_step: int = 0


class Candidate(TenantRecord, table=True):
    __tablename__ = "recruitment_candidates"
    __table_args__ = (Index("ix_rec_candidate_email", "tenant_id", "email"),
                      Index("ix_rec_candidate_phone", "tenant_id", "phone_key"))
    name: str
    email: str | None = None
    phone: str | None = None
    phone_key: str | None = None
    purge_pending: bool = Field(default=False)
    recruiter_id: int = Field(index=True)
    source: str = Field(index=True)
    first_source_date: date
    profile: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Application(TenantRecord, table=True):
    __tablename__ = "recruitment_applications"
    __table_args__ = (UniqueConstraint("tenant_id", "requisition_id", "candidate_id"),)
    requisition_id: int = Field(foreign_key="recruitment_requisitions.id", index=True)
    candidate_id: int = Field(foreign_key="recruitment_candidates.id", index=True)
    recruiter_id: int = Field(index=True)
    stage: str = Field(default="New", index=True)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class CandidateDocument(TenantRecord, table=True):
    __tablename__ = "recruitment_documents"
    __table_args__ = (
        Index("ix_rec_resume_text_fts", text("to_tsvector('simple', resume_text)"),
              postgresql_using="gin").ddl_if(dialect="postgresql"),
    )
    candidate_id: int = Field(foreign_key="recruitment_candidates.id", index=True)
    application_id: int | None = Field(default=None, foreign_key="recruitment_applications.id", index=True)
    kind: str
    filename: str
    media_type: str
    object_key: str
    size: int
    parse_status: str = "Not requested"
    resume_text: str = ""
    suggestions: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)





class Interview(TenantRecord, table=True):
    __tablename__ = "recruitment_interviews"
    application_id: int = Field(foreign_key="recruitment_applications.id", index=True)
    round_name: str
    starts_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False, index=True))
    ends_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    timezone: str
    mode: str
    destination: str
    instructions: str = ""
    notes: str = ""
    rubric: list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    status: str = "Scheduled"


class InterviewPanel(TenantRecord, table=True):
    __tablename__ = "recruitment_interview_panel"
    __table_args__ = (UniqueConstraint("tenant_id", "interview_id", "user_id"),)
    interview_id: int = Field(foreign_key="recruitment_interviews.id", index=True)
    user_id: int = Field(index=True)


class Feedback(TenantRecord, table=True):
    __tablename__ = "recruitment_feedback"
    __table_args__ = (UniqueConstraint("tenant_id", "interview_id", "interviewer_id"),)
    interview_id: int = Field(foreign_key="recruitment_interviews.id", index=True)
    interviewer_id: int = Field(index=True)
    recommendation: str
    evaluation: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    updated_at: datetime = Field(default_factory=utcnow)


class Offer(TenantRecord, table=True):
    __tablename__ = "recruitment_offers"
    __table_args__ = (UniqueConstraint("tenant_id", "application_id", "revision"),)
    application_id: int = Field(foreign_key="recruitment_applications.id", index=True)
    revision: int
    terms: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    approver_id: int | None = None
    approval_queue: list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    approval_step: int = 0
    status: str = "Draft"
    expires_on: date
    response: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    released_at: datetime | None = None
    accepted_at: datetime | None = None


class JoiningHandoff(TenantRecord, table=True):
    __tablename__ = "recruitment_joining_handoffs"
    __table_args__ = (UniqueConstraint("tenant_id", "application_id"),)
    application_id: int = Field(foreign_key="recruitment_applications.id", index=True)
    candidate_id: int = Field(foreign_key="recruitment_candidates.id", index=True)
    requisition_id: int = Field(foreign_key="recruitment_requisitions.id")
    offer_id: int = Field(foreign_key="recruitment_offers.id")
    joined_on: date
    created_at: datetime = Field(default_factory=utcnow)


class Activity(TenantRecord, table=True):
    __tablename__ = "recruitment_activity"
    # References in the audit log can survive a policy-driven purge.
    entity: str
    record_id: int = Field(index=True)
    candidate_id: int | None = Field(default=None, index=True)
    application_id: int | None = Field(default=None, index=True)
    actor_id: int
    action: str = Field(index=True)
    reason: str = ""
    changes: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)
