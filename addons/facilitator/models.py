"""
fac_* tables (facilitator database). Designed from the TS Prisma schema (apps/next/prisma/schema.prisma)
with CRM tenancy and CRM references:

  * ``tenant_id`` (CRM tenants.id, int) on every tenant table instead of organizationId;
  * CRM rows are referenced by int columns (owner_user_id, user_id, contact_id, lead_id, client_id,
    created_by_user_id, ...) - no foreign keys across databases;
  * Facilitator rows use UUID (v7) strings as primary keys;
  * organizations/users/teams/companies/contacts/auth/api-key/webhook tables are gone (the CRM owns them);
  * enums are TEXT columns with CHECK constraints (see migrations/001_init.sql, the source of truth for
    the DDL - these classes must match it; tests compare the two).

All classes use ``FacModel`` (own registry) so ``SQLModel.metadata`` never contains them.
"""
from datetime import date, datetime
from typing import Any, List, Optional

from sqlalchemy import BigInteger, Boolean, Column, Date, DateTime, ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field

from .db import FAC_METADATA, FacModel, new_id, utcnow

# ── enum vocabularies (same values as the TS enums) ──
MEETING_STATUSES = ("SCHEDULED", "COMPLETED", "CANCELLED")
LOCATION_TYPES = ("IN_PERSON", "ONLINE", "PHONE")
MEETING_PLATFORMS = ("GOOGLE_MEET", "ZOOM", "TEAMS", "CUSTOM")
PARTICIPANT_KINDS = ("INTERNAL", "EXTERNAL")
PARTICIPANT_ROLES = ("ORGANIZER", "REQUIRED", "OPTIONAL")
INVITE_STATUSES = ("PENDING", "ACCEPTED", "DECLINED")
NOTIFICATION_TYPES = ("INVITE", "UPDATE", "CANCELLATION", "CONFIRMATION", "REMINDER", "RSVP_RESPONSE",
                      "OUTCOME_DIGEST", "TASK_ASSIGNED", "EXPORT_READY", "MINUTES_READY")
NOTIFICATION_STATUSES = ("QUEUED", "SENT", "FAILED", "SKIPPED")
MINUTES_ITEM_TYPES = ("DISCUSSION_POINT", "DECISION")
CONTENT_SOURCES = ("MANUAL", "AI")
PRIORITIES = ("LOW", "MEDIUM", "HIGH", "URGENT")
ACTION_ITEM_STATUSES = ("OPEN", "DONE")
CRM_SYNC_STATUSES = ("NOT_SYNCED", "PENDING", "SYNCED", "FAILED")
TASK_STATUSES = ("TODO", "IN_PROGRESS", "DONE", "CANCELLED")
RECORDING_STATUSES = ("PENDING_UPLOAD", "UPLOADED", "PROCESSING", "TRANSCRIBED", "FAILED", "EXPIRED")
RECORDING_SOURCES = ("UPLOAD", "RECORDER", "BOT")
TRANSCRIPT_SOURCES = ("RECORDING", "PASTE", "UPLOAD_TEXT")
SUMMARY_STATUSES = ("PENDING", "PROCESSING", "READY", "FAILED")
ACTOR_TYPES = ("USER", "SYSTEM")
RECALL_BOT_STATUSES = ("STARTING", "JOINING", "RECORDING", "PROCESSING", "COMPLETED", "FAILED", "CANCELLED")
RECALL_RECORDING_STATUSES = ("NONE", "PROCESSING", "DONE", "FAILED")
RECALL_TRANSCRIPT_STATUSES = ("NONE", "PROCESSING", "DONE", "FAILED", "FALLBACK_OPENAI")
JOB_STATUSES = ("QUEUED", "RUNNING", "DONE", "FAILED")


def _ts(nullable: bool = True):
    return Column(DateTime(timezone=True), nullable=nullable)


def _now_field(**kw):
    return Field(default_factory=utcnow, sa_column=_ts(False), **kw)


def _json(nullable: bool = False):
    return Column(JSONB, nullable=nullable)


def _text(nullable: bool = True, **kw):
    return Column(Text, nullable=nullable, **kw)


def _tenant():
    return Field(sa_column=Column(Integer, nullable=False, index=False))


def _meeting_fk(ondelete: str = "CASCADE", nullable: bool = False):
    return Column(Text, ForeignKey("fac_meetings.id", ondelete=ondelete), nullable=nullable)


# ───────────────────────── settings ─────────────────────────

class FacSettings(FacModel, table=True):
    """Per-tenant Facilitator settings (TS OrganizationSettings minus the module switch, which is the
    CRM feature key `facilitator`)."""
    __tablename__ = "fac_settings"
    tenant_id: int = Field(sa_column=Column(Integer, primary_key=True, autoincrement=False))
    default_duration_min: int = Field(default=30, sa_column=Column(Integer, nullable=False))
    default_reminder_offsets: List[int] = Field(default_factory=lambda: [15], sa_column=_json())
    default_location_type: str = Field(default="ONLINE", sa_column=_text(False))
    allowed_platforms: List[str] = Field(default_factory=lambda: list(MEETING_PLATFORMS), sa_column=_json())
    join_window_minutes: int = Field(default=15, sa_column=Column(Integer, nullable=False))
    ai_enabled: bool = Field(default=True, sa_column=Column(Boolean, nullable=False))
    recording_enabled: bool = Field(default=True, sa_column=Column(Boolean, nullable=False))
    recording_retention_days: int = Field(default=90, sa_column=Column(Integer, nullable=False))
    ai_auto_summarize: bool = Field(default=True, sa_column=Column(Boolean, nullable=False))
    ai_auto_apply_minutes: bool = Field(default=True, sa_column=Column(Boolean, nullable=False))
    sync_crm_tasks: bool = Field(default=True, sa_column=Column(Boolean, nullable=False))
    disabled_notifications: List[str] = Field(default_factory=list, sa_column=_json())
    meeting_types: List[Any] = Field(default_factory=list, sa_column=_json())
    outcome_options: List[Any] = Field(default_factory=list, sa_column=_json())
    branding: dict = Field(default_factory=dict, sa_column=_json())
    created_at: datetime = _now_field()
    updated_at: datetime = _now_field()


# ───────────────────────── meetings ─────────────────────────

class FacMeeting(FacModel, table=True):
    __tablename__ = "fac_meetings"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    title: str = Field(sa_column=_text(False))
    description: Optional[str] = Field(default=None, sa_column=_text())
    meeting_type: Optional[str] = Field(default=None, sa_column=_text())
    start_at: datetime = Field(sa_column=_ts(False))
    end_at: datetime = Field(sa_column=_ts(False))
    duration_min: int = Field(sa_column=Column(Integer, nullable=False))
    timezone: str = Field(sa_column=_text(False))            # IANA zone the meeting was scheduled in
    status: str = Field(default="SCHEDULED", sa_column=_text(False))
    location_type: str = Field(sa_column=_text(False))
    location: Optional[str] = Field(default=None, sa_column=_text())
    platform: Optional[str] = Field(default=None, sa_column=_text())
    meeting_url: Optional[str] = Field(default=None, sa_column=_text())
    platform_meeting_id: Optional[str] = Field(default=None, sa_column=_text())
    passcode: Optional[str] = Field(default=None, sa_column=_text())
    owner_user_id: int = Field(sa_column=Column(Integer, nullable=False))         # CRM users.id
    created_by_user_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    outcome: Optional[str] = Field(default=None, sa_column=_text())
    outcome_notes: Optional[str] = Field(default=None, sa_column=_text())
    cancel_reason: Optional[str] = Field(default=None, sa_column=_text())
    completed_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    cancelled_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    ics_uid: str = Field(default_factory=new_id, sa_column=_text(False, unique=True))   # stable iCalendar UID
    sequence: int = Field(default=0, sa_column=Column(Integer, nullable=False))        # iCalendar SEQUENCE
    version: int = Field(default=1, sa_column=Column(Integer, nullable=False))         # optimistic concurrency
    reminder_offsets: List[int] = Field(default_factory=list, sa_column=_json())
    notified_snapshot: Optional[dict] = Field(default=None, sa_column=_json(True))
    created_at: datetime = _now_field()
    updated_at: datetime = _now_field()
    deleted_at: Optional[datetime] = Field(default=None, sa_column=_ts())


class FacMeetingCompany(FacModel, table=True):
    """Meeting <-> CRM "company": a client (client_profiles.id) or a lead (leads.id). Exactly one is set.
    API ids are "client:12" / "lead:5"."""
    __tablename__ = "fac_meeting_companies"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    meeting_id: str = Field(sa_column=_meeting_fk())
    client_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    lead_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    created_at: datetime = _now_field()


class FacParticipant(FacModel, table=True):
    __tablename__ = "fac_participants"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    meeting_id: str = Field(sa_column=_meeting_fk())
    kind: str = Field(sa_column=_text(False))
    user_id: Optional[int] = Field(default=None, sa_column=Column(Integer))       # CRM users.id (INTERNAL)
    contact_id: Optional[int] = Field(default=None, sa_column=Column(Integer))    # CRM contacts.id (EXTERNAL)
    email: Optional[str] = Field(default=None, sa_column=_text())                 # snapshot
    name: str = Field(sa_column=_text(False))                                     # snapshot
    role: str = Field(default="REQUIRED", sa_column=_text(False))
    send_invite: bool = Field(default=True, sa_column=Column(Boolean, nullable=False))
    invite_status: str = Field(default="PENDING", sa_column=_text(False))
    rsvp_token_hash: Optional[str] = Field(default=None, sa_column=_text(unique=True))
    rsvp_nonce: str = Field(default_factory=new_id, sa_column=_text(False))
    last_notified_sequence: Optional[int] = Field(default=None, sa_column=Column(Integer))
    invited_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    responded_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    created_at: datetime = _now_field()
    updated_at: datetime = _now_field()


# ───────────────────────── notes, minutes, action items, tasks ─────────────────────────

class FacNote(FacModel, table=True):
    """One shared rich-text notes document per meeting (TipTap JSON). content_text feeds search and AI."""
    __tablename__ = "fac_notes"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    meeting_id: str = Field(sa_column=Column(Text, ForeignKey("fac_meetings.id", ondelete="CASCADE"), nullable=False, unique=True))
    content: Any = Field(default_factory=dict, sa_column=_json())
    content_text: str = Field(default="", sa_column=_text(False))
    version: int = Field(default=1, sa_column=Column(Integer, nullable=False))
    updated_by_user_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    ai_summary_id: Optional[str] = Field(default=None, sa_column=_text())   # set while the notes are the AI's text
    created_at: datetime = _now_field()
    updated_at: datetime = _now_field()


class FacMinutesItem(FacModel, table=True):
    __tablename__ = "fac_minutes_items"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    meeting_id: str = Field(sa_column=_meeting_fk())
    type: str = Field(sa_column=_text(False))
    text: str = Field(sa_column=_text(False))
    position: int = Field(default=0, sa_column=Column(Integer, nullable=False))
    source: str = Field(default="MANUAL", sa_column=_text(False))
    created_by_user_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    created_at: datetime = _now_field()
    updated_at: datetime = _now_field()


class FacActionItem(FacModel, table=True):
    __tablename__ = "fac_action_items"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    meeting_id: str = Field(sa_column=_meeting_fk())
    title: str = Field(sa_column=_text(False))
    description: Optional[str] = Field(default=None, sa_column=_text())
    assignee_user_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    assignee_name: Optional[str] = Field(default=None, sa_column=_text())   # free-text owner when not a user
    due_date: Optional[date] = Field(default=None, sa_column=Column(Date))
    priority: str = Field(default="MEDIUM", sa_column=_text(False))
    status: str = Field(default="OPEN", sa_column=_text(False))
    position: int = Field(default=0, sa_column=Column(Integer, nullable=False))
    source: str = Field(default="MANUAL", sa_column=_text(False))
    created_by_user_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    crm_task_id: Optional[int] = Field(default=None, sa_column=Column(Integer, index=True))
    crm_sync_status: str = Field(default="NOT_SYNCED", sa_column=_text(False))
    crm_sync_error: Optional[str] = Field(default=None, sa_column=_text())
    crm_synced_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    completed_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    created_at: datetime = _now_field()
    updated_at: datetime = _now_field()


class FacTask(FacModel, table=True):
    """Facilitator's own follow-up tasks. Nothing is written to CRM tasks."""
    __tablename__ = "fac_tasks"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    title: str = Field(sa_column=_text(False))
    description: Optional[str] = Field(default=None, sa_column=_text())
    assignee_user_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    due_date: Optional[date] = Field(default=None, sa_column=Column(Date))
    priority: str = Field(default="MEDIUM", sa_column=_text(False))
    status: str = Field(default="TODO", sa_column=_text(False))
    meeting_id: Optional[str] = Field(default=None, sa_column=_meeting_fk("SET NULL", True))
    action_item_id: Optional[str] = Field(default=None, sa_column=Column(
        Text, ForeignKey("fac_action_items.id", ondelete="SET NULL"), unique=True))
    contact_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    client_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    lead_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    created_by_user_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    crm_task_id: Optional[int] = Field(default=None, sa_column=Column(Integer, index=True))
    crm_sync_status: str = Field(default="NOT_SYNCED", sa_column=_text(False))
    crm_sync_error: Optional[str] = Field(default=None, sa_column=_text())
    crm_synced_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    completed_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    version: int = Field(default=1, sa_column=Column(Integer, nullable=False))
    created_at: datetime = _now_field()
    updated_at: datetime = _now_field()
    deleted_at: Optional[datetime] = Field(default=None, sa_column=_ts())


# ───────────────────────── AI meeting intelligence ─────────────────────────

class FacRecording(FacModel, table=True):
    __tablename__ = "fac_recordings"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    meeting_id: str = Field(sa_column=_meeting_fk())
    storage_key: str = Field(sa_column=_text(False, unique=True))
    storage_backend: Optional[str] = Field(default=None, sa_column=_text())
    filename: str = Field(sa_column=_text(False))
    mime_type: str = Field(sa_column=_text(False))
    size_bytes: int = Field(sa_column=Column(BigInteger, nullable=False))
    duration_sec: Optional[int] = Field(default=None, sa_column=Column(Integer))
    status: str = Field(default="PENDING_UPLOAD", sa_column=_text(False))
    source: str = Field(default="UPLOAD", sa_column=_text(False))
    error: Optional[str] = Field(default=None, sa_column=_text())
    consent_confirmed_by_user_id: int = Field(sa_column=Column(Integer, nullable=False))
    consent_confirmed_at: datetime = Field(sa_column=_ts(False))
    uploaded_by_user_id: int = Field(sa_column=Column(Integer, nullable=False))
    expires_at: datetime = Field(sa_column=_ts(False))          # audio deleted after this; transcript stays
    audio_deleted_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    created_at: datetime = _now_field()
    updated_at: datetime = _now_field()


class FacTranscript(FacModel, table=True):
    __tablename__ = "fac_transcripts"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    meeting_id: str = Field(sa_column=_meeting_fk())
    recording_id: Optional[str] = Field(default=None, sa_column=Column(
        Text, ForeignKey("fac_recordings.id", ondelete="SET NULL"), unique=True))
    source: str = Field(sa_column=_text(False))
    text: str = Field(sa_column=_text(False))
    edited_text: Optional[str] = Field(default=None, sa_column=_text())
    segments: Optional[Any] = Field(default=None, sa_column=_json(True))
    language: Optional[str] = Field(default=None, sa_column=_text())
    model: Optional[str] = Field(default=None, sa_column=_text())
    created_by_user_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    created_at: datetime = _now_field()
    updated_at: datetime = _now_field()


class FacAiSummary(FacModel, table=True):
    __tablename__ = "fac_ai_summaries"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    meeting_id: str = Field(sa_column=_meeting_fk())
    version: int = Field(sa_column=Column(Integer, nullable=False))
    status: str = Field(default="PENDING", sa_column=_text(False))
    input_sources: List[str] = Field(default_factory=list, sa_column=_json())
    transcript_id: Optional[str] = Field(default=None, sa_column=_text())
    model: Optional[str] = Field(default=None, sa_column=_text())
    prompt_version: str = Field(sa_column=_text(False))
    output: Optional[Any] = Field(default=None, sa_column=_json(True))
    edited_output: Optional[Any] = Field(default=None, sa_column=_json(True))
    is_saved: bool = Field(default=False, sa_column=Column(Boolean, nullable=False))
    saved_by_user_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    saved_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    input_tokens: Optional[int] = Field(default=None, sa_column=Column(Integer))
    output_tokens: Optional[int] = Field(default=None, sa_column=Column(Integer))
    error: Optional[str] = Field(default=None, sa_column=_text())
    requested_by_user_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    auto: bool = Field(default=False, sa_column=Column(Boolean, nullable=False))
    auto_applied: bool = Field(default=False, sa_column=Column(Boolean, nullable=False))
    created_at: datetime = _now_field()
    updated_at: datetime = _now_field()


# ───────────────────────── notifications ─────────────────────────

class FacNotificationLog(FacModel, table=True):
    """One row per notification attempt. dedupe_key is UNIQUE: insert QUEUED first; a unique violation
    means the notification was already handled (exactly-once sending)."""
    __tablename__ = "fac_notification_logs"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    dedupe_key: str = Field(sa_column=_text(False, unique=True))
    type: str = Field(sa_column=_text(False))
    channel: str = Field(default="EMAIL", sa_column=_text(False))
    status: str = Field(default="QUEUED", sa_column=_text(False))
    meeting_id: Optional[str] = Field(default=None, sa_column=_meeting_fk("SET NULL", True))
    participant_id: Optional[str] = Field(default=None, sa_column=_text())
    user_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    recipient_email: str = Field(sa_column=_text(False))
    subject: Optional[str] = Field(default=None, sa_column=_text())
    job_id: Optional[str] = Field(default=None, sa_column=_text())
    attempts: int = Field(default=0, sa_column=Column(Integer, nullable=False))
    error: Optional[str] = Field(default=None, sa_column=_text())
    provider_message_id: Optional[str] = Field(default=None, sa_column=_text())
    sent_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    created_at: datetime = _now_field()
    updated_at: datetime = _now_field()


class FacNotificationPref(FacModel, table=True):
    """Per-user overrides; a missing row means the default (enabled)."""
    __tablename__ = "fac_notification_prefs"
    tenant_id: int = Field(sa_column=Column(Integer, primary_key=True, autoincrement=False))
    user_id: int = Field(sa_column=Column(Integer, primary_key=True, autoincrement=False))
    type: str = Field(sa_column=Column(Text, primary_key=True))
    email: bool = Field(default=True, sa_column=Column(Boolean, nullable=False))
    updated_at: datetime = _now_field()


# ───────────────────────── audit ─────────────────────────

class FacActivityLog(FacModel, table=True):
    """Every mutation writes one row. Never notes/transcript/summary content."""
    __tablename__ = "fac_activity_log"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    actor_user_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    actor_type: str = Field(default="USER", sa_column=_text(False))
    entity_type: str = Field(sa_column=_text(False))
    entity_id: str = Field(sa_column=_text(False))
    action: str = Field(sa_column=_text(False))
    changes: Optional[Any] = Field(default=None, sa_column=_json(True))
    meta: Optional[Any] = Field(default=None, sa_column=Column("metadata", JSONB, nullable=True))
    ip: Optional[str] = Field(default=None, sa_column=_text())
    user_agent: Optional[str] = Field(default=None, sa_column=_text())
    request_id: Optional[str] = Field(default=None, sa_column=_text())
    created_at: datetime = _now_field()


# ───────────────────────── jobs ─────────────────────────

class FacJob(FacModel, table=True):
    """Background job queue (see jobs/). tenant_id NULL = cross-tenant system job. Accessed with explicit
    SQL by the queue (not auto-scoped)."""
    __tablename__ = "fac_jobs"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: Optional[int] = Field(default=None, sa_column=Column(Integer))
    type: str = Field(sa_column=_text(False))
    payload: Any = Field(default_factory=dict, sa_column=_json())
    status: str = Field(default="QUEUED", sa_column=_text(False))
    run_at: datetime = _now_field()
    attempts: int = Field(default=0, sa_column=Column(Integer, nullable=False))
    max_attempts: int = Field(default=5, sa_column=Column(Integer, nullable=False))
    locked_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    locked_by: Optional[str] = Field(default=None, sa_column=_text())
    last_error: Optional[str] = Field(default=None, sa_column=_text())
    dedupe_key: Optional[str] = Field(default=None, sa_column=_text())
    finished_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    created_at: datetime = _now_field()
    updated_at: datetime = _now_field()


# ───────────────────────── exports ─────────────────────────

class FacExportLink(FacModel, table=True):
    """7-day capability links for large background exports (stores SHA-256 hash of token only)."""
    __tablename__ = "fac_export_links"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    user_id: int = Field(sa_column=Column(Integer, nullable=False))
    token_hash: str = Field(sa_column=_text(False, unique=True))
    storage_key: str = Field(sa_column=_text(False))
    storage_backend: Optional[str] = Field(default=None, sa_column=_text())
    filename: str = Field(sa_column=_text(False))
    expires_at: datetime = Field(sa_column=_ts(False))
    download_count: int = Field(default=0, sa_column=Column(Integer, nullable=False))
    last_accessed_at: Optional[datetime] = Field(default=None, sa_column=_ts())
    created_at: datetime = _now_field()


# ───────────────────────── Recall.ai (optional meeting bot) ─────────────────────────

class FacRecallBot(FacModel, table=True):
    """Recall.ai bot lifecycle tracking per meeting; recording & transcript states remain independent."""
    __tablename__ = "fac_recall_bots"
    id: str = Field(default_factory=new_id, sa_column=Column(Text, primary_key=True))
    tenant_id: int = _tenant()
    meeting_id: str = Field(sa_column=_meeting_fk())
    recall_bot_id: str = Field(sa_column=_text(False, unique=True))
    status: str = Field(default="STARTING", sa_column=_text(False))
    recording_status: str = Field(default="NONE", sa_column=_text(False))
    transcript_status: str = Field(default="NONE", sa_column=_text(False))
    meeting_url: str = Field(sa_column=_text(False))
    recall_recording_id: Optional[str] = Field(default=None, sa_column=_text())
    recall_transcript_id: Optional[str] = Field(default=None, sa_column=_text())
    recording_id: Optional[str] = Field(default=None, sa_column=Column(
        Text, ForeignKey("fac_recordings.id", ondelete="SET NULL")))
    transcript_id: Optional[str] = Field(default=None, sa_column=Column(
        Text, ForeignKey("fac_transcripts.id", ondelete="SET NULL")))
    error: Optional[str] = Field(default=None, sa_column=_text())
    created_by_user_id: int = Field(sa_column=Column(Integer, nullable=False))
    created_at: datetime = _now_field()
    updated_at: datetime = _now_field()


class FacRecallWebhookEvent(FacModel, table=True):
    """Idempotency ledger for Recall.ai webhook deliveries (keyed by webhook-id / svix-id)."""
    __tablename__ = "fac_recall_webhook_events"
    event_id: str = Field(sa_column=Column(Text, primary_key=True))
    event_type: str = Field(sa_column=_text(False))
    recall_bot_id: Optional[str] = Field(default=None, sa_column=_text())
    received_at: datetime = _now_field()


ALL_TABLES = tuple(sorted(FAC_METADATA.tables))
