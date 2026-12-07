from datetime import date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)]
Tags = Annotated[list[Name], Field(max_length=60)]
Role = Literal["HR Manager", "Recruiter", "Hiring Manager", "Interviewer"]
Source = Literal["Job portal", "LinkedIn", "Referral", "Website", "Agency", "Other"]
PERMISSIONS = ("documents", "compensation", "confidential_feedback", "exports", "duplicates")
DEFAULT_ROUNDS = ["HR screening", "Technical round 1", "Technical round 2", "Managerial round", "Final HR round"]
STAGES = (
    "New", "Screening", "Shortlisted", "Interview Scheduled", "Interview in Progress", "Next Round",
    "On Hold", "Selected", "Rejected", "Offer Released", "Offer Accepted", "Offer Declined", "Joined",
)


class SettingsInput(BaseModel):
    job_approval: bool = False
    offer_approval: bool = False
    additional_job_approvers: list[int] = Field(default_factory=list, max_length=8)
    additional_offer_approvers: list[int] = Field(default_factory=list, max_length=8)
    interview_rounds: Tags = Field(default_factory=lambda: list(DEFAULT_ROUNDS))
    rubric: Tags = Field(default_factory=lambda: ["Role skills", "Communication"])
    department_rounds: dict[Name, Tags] = Field(default_factory=dict, max_length=100)
    department_rubrics: dict[Name, Tags] = Field(default_factory=dict, max_length=100)
    role_rubrics: dict[Name, Tags] = Field(default_factory=dict, max_length=100)
    permission_roles: dict[str, list[Role]] = Field(default_factory=lambda: {
        "documents": ["HR Manager", "Recruiter"],
        "compensation": ["HR Manager", "Recruiter", "Hiring Manager"],
        "confidential_feedback": ["HR Manager", "Hiring Manager"],
        "exports": ["HR Manager"],
        "duplicates": ["HR Manager"],
    })
    stale_days: int = Field(default=7, ge=1, le=365)
    feedback_due_days: int = Field(default=2, ge=0, le=60)
    approval_escalation_days: int = Field(default=3, ge=1, le=60)
    approval_escalation_user_id: int | None = None
    retention_days: int | None = Field(default=None, ge=1, le=36500)

    @field_validator("permission_roles")
    @classmethod
    def validate_permissions(cls, value):
        if set(value) - set(PERMISSIONS):
            raise ValueError("Unknown recruitment permission")
        return value


class MemberInput(BaseModel):
    role: Role
    department: Short = ""


class RequisitionInput(BaseModel):
    code: Name
    title: Name
    department: Name
    recruiter_id: int
    manager_id: int
    vacancies: int = Field(ge=1, le=10000)
    description: Notes = ""
    responsibilities: Notes = ""
    skills: Tags = Field(default_factory=list)
    min_experience: float | None = Field(default=None, ge=0, le=80)
    max_experience: float | None = Field(default=None, ge=0, le=80)
    qualification: Short = ""
    location: Short = ""
    employment_type: Short = ""
    salary_budget: Short = ""
    priority: Literal["Low", "Normal", "High", "Urgent"] = "Normal"
    target_date: date | None = None
    interview_rounds: Tags = Field(default_factory=list)

    @model_validator(mode="after")
    def experience_range(self):
        if self.min_experience is not None and self.max_experience is not None and self.min_experience > self.max_experience:
            raise ValueError("Minimum experience must not exceed maximum experience")
        return self


class CandidateInput(BaseModel):
    name: Name
    email: Short | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] | None = None
    recruiter_id: int | None = None
    source: Source = "Other"
    first_source_date: date | None = None
    location: Short = ""
    current_company: Short = ""
    designation: Short = ""
    experience: float | None = Field(default=None, ge=0, le=80)
    education: Short = ""
    skills: Tags = Field(default_factory=list)
    current_ctc: float | None = Field(default=None, ge=0, le=10**12)
    expected_ctc: float | None = Field(default=None, ge=0, le=10**12)
    currency: Annotated[str, StringConstraints(to_upper=True, pattern=r"^[A-Za-z]{3}$")] = "INR"
    notice_period: int | None = Field(default=None, ge=0, le=730)
    availability: Short = ""
    referral_details: Notes = ""
    consent_notes: Notes = ""
    duplicate_reason: Notes = ""

    @field_validator("email")
    @classmethod
    def validate_email(cls, value):
        import re
        if value and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address")
        return value.lower() if value else None


class Decision(BaseModel):
    status: Name
    reason: Notes = ""


class ApplicationInput(BaseModel):
    candidate_id: int
    requisition_id: int
    recruiter_id: int | None = None


class OwnerInput(BaseModel):
    recruiter_id: int
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class NoteInput(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class InterviewInput(BaseModel):
    round_name: Name
    starts_at: datetime
    ends_at: datetime
    timezone: Name
    mode: Literal["Online", "Offline", "Phone"]
    destination: Name
    panel_ids: list[int] = Field(min_length=1, max_length=20)
    instructions: Notes = ""
    notes: Notes = ""
    reason: Notes = ""

    @model_validator(mode="after")
    def valid_schedule(self):
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Use a valid IANA time zone") from exc
        if self.starts_at.utcoffset() is None or self.ends_at.utcoffset() is None or self.ends_at <= self.starts_at:
            raise ValueError("Interview times must include an offset and end after the start")
        if self.mode == "Online":
            from urllib.parse import urlsplit
            url = urlsplit(self.destination)
            if url.scheme not in {"http", "https"} or not url.hostname:
                raise ValueError("Enter an HTTP or HTTPS meeting link")
        return self


class FeedbackInput(BaseModel):
    recommendation: Literal["Proceed to Next Round", "Reject", "Hold", "Pending Feedback"]
    ratings: dict[Name, Annotated[int, Field(ge=1, le=5)]] = Field(default_factory=dict, max_length=60)
    overall: int | None = Field(default=None, ge=1, le=5)
    strengths: Notes = ""
    concerns: Notes = ""
    comments: Notes = ""


class OfferInput(BaseModel):
    designation: Name
    department: Name
    location: Name
    proposed_ctc: float = Field(ge=0, le=10**12)
    currency: Annotated[str, StringConstraints(to_upper=True, pattern=r"^[A-Za-z]{3}$")] = "INR"
    components: dict[Name, Annotated[float, Field(ge=0, le=10**12)]] = Field(default_factory=dict, max_length=40)
    offer_date: date
    expires_on: date
    expected_joining_date: date
    approver_id: int | None = None
    revision_reason: Notes = ""

    @model_validator(mode="after")
    def valid_dates(self):
        if self.expires_on < self.offer_date or self.expected_joining_date < self.offer_date:
            raise ValueError("Offer expiry and expected joining dates must follow the offer date")
        return self


class JoiningInput(BaseModel):
    joined_on: date
    notes: Notes = ""
