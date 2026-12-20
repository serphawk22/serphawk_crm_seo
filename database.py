"""
Database Models and Engine Setup for Cold Outreach CRM
"""
import uuid
from datetime import datetime, timezone


def _utcnow():
    return datetime.now(timezone.utc)

from typing import Optional, List
from sqlmodel import SQLModel, Field, Relationship, create_engine, Session, JSON
from sqlalchemy import Column, String, Index, DateTime, select, func, Text, UniqueConstraint, LargeBinary, text
from sqlalchemy.dialects.postgresql import JSONB
import os
from modules.runtime_env import load_local_env

# Load the local .env file for development. The platform's environment variables always win:
# a stray .env next to the code must never be able to shadow a deployment's configuration
# (that is how a developer's ngrok tunnel URL ended up as the production voice-agent webhook
# base). In a deployment the file is ignored completely.
load_local_env()

# Database URL from environment
# Database URL from environment
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///database.db")

# Windows compatibility fix for psycopg2 and Neon SSL DLLs
if DATABASE_URL and DATABASE_URL.startswith("postgresql://"):
    # Use the direct compute host (no "-pooler."): the Neon pooler rejects
    # startup options (statement_timeout) and cold-wake connections can hang
    # indefinitely, whereas the direct endpoint wakes predictably in seconds.
    DATABASE_URL = DATABASE_URL.replace("-pooler.", ".")
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

# Create engine with SSL mode for Neon PostgreSQL
connect_args = {}
if DATABASE_URL and DATABASE_URL.startswith("postgresql"):
    connect_args = {
        "connect_timeout": 10,
        "keepalives": 1,
        "keepalives_idle": 30,
        "keepalives_interval": 10,
        "keepalives_count": 5,
        "options": "-c statement_timeout=90000 -c lock_timeout=20000",
    }
engine = create_engine(
    DATABASE_URL,
    echo=False,
    # Revalidate pooled connections before handing them out so a dropped Neon SSL connection is
    # transparently replaced instead of surfacing as a slow/failed query. Recycling
    # happens at checkout; it does not send periodic keepalive traffic.
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20,
    pool_recycle=280,             # recycle just under 5 min, ahead of idle SSL drops
    connect_args=connect_args
)

# Avoid paying a cross-region `SELECT 1` pre-ping round-trip on a pooled PostgreSQL connection
# that was returned healthy just moments ago, while still pinging connections idle >= 45s.
if DATABASE_URL and DATABASE_URL.startswith("postgresql"):
    import time as _time
    from sqlalchemy import event as _sa_event

    _PRE_PING_IDLE_SECONDS = 45.0

    @_sa_event.listens_for(engine, "checkin")
    def _record_pg_checkin(dbapi_conn, conn_record):
        if dbapi_conn is not None:
            conn_record.info["_last_checkin_mono"] = _time.monotonic()

    _orig_do_ping = engine.dialect.do_ping

    def _idle_aware_do_ping(dbapi_conn):
        # ConnectionFairy / raw connection: find matching PoolProxiedConnection record timestamp if recent
        try:
            now_mono = _time.monotonic()
            last = getattr(dbapi_conn, "_sh_last_ok_mono", 0.0)
            if last and (now_mono - last) < _PRE_PING_IDLE_SECONDS:
                return True
            ok = _orig_do_ping(dbapi_conn)
            if ok:
                try:
                    setattr(dbapi_conn, "_sh_last_ok_mono", now_mono)
                except Exception:
                    pass
            return ok
        except Exception:
            return _orig_do_ping(dbapi_conn)

    @_sa_event.listens_for(engine, "after_cursor_execute")
    def _mark_pg_conn_healthy(conn, cursor, statement, parameters, context, executemany):
        try:
            raw = conn.connection.dbapi_connection
            setattr(raw, "_sh_last_ok_mono", _time.monotonic())
        except Exception:
            pass

    engine.dialect.do_ping = _idle_aware_do_ping



class Tenant(SQLModel, table=True):
    __tablename__ = "tenants"
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(unique=True, index=True)
    business_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    is_trial: bool = Field(default=False)
    created_at: datetime = Field(default_factory=_utcnow)
    
    # Limits and Usage
    limit_clients: int = Field(default=15)
    limit_emails: int = Field(default=5)
    limit_searches: int = Field(default=5)
    limit_projects: int = Field(default=5)
    limit_calls: int = Field(default=5)
    
    usage_clients: int = Field(default=0)
    usage_emails: int = Field(default=0)
    usage_searches: int = Field(default=0)
    usage_projects: int = Field(default=0)
    usage_calls: int = Field(default=0)

    # Set on a demo workspace created for an organization (see modules/onboarding.py): the tenant it demonstrates.
    demo_of_tenant_id: Optional[int] = Field(default=None, index=True)

class TenantDomain(SQLModel, table=True):
    """Platform-managed hostname reservation; retired names are never recycled."""
    __tablename__ = "tenant_domains"
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(foreign_key="tenants.id", index=True, unique=True)
    slug: str = Field(max_length=63, unique=True, index=True)
    retired: bool = Field(default=False)
    created_at: datetime = Field(default_factory=_utcnow)


class EmailSettings(SQLModel, table=True):
    __tablename__ = "email_settings"
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(foreign_key="tenants.id", index=True, unique=True)
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_pass: str
    from_name: str
    from_email: str
    updated_at: datetime = Field(default_factory=_utcnow)

class ClientStatus(SQLModel, table=True):
    """
    Dynamic Status configuration for Clients
    """
    __tablename__ = "client_statuses"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(unique=True, max_length=100)
    color: str = Field(default="bg-gray-500", max_length=50) # Tailwind class
    created_at: datetime = Field(default_factory=_utcnow)


class User(SQLModel, table=True):
    """
    User model for authentication and role management
    """
    __tablename__ = "users"
    timezone: Optional[str] = Field(default=None, max_length=64)  # IANA tz, e.g. Asia/Kolkata
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    
    id: Optional[int] = Field(default=None, primary_key=True)
    email: str = Field(unique=True, index=True)
    password: str
    hashed_password: str = Field(default="")
    name: Optional[str] = None
    phone: Optional[str] = Field(default=None, max_length=50)
    role: str = Field(default="Client") # Admin, Employee, Client
    is_active: bool = Field(default=True)
    status: str = Field(default="Active")
    sidebar_preferences: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))
    createdAt: datetime = Field(default_factory=_utcnow, sa_column=Column("created_at", DateTime))
    updatedAt: datetime = Field(default_factory=_utcnow, sa_column=Column("updated_at", DateTime))
    
    # Relationships
    # Relationships
    profile: Optional["ClientProfile"] = Relationship(back_populates="user")
    activities: List["ActivityLog"] = Relationship(back_populates="user")
    assigned_requests: List["ServiceRequest"] = Relationship(back_populates="assigned_employee")
    deals: List["Deal"] = Relationship(back_populates="assigned_user")


class EmailAgentProfile(SQLModel, table=True):
    """Email Agent sender profile — deliberately separate from the login record.

    Holds the sender identity used for Email Agent generation/sending and the
    email signature. Nothing here is used for authentication: the users.email /
    users.password login credentials are never read or written through this
    table. One row per user (user_id unique).
    """
    __tablename__ = "email_agent_profiles"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True, unique=True)
    agent_name: Optional[str] = Field(default=None, max_length=255)
    agent_email: Optional[str] = Field(default=None, max_length=255)
    agent_phone: Optional[str] = Field(default=None, max_length=50)
    signature: Optional[str] = Field(default=None, sa_column=Column(Text))
    auto_append_signature: bool = Field(default=True)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)

    user: Optional[User] = Relationship()


class UserEmailIntegration(SQLModel, table=True):
    """Per-user Email Integration — SMTP/IMAP account used by the Email Agent.

    Distinct from the tenant-level EmailSettings table (quotes/inbox) and from
    the OAuth-based EmailIntegration tracker table. The app password is stored
    ENCRYPTED (Fernet, key from EMAIL_CREDENTIAL_ENCRYPTION_KEY) and is never
    returned by any API response.
    """
    __tablename__ = "user_email_integrations"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True, unique=True)
    email: str = Field(max_length=255)
    encrypted_app_password: str = Field(sa_column=Column(Text))
    provider: str = Field(default="custom", max_length=50)
    smtp_host: str = Field(max_length=255)
    smtp_port: int = Field(default=587)
    smtp_security: str = Field(default="starttls", max_length=20)  # ssl | starttls | none
    imap_host: str = Field(max_length=255)
    imap_port: int = Field(default=993)
    imap_security: str = Field(default="ssl", max_length=20)  # ssl | starttls | none
    is_active: bool = Field(default=True)
    smtp_status: Optional[str] = Field(default="not_tested", max_length=20)  # connected | failed | not_tested
    imap_status: Optional[str] = Field(default="not_tested", max_length=20)
    last_tested_at: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)

    user: Optional[User] = Relationship()

class PasswordResetToken(SQLModel, table=True):
    """One-time token used to reset a user's password."""
    __tablename__ = "password_reset_tokens"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    token: str = Field(unique=True, index=True, max_length=128)
    expires_at: datetime = Field(index=True)
    used: bool = Field(default=False)
    created_at: datetime = Field(default_factory=_utcnow)

    user: Optional["User"] = Relationship()


class EmailOTP(SQLModel, table=True):
    """One-time code sent to verify ownership of an email address for SMTP / integration setup."""
    __tablename__ = "email_otps"

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    email: str = Field(max_length=255, index=True)
    otp_code: str = Field(max_length=8)
    purpose: str = Field(max_length=50, default="smtp_settings")  # smtp_settings | integration | signup
    expires_at: datetime = Field(index=True)
    verified: bool = Field(default=False)
    attempts: int = Field(default=0)     # wrong guesses; the code is dead after MAX_OTP_ATTEMPTS
    created_at: datetime = Field(default_factory=_utcnow)

    user: Optional["User"] = Relationship()


class MarketplaceService(SQLModel, table=True):
    """
    Central B2B Marketplace catalog entry.
    Can be populated manually by admins or automatically by the customer web scraper.
    """
    __tablename__ = "marketplace_services"

    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    # Service identity
    service_name: str = Field(max_length=255)
    normalized_name: Optional[str] = Field(default=None, max_length=255)  # AI-standardized
    category: Optional[str] = Field(default=None, max_length=100, index=True)  # e.g. "Plumbing", "SEO", "Legal"
    description: Optional[str] = Field(default=None, sa_column=Column(Text))

    # Pricing
    estimated_cost: float = Field(default=0.0)
    cost_is_estimated: bool = Field(default=False)  # True if AI guessed the cost

    # Provider info (linked CRM client)
    provider_name: Optional[str] = Field(default=None, max_length=255)
    provider_client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id", index=True)
    provider_industry: Optional[str] = Field(default=None, max_length=200)
    provider_address: Optional[str] = Field(default=None, max_length=500)

    # Meta
    source: str = Field(default="manual", max_length=50)  # "manual" or "scraper"
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)

    # Relationship back to client profile
    provider: Optional["ClientProfile"] = Relationship(back_populates="marketplace_services")


class AutomationRule(SQLModel, table=True):
    """
    Workflow automations (If X happens, do Y)
    """
    __tablename__ = "automation_rules"
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    name: str = Field(max_length=255)
    trigger: str = Field(max_length=255)  # e.g., "deal_closed", "lead_stale"
    action: str = Field(max_length=255)   # e.g., "send_email", "create_project"
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=_utcnow)


class ServiceCatalog(SQLModel, table=True):

    """
    Admin-defined list of services available for clients to purchase or request.
    """
    __tablename__ = "service_catalog"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(max_length=255)
    cost: float = Field(default=0.0)
    intro_description: str = Field(sa_column=Column(Text))
    full_description: Optional[str] = Field(default=None, sa_column=Column(Text))
    handler_role: str = Field(default="Employee") # Admin, Employee, "SEO Specialist"
    image_url: Optional[str] = None
    past_results: Optional[str] = Field(default=None, sa_column=Column(Text))
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=_utcnow)

    # Relationship
    requests: List["ServiceRequest"] = Relationship(back_populates="service")

class ServiceRequest(SQLModel, table=True):
    """
    Client's request for a specific service from the catalog.
    """
    __tablename__ = "service_requests"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    service_id: int = Field(foreign_key="service_catalog.id")
    client_id: int = Field(foreign_key="client_profiles.id")
    assigned_employee_id: Optional[int] = Field(default=None, foreign_key="users.id")
    
    status: str = Field(default="Pending") # Pending, Quoted, Accepted, In Progress, Delivered
    requested_at: datetime = Field(default_factory=_utcnow)
    accepted_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    # Quote fields — Admin fills these in when replying
    quoted_amount: Optional[float] = None
    quote_message: Optional[str] = Field(default=None, sa_column=Column(Text))
    quote_doc_url: Optional[str] = None  # URL to uploaded proposal/document
    team_info: Optional[str] = Field(default=None, sa_column=Column(Text))
    quote_sent_at: Optional[datetime] = None
    client_accepted_quote: bool = Field(default=False)

    # Link to messaging
    threads: List["MessageThread"] = Relationship(back_populates="service_request")

    # Bi-directional relationships
    service: Optional[ServiceCatalog] = Relationship(back_populates="requests")
    client: Optional["ClientProfile"] = Relationship(back_populates="service_requests")
    assigned_employee: Optional[User] = Relationship(back_populates="assigned_requests")


class MessageThread(SQLModel, table=True):
    __tablename__ = "message_threads"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    service_request_id: int = Field(foreign_key="service_requests.id")
    client_id: int = Field(foreign_key="client_profiles.id")
    employee_id: Optional[int] = Field(default=None, foreign_key="users.id")
    status: str = Field(default="Active") # Active, Closed
    created_at: datetime = Field(default_factory=_utcnow)
    
    # Relationships
    service_request: "ServiceRequest" = Relationship(back_populates="threads")
    messages: List["ChatMessage"] = Relationship(back_populates="thread")

class ChatMessage(SQLModel, table=True):
    __tablename__ = "chat_messages"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    thread_id: int = Field(foreign_key="message_threads.id")
    sender_id: int = Field(foreign_key="users.id")
    content: str = Field(sa_column=Column(Text))
    is_system: bool = Field(default=False)
    is_read: bool = Field(default=False)
    read_at: Optional[datetime] = Field(default=None)
    timestamp: datetime = Field(default_factory=_utcnow)
    
    # Relationships
    thread: "MessageThread" = Relationship(back_populates="messages")



class Project(SQLModel, table=True):
    """
    Dedicated model for managing client projects, team assignments, and progress.
    """
    __tablename__ = "projects"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    description: Optional[str] = Field(default=None, sa_column=Column(Text))
    status: str = Field(default="Planning") # Planning, Active, Completed, Hold
    progress: int = Field(default=0) # 0-100
    
    # Team assignments stored as JSONB list of IDs for flexibility
    # In a larger app, these would be junction tables
    employeeIds: Optional[List[int]] = Field(default_factory=list, sa_column=Column(JSON))
    internIds: Optional[List[int]] = Field(default_factory=list, sa_column=Column(JSON))
    clientIds: Optional[List[int]] = Field(default_factory=list, sa_column=Column(JSON))
    projectMemberIds: Optional[List[int]] = Field(default_factory=list, sa_column=Column(JSON))
    
    project_type: str = Field(default="Development")
    clientId: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    leadId: Optional[int] = Field(default=None, foreign_key="leads.id")
    
    createdAt: datetime = Field(default_factory=_utcnow)
    updatedAt: datetime = Field(default_factory=_utcnow)
    
    # Relationships
    remarks: List["Remark"] = Relationship(back_populates="project")

class ProjectTicket(SQLModel, table=True):
    """
    Jira-style tickets for project management (Kanban).
    """
    __tablename__ = "project_tickets"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="projects.id")
    
    competitor: Optional[str] = None
    category: Optional[str] = None
    task: str = Field(max_length=500)
    github_link: Optional[str] = None
    production_url: Optional[str] = None
    
    current_state: str = Field(default="Planning") # Planning, In Dev, Given to QA, Prod Release
    
    requested_date: Optional[str] = None
    requested_by: Optional[str] = None
    
    current_owner_role: Optional[str] = None
    current_owner: Optional[str] = None
    
    date_dev_start: Optional[str] = None
    date_dev_complete: Optional[str] = None
    date_qa_start: Optional[str] = None
    date_qa_complete: Optional[str] = None
    date_release_prod: Optional[str] = None
    
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class ProjectTicketHistory(SQLModel, table=True):
    """
    Logs state transitions and metadata for project tickets.
    """
    __tablename__ = "project_ticket_history"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    
    id: Optional[int] = Field(default=None, primary_key=True)
    ticket_id: int = Field(foreign_key="project_tickets.id")
    user_name: Optional[str] = None
    old_state: str
    new_state: str
    moved_at: datetime = Field(default_factory=_utcnow)


class ProjectTicketNote(SQLModel, table=True):
    """
    Notes attached to project tickets.
    """
    __tablename__ = "project_ticket_notes"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    
    id: Optional[int] = Field(default=None, primary_key=True)
    ticket_id: int = Field(foreign_key="project_tickets.id")
    user_name: Optional[str] = None
    note: str
    created_at: datetime = Field(default_factory=_utcnow)


class ClientProfile(SQLModel, table=True):
    created_by: Optional[int] = Field(default=None, index=True)
    """
    Detailed profile for clients
    """
    __tablename__ = "client_profiles"
    lead_source_id: Optional[int] = Field(default=None)  # link to lead_sources.id (business_suite add-on)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    
    id: Optional[int] = Field(default=None, primary_key=True)
    userId: Optional[int] = Field(default=None, foreign_key="users.id")
    projectId: Optional[int] = Field(default=None, foreign_key="projects.id")
    companyName: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    status: str = Field(default="Active") # Active, Hold, Pending
    customFields: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))
    assignedEmployeeId: Optional[int] = None
    projectName: Optional[str] = None
    gmbName: Optional[str] = None
    seoStrategy: Optional[str] = None
    tagline: Optional[str] = None
    targetKeywords: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    websiteUrl: Optional[str] = None
    recommended_services: Optional[str] = Field(default=None, max_length=1000)
    nextMilestone: Optional[str] = None
    nextMilestoneDate: Optional[str] = None
    lastActivity: Optional[str] = None
    lastActivityDate: Optional[str] = None
    
    # SEO Client Management Tool Workflow fields
    payment_status: str = Field(default="Pending") # Pending, Paid, Failed
    sitemap_url: Optional[str] = None
    cms_type: Optional[str] = None
    
    # Service Tracking
    services_offered: Optional[str] = Field(default=None, sa_column=Column(Text))
    services_requested: Optional[str] = Field(default=None, sa_column=Column(Text))
    outbound_email_sent: bool = Field(default=False)
    inbound_email_sent: bool = Field(default=False)

    # CRM Sales Intelligence Fields
    lead_score: Optional[int] = Field(default=None)  # 0-100
    lead_source: Optional[str] = Field(default=None, max_length=100)  # Cold Email, Referral, Inbound, etc.
    deal_value: Optional[float] = Field(default=None)
    industry: Optional[str] = Field(default=None, max_length=200)
    employee_count: Optional[str] = Field(default=None, max_length=100)
    revenue_range: Optional[str] = Field(default=None, max_length=100)
    linkedin_url: Optional[str] = Field(default=None, max_length=500)
    contact_person: Optional[str] = Field(default=None, max_length=255)
    last_contact_date: Optional[str] = Field(default=None, max_length=50)
    next_followup_date: Optional[str] = Field(default=None, max_length=50)
    
    # AI Call Pitch Widget Tracking
    call_pitch_done: bool = Field(default=False)
    call_pitch_text: Optional[str] = Field(default=None, sa_column=Column(Text))

    # Geo & Radar Discovery Fields
    latitude: Optional[float] = Field(default=None)
    longitude: Optional[float] = Field(default=None)
    place_id: Optional[str] = Field(default=None, max_length=255)
    google_rating: Optional[float] = Field(default=None)
    google_reviews: Optional[int] = Field(default=None)
    market_size_score: Optional[int] = Field(default=None)  # 0-100
    team_size_estimate: Optional[str] = Field(default=None, max_length=50)  # e.g. '11-25'
    business_category: Optional[str] = Field(default=None, max_length=255)

    # CRM Discovery Attribution (Found From)
    discovered_from_client_id: Optional[int] = Field(default=None)  # source client
    discovered_via: Optional[str] = Field(default=None, max_length=100)  # 'Radar Analysis'
    discovery_date: Optional[str] = Field(default=None, max_length=50)
    discovered_from_name: Optional[str] = Field(default=None, max_length=255)  # denormalized label
    
    swot_analysis: Optional[str] = Field(default=None, sa_column=Column(Text))
    
    # Relationships
    user: Optional[User] = Relationship(back_populates="profile")
    remarks: List["Remark"] = Relationship(back_populates="client")
    documents: List["Document"] = Relationship(back_populates="client")
    
    # New relationships for SEO Workflow
    social_profiles: List["SocialProfile"] = Relationship(back_populates="client")
    seo_audits: List["SEOAudit"] = Relationship(back_populates="client")
    competitor_analyses: List["CompetitorAnalysis"] = Relationship(back_populates="client")
    ranking_records: List["RankingTracker"] = Relationship(back_populates="client")
    analytics_data: List["AnalyticsData"] = Relationship(back_populates="client")
    
    # Store requests
    service_requests: List["ServiceRequest"] = Relationship(back_populates="client")

    # New feature relationships
    file_uploads: List["ClientFileUpload"] = Relationship(back_populates="client")
    milestones: List["Milestone"] = Relationship(back_populates="client")
    marketplace_services: List["MarketplaceService"] = Relationship(back_populates="provider")
    nps_surveys: List["NPSSurvey"] = Relationship(back_populates="client")
    deals: List["Deal"] = Relationship(back_populates="client")
    invoices: List["Invoice"] = Relationship(back_populates="client")
    proposals: List["Proposal"] = Relationship(back_populates="client")
    keyword_ranks: List["KeywordRankEntry"] = Relationship(back_populates="client")


class RadarAnalysis(SQLModel, table=True):
    """
    Stores a full Google Maps Radar Analysis run for a client.
    """
    __tablename__ = "radar_analyses"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id", index=True)
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id", index=True)
    run_date: datetime = Field(default_factory=_utcnow)

    # Target business info
    target_name: Optional[str] = Field(default=None, max_length=255)
    target_place_id: Optional[str] = Field(default=None, max_length=255)
    target_lat: Optional[float] = Field(default=None)
    target_lng: Optional[float] = Field(default=None)
    target_address: Optional[str] = Field(default=None, max_length=500)
    target_phone: Optional[str] = Field(default=None, max_length=100)
    target_website: Optional[str] = Field(default=None, max_length=500)
    target_rating: Optional[float] = Field(default=None)
    target_reviews: Optional[int] = Field(default=None)
    target_category: Optional[str] = Field(default=None, max_length=255)

    # Analysis config
    radius_km: int = Field(default=5)
    market_density_score: Optional[int] = Field(default=None)  # 0-100
    competitor_count: int = Field(default=0)

    # Full competitors JSON array
    competitors: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))


class CompetitorRelationship(SQLModel, table=True):
    """
    Tracks the discovery graph: which client was found FROM which radar analysis.
    """
    __tablename__ = "competitor_relationships"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    source_client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id", index=True)
    source_lead_id: Optional[int] = Field(default=None, foreign_key="leads.id", index=True)
    source_client_name: Optional[str] = Field(default=None, max_length=255)
    discovered_client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id", index=True)
    discovered_lead_id: Optional[int] = Field(default=None, foreign_key="leads.id", index=True)
    discovered_client_name: Optional[str] = Field(default=None, max_length=255)
    source_radar_id: Optional[int] = Field(default=None, foreign_key="radar_analyses.id")
    discovery_method: str = Field(default="Radar Analysis", max_length=100)
    discovered_date: datetime = Field(default_factory=_utcnow)
    competitor_data: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))  # snapshot of competitor info at discovery time


class Remark(SQLModel, table=True):
    """
    Internal or client-facing remarks/comments
    """
    __tablename__ = "remarks"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    
    id: Optional[int] = Field(default=None, primary_key=True)
    content: str = Field(sa_column=Column(Text))
    authorId: Optional[int] = Field(default=None, foreign_key="users.id")
    clientId: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    projectId: Optional[int] = Field(default=None, foreign_key="projects.id")
    isInternal: bool = Field(default=True)
    createdAt: datetime = Field(default_factory=_utcnow)
    
    # Relationships
    client: Optional[ClientProfile] = Relationship(back_populates="remarks")
    project: Optional[Project] = Relationship(back_populates="remarks")


class Document(SQLModel, table=True):
    """
    Documents and OCR results
    """
    __tablename__ = "documents"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    
    id: Optional[int] = Field(default=None, primary_key=True)
    filename: str
    fileUrl: str
    ocrText: Optional[str] = Field(default=None, sa_column=Column(Text))
    status: str = Field(default="Pending")
    uploaderId: Optional[int] = Field(default=None, foreign_key="users.id")
    clientId: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    createdAt: datetime = Field(default_factory=_utcnow)
    
    # Relationships
    client: Optional[ClientProfile] = Relationship(back_populates="documents")


class ActivityLog(SQLModel, table=True):
    """
    Logs of user actions and manual client activities
    """
    __tablename__ = "activity_logs"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    
    id: Optional[int] = Field(default=None, primary_key=True)
    userId: Optional[int] = Field(default=None, foreign_key="users.id")
    clientId: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id")
    action: str # e.g., "Manual Activity", "Login", "Profile Update"
    method: Optional[str] = None # Email, Phone, In-person, WhatsApp, Website
    content: Optional[str] = Field(default=None, sa_column=Column(Text))
    details: Optional[str] = Field(default=None, sa_column=Column(Text))
    createdAt: datetime = Field(default_factory=_utcnow)
    
    # Relationships
    user: Optional[User] = Relationship(back_populates="activities")
    client: Optional[ClientProfile] = Relationship()


class AuditLog(SQLModel, table=True):
    """
    Universal audit log capturing created/updated by across all models.
    """
    __tablename__ = "audit_logs"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    table_name: str = Field(max_length=100, index=True)
    record_id: Optional[int] = Field(default=None, index=True)
    action: str = Field(max_length=20) # CREATE, UPDATE, DELETE
    changes: Optional[str] = Field(default=None, sa_column=Column(Text))
    timestamp: datetime = Field(default_factory=_utcnow)



class Company(SQLModel, table=True):
    """
    Company model - stores prospect information
    """
    __tablename__ = "companies"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    
    id: uuid.UUID = Field(
        default_factory=uuid.uuid4,
        primary_key=True
    )
    company_name: str = Field(max_length=255)
    website_url: str = Field(
        max_length=500,
        sa_column=Column(String(500), unique=True, index=True, nullable=False)
    )
    primary_email: str = Field(max_length=255)
    email_sender: str = Field(default="padilla@dapros.com", max_length=255)
    email_sent_status: bool = Field(default=False)
    recommended_services: Optional[str] = Field(default=None, max_length=1000)
    created_at: datetime = Field(default_factory=_utcnow)
    
    # Relationship to EmailLog
    email_logs: List["EmailLog"] = Relationship(back_populates="company")


class EmailLog(SQLModel, table=True):
    """
    EmailLog model - tracks all sent emails for rate limiting
    """
    __tablename__ = "email_logs"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    __table_args__ = (
        Index('ix_email_logs_sender_sent_at', 'sender_email', 'sent_at'),
    )
    
    id: uuid.UUID = Field(
        default_factory=uuid.uuid4,
        primary_key=True
    )
    company_id: uuid.UUID = Field(foreign_key="companies.id")
    sender_email: str = Field(max_length=255)
    sent_at: datetime = Field(
        default_factory=_utcnow,
        nullable=False
    )
    subject: Optional[str] = Field(default=None, max_length=500)
    content: Optional[str] = Field(default=None, sa_column=Column(Text))
    
    # Relationship back to Company
    company: Optional[Company] = Relationship(back_populates="email_logs")


class CallLog(SQLModel, table=True):
    created_by: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    """
    Logs incoming/outgoing calls with duration and optional summary
    """
    __tablename__ = "call_logs"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    phone_number: str = Field(max_length=50)
    received_at: datetime = Field(default_factory=_utcnow)
    duration_seconds: Optional[int] = Field(default=None)
    summary: Optional[str] = Field(default=None, sa_column=Column(Text))
    description: Optional[str] = Field(default=None, sa_column=Column(Text))
    work_done: Optional[str] = Field(default=None, sa_column=Column(Text))
    assigned_to: Optional[str] = Field(default=None, max_length=255)
    followup_needed: bool = Field(default=False)
    followup_date: Optional[str] = Field(default=None, max_length=50)
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    createdAt: datetime = Field(default_factory=_utcnow)


class ScheduledCall(SQLModel, table=True):
    created_by: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    """
    Scheduled future calls with optional AI-generated pitch
    """
    __tablename__ = "scheduled_calls"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    title: str = Field(max_length=500)
    scheduled_at: Optional[datetime] = Field(default=None)
    entity_type: str = Field(default="client", max_length=50)  # client, lead, contact
    entity_id: Optional[int] = Field(default=None)
    entity_name: Optional[str] = Field(default=None, max_length=255)
    entity_email: Optional[str] = Field(default=None, max_length=255)
    pitch: Optional[str] = Field(default=None, sa_column=Column(Text))
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    assigned_to: Optional[str] = Field(default=None, max_length=255)
    status: str = Field(default="Scheduled", max_length=50)  # Scheduled, Completed, Cancelled
    created_at: datetime = Field(default_factory=_utcnow)


class SentEmail(SQLModel, table=True):
    """
    Stores all sent emails with bilingual body content
    """
    __tablename__ = "sent_emails"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id")
    to_email: str = Field(max_length=255)
    subject: str = Field(max_length=500)
    english_body: Optional[str] = Field(default=None, sa_column=Column(Text))
    spanish_body: Optional[str] = Field(default=None, sa_column=Column(Text))
    recommended_services: Optional[str] = Field(default=None, sa_column=Column(Text))
    manual: Optional[bool] = Field(default=False)
    draft_json: Optional[str] = Field(default=None, sa_column=Column(Text))  # Store the whole draft as JSON
    status: str = Field(default="Sent", max_length=50)  # Sent, Delivered, Opened, Replied
    sent_at: datetime = Field(default_factory=_utcnow)
    opened_at: Optional[datetime] = Field(default=None)  # first-ever pixel hit, any timing
    last_opened_at: Optional[datetime] = Field(default=None)  # most recent pixel hit
    open_count: int = Field(default=0)
    replied_at: Optional[datetime] = Field(default=None)
    reply_from: Optional[str] = Field(default=None, max_length=255)
    reply_subject: Optional[str] = Field(default=None, max_length=500)
    reply_body: Optional[str] = Field(default=None, sa_column=Column(Text))


class SalesPlanDraft(SQLModel, table=True):
    """An unsent sales plan draft that belongs to the salesperson who saved it."""
    __tablename__ = "sales_plan_drafts"
    __table_args__ = (Index("ix_sales_plan_drafts_record", "tenant_id", "kind", "record_id", "author_id"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(foreign_key="tenants.id")
    kind: str = Field(max_length=10)
    record_id: int
    author_id: int
    to_email: str = Field(max_length=255)
    subject: str = Field(max_length=500)
    body: str = Field(sa_column=Column(Text))


class EmailReply(SQLModel, table=True):
    """
    One row per inbound reply message, so a thread with several back-and-forth
    replies keeps every message instead of a single sent_emails.reply_body
    snapshot getting overwritten. `message_id` is the *inbound* message's own
    Message-ID header, used to dedupe across repeated IMAP scans (the manual checker
    re-scans the same date window every pass).
    """
    __tablename__ = "email_replies"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    sent_email_id: int = Field(foreign_key="sent_emails.id", index=True)
    message_id: Optional[str] = Field(default=None, max_length=998, index=True)
    from_address: Optional[str] = Field(default=None, max_length=255)
    subject: Optional[str] = Field(default=None, max_length=500)
    body_text: Optional[str] = Field(default=None, sa_column=Column(Text))  # quote-stripped, for the default clean view
    body_text_full: Optional[str] = Field(default=None, sa_column=Column(Text))  # raw, with quoted history
    body_html: Optional[str] = Field(default=None, sa_column=Column(Text))  # sanitized, inline images embedded as data: URIs
    received_at: datetime = Field(default_factory=_utcnow)


class InboxMessage(SQLModel, table=True):
    """
    One row per inbound message synced from a CRM mailbox's IMAP INBOX, so the
    in-app Inbox shows *every* received email — EmailReply only keeps the ones
    that match a previously sent email. Outbound mail is not duplicated here;
    the Inbox reads it straight from sent_emails.

    lead_id / client_id / contact_id / sent_email_id are plain integers on
    purpose (no FK constraint): deleting a lead or client must never be blocked
    by its mail history, and a dangling id simply renders as "unlinked".
    """
    __tablename__ = "inbox_messages"
    __table_args__ = (
        UniqueConstraint("mailbox", "message_id", name="uq_inbox_messages_mailbox_message_id"),
        Index("ix_inbox_messages_tenant_received", "tenant_id", "received_at"),
    )
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    mailbox: str = Field(max_length=255)  # address of the synced mailbox
    message_id: str = Field(max_length=998)  # RFC Message-ID header, or a synthesized stable key
    imap_uid: Optional[int] = Field(default=None)
    in_reply_to: Optional[str] = Field(default=None, max_length=998)
    references_header: Optional[str] = Field(default=None, sa_column=Column(Text))
    from_name: Optional[str] = Field(default=None, max_length=255)
    from_address: str = Field(max_length=255, index=True)
    to_addresses: Optional[str] = Field(default=None, sa_column=Column(Text))
    cc_addresses: Optional[str] = Field(default=None, sa_column=Column(Text))
    subject: Optional[str] = Field(default=None, max_length=500)
    snippet: Optional[str] = Field(default=None, max_length=500)
    body_text: Optional[str] = Field(default=None, sa_column=Column(Text))  # quote-stripped
    body_text_full: Optional[str] = Field(default=None, sa_column=Column(Text))  # raw, with quoted history
    body_html: Optional[str] = Field(default=None, sa_column=Column(Text))  # sanitized
    attachments: Optional[List[dict]] = Field(default_factory=list, sa_column=Column(JSON))  # [{filename, size, content_type}]
    received_at: datetime = Field(default_factory=_utcnow)

    lead_id: Optional[int] = Field(default=None, index=True)
    client_id: Optional[int] = Field(default=None, index=True)
    contact_id: Optional[int] = Field(default=None)
    sent_email_id: Optional[int] = Field(default=None, index=True)

    # Shared team-inbox state (one flag per message, not per user)
    is_read: bool = Field(default=False)
    is_starred: bool = Field(default=False)
    is_archived: bool = Field(default=False)
    replied_at: Optional[datetime] = Field(default=None)  # set when answered from the CRM

    # AI triage, filled in asynchronously after sync
    ai_category: Optional[str] = Field(default=None, max_length=50, index=True)
    ai_priority: Optional[str] = Field(default=None, max_length=20)
    ai_sentiment: Optional[str] = Field(default=None, max_length=20)
    ai_needs_reply: Optional[bool] = Field(default=None)
    ai_summary: Optional[str] = Field(default=None, sa_column=Column(Text))
    ai_classified_at: Optional[datetime] = Field(default=None)

    created_at: datetime = Field(default_factory=_utcnow)


class FollowUp(SQLModel, table=True):
    """
    A dated follow-up with a lead, client or bare contact (routers/followups.py).

    status is only Pending / Completed / Cancelled — "overdue" and "due today"
    are derived from due_at at read time so they can never go stale.
    lead_id / client_id / user ids are plain integers (no FK), like
    InboxMessage: deleting a lead, client or user must not be blocked by its
    follow-up history.
    """
    __tablename__ = "follow_ups"
    __table_args__ = (
        Index("ix_follow_ups_tenant_status_due", "tenant_id", "status", "due_at"),
        Index("uq_follow_ups_tenant_idempotency", "tenant_id", "idempotency_key", unique=True),
    )
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    lead_id: Optional[int] = Field(default=None, index=True)
    client_id: Optional[int] = Field(default=None, index=True)
    contact_name: Optional[str] = Field(default=None, max_length=255)
    contact_email: Optional[str] = Field(default=None, max_length=255)
    company_name: Optional[str] = Field(default=None, max_length=255)

    title: str = Field(max_length=500)
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))  # why / what was discussed
    channel: str = Field(default="email", max_length=30)  # email | call | meeting | whatsapp | other
    due_at: datetime = Field(index=True)
    remind_at: Optional[datetime] = Field(default=None)  # defaults to due_at
    status: str = Field(default="Pending", max_length=20)  # Pending | Completed | Cancelled
    priority: str = Field(default="medium", max_length=20)  # high | medium | low

    # Where it came from: manual | ai_suggested | ai_auto | campaign | completed_chain
    source: str = Field(default="manual", max_length=30)
    source_ref: Optional[str] = Field(default=None, max_length=100)  # e.g. "note-12", "conv-4", "campaign-3"
    ai_reason: Optional[str] = Field(default=None, sa_column=Column(Text))  # quote/explanation from the AI
    conversation_id: Optional[int] = Field(default=None, index=True)
    follow_up_type: Optional[str] = Field(default=None, max_length=40)
    ai_detected: bool = Field(default=False, sa_column_kwargs={"server_default": text("FALSE")})
    schedule_status: str = Field(default="confirmed", max_length=30, sa_column_kwargs={"server_default": "confirmed"})
    requested_window: Optional[str] = Field(default=None, max_length=120)
    condition: Optional[str] = Field(default=None, sa_column=Column(Text))
    requested_at_text: Optional[str] = Field(default=None, max_length=200)
    reschedule_count: int = Field(default=0, sa_column_kwargs={"server_default": text("0")})
    rescheduled_at: Optional[datetime] = Field(default=None)
    idempotency_key: Optional[str] = Field(default=None, max_length=200)

    assigned_to: Optional[int] = Field(default=None, index=True)
    created_by: Optional[int] = Field(default=None)

    # Personalized follow-up email (drafted by hand or by AI from previous notes)
    email_subject: Optional[str] = Field(default=None, max_length=500)
    email_body: Optional[str] = Field(default=None, sa_column=Column(Text))
    auto_send: bool = Field(default=False)  # send email_body to the contact automatically when due
    email_sent_at: Optional[datetime] = Field(default=None)
    sent_email_id: Optional[int] = Field(default=None)
    last_error: Optional[str] = Field(default=None, sa_column=Column(Text))

    reminder_sent_at: Optional[datetime] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None)
    completed_by: Optional[int] = Field(default=None)
    outcome: Optional[str] = Field(default=None, sa_column=Column(Text))

    # Used by the follow-up board (addons/business_suite/follow_up_board.py, the SCM BPO screens); nullable for everyone else
    timezone: Optional[str] = Field(default=None, max_length=64)       # IANA zone the creator scheduled it in
    overdue_notified_at: Optional[datetime] = Field(default=None)       # the one "overdue" notice was sent
    contact_id: Optional[int] = Field(default=None, index=True)         # contacts.id (plain integer, no FK)
    last_email_at: Optional[datetime] = Field(default=None)

    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class FollowUpNoteScan(SQLModel, table=True):
    """Which notes / conversation logs the AI follow-up scanner has already read,
    so each one is analysed exactly once ("note-12", "leadnote-3", "conv-7", "reply-9")."""
    __tablename__ = "follow_up_note_scans"
    __table_args__ = (UniqueConstraint("source_key", name="uq_follow_up_note_scans_source_key"),)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    source_key: str = Field(max_length=60)
    follow_up_id: Optional[int] = Field(default=None)  # set when the scan created / updated one
    scanned_at: datetime = Field(default_factory=_utcnow)


class EmailCampaign(SQLModel, table=True):
    """One Excel/CSV upload sent as personalized emails (routers/email_campaigns.py)."""
    __tablename__ = "email_campaigns"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(max_length=255)
    source_filename: Optional[str] = Field(default=None, max_length=255)
    columns: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    mapping: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))  # {email, name, first_name, company}
    subject_template: str = Field(max_length=500)
    body_template: str = Field(sa_column=Column(Text))
    ai_personalize: bool = Field(default=False)
    ai_instructions: Optional[str] = Field(default=None, sa_column=Column(Text))
    create_leads: bool = Field(default=True)
    followup_days: Optional[int] = Field(default=None)  # create a follow-up N days after each send

    # Sending account snapshot (the account itself is re-resolved at send time)
    created_by: Optional[int] = Field(default=None, index=True)
    sender_email: Optional[str] = Field(default=None, max_length=255)
    sender_source: Optional[str] = Field(default=None, max_length=50)  # user_integration | tenant_settings

    status: str = Field(default="Queued", max_length=20)  # Queued | Sending | Completed | Cancelled | Failed
    total: int = Field(default=0)
    sent_count: int = Field(default=0)
    failed_count: int = Field(default=0)
    skipped_count: int = Field(default=0)
    last_error: Optional[str] = Field(default=None, sa_column=Column(Text))

    created_at: datetime = Field(default_factory=_utcnow)
    started_at: Optional[datetime] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None)


class EmailCampaignRecipient(SQLModel, table=True):
    """One row of the uploaded sheet = one personalized email, with its own delivery status."""
    __tablename__ = "email_campaign_recipients"
    __table_args__ = (
        Index("ix_email_campaign_recipients_campaign_status", "campaign_id", "status"),
    )
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    campaign_id: int = Field(foreign_key="email_campaigns.id", index=True)
    row_number: int = Field(default=0)  # 1-based data row in the uploaded sheet
    email: str = Field(max_length=255)
    name: Optional[str] = Field(default=None, max_length=255)
    company: Optional[str] = Field(default=None, max_length=255)
    data: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))  # the full row

    subject: Optional[str] = Field(default=None, max_length=500)  # final rendered subject
    body: Optional[str] = Field(default=None, sa_column=Column(Text))  # final rendered body
    status: str = Field(default="Pending", max_length=20)  # Pending | Sending | Sent | Failed | Skipped
    error: Optional[str] = Field(default=None, sa_column=Column(Text))
    attempts: int = Field(default=0)
    claimed_at: Optional[datetime] = Field(default=None)
    sent_at: Optional[datetime] = Field(default=None)
    sent_email_id: Optional[int] = Field(default=None)
    lead_id: Optional[int] = Field(default=None)
    client_id: Optional[int] = Field(default=None)
    follow_up_id: Optional[int] = Field(default=None)


class SocialProfile(SQLModel, table=True):
    __tablename__ = "social_profiles"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    clientId: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    platform: str # Facebook, Instagram, LinkedIn, YouTube
    profile_url: Optional[str] = None
    access_token: Optional[str] = None
    is_connected: bool = Field(default=False)
    createdAt: datetime = Field(default_factory=_utcnow)
    
    client: Optional[ClientProfile] = Relationship(back_populates="social_profiles")

class SEOAudit(SQLModel, table=True):
    __tablename__ = "seo_audits"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    clientId: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    health_score: Optional[int] = None
    page_speed_desktop: Optional[int] = None
    page_speed_mobile: Optional[int] = None
    core_web_vitals_passed: bool = Field(default=False)
    on_page_issues: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))
    tech_seo_issues: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))
    last_run: datetime = Field(default_factory=_utcnow)
    
    client: Optional[ClientProfile] = Relationship(back_populates="seo_audits")

class CompetitorAnalysis(SQLModel, table=True):
    __tablename__ = "competitor_analyses"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    clientId: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    competitor_domain: str
    keyword_gap_data: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))
    backlink_comparison: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))
    content_benchmarks: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))
    last_updated: datetime = Field(default_factory=_utcnow)
    
    client: Optional[ClientProfile] = Relationship(back_populates="competitor_analyses")

class RankingTracker(SQLModel, table=True):
    __tablename__ = "ranking_tracker"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    clientId: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    keyword: str
    position: int
    url: str
    serp_features: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))
    tracked_date: datetime = Field(default_factory=_utcnow)
    
    client: Optional[ClientProfile] = Relationship(back_populates="ranking_records")

class AnalyticsData(SQLModel, table=True):
    __tablename__ = "analytics_data"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    clientId: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    date: str # YYYY-MM-DD
    sessions: int = Field(default=0)
    pageviews: int = Field(default=0)
    bounce_rate: float = Field(default=0.0)
    traffic_sources: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))
    gsc_impressions: int = Field(default=0)
    gsc_clicks: int = Field(default=0)
    gsc_ctr: float = Field(default=0.0)
    gsc_position: float = Field(default=0.0)
    google_ads_spend: float = Field(default=0.0)  # New field for Google Ads spend
    meta_ads_spend: float = Field(default=0.0)    # New field for Meta Ads spend
    google_ads_conversions: int = Field(default=0) # New field for Google Ads conversions
    meta_ads_conversions: int = Field(default=0)   # New field for Meta Ads conversions
    last_synced: datetime = Field(default_factory=_utcnow)

    client: Optional[ClientProfile] = Relationship(back_populates="analytics_data")


# ─────────────────────────────────────────────────────────────────────────────
# New Feature Models
# ─────────────────────────────────────────────────────────────────────────────

class Task(SQLModel, table=True):
    """Task/Kanban item for tracking work"""
    __tablename__ = "tasks"
    student_id: Optional[int] = Field(default=None, index=True)  # students.id (institute add-on)
    batch_id: Optional[int] = Field(default=None, index=True)    # batches.id (institute add-on)
    submission_url: Optional[str] = Field(default=None, max_length=1000)
    submission_file: Optional[str] = Field(default=None, max_length=1000)
    submission_notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    submitted_at: Optional[datetime] = None
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str = Field(max_length=500)
    description: Optional[str] = Field(default=None, sa_column=Column(Text))
    status: str = Field(default="Todo")  # Todo, InProgress, Done
    priority: str = Field(default="Medium")  # Low, Medium, High, Urgent
    due_date: Optional[str] = None
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id")
    project_id: Optional[int] = Field(default=None, foreign_key="projects.id")
    assigned_to: Optional[int] = Field(default=None, foreign_key="users.id")
    created_by: Optional[int] = Field(default=None, foreign_key="users.id")
    meeting_id: Optional[str] = Field(default=None, max_length=64, index=True)
    action_item_id: Optional[str] = Field(default=None, max_length=64, index=True)
    fac_task_id: Optional[str] = Field(default=None, max_length=64, index=True)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)
    comments: List["TaskComment"] = Relationship(back_populates="task")

    __table_args__ = (
        Index(
            "uq_tasks_tenant_action_item",
            "tenant_id",
            "action_item_id",
            unique=True,
            postgresql_where=text("action_item_id IS NOT NULL"),
            sqlite_where=text("action_item_id IS NOT NULL"),
        ),
    )


class TaskComment(SQLModel, table=True):
    """Comments on tasks"""
    __tablename__ = "task_comments"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: int = Field(foreign_key="tasks.id")
    author_id: Optional[int] = Field(default=None, foreign_key="users.id")
    content: str = Field(sa_column=Column(Text))
    created_at: datetime = Field(default_factory=_utcnow)
    task: Optional["Task"] = Relationship(back_populates="comments")


class Invoice(SQLModel, table=True):
    """Invoice for billing clients"""
    __tablename__ = "invoices"
    quote_id: Optional[int] = Field(default=None, foreign_key="quotes.id")
    proposal_id: Optional[int] = Field(default=None, foreign_key="proposals.id", index=True)
    deal_id: Optional[int] = Field(default=None, foreign_key="deals.id")
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    invoice_number: str = Field(max_length=50, index=True)
    student_id: Optional[int] = Field(default=None, foreign_key="students.id", index=True)
    enrollment_id: Optional[int] = Field(default=None, foreign_key="enrollments.id", index=True, unique=True)
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    service_request_id: Optional[int] = Field(default=None, foreign_key="service_requests.id")
    amount: float = Field(default=0.0)
    tax: float = Field(default=0.0)
    total: float = Field(default=0.0)
    currency: str = Field(default="MXN", max_length=10)
    status: str = Field(default="Draft")  # Draft, Sent, Paid, Overdue, Partial, Cancelled
    due_date: Optional[str] = None
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    line_items: Optional[List] = Field(default_factory=list, sa_column=Column(JSON))
    paid_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)
    client: Optional[ClientProfile] = Relationship(back_populates="invoices")


class Notification(SQLModel, table=True):
    """In-app notifications for users"""
    __tablename__ = "notifications"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id")
    title: str = Field(max_length=255)
    message: str = Field(sa_column=Column(Text))
    type: str = Field(default="info")  # info, success, warning, error
    link: Optional[str] = None
    is_read: bool = Field(default=False)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Milestone(SQLModel, table=True):
    """Project/client milestones for tracking deliverables"""
    __tablename__ = "milestones"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str = Field(max_length=500)
    description: Optional[str] = Field(default=None, sa_column=Column(Text))
    project_id: Optional[int] = Field(default=None, foreign_key="projects.id")
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    due_date: Optional[str] = None
    status: str = Field(default="Pending")  # Pending, InProgress, Achieved
    order: int = Field(default=0)
    created_at: datetime = Field(default_factory=_utcnow)
    client: Optional[ClientProfile] = Relationship(back_populates="milestones")


class NPSSurvey(SQLModel, table=True):
    """NPS satisfaction surveys"""
    __tablename__ = "nps_surveys"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    client_id: int = Field(foreign_key="client_profiles.id")
    score: Optional[int] = None  # 0-10
    feedback: Optional[str] = Field(default=None, sa_column=Column(Text))
    triggered_by: Optional[str] = None  # "project_complete", "manual"
    responded_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=_utcnow)
    client: Optional[ClientProfile] = Relationship(back_populates="nps_surveys")


class Proposal(SQLModel, table=True):
    """Proposals and contracts"""
    __tablename__ = "proposals"
    deal_id: Optional[int] = Field(default=None, foreign_key="deals.id")
    public_uuid: str = Field(default_factory=lambda: str(uuid.uuid4()), index=True, max_length=50)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str = Field(max_length=500)
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id")
    recipient_type: str = Field(default="client")  # "client" or "lead"
    service_request_id: Optional[int] = Field(default=None, foreign_key="service_requests.id")
    content: Optional[str] = Field(default=None, sa_column=Column(Text))
    line_items: Optional[List] = Field(default_factory=list, sa_column=Column(JSON))
    currency: str = Field(default="MXN", max_length=10)
    status: str = Field(default="Draft")  # Draft, Sent, Accepted, Rejected, Demo Requested
    valid_until: Optional[str] = None
    total_value: Optional[float] = None
    signed_at: Optional[datetime] = None
    signed_by_ip: Optional[str] = None
    signature_data: Optional[str] = Field(default=None, sa_column=Column(Text))
    created_by: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)
    client: Optional[ClientProfile] = Relationship(back_populates="proposals")


class ClientFileUpload(SQLModel, table=True):
    """Files uploaded by clients or on their behalf"""
    __tablename__ = "client_file_uploads"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    client_id: int = Field(foreign_key="client_profiles.id")
    uploaded_by: Optional[int] = Field(default=None, foreign_key="users.id")
    filename: str = Field(max_length=500)
    file_url: str = Field(max_length=1000)
    file_size: Optional[int] = None
    mime_type: Optional[str] = None
    description: Optional[str] = Field(default=None, max_length=500)
    created_at: datetime = Field(default_factory=_utcnow)
    client: Optional[ClientProfile] = Relationship(back_populates="file_uploads")


class KeywordRankEntry(SQLModel, table=True):
    """Manual/tracked keyword ranking entries per client"""
    __tablename__ = "keyword_rank_entries"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    client_id: int = Field(foreign_key="client_profiles.id")
    keyword: str = Field(max_length=500)
    position: Optional[int] = None
    url: Optional[str] = None
    search_engine: str = Field(default="Google")
    notes: Optional[str] = Field(default=None, max_length=500)
    recorded_at: datetime = Field(default_factory=_utcnow)
    recorded_by: Optional[int] = Field(default=None, foreign_key="users.id")
    client: Optional[ClientProfile] = Relationship(back_populates="keyword_ranks")


class ClientNote(SQLModel, table=True):
    """Rich notes with tags and pinning for a client"""
    __tablename__ = "client_notes"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id")
    content: str = Field(sa_column=Column(Text))
    tags: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    is_pinned: bool = Field(default=False)
    author_id: Optional[int] = Field(default=None, foreign_key="users.id")
    author_name: Optional[str] = Field(default=None, max_length=255)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class Deal(SQLModel, table=True):
    """Sales Pipeline Deal / Opportunity"""
    __tablename__ = "deals"
    final_value: Optional[float] = Field(default=None)   # agreed price after negotiation
    currency: Optional[str] = Field(default="INR", max_length=10)
    won_at: Optional[datetime] = Field(default=None)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str = Field(max_length=500)
    value: float = Field(default=0.0)
    client_id: int = Field(foreign_key="client_profiles.id")
    assigned_to: Optional[int] = Field(default=None, foreign_key="users.id")
    stage: str = Field(default="Lead") # Lead, Discovery, Demo, Negotiation, Closed Won, Closed Lost
    expected_close_date: Optional[str] = Field(default=None, max_length=50)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)

    client: Optional[ClientProfile] = Relationship(back_populates="deals")
    assigned_user: Optional["User"] = Relationship(back_populates="deals")


class ConversationLog(SQLModel, table=True):
    """Call/meeting/WhatsApp/email/visit conversation logs"""
    __tablename__ = "conversation_logs"
    __table_args__ = (Index("uq_conversation_logs_source_ref", "tenant_id", "source_ref", unique=True),)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id")
    title: str = Field(max_length=500)
    type: str = Field(default="call")  # call, meeting, email, whatsapp, visit, other
    description: Optional[str] = Field(default=None, sa_column=Column(Text))
    author_id: Optional[int] = Field(default=None, foreign_key="users.id")
    author_name: Optional[str] = Field(default=None, max_length=255)
    attachment_urls: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    conversation_at: Optional[datetime] = Field(default=None)
    transcript: Optional[str] = Field(default=None, sa_column=Column(Text))
    ai_summary: Optional[str] = Field(default=None, sa_column=Column(Text))
    key_points: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    requirements: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    objections: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    decisions: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    follow_up_actions: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    follow_up_date: Optional[datetime] = Field(default=None)
    ai_status: str = Field(default="pending", max_length=20, sa_column_kwargs={"server_default": "pending"})
    ai_error: Optional[str] = Field(default=None, sa_column=Column(Text))
    source: str = Field(default="manual", max_length=50, sa_column_kwargs={"server_default": "manual"})
    source_ref: Optional[str] = Field(default=None, max_length=120)
    updated_at: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=_utcnow)
    replies: List["ConversationReply"] = Relationship(back_populates="conversation")


class ConversationReply(SQLModel, table=True):
    """Threaded replies on conversation logs"""
    __tablename__ = "conversation_replies"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    conversation_id: int = Field(foreign_key="conversation_logs.id")
    content: str = Field(sa_column=Column(Text))
    author_id: Optional[int] = Field(default=None, foreign_key="users.id")
    author_name: Optional[str] = Field(default=None, max_length=255)
    created_at: datetime = Field(default_factory=_utcnow)
    conversation: Optional[ConversationLog] = Relationship(back_populates="replies")


class ClientResearch(SQLModel, table=True):
    """Pre-sales research data for a client or lead"""
    __tablename__ = "client_research"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id", unique=True)
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id", unique=True)
    company_overview: Optional[str] = Field(default=None, sa_column=Column(Text))
    competitors: Optional[str] = Field(default=None, sa_column=Column(Text))
    tech_stack: Optional[str] = Field(default=None, sa_column=Column(Text))
    recent_news: Optional[str] = Field(default=None, sa_column=Column(Text))
    pain_points: Optional[str] = Field(default=None, sa_column=Column(Text))
    business_goals: Optional[str] = Field(default=None, sa_column=Column(Text))
    key_decision_makers: Optional[str] = Field(default=None, sa_column=Column(Text))
    email_agent_data: Optional[str] = Field(default=None, sa_column=Column(Text))
    updated_at: datetime = Field(default_factory=_utcnow)


class ClientTicket(SQLModel, table=True):
    """Internal support tickets raised by Salesperson to Admin"""
    __tablename__ = "client_tickets"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    client_id: int = Field(foreign_key="client_profiles.id")
    author_id: Optional[int] = Field(default=None, foreign_key="users.id")
    title: str = Field(max_length=255)
    description: Optional[str] = Field(default=None, sa_column=Column(Text))
    status: str = Field(default="Pending")  # Pending, Done, Not Done
    created_at: datetime = Field(default_factory=_utcnow)


class Account(SQLModel, table=True):
    __tablename__ = "accounts"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    company_name: str = Field(max_length=255, index=True)
    website: Optional[str] = Field(default=None, max_length=500)
    industry: Optional[str] = Field(default=None, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=100)
    address: Optional[str] = Field(default=None, sa_column=Column(Text))
    owner_id: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=_utcnow)
    last_activity: Optional[str] = Field(default=None, max_length=500)
    
    contacts: List["Contact"] = Relationship(back_populates="account")
    leads: List["Lead"] = Relationship(back_populates="account")

DEFAULT_SPACE_STAGES = [
    {"id": "new", "name": "New", "color": "#3B82F6", "order": 0, "is_won": False, "is_lost": False},
    {"id": "contacted", "name": "Contacted", "color": "#0EA5E9", "order": 1, "is_won": False, "is_lost": False},
    {"id": "qualified", "name": "Qualified", "color": "#F59E0B", "order": 2, "is_won": False, "is_lost": False},
    {"id": "proposal", "name": "Proposal Sent", "color": "#F97316", "order": 3, "is_won": False, "is_lost": False},
    {"id": "negotiation", "name": "Negotiation", "color": "#6366F1", "order": 4, "is_won": False, "is_lost": False},
    {"id": "won", "name": "Won", "color": "#10B981", "order": 5, "is_won": True, "is_lost": False},
    {"id": "lost", "name": "Lost", "color": "#EF4444", "order": 6, "is_won": False, "is_lost": True},
]

class LeadSpace(SQLModel, table=True):
    __tablename__ = "lead_spaces"
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    name: str = Field(max_length=200, index=True)
    description: Optional[str] = Field(default=None, sa_column=Column(Text))
    is_default: bool = Field(default=False)
    sort_order: int = Field(default=0)
    stages: Optional[List[dict]] = Field(default_factory=lambda: list(DEFAULT_SPACE_STAGES), sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)

class Lead(SQLModel, table=True):
    created_by: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    __tablename__ = "leads"
    space_id: Optional[int] = Field(default=None, foreign_key="lead_spaces.id", index=True)
    follow_up_needed: bool = Field(default=False, sa_column_kwargs={"server_default": text("FALSE")})
    next_follow_up_at: Optional[datetime] = Field(default=None, index=True)
    follow_up_reason: Optional[str] = Field(default=None, sa_column=Column(Text))
    last_contact_at: Optional[datetime] = Field(default=None)
    # Auto-calling state. `auto_call_status` is also the idempotency guard: only a lead with no
    # status is ever claimed for an automatic call; every later attempt writes its outcome here.
    auto_call_status: Optional[str] = Field(default=None, max_length=30, index=True)
    auto_called_at: Optional[datetime] = Field(default=None, index=True)
    auto_call_reason: Optional[str] = Field(default=None, sa_column=Column(Text))
    auto_call_attempts: int = Field(default=0)
    do_not_call: bool = Field(default=False, sa_column_kwargs={"server_default": text("FALSE")})
    course_interest_id: Optional[int] = Field(default=None, index=True)  # courses.id (institute add-on)
    gpa: Optional[float] = Field(default=None)
    education_level: Optional[str] = Field(default=None, max_length=120)
    academic_background: Optional[str] = Field(default=None, sa_column=Column(Text))
    background_details: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    career_goal: Optional[str] = Field(default=None, sa_column=Column(Text))
    course_plan: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    converted_student_id: Optional[int] = Field(default=None, index=True)  # students.id (institute add-on)
    lead_source_id: Optional[int] = Field(default=None)  # link to lead_sources.id (business_suite add-on)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    company_name: str = Field(max_length=255, index=True)
    website: Optional[str] = Field(default=None, max_length=500)
    industry: Optional[str] = Field(default=None, max_length=200)
    email: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=100)
    address: Optional[str] = Field(default=None, sa_column=Column(Text))
    city: Optional[str] = Field(default=None, max_length=120)
    country: Optional[str] = Field(default=None, max_length=120)
    deal_value: Optional[float] = Field(default=None)
    linkedin_url: Optional[str] = Field(default=None, max_length=500)
    twitter_url: Optional[str] = Field(default=None, max_length=500)
    instagram_url: Optional[str] = Field(default=None, max_length=500)
    facebook_url: Optional[str] = Field(default=None, max_length=500)
    source: Optional[str] = Field(default=None, max_length=100)
    owner_id: Optional[int] = Field(default=None, foreign_key="users.id")
    status: str = Field(default="New")
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    is_converted: bool = Field(default=False)
    converted_client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    account_id: Optional[int] = Field(default=None, foreign_key="accounts.id")
    created_at: datetime = Field(default_factory=_utcnow)
    last_activity: Optional[str] = Field(default=None, max_length=500)
    ai_analysis_results: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    swot_analysis: Optional[str] = Field(default=None, sa_column=Column(Text))
    custom_fields: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))

    account: Optional[Account] = Relationship(back_populates="leads")
    contacts: List["Contact"] = Relationship(back_populates="lead")


class TempLead(SQLModel, table=True):
    """Temporary discovered leads (Radar / Google Maps / Scraper) awaiting verification before promotion to CRM Leads."""
    __tablename__ = "temp_leads"
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    company_name: str = Field(max_length=255, index=True)
    city: Optional[str] = Field(default=None, max_length=150)
    country: Optional[str] = Field(default=None, max_length=150)
    category: Optional[str] = Field(default=None, max_length=150)
    address: Optional[str] = Field(default=None, max_length=500)
    phone: Optional[str] = Field(default=None, max_length=100)
    website: Optional[str] = Field(default=None, max_length=500)
    rating: Optional[float] = Field(default=None)
    reviews_count: Optional[int] = Field(default=None)
    place_id: Optional[str] = Field(default=None, max_length=255, index=True)
    maps_url: Optional[str] = Field(default=None, sa_column=Column(Text))
    source: Optional[str] = Field(default="Radar Analysis", max_length=100)
    verified_with_ai: bool = Field(default=False)
    verification_status: str = Field(default="pending", max_length=50)  # "pending", "verified", "questionable", "invalid"
    verification_notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    verified_data: Optional[str] = Field(default=None, sa_column=Column(Text))
    is_promoted: bool = Field(default=False)
    promoted_lead_id: Optional[int] = Field(default=None, foreign_key="leads.id")
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class LeadNote(SQLModel, table=True):
    """Note attached to an individual lead, with author and timestamp"""
    __tablename__ = "lead_notes"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    lead_id: int = Field(foreign_key="leads.id", index=True)
    content: str = Field(sa_column=Column(Text))
    author_id: Optional[int] = Field(default=None, foreign_key="users.id")
    author_name: Optional[str] = Field(default=None, max_length=255)
    created_at: datetime = Field(default_factory=_utcnow)

class Contact(SQLModel, table=True):
    created_by: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    __tablename__ = "contacts"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    first_name: str = Field(max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)
    full_name: Optional[str] = Field(default=None, max_length=255)
    designation: Optional[str] = Field(default=None, max_length=200)
    department: Optional[str] = Field(default=None, max_length=100)
    email: Optional[str] = Field(default=None, max_length=255)
    mobile_number: Optional[str] = Field(default=None, max_length=100)
    alternate_number: Optional[str] = Field(default=None, max_length=100)
    linkedin_url: Optional[str] = Field(default=None, max_length=500)
    twitter_url: Optional[str] = Field(default=None, max_length=500)
    
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id")
    account_id: Optional[int] = Field(default=None, foreign_key="accounts.id")
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    tags: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    custom_fields: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))
    owner_id: Optional[int] = Field(default=None, foreign_key="users.id")
    parent_contact_id: Optional[int] = Field(default=None, foreign_key="contacts.id")
    created_at: datetime = Field(default_factory=_utcnow)

    lead: Optional[Lead] = Relationship(back_populates="contacts")
    account: Optional[Account] = Relationship(back_populates="contacts")



# ──────────────────────────────────────────────────────
# ACTIVITIES: Meeting
# ──────────────────────────────────────────────────────

class Meeting(SQLModel, table=True):
    """Scheduled or logged meetings"""
    __tablename__ = "meetings"
    meeting_link: Optional[str] = Field(default=None, max_length=1000)  # video call URL
    timezone: Optional[str] = Field(default=None, max_length=64)        # organiser's IANA tz; scheduled_at stored in UTC
    created_by: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str = Field(max_length=500)
    description: Optional[str] = Field(default=None, sa_column=Column(Text))
    location: Optional[str] = Field(default=None, max_length=500)
    meeting_type: str = Field(default="Meeting", max_length=100)  # Meeting, Demo, Follow-up, Discovery
    status: str = Field(default="Scheduled", max_length=50)  # Scheduled, Completed, Cancelled, No-show
    scheduled_at: Optional[datetime] = Field(default=None)
    duration_minutes: Optional[int] = Field(default=None)
    host_id: Optional[int] = Field(default=None, foreign_key="users.id")
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id")
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    contact_id: Optional[int] = Field(default=None, foreign_key="contacts.id")
    attendees: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    outcome: Optional[str] = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


# ──────────────────────────────────────────────────────
# INVENTORY: Products
# ──────────────────────────────────────────────────────

class Product(SQLModel, table=True):
    """Products / services catalog for quotes and orders"""
    __tablename__ = "products"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(max_length=500, index=True)
    sku: Optional[str] = Field(default=None, max_length=100, index=True)
    description: Optional[str] = Field(default=None, sa_column=Column(Text))
    category: Optional[str] = Field(default=None, max_length=200)
    unit_price: float = Field(default=0.0)
    currency: str = Field(default="USD", max_length=10)
    photo_url: Optional[str] = Field(default=None, max_length=500)
    tax_rate: float = Field(default=0.0)
    stock_quantity: Optional[int] = Field(default=None)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class QuoteItem(SQLModel, table=True):
    """Line items for a Quote"""
    __tablename__ = "quote_items"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    quote_id: int = Field(foreign_key="quotes.id")
    product_id: Optional[int] = Field(default=None, foreign_key="products.id")
    description: str = Field(max_length=500)
    quantity: float = Field(default=1.0)
    unit_price: float = Field(default=0.0)
    discount_pct: float = Field(default=0.0)
    tax_rate: float = Field(default=0.0)
    total: float = Field(default=0.0)


class CRMQuote(SQLModel, table=True):
    """Sales quotes sent to leads/clients"""
    __tablename__ = "quotes"
    deal_id: Optional[int] = Field(default=None, foreign_key="deals.id")
    public_uuid: str = Field(default_factory=lambda: str(uuid.uuid4()), index=True, max_length=50)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    quote_number: Optional[str] = Field(default=None, max_length=100, index=True)
    title: str = Field(max_length=500)
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id")
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    contact_id: Optional[int] = Field(default=None, foreign_key="contacts.id")
    status: str = Field(default="Draft", max_length=50)  # Draft, Sent, Accepted, Rejected, Expired
    subtotal: float = Field(default=0.0)
    tax_total: float = Field(default=0.0)
    discount_total: float = Field(default=0.0)
    grand_total: float = Field(default=0.0)
    currency: str = Field(default="USD", max_length=10)
    valid_until: Optional[str] = Field(default=None, max_length=50)
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    terms: Optional[str] = Field(default=None, sa_column=Column(Text))
    owner_id: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class SalesOrder(SQLModel, table=True):
    """Confirmed sales orders (from accepted quotes or direct)"""
    __tablename__ = "sales_orders"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    order_number: Optional[str] = Field(default=None, max_length=100, index=True)
    quote_id: Optional[int] = Field(default=None, foreign_key="quotes.id")
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id")
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    status: str = Field(default="Draft", max_length=50)  # Draft, Sent, Received, Cancelled
    grand_total: float = Field(default=0.0)
    currency: str = Field(default="USD", max_length=10)
    delivery_date: Optional[str] = Field(default=None, max_length=50)
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    owner_id: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class PurchaseOrder(SQLModel, table=True):
    """Purchase orders sent to vendors/suppliers"""
    __tablename__ = "purchase_orders"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    po_number: Optional[str] = Field(default=None, max_length=100, index=True)
    vendor_name: str = Field(default="", max_length=500)
    vendor_email: Optional[str] = Field(default=None, max_length=255)
    supplier_id: Optional[int] = Field(default=None, index=True)
    supplier_user_id: Optional[int] = Field(default=None, index=True)
    rfq_id: Optional[int] = Field(default=None, index=True)
    rfq_response_id: Optional[int] = Field(default=None)
    warehouse_id: Optional[int] = Field(default=None, index=True)
    items: Optional[List[dict]] = Field(default_factory=list, sa_column=Column(JSON))
    subtotal: float = Field(default=0.0)
    tax_amount: float = Field(default=0.0)
    discount: float = Field(default=0.0)
    total_amount: float = Field(default=0.0)
    status: str = Field(default="Draft", max_length=50)  # Draft, Pending Approval, Approved, Sent, Confirmed, Partially Received, Received, Cancelled
    payment_status: str = Field(default="Unpaid", max_length=50)  # Unpaid, Partially Paid, Fully Paid
    paid_amount: float = Field(default=0.0)
    grand_total: float = Field(default=0.0)
    currency: str = Field(default="USD", max_length=10)
    expected_delivery: Optional[str] = Field(default=None, max_length=50)
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    owner_id: Optional[int] = Field(default=None, foreign_key="users.id")
    created_by: Optional[int] = Field(default=None, foreign_key="users.id")
    approved_by: Optional[int] = Field(default=None, foreign_key="users.id")
    approved_at: Optional[datetime] = Field(default=None)
    supplier_confirmed_at: Optional[datetime] = Field(default=None)
    supplier_confirmed_delivery: Optional[str] = Field(default=None, max_length=50)
    supplier_invoice_number: Optional[str] = Field(default=None, max_length=120)
    supplier_invoice_amount: Optional[float] = Field(default=None)
    supplier_notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


# ──────────────────────────────────────────────────────
# SUPPORT: Cases & Solutions
# ──────────────────────────────────────────────────────

class Case(SQLModel, table=True):
    """Support cases raised by clients or internal team"""
    __tablename__ = "cases"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    case_number: Optional[str] = Field(default=None, max_length=100, index=True)
    subject: str = Field(max_length=500)
    description: Optional[str] = Field(default=None, sa_column=Column(Text))
    status: str = Field(default="Open", max_length=50)  # Open, In Progress, Resolved, Closed
    priority: str = Field(default="Medium", max_length=50)  # Low, Medium, High, Urgent
    category: Optional[str] = Field(default=None, max_length=200)
    case_type: Optional[str] = Field(default="Bug", max_length=100)  # Bug, Feature Request
    url: Optional[str] = Field(default=None, max_length=1000)  # Related URL
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id")
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id")
    contact_id: Optional[int] = Field(default=None, foreign_key="contacts.id")
    assigned_to: Optional[int] = Field(default=None, foreign_key="users.id")
    resolution: Optional[str] = Field(default=None, sa_column=Column(Text))
    resolved_at: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class Solution(SQLModel, table=True):
    """Knowledge base solutions for common support cases"""
    __tablename__ = "solutions"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str = Field(max_length=500, index=True)
    content: str = Field(sa_column=Column(Text))
    category: Optional[str] = Field(default=None, max_length=200)
    tags: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    is_published: bool = Field(default=True)
    view_count: int = Field(default=0)
    helpful_count: int = Field(default=0)
    author_id: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)
# ──────────────────────────────────────────────────────
# EMAIL TRACKER: Integrations & Extracted Emails
# ──────────────────────────────────────────────────────

class EmailIntegration(SQLModel, table=True):
    __tablename__ = "email_integrations"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id")
    email_address: str = Field(max_length=255)
    provider: str = Field(max_length=50) # Gmail, Outlook, IMAP
    status: str = Field(default="Connected") # Connected, Error, Disconnected
    
    # OAuth Tokens
    access_token: Optional[str] = Field(default=None, sa_column=Column(Text))
    refresh_token: Optional[str] = Field(default=None, sa_column=Column(Text))
    token_expiry: Optional[datetime] = Field(default=None)
    
    last_synced_at: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=_utcnow)

class ExtractedEmail(SQLModel, table=True):
    __tablename__ = "extracted_emails"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    integration_id: Optional[int] = Field(default=None, foreign_key="email_integrations.id")
    sender_name: str = Field(max_length=255)
    sender_email: str = Field(max_length=255)
    subject: str = Field(max_length=500)
    body_snippet: Optional[str] = Field(default=None, sa_column=Column(Text))
    suggested_type: str = Field(default="Unknown") # Lead, Client, Spam, Inquiry
    ai_analysis: Optional[str] = Field(default=None, sa_column=Column(Text))
    status: str = Field(default="Pending") # Pending, Verified_Lead, Verified_Client, Dismissed
    received_at: datetime = Field(default_factory=_utcnow)
    created_at: datetime = Field(default_factory=_utcnow)


class DemoServiceUsage(SQLModel, table=True):
    __tablename__ = "demo_service_usage"
    tenant_id: int = Field(foreign_key="tenants.id", primary_key=True)
    resource: str = Field(max_length=20, primary_key=True)
    used: int = Field(default=0)


class TenantFeature(SQLModel, table=True):
    """Per-tenant feature entitlement. A missing row falls back to the registry default
    (modules/features.py), so tenants that predate this table keep every feature they had."""
    __tablename__ = "tenant_features"
    __table_args__ = (UniqueConstraint("tenant_id", "feature_key", name="uq_tenant_feature"),)
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(foreign_key="tenants.id", index=True)
    feature_key: str = Field(max_length=100, index=True)
    enabled: bool = Field(default=True)
    config: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    updated_at: datetime = Field(default_factory=_utcnow)


class PlatformSecuritySettings(SQLModel, table=True):
    """Platform-wide bot protection; accessible only through operator settings."""
    __tablename__ = "platform_security_settings"
    key: str = Field(default="turnstile", primary_key=True, max_length=50)
    site_key: str = Field(default="", max_length=200)
    encrypted_secret: str = Field(default="", sa_column=Column(Text))
    updated_at: datetime = Field(default_factory=_utcnow)


class TenantSettings(SQLModel, table=True):
    """Per-tenant branding and behaviour settings (one row per tenant); see modules/tenant_settings.py."""
    __tablename__ = "tenant_settings"
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(foreign_key="tenants.id", index=True, unique=True)
    preset: Optional[str] = Field(default=None, max_length=100)
    settings: dict = Field(default_factory=dict, sa_column=Column(JSON))
    updated_at: datetime = Field(default_factory=_utcnow)


class TenantAsset(SQLModel, table=True):
    """A tenant's uploaded brand asset (today: its logo), stored in the database so it survives redeploys."""
    __tablename__ = "tenant_assets"
    __table_args__ = (UniqueConstraint("tenant_id", "kind", name="uq_tenant_asset_kind"),)
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(foreign_key="tenants.id", index=True)
    kind: str = Field(default="logo", max_length=30)
    content_type: str = Field(max_length=50)
    data: bytes = Field(sa_column=Column(LargeBinary))
    size: int = Field(default=0)
    updated_at: datetime = Field(default_factory=_utcnow)


class CustomizationRequest(SQLModel, table=True):
    """A client's request for an advanced customization, raised from inside the CRM and handled by the platform team."""
    __tablename__ = "customization_requests"
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(foreign_key="tenants.id", index=True)
    requested_by: Optional[int] = Field(default=None, foreign_key="users.id")
    requester_name: Optional[str] = Field(default=None, max_length=255)
    title: str = Field(max_length=200)
    description: str = Field(sa_column=Column(Text))
    category: str = Field(default="other", max_length=40)
    priority: str = Field(default="normal", max_length=20)
    status: str = Field(default="new", max_length=20, index=True)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class CustomizationRequestMessage(SQLModel, table=True):
    """One message in a customization request thread, from the client or from the platform team."""
    __tablename__ = "customization_request_messages"
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(foreign_key="tenants.id", index=True)
    request_id: int = Field(foreign_key="customization_requests.id", index=True)
    author_id: Optional[int] = Field(default=None, foreign_key="users.id")
    author_name: Optional[str] = Field(default=None, max_length=255)
    from_platform: bool = Field(default=False)
    body: str = Field(sa_column=Column(Text))
    created_at: datetime = Field(default_factory=_utcnow)


class TeamChatMessage(SQLModel, table=True):
    """Team directory internal chat message with text and file attachments."""
    __tablename__ = "team_chat_messages"
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(index=True)
    sender_id: int = Field(index=True)
    recipient_id: Optional[int] = Field(default=None, index=True)
    channel_name: Optional[str] = Field(default=None, index=True)
    content: str = Field(sa_column=Column(Text, nullable=False))
    attachment_url: Optional[str] = Field(default=None)
    attachment_name: Optional[str] = Field(default=None)
    attachment_type: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=_utcnow, index=True)
    read_at: Optional[datetime] = Field(default=None)


# Plan-verified indexes for NEW schemas. create_all does not add indexes to
# existing tables; existing deployments add them concurrently,
# outside startup transactions, after reviewing their own plans.
Index("ix_sent_emails_tenant_recipient_time", SentEmail.tenant_id,
      func.lower(SentEmail.to_email), SentEmail.sent_at.desc(), info={"manual_existing_install": True})
Index("ix_inbox_pending_classification", InboxMessage.received_at.desc(),
      postgresql_where=InboxMessage.ai_classified_at.is_(None),
      sqlite_where=InboxMessage.ai_classified_at.is_(None), info={"manual_existing_install": True})
Index("ix_follow_ups_pending_reminder", func.coalesce(FollowUp.remind_at, FollowUp.due_at), FollowUp.due_at,
      postgresql_where=(FollowUp.status.in_(("Pending", "In Progress")) & FollowUp.reminder_sent_at.is_(None)),
      sqlite_where=(FollowUp.status.in_(("Pending", "In Progress")) & FollowUp.reminder_sent_at.is_(None)),
      info={"manual_existing_install": True})


def schema_fingerprint() -> str:
    """Deterministic digest of all registered SQLModel tables, columns, lengths, and migration revision."""
    import hashlib
    import json as _json
    spec = []
    for tname in sorted(SQLModel.metadata.tables.keys()):
        tbl = SQLModel.metadata.tables[tname]
        cols = sorted((c.name, getattr(c.type, "length", None)) for c in tbl.columns)
        spec.append((tname, cols))
    payload = _json.dumps({"rev": 2, "tables": spec}, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def is_postgres_schema_current(db_engine=None) -> bool:
    """True when PostgreSQL already has the exact schema_fingerprint() applied."""
    target_engine = db_engine or engine
    if target_engine.url.get_backend_name() != "postgresql":
        return False
    from sqlalchemy import text
    expected = schema_fingerprint()
    try:
        with target_engine.connect() as conn:
            row = conn.execute(
                text("SELECT fingerprint FROM app_schema_state WHERE state_key = 'schema_v1'")
            ).first()
            return bool(row and row[0] == expected)
    except Exception:
        return False


def mark_postgres_schema_current(db_engine=None) -> None:
    target_engine = db_engine or engine
    if target_engine.url.get_backend_name() != "postgresql":
        return
    from sqlalchemy import text
    fp = schema_fingerprint()
    try:
        with target_engine.begin() as conn:
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS app_schema_state (
                    state_key VARCHAR(64) PRIMARY KEY,
                    fingerprint VARCHAR(128) NOT NULL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """))
            conn.execute(
                text("""
                    INSERT INTO app_schema_state (state_key, fingerprint, updated_at)
                    VALUES ('schema_v1', :fp, CURRENT_TIMESTAMP)
                    ON CONFLICT (state_key) DO UPDATE
                    SET fingerprint = EXCLUDED.fingerprint,
                        updated_at = CURRENT_TIMESTAMP
                """),
                {"fp": fp},
            )
    except Exception as e:
        print(f"[startup] could not record schema state: {e}")


def create_db_and_tables():
    """
    Create all database tables (drops existing tables first to ensure schema matches)
    """
    # Create all tables if they don't exist
    SQLModel.metadata.create_all(engine)
    # Additive ownership metadata for databases created before sales visibility rules.
    from sqlalchemy import inspect as inspect_schema, text
    for table_name in ("call_logs", "scheduled_calls", "client_profiles", "leads", "contacts"):
        with engine.begin() as connection:
            if "created_by" not in {column["name"] for column in inspect_schema(connection).get_columns(table_name)}:
                connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN created_by INTEGER REFERENCES users(id)"))
            connection.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table_name}_created_by ON {table_name} (created_by)"))
    # Convert unambiguous legacy display-name assignments to stable account ids.
    # Ambiguous names stay visible to Admins for manual reassignment.
    for table_name in ("call_logs", "scheduled_calls"):
        match = f"users.tenant_id = {table_name}.tenant_id AND (users.name = {table_name}.assigned_to OR users.email = {table_name}.assigned_to)"
        with engine.begin() as connection:
            connection.execute(text(f"UPDATE {table_name} SET assigned_to = CAST((SELECT MIN(users.id) FROM users WHERE {match}) AS VARCHAR) WHERE (SELECT COUNT(*) FROM users WHERE {match}) = 1"))
    from modules.conversation_store import ensure_conversation_schema
    ensure_conversation_schema(engine)
    
    # Run migrations (SQLite safe)
    from sqlalchemy import text
    
    # List of migration queries (removed IF NOT EXISTS for SQLite compatibility)
    migrations = [
        "ALTER TABLE client_profiles ADD COLUMN \"nextMilestone\" VARCHAR(255)",
        "ALTER TABLE client_profiles ADD COLUMN \"nextMilestoneDate\" VARCHAR(255)",
        "ALTER TABLE client_profiles ADD COLUMN \"lastActivity\" VARCHAR(500)",
        "ALTER TABLE client_profiles ADD COLUMN \"lastActivityDate\" VARCHAR(255)",
        "ALTER TABLE client_profiles ADD COLUMN \"services_offered\" TEXT",
        "ALTER TABLE client_profiles ADD COLUMN \"services_requested\" TEXT",
        "ALTER TABLE client_profiles ADD COLUMN \"outbound_email_sent\" BOOLEAN DEFAULT FALSE",
        "ALTER TABLE client_profiles ADD COLUMN \"inbound_email_sent\" BOOLEAN DEFAULT FALSE",
        "ALTER TABLE client_profiles ADD COLUMN \"payment_status\" VARCHAR(50) DEFAULT 'Pending'",
        "ALTER TABLE client_profiles ADD COLUMN \"sitemap_url\" VARCHAR(500)",
        "ALTER TABLE client_profiles ADD COLUMN \"cms_type\" VARCHAR(100)",
        "ALTER TABLE email_logs ADD COLUMN \"subject\" VARCHAR(500)",
        "ALTER TABLE email_logs ADD COLUMN \"content\" TEXT",
        "ALTER TABLE analytics_data ADD COLUMN \"google_ads_spend\" FLOAT DEFAULT 0.0",
        "ALTER TABLE analytics_data ADD COLUMN \"meta_ads_spend\" FLOAT DEFAULT 0.0",
        "ALTER TABLE analytics_data ADD COLUMN \"google_ads_conversions\" INTEGER DEFAULT 0",
        "ALTER TABLE analytics_data ADD COLUMN \"meta_ads_conversions\" INTEGER DEFAULT 0",
        "ALTER TABLE client_profiles ADD COLUMN lead_score INTEGER",
        "ALTER TABLE client_profiles ADD COLUMN lead_source VARCHAR(100)",
        "ALTER TABLE client_profiles ADD COLUMN deal_value FLOAT",
        "ALTER TABLE client_profiles ADD COLUMN industry VARCHAR(200)",
        "ALTER TABLE client_profiles ADD COLUMN employee_count VARCHAR(100)",
        "ALTER TABLE client_profiles ADD COLUMN revenue_range VARCHAR(100)",
        "ALTER TABLE client_profiles ADD COLUMN linkedin_url VARCHAR(500)",
        "ALTER TABLE client_profiles ADD COLUMN contact_person VARCHAR(255)",
        "ALTER TABLE client_profiles ADD COLUMN last_contact_date VARCHAR(50)",
        "ALTER TABLE client_profiles ADD COLUMN next_followup_date VARCHAR(50)",
        # Marketplace indexes (table created by SQLModel.metadata.create_all)
        "CREATE INDEX IF NOT EXISTS ix_marketplace_services_category ON marketplace_services (category)",
        "CREATE INDEX IF NOT EXISTS ix_marketplace_services_provider ON marketplace_services (provider_client_id)",
        # Lead-related columns for cross-module linking
        "ALTER TABLE client_research ADD COLUMN lead_id INTEGER REFERENCES leads(id)",
        "ALTER TABLE sent_emails ADD COLUMN lead_id INTEGER REFERENCES leads(id)",
        "ALTER TABLE activity_logs ADD COLUMN lead_id INTEGER REFERENCES leads(id)",
        "ALTER TABLE tasks ADD COLUMN lead_id INTEGER REFERENCES leads(id)",
        "ALTER TABLE whatsappsession ADD COLUMN active_live_chat_session VARCHAR",
        "ALTER TABLE whatsappsession ALTER COLUMN pending_action DROP NOT NULL",
        "ALTER TABLE whatsappsession ALTER COLUMN action_data DROP NOT NULL",
        "ALTER TABLE products ADD COLUMN photo_url VARCHAR(500)",
        "ALTER TABLE marketplace_services ADD COLUMN tenant_id INTEGER REFERENCES tenants(id)",
        "ALTER TABLE email_otps ALTER COLUMN user_id DROP NOT NULL",
        # Supplier credentials emailing
        "ALTER TABLE inventory_suppliers ADD COLUMN login_password VARCHAR(255)",
        "ALTER TABLE inventory_suppliers ADD COLUMN credentials_sent BOOLEAN DEFAULT FALSE",
        # AI voice agent: call language
        "ALTER TABLE voice_pitches ADD COLUMN language VARCHAR(20) DEFAULT 'en'",
        "ALTER TABLE ai_calls ADD COLUMN language VARCHAR(20) DEFAULT 'en'",
        # AI voice agent: speaking speed (nullable) so replies use the pitch's speed
        "ALTER TABLE ai_calls ADD COLUMN speed FLOAT",
        # Auto-call new leads. Kept here as well as in migrations/2026_11_20_auto_call_new_leads.sql
        # because the Lead ORM model now reads these columns on every leads query.
        "ALTER TABLE leads ADD COLUMN auto_call_status VARCHAR(30)",
        "ALTER TABLE leads ADD COLUMN auto_called_at TIMESTAMP",
        "ALTER TABLE leads ADD COLUMN auto_call_reason TEXT",
        "ALTER TABLE leads ADD COLUMN auto_call_attempts INTEGER DEFAULT 0",
        "ALTER TABLE leads ADD COLUMN do_not_call BOOLEAN DEFAULT FALSE",
        "CREATE INDEX IF NOT EXISTS ix_leads_auto_call_status ON leads (auto_call_status)",
        "CREATE INDEX IF NOT EXISTS ix_leads_auto_called_at ON leads (auto_called_at)",
        # Tenant ownership for child tables that had none
        "ALTER TABLE inventory_suppliers ADD COLUMN tenant_id INTEGER REFERENCES tenants(id)",
        "ALTER TABLE rfq_responses ADD COLUMN tenant_id INTEGER REFERENCES tenants(id)",
        "CREATE INDEX IF NOT EXISTS ix_inventory_suppliers_tenant_id ON inventory_suppliers (tenant_id)",
        "CREATE INDEX IF NOT EXISTS ix_rfq_responses_tenant_id ON rfq_responses (tenant_id)",
        # Columns used by the business_suite add-on (additive, nullable)
        "ALTER TABLE users ADD COLUMN timezone VARCHAR(64)",
        "ALTER TABLE dropped_clients ADD COLUMN previous_status VARCHAR(100)",
        "ALTER TABLE dropped_clients ADD COLUMN reactivated_at TIMESTAMP",
        "ALTER TABLE follow_ups ADD COLUMN timezone VARCHAR(64)",
        "ALTER TABLE follow_ups ADD COLUMN overdue_notified_at TIMESTAMP",
        "ALTER TABLE follow_ups ADD COLUMN contact_id INTEGER",
        "ALTER TABLE follow_ups ADD COLUMN last_email_at TIMESTAMP",
        "CREATE INDEX IF NOT EXISTS ix_follow_ups_contact_id ON follow_ups (contact_id)",
        "ALTER TABLE tenants ADD COLUMN demo_of_tenant_id INTEGER",
        "CREATE INDEX IF NOT EXISTS ix_tenants_demo_of_tenant_id ON tenants (demo_of_tenant_id)",
        "ALTER TABLE email_otps ADD COLUMN attempts INTEGER DEFAULT 0",
        "ALTER TABLE leads ADD COLUMN lead_source_id INTEGER",
        "ALTER TABLE client_profiles ADD COLUMN lead_source_id INTEGER",
        "ALTER TABLE meetings ADD COLUMN meeting_link VARCHAR(1000)",
        "ALTER TABLE meetings ADD COLUMN timezone VARCHAR(64)",
        "ALTER TABLE meetings ADD COLUMN created_by INTEGER REFERENCES users(id)",
        "ALTER TABLE deals ADD COLUMN final_value FLOAT",
        "ALTER TABLE deals ADD COLUMN currency VARCHAR(10) DEFAULT 'INR'",
        "ALTER TABLE deals ADD COLUMN won_at TIMESTAMP",
        "ALTER TABLE invoices ADD COLUMN quote_id INTEGER REFERENCES quotes(id)",
        "ALTER TABLE invoices ADD COLUMN proposal_id INTEGER REFERENCES proposals(id)",
        "ALTER TABLE invoices ADD COLUMN deal_id INTEGER REFERENCES deals(id)",
        "ALTER TABLE quotes ADD COLUMN deal_id INTEGER REFERENCES deals(id)",
        "ALTER TABLE quotes ADD COLUMN public_uuid VARCHAR(50)",
        "ALTER TABLE proposals ADD COLUMN deal_id INTEGER REFERENCES deals(id)",
        "ALTER TABLE proposals ADD COLUMN public_uuid VARCHAR(50)",
        "ALTER TABLE task_sheet_entries ADD COLUMN outreaches_count INTEGER DEFAULT 0",
        "ALTER TABLE task_sheet_entries ADD COLUMN positives_count INTEGER DEFAULT 0",
        "ALTER TABLE task_sheet_entries ADD COLUMN negatives_count INTEGER DEFAULT 0",
        "ALTER TABLE task_sheet_entries ADD COLUMN followups_scheduled INTEGER DEFAULT 0",
        "ALTER TABLE task_sheet_entries ADD COLUMN meetings_scheduled INTEGER DEFAULT 0",
        "ALTER TABLE task_sheet_entries ADD COLUMN key_focus TEXT",
        # Columns used by the institute add-on (additive, nullable)
        "ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'Admissions'",
        "ALTER TABLE students ADD COLUMN admissions_assignee_id INTEGER REFERENCES users(id)",
        "ALTER TABLE invoices ADD COLUMN student_id INTEGER REFERENCES students(id)",
        "ALTER TABLE invoices ADD COLUMN enrollment_id INTEGER REFERENCES enrollments(id)",
        "CREATE INDEX IF NOT EXISTS ix_students_admissions_assignee_id ON students (admissions_assignee_id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_invoices_enrollment ON invoices (enrollment_id)",
        "ALTER TABLE leads ADD COLUMN course_interest_id INTEGER",
        "ALTER TABLE leads ADD COLUMN gpa FLOAT",
        "ALTER TABLE leads ADD COLUMN education_level VARCHAR(120)",
        "ALTER TABLE leads ADD COLUMN academic_background TEXT",
        "ALTER TABLE leads ADD COLUMN background_details JSON",
        "ALTER TABLE leads ADD COLUMN career_goal TEXT",
        "ALTER TABLE leads ADD COLUMN course_plan JSON",
        "ALTER TABLE leads ADD COLUMN converted_student_id INTEGER",
        "ALTER TABLE tasks ADD COLUMN student_id INTEGER",
        "ALTER TABLE tasks ADD COLUMN batch_id INTEGER",
        "ALTER TABLE tasks ADD COLUMN submission_url VARCHAR(1000)",
        "ALTER TABLE tasks ADD COLUMN submission_file VARCHAR(1000)",
        "ALTER TABLE tasks ADD COLUMN submission_notes TEXT",
        "ALTER TABLE tasks ADD COLUMN submitted_at TIMESTAMP",
        "ALTER TABLE task_sheet_entries ADD COLUMN proof_of_work TEXT",
        "ALTER TABLE task_sheet_entries ADD COLUMN expected_date VARCHAR(50)",
        "CREATE INDEX IF NOT EXISTS ix_leads_course_interest_id ON leads (course_interest_id)",
        "CREATE INDEX IF NOT EXISTS ix_leads_converted_student_id ON leads (converted_student_id)",
        "CREATE INDEX IF NOT EXISTS ix_tasks_student_id ON tasks (student_id)",
        "CREATE INDEX IF NOT EXISTS ix_tasks_batch_id ON tasks (batch_id)",
        # Pulpos Inventory, Procurement, Warehouse & Stock Ledger migrations (additive)
        "ALTER TABLE inventory_items ADD COLUMN barcode VARCHAR(120)",
        "ALTER TABLE inventory_items ADD COLUMN brand VARCHAR(200)",
        "ALTER TABLE inventory_items ADD COLUMN cost_price FLOAT DEFAULT 0.0",
        "ALTER TABLE inventory_items ADD COLUMN selling_price FLOAT DEFAULT 0.0",
        "ALTER TABLE inventory_items ADD COLUMN tax_rate FLOAT DEFAULT 0.0",
        "ALTER TABLE inventory_items ADD COLUMN status VARCHAR(50) DEFAULT 'Active'",
        "ALTER TABLE inventory_items ADD COLUMN variants JSON",
        "ALTER TABLE inventory_items ADD COLUMN currency VARCHAR(10) DEFAULT 'USD'",
        "CREATE INDEX IF NOT EXISTS ix_inventory_items_barcode ON inventory_items (barcode)",
        "ALTER TABLE stock_movements ADD COLUMN warehouse_id INTEGER",
        "ALTER TABLE stock_movements ADD COLUMN movement_type VARCHAR(50) DEFAULT 'ADJUSTMENT_IN'",
        "ALTER TABLE stock_movements ADD COLUMN quantity FLOAT DEFAULT 0.0",
        "ALTER TABLE stock_movements ADD COLUMN previous_stock FLOAT DEFAULT 0.0",
        "ALTER TABLE stock_movements ADD COLUMN new_stock FLOAT DEFAULT 0.0",
        "ALTER TABLE stock_movements ADD COLUMN reference_id VARCHAR(120)",
        "ALTER TABLE stock_movements ADD COLUMN reference_type VARCHAR(50)",
        "ALTER TABLE stock_movements ADD COLUMN performed_by INTEGER",
        "ALTER TABLE stock_movements ADD COLUMN performed_by_name VARCHAR(200)",
        "ALTER TABLE stock_movements ADD COLUMN idempotency_key VARCHAR(120)",
        "CREATE INDEX IF NOT EXISTS ix_stock_movements_warehouse_id ON stock_movements (warehouse_id)",
        "CREATE INDEX IF NOT EXISTS ix_stock_movements_movement_type ON stock_movements (movement_type)",
        "CREATE INDEX IF NOT EXISTS ix_stock_movements_idempotency_key ON stock_movements (idempotency_key)",
        "ALTER TABLE rfq_requests ADD COLUMN deadline VARCHAR(50)",
        "ALTER TABLE rfq_requests ADD COLUMN warehouse_id INTEGER",
        "ALTER TABLE rfq_requests ADD COLUMN rfq_group_code VARCHAR(64)",
        "ALTER TABLE rfq_requests ADD COLUMN approved_response_id INTEGER",
        "ALTER TABLE rfq_requests ADD COLUMN approved_by INTEGER",
        "ALTER TABLE rfq_requests ADD COLUMN approved_at TIMESTAMP",
        "ALTER TABLE rfq_requests ADD COLUMN approval_status VARCHAR(50) DEFAULT 'Pending'",
        "CREATE INDEX IF NOT EXISTS ix_rfq_requests_rfq_group_code ON rfq_requests (rfq_group_code)",
        "ALTER TABLE rfq_responses ADD COLUMN supplier_id INTEGER",
        "ALTER TABLE rfq_responses ADD COLUMN supplier_name VARCHAR(255)",
        "ALTER TABLE rfq_responses ADD COLUMN supplier_email VARCHAR(255)",
        "ALTER TABLE rfq_responses ADD COLUMN min_order_qty FLOAT",
        "ALTER TABLE rfq_responses ADD COLUMN availability VARCHAR(100) DEFAULT 'In Stock'",
        "ALTER TABLE rfq_responses ADD COLUMN attachment_url VARCHAR(1000)",
        "ALTER TABLE rfq_responses ADD COLUMN status VARCHAR(50) DEFAULT 'Submitted'",
        "ALTER TABLE purchase_orders ADD COLUMN supplier_id INTEGER",
        "ALTER TABLE purchase_orders ADD COLUMN supplier_user_id INTEGER",
        "ALTER TABLE purchase_orders ADD COLUMN rfq_id INTEGER",
        "ALTER TABLE purchase_orders ADD COLUMN rfq_response_id INTEGER",
        "ALTER TABLE purchase_orders ADD COLUMN warehouse_id INTEGER",
        "ALTER TABLE purchase_orders ADD COLUMN items JSON",
        "ALTER TABLE purchase_orders ADD COLUMN subtotal FLOAT DEFAULT 0.0",
        "ALTER TABLE purchase_orders ADD COLUMN tax_amount FLOAT DEFAULT 0.0",
        "ALTER TABLE purchase_orders ADD COLUMN discount FLOAT DEFAULT 0.0",
        "ALTER TABLE purchase_orders ADD COLUMN total_amount FLOAT DEFAULT 0.0",
        "ALTER TABLE purchase_orders ADD COLUMN payment_status VARCHAR(50) DEFAULT 'Unpaid'",
        "ALTER TABLE purchase_orders ADD COLUMN paid_amount FLOAT DEFAULT 0.0",
        "ALTER TABLE purchase_orders ADD COLUMN created_by INTEGER",
        "ALTER TABLE purchase_orders ADD COLUMN approved_by INTEGER",
        "ALTER TABLE purchase_orders ADD COLUMN approved_at TIMESTAMP",
        "ALTER TABLE purchase_orders ADD COLUMN supplier_confirmed_at TIMESTAMP",
        "ALTER TABLE purchase_orders ADD COLUMN supplier_confirmed_delivery VARCHAR(50)",
        "ALTER TABLE purchase_orders ADD COLUMN supplier_invoice_number VARCHAR(120)",
        "ALTER TABLE purchase_orders ADD COLUMN supplier_invoice_amount FLOAT",
        "ALTER TABLE purchase_orders ADD COLUMN supplier_notes TEXT",
        "UPDATE inventory_suppliers SET login_password = NULL WHERE login_password IS NOT NULL",
        "ALTER TABLE instructors ADD COLUMN course_id INTEGER REFERENCES courses(id)",
        "ALTER TABLE students ADD COLUMN course_id INTEGER REFERENCES courses(id)",
        "CREATE INDEX IF NOT EXISTS ix_instructors_course_id ON instructors (course_id)",
        "CREATE INDEX IF NOT EXISTS ix_students_course_id ON students (course_id)",
        "ALTER TABLE contacts ADD COLUMN custom_fields JSON DEFAULT '{}'",
        "ALTER TABLE leads ADD COLUMN space_id INTEGER REFERENCES lead_spaces(id)",
        "CREATE INDEX IF NOT EXISTS ix_leads_space_id ON leads (space_id)",
        "ALTER TABLE stock_movements ALTER COLUMN reason TYPE VARCHAR(255)",
        "ALTER TABLE temp_leads ALTER COLUMN city TYPE VARCHAR(150)",
        "ALTER TABLE temp_leads ALTER COLUMN country TYPE VARCHAR(150)",
        # Facilitator / AI Meeting Facilitator task linking
        "ALTER TABLE tasks ADD COLUMN meeting_id VARCHAR(64)",
        "ALTER TABLE tasks ADD COLUMN action_item_id VARCHAR(64)",
        "CREATE INDEX IF NOT EXISTS ix_tasks_meeting_id ON tasks (meeting_id)",
        "CREATE INDEX IF NOT EXISTS ix_tasks_action_item_id ON tasks (action_item_id)",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_tasks_tenant_action_item ON tasks (tenant_id, action_item_id) WHERE action_item_id IS NOT NULL",
    ]
    
    import re as _re
    existing_pg_cols: set = set()
    if engine.dialect.name == "postgresql":
        try:
            with engine.connect() as conn:
                rows = conn.execute(text(
                    "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'"
                )).fetchall()
                existing_pg_cols = {(r[0], r[1]) for r in rows}
        except Exception:
            existing_pg_cols = set()

    _add_col_re = _re.compile(r'^ALTER\s+TABLE\s+"?([a-zA-Z0-9_]+)"?\s+ADD\s+COLUMN\s+(?:IF\s+NOT\s+EXISTS\s+)?"?([a-zA-Z0-9_]+)"?\b', _re.IGNORECASE)

    with engine.connect() as conn:
        for query in migrations:
            if existing_pg_cols:
                m = _add_col_re.match(query.strip())
                if m and (m.group(1), m.group(2)) in existing_pg_cols:
                    continue
            try:
                conn.execute(text(query))
                conn.commit()
            except Exception as e:
                # Column likely already exists or unsupported on dialect
                conn.rollback()
        
    # Backfill tenant_id on marketplace_services from client_profiles
    try:
        with engine.connect() as conn:
            dialect = engine.dialect.name
            if dialect == "postgresql":
                conn.execute(text("""
                    UPDATE marketplace_services ms
                    SET tenant_id = cp.tenant_id
                    FROM client_profiles cp
                    WHERE ms.provider_client_id = cp.id
                      AND ms.tenant_id IS NULL
                      AND cp.tenant_id IS NOT NULL
                """))
            else:
                conn.execute(text("""
                    UPDATE marketplace_services
                    SET tenant_id = (
                        SELECT cp.tenant_id FROM client_profiles cp
                        WHERE cp.id = marketplace_services.provider_client_id
                          AND cp.tenant_id IS NOT NULL
                    )
                    WHERE marketplace_services.tenant_id IS NULL
                      AND marketplace_services.provider_client_id IS NOT NULL
                """))
            conn.commit()
    except Exception:
        pass
        
    # Backfill tenant_id on child tables from their parent row (idempotent)
    for child, fk, parent in (("inventory_suppliers", "item_id", "inventory_items"),
                              ("rfq_responses", "rfq_id", "rfq_requests"),
                              ("client_research", "lead_id", "leads"),
                              ("client_research", "client_id", "client_profiles")):
        try:
            with engine.connect() as conn:
                if engine.dialect.name == "postgresql":
                    conn.execute(text(f"""
                        UPDATE {child} c SET tenant_id = p.tenant_id
                        FROM {parent} p
                        WHERE c.{fk} = p.id AND c.tenant_id IS NULL AND p.tenant_id IS NOT NULL
                    """))
                else:
                    conn.execute(text(f"""
                        UPDATE {child} SET tenant_id = (
                            SELECT p.tenant_id FROM {parent} p WHERE p.id = {child}.{fk})
                        WHERE tenant_id IS NULL
                    """))
                conn.commit()
        except Exception as e:
            print(f"[startup] tenant backfill for {child} skipped: {type(e).__name__}")

    # Backfill the public share id on existing quotes / proposals, and won_at on already-won deals (idempotent)
    for table in ("quotes", "proposals"):
        try:
            with engine.connect() as conn:
                if engine.dialect.name == "postgresql":
                    conn.execute(text(f"UPDATE {table} SET public_uuid = md5(random()::text || id::text) WHERE public_uuid IS NULL"))
                else:
                    conn.execute(text(f"UPDATE {table} SET public_uuid = lower(hex(randomblob(16))) WHERE public_uuid IS NULL"))
                conn.commit()
        except Exception as e:
            print(f"[startup] public_uuid backfill for {table} skipped: {type(e).__name__}")
    try:
        with engine.connect() as conn:
            conn.execute(text("UPDATE deals SET won_at = updated_at WHERE stage = 'Closed Won' AND won_at IS NULL"))
            conn.commit()
    except Exception as e:
        print(f"[startup] deals.won_at backfill skipped: {type(e).__name__}")

    # Seed default statuses if none exist
    try:
        with Session(engine) as session:
            existing_count = session.exec(select(func.count(ClientStatus.id))).one()
            if existing_count == 0:
                print("Seeding default client statuses...")
                defaults = [
                    ClientStatus(name="Active", color="bg-green-500"),
                    ClientStatus(name="Hold", color="bg-orange-500"),
                    ClientStatus(name="Pending", color="bg-blue-500")
                ]
                session.add_all(defaults)
                session.commit()
    except Exception as e:
         print(f"Status seed note: {e}")

    mark_postgres_schema_current(engine)






# ─── API Intelligence Center Models ──────────────────────────────────────────

class ApiRequest(SQLModel, table=True):
    """
    Tracks every AI API call made in the platform.
    Single source of truth for token usage, cost, and performance.
    """
    __tablename__ = "api_requests"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    salesperson_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    client_id: Optional[int] = Field(default=None, foreign_key="client_profiles.id", index=True)
    endpoint: Optional[str] = Field(default=None, max_length=255, index=True)
    model: Optional[str] = Field(default=None, max_length=100)
    provider: Optional[str] = Field(default=None, max_length=50, index=True)
    input_tokens: int = Field(default=0)
    output_tokens: int = Field(default=0)
    reasoning_tokens: int = Field(default=0)
    total_tokens: int = Field(default=0)
    input_cost: float = Field(default=0.0)
    output_cost: float = Field(default=0.0)
    total_cost: float = Field(default=0.0)
    response_time_ms: int = Field(default=0)
    status_code: int = Field(default=200)
    success: bool = Field(default=True)
    content_type: Optional[str] = Field(default=None, max_length=100)
    request_meta: Optional[dict] = Field(default=None, sa_column=Column("request_meta", JSON))
    timestamp: datetime = Field(default_factory=_utcnow, index=True)


class ApiUsageDaily(SQLModel, table=True):
    """Pre-aggregated daily rollups for fast analytics queries."""
    __tablename__ = "api_usage_daily"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    date: str = Field(index=True)
    salesperson_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    provider: Optional[str] = Field(default=None, max_length=50)
    endpoint: Optional[str] = Field(default=None, max_length=255)
    total_calls: int = Field(default=0)
    total_tokens: int = Field(default=0)
    total_cost: float = Field(default=0.0)
    avg_response_time: float = Field(default=0.0)
    error_count: int = Field(default=0)


class PageVisitTelemetry(SQLModel, table=True):
    """Tracks raw page visits and time spent (dwell time) for SuperAdmin analytics."""
    __tablename__ = "page_visit_telemetry"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id", index=True)
    page_path: str = Field(index=True)
    time_spent_seconds: int = Field(default=0)
    timestamp: datetime = Field(default_factory=_utcnow, index=True)

class ApiAlert(SQLModel, table=True):
    """Alert configuration for API cost and usage thresholds."""
    __tablename__ = "api_alerts"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(max_length=255)
    alert_type: str = Field(max_length=50)
    threshold: float = Field(default=0.0)
    period: str = Field(default="daily", max_length=20)
    target: Optional[str] = Field(default="global", max_length=100)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=_utcnow)


class WhatsAppSession(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    phone_number: str = Field(index=True)
    pending_action: Optional[str] = None
    action_data: Optional[str] = None  # JSON string of parameters
    active_live_chat_session: Optional[str] = None
    created_at: datetime = Field(default_factory=_utcnow)

class ChatbotSession(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    session_id: str = Field(index=True, unique=True)
    user_id: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=_utcnow)

class ChatbotMessage(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    session_id: str = Field(index=True, foreign_key="chatbotsession.session_id")
    role: str = Field(default="user") # user, assistant
    content: str = Field(sa_column=Column(Text))
    action_taken: Optional[str] = None
    created_at: datetime = Field(default_factory=_utcnow)

class LiveChatSession(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    session_id: str = Field(index=True, unique=True)
    status: str = Field(default="pending") # pending, active, ended
    client_id: Optional[int] = None
    created_at: datetime = Field(default_factory=_utcnow)

class LiveChatMessage(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    session_id: str = Field(index=True)
    sender: str = Field(default="user") # user, admin
    message: str
    timestamp: datetime = Field(default_factory=_utcnow)



# ──────────────────────────────────────────────────────
# INVENTORY MODULE
# ──────────────────────────────────────────────────────

class InventoryItem(SQLModel, table=True):
    """Product/inventory item with multi-supplier support"""
    __tablename__ = "inventory_items"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    code: str = Field(max_length=100, index=True)
    name: str = Field(max_length=500)
    description: Optional[str] = Field(default=None, sa_column=Column(Text))
    category: Optional[str] = Field(default=None, max_length=200)
    tags: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    photo_url: Optional[str] = Field(default=None, max_length=1000)
    unit: Optional[str] = Field(default=None, max_length=50)   # kg, pcs, box, etc.
    min_stock: Optional[float] = Field(default=0)
    current_stock: Optional[float] = Field(default=0)
    barcode: Optional[str] = Field(default=None, max_length=120, index=True)
    brand: Optional[str] = Field(default=None, max_length=200)
    cost_price: Optional[float] = Field(default=0.0)
    selling_price: Optional[float] = Field(default=0.0)
    tax_rate: Optional[float] = Field(default=0.0)
    status: str = Field(default="Active", max_length=50)  # Active, Inactive, Discontinued
    variants: Optional[List[dict]] = Field(default_factory=list, sa_column=Column(JSON))
    currency: str = Field(default="USD", max_length=10)
    owner_id: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)

    suppliers: List["InventorySupplier"] = Relationship(back_populates="item")
    rfq_requests: List["RFQRequest"] = Relationship(back_populates="item")


class InventorySupplier(SQLModel, table=True):
    """Supplier-specific pricing/lot data per inventory item"""
    __tablename__ = "inventory_suppliers"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    item_id: int = Field(foreign_key="inventory_items.id")
    supplier_name: str = Field(max_length=255)
    supplier_brand: Optional[str] = Field(default=None, max_length=255)
    supplier_email: Optional[str] = Field(default=None, max_length=255)
    supplier_user_id: Optional[int] = Field(default=None, foreign_key="users.id")  # if supplier has portal login
    lot_number: Optional[str] = Field(default=None, max_length=100)
    unit_cost: Optional[float] = Field(default=None)
    currency: str = Field(default="USD", max_length=10)
    lead_time_days: Optional[int] = Field(default=None)
    min_order_qty: Optional[float] = Field(default=None)
    is_preferred: bool = Field(default=False)
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    login_password: Optional[str] = Field(default=None, max_length=255)  # deprecated: kept NULL in DB
    credentials_sent: bool = Field(default=False)  # whether credentials email has been sent
    created_at: datetime = Field(default_factory=_utcnow)

    item: Optional[InventoryItem] = Relationship(back_populates="suppliers")


# ──────────────────────────────────────────────────────
# RFQ (Request for Quotation) SYSTEM
# ──────────────────────────────────────────────────────

class RFQRequest(SQLModel, table=True):
    """RFQ sent to a supplier"""
    __tablename__ = "rfq_requests"
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    item_id: int = Field(foreign_key="inventory_items.id")
    supplier_name: str = Field(max_length=255)
    supplier_email: str = Field(max_length=255)
    quantity: Optional[float] = Field(default=None)
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    status: str = Field(default="Pending")   # Pending, Responded, Accepted, Rejected, Expired, Cancelled
    token: Optional[str] = Field(default=None, max_length=64)  # unique link token
    deadline: Optional[str] = Field(default=None, max_length=50)
    warehouse_id: Optional[int] = Field(default=None)
    rfq_group_code: Optional[str] = Field(default=None, max_length=64, index=True)
    approved_response_id: Optional[int] = Field(default=None)
    approved_by: Optional[int] = Field(default=None)
    approved_at: Optional[datetime] = Field(default=None)
    approval_status: str = Field(default="Pending", max_length=50)  # Pending, Approved, Rejected
    sent_by: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=_utcnow)

    item: Optional[InventoryItem] = Relationship(back_populates="rfq_requests")
    responses: List["RFQResponse"] = Relationship(back_populates="rfq")


class RFQResponse(SQLModel, table=True):
    """Supplier's response to an RFQ"""
    __tablename__ = "rfq_responses"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    rfq_id: int = Field(foreign_key="rfq_requests.id")
    supplier_id: Optional[int] = Field(default=None)
    supplier_name: Optional[str] = Field(default=None, max_length=255)
    supplier_email: Optional[str] = Field(default=None, max_length=255)
    unit_price: float
    currency: str = Field(default="USD", max_length=10)
    lead_time_days: Optional[int] = Field(default=None)
    min_order_qty: Optional[float] = Field(default=None)
    availability: Optional[str] = Field(default="In Stock", max_length=100)
    attachment_url: Optional[str] = Field(default=None, max_length=1000)
    status: str = Field(default="Submitted", max_length=50)  # Submitted, Selected, Approved, Rejected
    valid_until: Optional[str] = Field(default=None, max_length=50)
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    submitted_at: datetime = Field(default_factory=_utcnow)

    rfq: Optional[RFQRequest] = Relationship(back_populates="responses")


# ──────────────────────────────────────────────────────
# WAREHOUSE, GOODS RECEIVING, TRANSFERS, COUNTS & SUPPLIER PAYMENTS
# ──────────────────────────────────────────────────────

class Warehouse(SQLModel, table=True):
    """Physical or logical warehouse location"""
    __tablename__ = "warehouses"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    warehouse_name: str = Field(max_length=255)
    warehouse_code: str = Field(max_length=100, index=True)
    address: Optional[str] = Field(default=None, sa_column=Column(Text))
    contact_person: Optional[str] = Field(default=None, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=50)
    email: Optional[str] = Field(default=None, max_length=255)
    status: str = Field(default="Active", max_length=50)  # Active, Inactive
    is_default: bool = Field(default=False)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class WarehouseStock(SQLModel, table=True):
    """Per-warehouse inventory stock level"""
    __tablename__ = "warehouse_stocks"
    __table_args__ = (UniqueConstraint("tenant_id", "warehouse_id", "item_id", name="uq_warehouse_item_stock"),)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    warehouse_id: int = Field(foreign_key="warehouses.id", index=True)
    item_id: int = Field(foreign_key="inventory_items.id", index=True)
    quantity: float = Field(default=0.0)
    reserved_qty: float = Field(default=0.0)
    damaged_qty: float = Field(default=0.0)
    updated_at: datetime = Field(default_factory=_utcnow)


class GoodsReceipt(SQLModel, table=True):
    """Goods receiving against a purchase order"""
    __tablename__ = "goods_receipts"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    receipt_number: str = Field(max_length=100, index=True)
    purchase_order_id: int = Field(foreign_key="purchase_orders.id", index=True)
    supplier_id: Optional[int] = Field(default=None, index=True)
    warehouse_id: Optional[int] = Field(default=None, index=True)
    items: Optional[List[dict]] = Field(default_factory=list, sa_column=Column(JSON))
    status: str = Field(default="Completed", max_length=50)  # Completed, Partial, Discrepancy
    received_by: Optional[int] = Field(default=None, foreign_key="users.id")
    received_by_name: Optional[str] = Field(default=None, max_length=200)
    received_at: datetime = Field(default_factory=_utcnow)
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    idempotency_key: Optional[str] = Field(default=None, max_length=120, index=True)


class StockTransfer(SQLModel, table=True):
    """Inter-warehouse stock transfer"""
    __tablename__ = "stock_transfers"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    transfer_number: str = Field(max_length=100, index=True)
    source_warehouse_id: int = Field(foreign_key="warehouses.id", index=True)
    destination_warehouse_id: int = Field(foreign_key="warehouses.id", index=True)
    items: Optional[List[dict]] = Field(default_factory=list, sa_column=Column(JSON))
    status: str = Field(default="Draft", max_length=50)  # Draft, Pending Approval, Approved, Dispatched, Partially Received, Completed, Cancelled
    requested_by: Optional[int] = Field(default=None, foreign_key="users.id")
    approved_by: Optional[int] = Field(default=None, foreign_key="users.id")
    dispatched_at: Optional[datetime] = Field(default=None)
    received_at: Optional[datetime] = Field(default=None)
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class StockCount(SQLModel, table=True):
    """Physical inventory stock count & discrepancy audit"""
    __tablename__ = "stock_counts"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    count_number: str = Field(max_length=100, index=True)
    warehouse_id: Optional[int] = Field(default=None, index=True)
    status: str = Field(default="Draft", max_length=50)  # Draft, Submitted, Approved, Rejected
    items: Optional[List[dict]] = Field(default_factory=list, sa_column=Column(JSON))
    counted_by: Optional[int] = Field(default=None, foreign_key="users.id")
    approved_by: Optional[int] = Field(default=None, foreign_key="users.id")
    submitted_at: Optional[datetime] = Field(default=None)
    approved_at: Optional[datetime] = Field(default=None)
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    created_at: datetime = Field(default_factory=_utcnow)


class SupplierPayment(SQLModel, table=True):
    """Supplier payment ledger"""
    __tablename__ = "supplier_payments"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    payment_number: Optional[str] = Field(default=None, max_length=100, index=True)
    supplier_id: Optional[int] = Field(default=None, index=True)
    supplier_user_id: Optional[int] = Field(default=None, index=True)
    supplier_name: Optional[str] = Field(default=None, max_length=255)
    supplier_email: Optional[str] = Field(default=None, max_length=255)
    purchase_order_id: Optional[int] = Field(default=None, foreign_key="purchase_orders.id", index=True)
    amount: float = Field(default=0.0)
    currency: str = Field(default="USD", max_length=10)
    payment_method: str = Field(default="Bank Transfer", max_length=100)
    transaction_reference: Optional[str] = Field(default=None, max_length=200)
    payment_date: Optional[str] = Field(default=None, max_length=50)
    status: str = Field(default="Completed", max_length=50)  # Completed, Pending, Voided
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    created_by: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=_utcnow)


# ──────────────────────────────────────────────────────
# API KEYS
# ──────────────────────────────────────────────────────

class APIKey(SQLModel, table=True):
    """API keys for external integrations"""
    __tablename__ = "api_keys"
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    name: str = Field(max_length=255)          # friendly label
    key_hash: str = Field(max_length=128, index=True)   # SHA-256 hash of the actual key
    key_prefix: str = Field(max_length=12)     # first 8 chars shown in UI e.g. "sk_live_ab"
    scopes: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    created_by: Optional[int] = Field(default=None, foreign_key="users.id")
    last_used_at: Optional[datetime] = Field(default=None)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=_utcnow)



class ContactLeadLink(SQLModel, table=True):
    __tablename__ = "contact_lead_links"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    
    id: Optional[int] = Field(default=None, primary_key=True)
    contact_id: int = Field(foreign_key="contacts.id", index=True)
    lead_id: int = Field(foreign_key="leads.id", index=True)
    role_at_company: Optional[str] = Field(default=None, max_length=100)
    is_primary: bool = Field(default=False)
    created_at: datetime = Field(default_factory=_utcnow)


class ContactClientLink(SQLModel, table=True):
    __tablename__ = "contact_client_links"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    
    id: Optional[int] = Field(default=None, primary_key=True)
    contact_id: int = Field(foreign_key="contacts.id", index=True)
    client_id: int = Field(foreign_key="client_profiles.id", index=True)
    role_at_company: Optional[str] = Field(default=None, max_length=100)
    is_primary: bool = Field(default=False)
    created_at: datetime = Field(default_factory=_utcnow)


def get_session():

    """
    Dependency to get database session
    """
    with Session(engine) as session:
        yield session


if __name__ == "__main__":
    print("Creating database tables...")
    create_db_and_tables()
    print("Database tables created successfully!")



class APIUsageLog(SQLModel, table=True):
    __tablename__ = "api_usage_logs"
    id: Optional[int] = Field(default=None, primary_key=True)
    method: str = Field(max_length=10)
    path: str = Field(max_length=255)
    status_code: int
    response_time_ms: float
    ip_address: Optional[str] = Field(default=None, max_length=50)
    user_agent: Optional[str] = Field(default=None, max_length=255)
    created_at: datetime = Field(default_factory=_utcnow, index=True)



class TaskSheetEntry(SQLModel, table=True):
    """Daily work log entries for sales and delivery team members."""
    __tablename__ = "task_sheet_entries"
    proof_of_work: Optional[str] = Field(default=None, sa_column=Column(Text))
    expected_date: Optional[str] = Field(default=None, max_length=50)
    outreaches_count: int = Field(default=0)
    positives_count: int = Field(default=0)
    negatives_count: int = Field(default=0)
    followups_scheduled: int = Field(default=0)
    meetings_scheduled: int = Field(default=0)
    key_focus: Optional[str] = Field(default=None, sa_column=Column(Text))
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    work_date: str = Field(index=True)
    area: str = Field(default="General", max_length=100)
    project_id: Optional[int] = Field(default=None, foreign_key="projects.id")
    ticket_id: Optional[int] = Field(default=None, foreign_key="project_tickets.id")
    summary: str = Field(sa_column=Column(Text))
    status: str = Field(default="Done", max_length=50)
    time_spent_minutes: Optional[int] = Field(default=None)
    blocker: Optional[str] = Field(default=None, sa_column=Column(Text))
    follow_up_date: Optional[str] = Field(default=None, index=True)
    completion_date: Optional[str] = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class SalesDailyReport(SQLModel, table=True):
    """CRM-sourced daily sales activity report submitted for manager review."""
    __tablename__ = "sales_daily_reports"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True)
    work_date: str = Field(index=True, max_length=10)
    summary: str = Field(sa_column=Column(Text))
    metrics: dict = Field(default_factory=dict, sa_column=Column(JSON))
    details: dict = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


# ──────────────────────────────────────────────────────
# AI VOICE AGENT: TTS pitches, outbound AI calls, follow-ups, knowledge base
# ──────────────────────────────────────────────────────

class VoicePitch(SQLModel, table=True):
    """A sales pitch converted to speech with a chosen voice/accent."""
    __tablename__ = "voice_pitches"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    title: str = Field(max_length=500)
    entity_type: Optional[str] = Field(default=None, max_length=50)  # client, lead, contact
    entity_id: Optional[int] = Field(default=None)
    entity_name: Optional[str] = Field(default=None, max_length=255)
    pitch_text: str = Field(sa_column=Column(Text))
    language: str = Field(default="en", max_length=20)
    voice: str = Field(default="nova", max_length=50)
    accent: str = Field(default="american", max_length=50)
    style: str = Field(default="friendly", max_length=50)
    speed: float = Field(default=1.0)
    audio_url: Optional[str] = Field(default=None, max_length=500)
    version: int = Field(default=1)
    created_by: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class AICall(SQLModel, table=True):
    """An outbound Twilio call driven by the AI voice agent (with optional human takeover)."""
    __tablename__ = "ai_calls"
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id", index=True)
    follow_up_needed: bool = Field(default=False, sa_column_kwargs={"server_default": text("FALSE")})
    follow_up_at: Optional[datetime] = Field(default=None, index=True)
    follow_up_reason: Optional[str] = Field(default=None, sa_column=Column(Text))
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    pitch_id: Optional[int] = Field(default=None, foreign_key="voice_pitches.id")
    entity_type: Optional[str] = Field(default=None, max_length=50)
    entity_id: Optional[int] = Field(default=None)
    entity_name: Optional[str] = Field(default=None, max_length=255)
    to_number: str = Field(max_length=50)
    from_number: Optional[str] = Field(default=None, max_length=50)
    twilio_call_sid: Optional[str] = Field(default=None, max_length=100, index=True)
    # queued, initiated, ringing, in-progress, completed, failed, busy, no-answer, canceled
    status: str = Field(default="queued", max_length=50)
    # ai = AI talks; agent_typed = agent types, AI voice speaks; agent_phone = agent bridged by phone
    mode: str = Field(default="ai", max_length=30)
    language: str = Field(default="en", max_length=20)
    voice: str = Field(default="nova", max_length=50)
    accent: str = Field(default="american", max_length=50)
    style: str = Field(default="friendly", max_length=50)
    # speaking speed copied from the pitch so every live line of the call (pitch, replies,
    # filler) is synthesized with the same voice/accent/style/speed settings
    speed: Optional[float] = Field(default=None)
    agent_phone: Optional[str] = Field(default=None, max_length=50)
    webhook_token: str = Field(default_factory=lambda: uuid.uuid4().hex, max_length=64)
    transcript: Optional[list] = Field(default_factory=list, sa_column=Column(JSON))
    # conversation state: stage, doubts, objections, adaptation, silence_count ...
    context: Optional[dict] = Field(default_factory=dict, sa_column=Column(JSON))
    current_intent: Optional[str] = Field(default=None, max_length=100)
    sentiment: Optional[str] = Field(default=None, max_length=50)
    interest_score: Optional[int] = Field(default=None)
    pending_agent_message: Optional[str] = Field(default=None, sa_column=Column(Text))
    summary: Optional[str] = Field(default=None, sa_column=Column(Text))
    # Short, deterministic note surfaced in the AI Calls list (Not interested / meeting / blank).
    important_notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    outcome: Optional[str] = Field(default=None, max_length=100)
    next_steps: Optional[str] = Field(default=None, sa_column=Column(Text))
    recording_url: Optional[str] = Field(default=None, max_length=1000)
    duration_seconds: Optional[int] = Field(default=None)
    error: Optional[str] = Field(default=None, sa_column=Column(Text))
    # CRM call-log style follow-up fields, editable from the AI Calls detail form.
    assigned_to: Optional[str] = Field(default=None, max_length=255)
    followup_needed: bool = Field(default=False)
    followup_date: Optional[str] = Field(default=None, max_length=50)
    call_log_id: Optional[int] = Field(default=None, foreign_key="call_logs.id")
    started_by: Optional[int] = Field(default=None, foreign_key="users.id")
    answered_at: Optional[datetime] = Field(default=None)
    ended_at: Optional[datetime] = Field(default=None)
    # Set exactly once by _finalize_call (conditional claim) so a call is summarized/logged only once.
    finalized_at: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class CallQuestion(SQLModel, table=True):
    """Client doubts / objections / questions detected during AI calls; unresolved ones need follow-up."""
    __tablename__ = "call_questions"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    call_id: Optional[int] = Field(default=None, foreign_key="ai_calls.id", index=True)
    entity_type: Optional[str] = Field(default=None, max_length=50)
    entity_id: Optional[int] = Field(default=None)
    entity_name: Optional[str] = Field(default=None, max_length=255)
    question: str = Field(sa_column=Column(Text))
    category: str = Field(default="question", max_length=50)  # question, doubt, objection, info_request
    ai_answer: Optional[str] = Field(default=None, sa_column=Column(Text))
    status: str = Field(default="open", max_length=30)  # answered, open, escalated, resolved
    escalation_reason: Optional[str] = Field(default=None, sa_column=Column(Text))
    resolution: Optional[str] = Field(default=None, sa_column=Column(Text))
    assigned_to: Optional[int] = Field(default=None, foreign_key="users.id")
    follow_up_date: Optional[str] = Field(default=None, max_length=50)
    created_at: datetime = Field(default_factory=_utcnow)
    resolved_at: Optional[datetime] = Field(default=None)


class CallKnowledge(SQLModel, table=True):
    """FAQ / objection handling / product info used by the AI voice agent to answer clients."""
    __tablename__ = "call_knowledge"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    kind: str = Field(default="faq", max_length=30)  # faq, objection, product
    title: str = Field(sa_column=Column(Text))  # question / objection / product name
    answer: str = Field(sa_column=Column(Text))
    tags: Optional[List[str]] = Field(default_factory=list, sa_column=Column(JSON))
    is_active: bool = Field(default=True)
    usage_count: int = Field(default=0)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class DeletedRecord(SQLModel, table=True):
    """Stores full metadata and snapshots of deleted records (salespersons, leads, clients, contacts, etc.)
    with offboarding and fair lead transfer audit trails, supporting recovery/restore.
    """
    __tablename__ = "deleted_records"
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    record_type: str = Field(index=True)  # "salesperson", "user", "lead", "client", "contact"
    record_id: int = Field(index=True)
    record_name: str = Field(max_length=255)
    details: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    deleted_by_id: Optional[int] = Field(default=None, foreign_key="users.id")
    deleted_by_name: Optional[str] = Field(default=None, max_length=255)
    deleted_at: datetime = Field(default_factory=_utcnow, index=True)
    is_restored: bool = Field(default=False, index=True)
    restored_at: Optional[datetime] = Field(default=None)
    restored_by_id: Optional[int] = Field(default=None)
    transfer_summary: Optional[dict] = Field(default=None, sa_column=Column(JSON))


class BlogPost(SQLModel, table=True):
    """Public blogs, tutorials, product updates, and growth guides.
    Publicly viewable by anyone. Creation and editing is restricted to SuperAdmin and Admin.
    """
    __tablename__ = "blog_posts"

    id: Optional[int] = Field(default=None, primary_key=True)
    title: str = Field(max_length=300, index=True)
    slug: str = Field(max_length=350, unique=True, index=True)
    summary: Optional[str] = Field(default=None, sa_column=Column(Text))
    content: str = Field(sa_column=Column(Text))
    cover_image: Optional[str] = Field(default=None, max_length=1000)
    category: str = Field(default="CRM Guide", max_length=100, index=True)
    tags: Optional[str] = Field(default=None, max_length=500)
    author_id: Optional[int] = Field(default=None, foreign_key="users.id")
    author_name: str = Field(default="SerpHawk Team", max_length=200)
    author_role: str = Field(default="Super Admin", max_length=100)
    author_avatar: Optional[str] = Field(default=None, max_length=500)
    is_published: bool = Field(default=True, index=True)
    read_time_minutes: int = Field(default=4)
    views_count: int = Field(default=0)
    created_at: datetime = Field(default_factory=_utcnow, index=True)
    updated_at: datetime = Field(default_factory=_utcnow)
    tenant_id: Optional[int] = Field(default=1)


class CallReminder(SQLModel, table=True):
    """Scheduled AI calling reminders (e.g. 15 minutes before B2B meetings, B2C institute demos,
    webinars, walk-ins, scheduled calls, or manual calling reminders).
    """
    __tablename__ = "call_reminders"
    tenant_id: Optional[int] = Field(default=None, foreign_key="tenants.id", index=True)
    id: Optional[int] = Field(default=None, primary_key=True)
    # "meeting" | "demo_session" | "webinar" | "walk_in" | "scheduled_call" | "manual"
    source_type: str = Field(default="manual", max_length=50, index=True)
    source_id: Optional[int] = Field(default=None, index=True)
    entity_type: str = Field(default="lead", max_length=30)  # "lead" | "client" | "contact"
    entity_id: Optional[int] = Field(default=None, index=True)
    lead_id: Optional[int] = Field(default=None, foreign_key="leads.id", index=True)
    title: str = Field(max_length=500)
    event_at: Optional[datetime] = Field(default=None, index=True)
    remind_at: datetime = Field(index=True)
    offset_minutes: int = Field(default=15)
    auto_call: bool = Field(default=True)
    to_number: Optional[str] = Field(default=None, max_length=50)
    meeting_url: Optional[str] = Field(default=None, max_length=1000)
    location: Optional[str] = Field(default=None, max_length=500)
    notes: Optional[str] = Field(default=None, sa_column=Column(Text))
    # "pending" | "processing" | "completed" | "skipped" | "failed" | "cancelled"
    status: str = Field(default="pending", max_length=30, index=True)
    ai_call_id: Optional[int] = Field(default=None, foreign_key="ai_calls.id")
    notified_at: Optional[datetime] = Field(default=None)
    called_at: Optional[datetime] = Field(default=None)
    error: Optional[str] = Field(default=None, sa_column=Column(Text))
    created_by: Optional[int] = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


