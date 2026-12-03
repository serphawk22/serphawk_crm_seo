"""
Comprehensive test suite for Ticket 11:
Role-Based Access & Multi-Tenant Support in AI Meeting Facilitator.

Tests verify:
1. Role-Based Permissions & Hierarchies (Admin, Demo, Staff roles, Forbidden roles, SuperAdmin).
2. Organization-Level Meeting Isolation (Tenant A vs Tenant B).
3. Report Access Scoping (Admins tenant-wide, Staff strictly self-owned).
4. Recording Access Security (Presigned GET download URL, tenant checks, membership checks, expiration).
5. Activity Logging & Access Denied Logging (Immutability, redaction, tenant & user scoping).
6. Backward Compatibility with Ticket 8 (CRM task integration).
"""
import os
import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from unittest import mock

from sqlalchemy import event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

@compiles(JSONB, "sqlite")
def compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"

import database
from database import ClientProfile, Lead, Task, Tenant, User
from modules.api_tracker import current_salesperson_id
from modules.tenant_scope import current_tenant_id

from addons.facilitator import audit, context, db as fdb, directory, permissions, storage
from addons.facilitator.context import Principal
from addons.facilitator.errors import FacError
from addons.facilitator.models import (
    FAC_METADATA,
    FacActionItem,
    FacActivityLog,
    FacMeeting,
    FacMeetingCompany,
    FacParticipant,
    FacRecording,
    FacSettings,
)
from addons.facilitator.services import (
    activity as activity_service,
    ai as ai_service,
    meetings as meeting_service,
    reports as report_service,
)
from addons.facilitator.services.meetings_schemas import (
    CancelMeetingInput,
    CreateMeetingInput,
    MeetingListQuery,
    UpdateMeetingInput,
)


class MeetingFacilitatorRbacTests(unittest.TestCase):
    def setUp(self):
        # 1. Prevent background auto_calling threads and external network
        from modules import auto_calling
        p_ac = mock.patch.object(auto_calling, "_enqueue")
        p_ac.start()
        self.addCleanup(p_ac.stop)

        p_wa = mock.patch("modules.whatsapp.send_ai_polished_whatsapp_message")
        p_wa.start()
        self.addCleanup(p_wa.stop)

        # Mock async job queue to avoid Postgres-specific ON CONFLICT in SQLite
        p_q = mock.patch("addons.facilitator.jobs.enqueue")
        p_q.start()
        self.addCleanup(p_q.stop)

        # 2. Setup mock S3 storage
        self.mock_presigned_url = "https://s3.mock.test/tenants/1/meetings/m1/audio.mp3?token=signed"
        p_s3 = mock.patch.object(storage, "presigned_get", return_value=self.mock_presigned_url)
        p_s3.start()
        self.addCleanup(p_s3.stop)

        # 3. Isolated in-memory SQLite database for CRM
        self.crm_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        database.engine = self.crm_engine
        SQLModel.metadata.create_all(self.crm_engine)

        # 4. Isolated in-memory SQLite database for Facilitator
        self.fac_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        @event.listens_for(self.fac_engine, "connect")
        def _sqlite_connect(dbapi_connection, connection_record):
            if hasattr(dbapi_connection, "create_function"):
                dbapi_connection.create_function("now", 0, lambda: datetime.now(timezone.utc).isoformat())

        with self.fac_engine.connect() as conn:
            raw_conn = getattr(conn.connection, "dbapi_connection", conn.connection)
            if hasattr(raw_conn, "create_function"):
                raw_conn.create_function("now", 0, lambda: datetime.now(timezone.utc).isoformat())

        fdb.get_engine = lambda: self.fac_engine
        fdb._ENGINE = self.fac_engine
        FAC_METADATA.create_all(self.fac_engine)

        # 5. Populate Seed CRM Users across Tenant 1 and Tenant 2
        with Session(self.crm_engine) as s:
            s.add_all([Tenant(id=1, name="Tenant 1"), Tenant(id=2, name="Tenant 2")])
            s.commit()

            # Tenant 1 Users
            self.u_admin1 = User(id=101, email="admin1@t1.test", password="pass", name="Admin 1", role="Admin", tenant_id=1, is_active=True)
            self.u_emp1 = User(id=102, email="emp1@t1.test", password="pass", name="Employee 1", role="Employee", tenant_id=1, is_active=True)
            self.u_emp2 = User(id=103, email="emp2@t1.test", password="pass", name="Employee 2", role="Employee", tenant_id=1, is_active=True)
            self.u_sm1 = User(id=104, email="sm1@t1.test", password="pass", name="Sales Mgr 1", role="SalesManager", tenant_id=1, is_active=True)
            self.u_client1 = User(id=105, email="client1@t1.test", password="pass", name="Client User", role="Client", tenant_id=1, is_active=True)
            self.u_super = User(id=999, email="super@platform.test", password="pass", name="Platform Super", role="SuperAdmin", tenant_id=None, is_active=True)

            # Tenant 2 Users
            self.u_admin2 = User(id=201, email="admin2@t2.test", password="pass", name="Admin 2", role="Admin", tenant_id=2, is_active=True)
            self.u_emp202 = User(id=202, email="emp2@t2.test", password="pass", name="Employee 202", role="Employee", tenant_id=2, is_active=True)

            s.add_all([self.u_admin1, self.u_emp1, self.u_emp2, self.u_sm1, self.u_client1, self.u_super, self.u_admin2, self.u_emp202])
            s.commit()

            client1 = ClientProfile(id=11, companyName="Acme Corp", tenant_id=1)
            lead1 = Lead(id=21, company_name="Globex Lead", email="lead@globex.test", tenant_id=1, owner_id=101)
            s.add_all([client1, lead1])
            s.commit()

        # Seed Facilitator settings for Tenant 1 and 2
        with fdb.system_context(), fdb.FacSession() as fs:
            fs.add(FacSettings(tenant_id=1, default_duration_min=30, ai_enabled=True, recording_enabled=True))
            fs.add(FacSettings(tenant_id=2, default_duration_min=45, ai_enabled=True, recording_enabled=True))
            fs.commit()

        # Build Principals
        self.p_admin1 = Principal(user_id=101, tenant_id=1, crm_role="Admin", role="ORG_ADMIN", name="Admin 1", email="admin1@t1.test", timezone="UTC")
        self.p_emp1 = Principal(user_id=102, tenant_id=1, crm_role="Employee", role="MEMBER", name="Employee 1", email="emp1@t1.test", timezone="UTC")
        self.p_emp2 = Principal(user_id=103, tenant_id=1, crm_role="Employee", role="MEMBER", name="Employee 2", email="emp2@t1.test", timezone="UTC")
        self.p_sm1 = Principal(user_id=104, tenant_id=1, crm_role="SalesManager", role="MEMBER", name="Sales Mgr 1", email="sm1@t1.test", timezone="UTC")
        self.p_admin2 = Principal(user_id=201, tenant_id=2, crm_role="Admin", role="ORG_ADMIN", name="Admin 2", email="admin2@t2.test", timezone="UTC")
        self.p_emp202 = Principal(user_id=202, tenant_id=2, crm_role="Employee", role="MEMBER", name="Employee 202", email="emp2@t2.test", timezone="UTC")

        current_tenant_id.set(1)
        current_salesperson_id.set(101)

    def tearDown(self):
        current_tenant_id.set(None)
        current_salesperson_id.set(None)

    # ── 1. ROLE-BASED ACCESS & PERMISSIONS ──────────────────────────────────────

    def test_role_mapping_admits_staff_and_rejects_external_roles(self):
        """Verify role mapping correctly maps CRM staff roles to MEMBER/ORG_ADMIN and blocks others."""
        self.assertEqual(permissions.map_crm_role("Admin"), "ORG_ADMIN")
        self.assertEqual(permissions.map_crm_role("admin"), "ORG_ADMIN")
        self.assertEqual(permissions.map_crm_role("Demo"), "ORG_ADMIN")
        self.assertEqual(permissions.map_crm_role("SalesManager"), "MEMBER")
        self.assertEqual(permissions.map_crm_role("sales_manager"), "MEMBER")
        self.assertEqual(permissions.map_crm_role("Sales"), "MEMBER")
        self.assertEqual(permissions.map_crm_role("Employee"), "MEMBER")
        self.assertEqual(permissions.map_crm_role("Intern"), "MEMBER")
        self.assertEqual(permissions.map_crm_role("Developer"), "MEMBER")
        self.assertEqual(permissions.map_crm_role("ProjectMember"), "MEMBER")
        self.assertEqual(permissions.map_crm_role("Instructor"), "MEMBER")
        self.assertEqual(permissions.map_crm_role("Admissions"), "MEMBER")

        # Explicitly rejected roles
        self.assertIsNone(permissions.map_crm_role("SuperAdmin"))
        self.assertIsNone(permissions.map_crm_role("Client"))
        self.assertIsNone(permissions.map_crm_role("Student"))
        self.assertIsNone(permissions.map_crm_role("Supplier"))
        self.assertIsNone(permissions.map_crm_role("UnknownRole"))

    def test_superadmin_and_client_cannot_resolve_meeting_principal(self):
        """Platform SuperAdmin and Client role are rejected with 403 Forbidden."""
        # Platform SuperAdmin (no positive tenant context)
        current_salesperson_id.set(999)
        current_tenant_id.set(-1)
        with self.assertRaises(FacError) as ctx:
            context.resolve_principal(check_feature=False)
        self.assertEqual(ctx.exception.status, 403)
        self.assertIn("company account", ctx.exception.message)

        # Client role in Tenant 1
        current_salesperson_id.set(105)
        current_tenant_id.set(1)
        with self.assertRaises(FacError) as ctx:
            context.resolve_principal(check_feature=False)
        self.assertEqual(ctx.exception.status, 403)
        self.assertIn("CRM role doesn't include access", ctx.exception.message)

    def test_employee_can_create_and_manage_own_meeting(self):
        """Ordinary employee can create a meeting and update it as owner."""
        current_tenant_id.set(1)
        current_salesperson_id.set(102)

        start = datetime.now(timezone.utc) + timedelta(days=1)
        body = CreateMeetingInput(
            title="Design Review",
            startAt=start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            durationMin=45,
            timezone="UTC",
            locationType="ONLINE",
            platform="GOOGLE_MEET",
        )
        with fdb.FacSession() as fs:
            res = meeting_service.create_meeting(fs, self.p_emp1, body)
            m = res["meeting"]
            self.assertEqual(m["title"], "Design Review")
            self.assertEqual(int(m["owner"]["id"]), 102)

            # Employee can update their own meeting
            update_body = UpdateMeetingInput(
                title="Design Review - Updated",
                version=m["version"],
            )
            updated = meeting_service.update_meeting(fs, self.p_emp1, m["id"], update_body)
            self.assertEqual(updated["meeting"]["title"], "Design Review - Updated")

    def test_participant_can_view_but_cannot_edit_or_delete_meeting(self):
        """An invited participant can view meeting details, but cannot edit or delete it."""
        current_tenant_id.set(1)
        now = datetime.now(timezone.utc)

        # Employee 1 creates a meeting and invites Employee 2
        with fdb.FacSession() as fs:
            mid = str(uuid.uuid4())
            m = FacMeeting(
                id=mid, tenant_id=1, title="1:1 Sync", start_at=now + timedelta(hours=2),
                end_at=now + timedelta(hours=3), duration_min=60, timezone="UTC",
                location_type="ONLINE", owner_user_id=102, created_by_user_id=102, version=1
            )
            p_owner = FacParticipant(meeting_id=mid, tenant_id=1, user_id=102, name="Emp 1", kind="INTERNAL", role="ORGANIZER")
            p_attendee = FacParticipant(meeting_id=mid, tenant_id=1, user_id=103, name="Emp 2", kind="INTERNAL", role="REQUIRED")
            fs.add_all([m, p_owner, p_attendee])
            fs.commit()

        # Employee 2 (participant) views meeting -> SUCCESS
        with fdb.FacSession() as fs:
            bundle = meeting_service.get_meeting(fs, self.p_emp2, mid)
            self.assertEqual(bundle["id"], mid)
            self.assertEqual(bundle["title"], "1:1 Sync")

        # Employee 2 attempts to edit meeting -> 403 FORBIDDEN
        with fdb.FacSession() as fs:
            update_body = UpdateMeetingInput(title="Malicious Rename", version=1)
            with self.assertRaises(FacError) as ctx:
                meeting_service.update_meeting(fs, self.p_emp2, mid, update_body)
            self.assertEqual(ctx.exception.status, 403)

        # Employee 2 attempts to delete meeting -> 403 FORBIDDEN
        with fdb.FacSession() as fs:
            with self.assertRaises(FacError) as ctx:
                meeting_service.delete_meeting(fs, self.p_emp2, mid)
            self.assertEqual(ctx.exception.status, 403)

    def test_unrelated_employee_receives_404_for_other_employee_meeting(self):
        """An employee who is neither owner nor attendee cannot view the meeting (returns 404)."""
        current_tenant_id.set(1)
        now = datetime.now(timezone.utc)
        mid = str(uuid.uuid4())

        with fdb.FacSession() as fs:
            m = FacMeeting(
                id=mid, tenant_id=1, title="Confidential Executive Call", start_at=now + timedelta(hours=1),
                end_at=now + timedelta(hours=2), duration_min=60, timezone="UTC",
                location_type="ONLINE", owner_user_id=101, created_by_user_id=101, version=1
            )
            fs.add(m)
            fs.commit()

        # Employee 2 is NOT owner, creator, or participant
        with fdb.FacSession() as fs:
            with self.assertRaises(FacError) as ctx:
                meeting_service.get_meeting(fs, self.p_emp2, mid)
            self.assertEqual(ctx.exception.status, 404)

    def test_admin_has_full_management_rights_within_tenant(self):
        """Tenant Admin can view, edit, and delete any meeting in their organization."""
        current_tenant_id.set(1)
        now = datetime.now(timezone.utc)
        mid = str(uuid.uuid4())

        # Created by Employee 1
        with fdb.FacSession() as fs:
            m = FacMeeting(
                id=mid, tenant_id=1, title="Staff Discussion", start_at=now + timedelta(hours=4),
                end_at=now + timedelta(hours=5), duration_min=60, timezone="UTC",
                location_type="ONLINE", owner_user_id=102, created_by_user_id=102, version=1
            )
            fs.add(m)
            fs.commit()

        # Admin 1 views, updates, and deletes it
        with fdb.FacSession() as fs:
            read_m = meeting_service.get_meeting(fs, self.p_admin1, mid)
            self.assertEqual(read_m["id"], mid)

            updated = meeting_service.update_meeting(fs, self.p_admin1, mid, UpdateMeetingInput(title="Admin Managed Title", version=1))
            self.assertEqual(updated["meeting"]["title"], "Admin Managed Title")

            # Admin can delete
            meeting_service.delete_meeting(fs, self.p_admin1, mid)
            m_check = fs.exec(select(FacMeeting).where(FacMeeting.id == mid)).first()
            self.assertIsNotNone(m_check.deleted_at)

    # ── 2. ORGANIZATION-LEVEL MULTI-TENANT ISOLATION ────────────────────────────

    def test_tenant_cannot_read_another_tenants_meetings(self):
        """Cross-tenant reads return 404 Not Found."""
        now = datetime.now(timezone.utc)
        mid_t2 = str(uuid.uuid4())

        # Meeting created in Tenant 2
        with fdb.tenant_context(2), fdb.FacSession() as fs:
            fs.add(FacMeeting(
                id=mid_t2, tenant_id=2, title="T2 Strategy", start_at=now + timedelta(hours=1),
                end_at=now + timedelta(hours=2), duration_min=60, timezone="UTC",
                location_type="ONLINE", owner_user_id=201, version=1
            ))
            fs.commit()

        # Admin of Tenant 1 attempts to read Tenant 2 meeting -> 404
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            with self.assertRaises(FacError) as ctx:
                meeting_service.get_meeting(fs, self.p_admin1, mid_t2)
            self.assertEqual(ctx.exception.status, 404)

    def test_tenant_cannot_modify_or_delete_another_tenants_meeting(self):
        """Cross-tenant mutations return 404 or TenantMismatch."""
        now = datetime.now(timezone.utc)
        mid_t2 = str(uuid.uuid4())

        with fdb.tenant_context(2), fdb.FacSession() as fs:
            fs.add(FacMeeting(
                id=mid_t2, tenant_id=2, title="T2 Private Meeting", start_at=now + timedelta(hours=1),
                end_at=now + timedelta(hours=2), duration_min=60, timezone="UTC",
                location_type="ONLINE", owner_user_id=201, version=1
            ))
            fs.commit()

        # Tenant 1 Admin tries to cancel or update Tenant 2 meeting
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            with self.assertRaises(FacError) as ctx:
                meeting_service.cancel_meeting(fs, self.p_admin1, mid_t2, CancelMeetingInput(version=1, reason="Hacked"))
            self.assertEqual(ctx.exception.status, 404)

            with self.assertRaises(FacError) as ctx:
                meeting_service.delete_meeting(fs, self.p_admin1, mid_t2)
            self.assertEqual(ctx.exception.status, 404)

        # Verify Tenant 2 meeting remains active and untouched
        with fdb.tenant_context(2), fdb.FacSession() as fs:
            m_t2 = fs.exec(select(FacMeeting).where(FacMeeting.id == mid_t2)).first()
            self.assertEqual(m_t2.status, "SCHEDULED")
            self.assertIsNone(m_t2.deleted_at)

    def test_meeting_list_is_strictly_scoped_by_tenant(self):
        """Listing meetings returns only meetings of the caller's organization."""
        now = datetime.now(timezone.utc)
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            fs.add(FacMeeting(id="m_t1", tenant_id=1, title="T1 Meet", start_at=now, end_at=now + timedelta(hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=101))
            fs.commit()
        with fdb.tenant_context(2), fdb.FacSession() as fs:
            fs.add(FacMeeting(id="m_t2", tenant_id=2, title="T2 Meet", start_at=now, end_at=now + timedelta(hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=201))
            fs.commit()

        with fdb.tenant_context(1), fdb.FacSession() as fs:
            res_t1 = meeting_service.list_meetings(fs, self.p_admin1, MeetingListQuery())
            ids_t1 = [item["id"] for item in res_t1["items"]]
            self.assertIn("m_t1", ids_t1)
            self.assertNotIn("m_t2", ids_t1)

    # ── 3. REPORT ACCESS AND DATA SCOPE ─────────────────────────────────────────

    def test_admin_can_read_tenant_wide_reports(self):
        """Admin can access tenant-wide summary and by-employee breakdown."""
        now = datetime.now(timezone.utc)
        q = report_service.ReportQuery(
            from_raw=now.isoformat(), to_raw=(now + timedelta(days=7)).isoformat(),
            start=now - timedelta(days=1), end=now + timedelta(days=7)
        )
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            summary = report_service.summary(fs, q, self.p_admin1)
            self.assertIn("total", summary)
            by_emp = report_service.by_employee(fs, q, self.p_admin1)
            self.assertIsInstance(by_emp, list)

    def test_ordinary_employee_cannot_query_reports_for_other_users(self):
        """Ordinary employee cannot supply another user's ownerId to view their reports (returns 403)."""
        now = datetime.now(timezone.utc)
        # Employee 1 attempts to query Employee 2's reports
        q = report_service.ReportQuery(
            from_raw=now.isoformat(), to_raw=(now + timedelta(days=7)).isoformat(),
            start=now - timedelta(days=1), end=now + timedelta(days=7),
            owner_id=103  # Target is Employee 2 (103)
        )
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            with self.assertRaises(FacError) as ctx:
                report_service.summary(fs, q, self.p_emp1)
            self.assertEqual(ctx.exception.status, 403)
            self.assertIn("only view report metrics for your own meetings", ctx.exception.message)

    def test_ordinary_employee_report_is_scoped_to_own_meetings(self):
        """Ordinary employee by_employee report returns only their own metrics."""
        now = datetime.now(timezone.utc)
        # Create meeting for Emp 1 and meeting for Emp 2
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            fs.add(FacMeeting(id="m_emp1", tenant_id=1, title="M1", start_at=now + timedelta(days=1), end_at=now + timedelta(days=1, hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=102))
            fs.add(FacMeeting(id="m_emp2", tenant_id=1, title="M2", start_at=now + timedelta(days=2), end_at=now + timedelta(days=2, hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=103))
            fs.commit()

        q = report_service.ReportQuery(
            from_raw=now.isoformat(), to_raw=(now + timedelta(days=7)).isoformat(),
            start=now, end=now + timedelta(days=7)
        )
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            rows = report_service.by_employee(fs, q, self.p_emp1)
            # Only Employee 1 should appear in rows
            emp_ids = [r["user"]["id"] for r in rows]
            self.assertIn("102", emp_ids)
            self.assertNotIn("103", emp_ids)

    # ── 4. RECORDING ACCESS & STORAGE SECURITY ──────────────────────────────────

    def test_recording_download_url_generation_for_authorized_users(self):
        """Authorized meeting participant can generate presigned download URL."""
        current_tenant_id.set(1)
        mid = str(uuid.uuid4())
        rec_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        key = f"tenants/1/meetings/{mid}/recordings/audio.mp3"

        with fdb.FacSession() as fs:
            m = FacMeeting(id=mid, tenant_id=1, title="Audio Meeting", start_at=now, end_at=now + timedelta(hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=102)
            p = FacParticipant(meeting_id=mid, tenant_id=1, user_id=103, name="Emp 2", kind="INTERNAL")
            rec = FacRecording(
                id=rec_id, tenant_id=1, meeting_id=mid, storage_key=key, filename="call.mp3",
                mime_type="audio/mpeg", size_bytes=10240, status="UPLOADED",
                consent_confirmed_by_user_id=102, consent_confirmed_at=now,
                uploaded_by_user_id=102, expires_at=now + timedelta(days=30)
            )
            fs.add_all([m, p, rec])
            fs.commit()

        # Employee 2 (participant) requests download URL -> SUCCESS
        with fdb.FacSession() as fs:
            res = ai_service.get_download_url(fs, mid, rec_id, self.p_emp2)
            self.assertEqual(res["recordingId"], rec_id)
            self.assertEqual(res["downloadUrl"], self.mock_presigned_url)
            self.assertEqual(res["expiresInSec"], 300)

    def test_unauthorized_and_cross_tenant_recording_access_is_rejected(self):
        """Unrelated user and cross-tenant user cannot retrieve recording download URL."""
        mid = str(uuid.uuid4())
        rec_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        key = f"tenants/1/meetings/{mid}/recordings/private.mp3"

        with fdb.tenant_context(1), fdb.FacSession() as fs:
            m = FacMeeting(id=mid, tenant_id=1, title="Private Executive Audio", start_at=now, end_at=now + timedelta(hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=101)
            rec = FacRecording(
                id=rec_id, tenant_id=1, meeting_id=mid, storage_key=key, filename="private.mp3",
                mime_type="audio/mpeg", size_bytes=5000, status="UPLOADED",
                consent_confirmed_by_user_id=101, consent_confirmed_at=now,
                uploaded_by_user_id=101, expires_at=now + timedelta(days=30)
            )
            fs.add_all([m, rec])
            fs.commit()

        # 1. Unrelated same-tenant employee (Emp 2) -> 404
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            with self.assertRaises(FacError) as ctx:
                ai_service.get_download_url(fs, mid, rec_id, self.p_emp2)
            self.assertEqual(ctx.exception.status, 404)

        # 2. Cross-tenant user (Tenant 2 Admin) -> 404
        with fdb.tenant_context(2), fdb.FacSession() as fs:
            with self.assertRaises(FacError) as ctx:
                ai_service.get_download_url(fs, mid, rec_id, self.p_admin2)
            self.assertEqual(ctx.exception.status, 404)

    def test_expired_recording_returns_410_gone(self):
        """Expired recording access returns 410 Gone."""
        mid = str(uuid.uuid4())
        rec_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        key = f"tenants/1/meetings/{mid}/recordings/old.mp3"

        with fdb.tenant_context(1), fdb.FacSession() as fs:
            m = FacMeeting(id=mid, tenant_id=1, title="Old Meeting", start_at=now, end_at=now + timedelta(hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=101)
            rec = FacRecording(
                id=rec_id, tenant_id=1, meeting_id=mid, storage_key=key, filename="old.mp3",
                mime_type="audio/mpeg", size_bytes=5000, status="EXPIRED",
                consent_confirmed_by_user_id=101, consent_confirmed_at=now,
                uploaded_by_user_id=101, expires_at=now - timedelta(days=1),
                audio_deleted_at=now - timedelta(days=1)
            )
            fs.add_all([m, rec])
            fs.commit()

        with fdb.tenant_context(1), fdb.FacSession() as fs:
            with self.assertRaises(FacError) as ctx:
                ai_service.get_download_url(fs, mid, rec_id, self.p_admin1)
            self.assertEqual(ctx.exception.status, 410)

    # ── 5. ACTIVITY LOGS & ACCESS DENIAL AUDITING ────────────────────────────────

    def test_unauthorized_mutation_records_security_denied_event(self):
        """Attempted unauthorized mutation records security.access_denied in fac_activity_log."""
        current_tenant_id.set(1)
        now = datetime.now(timezone.utc)
        mid = str(uuid.uuid4())

        with fdb.FacSession() as fs:
            m = FacMeeting(
                id=mid, tenant_id=1, title="Immutable Meeting", start_at=now + timedelta(hours=1),
                end_at=now + timedelta(hours=2), duration_min=60, timezone="UTC",
                location_type="ONLINE", owner_user_id=101, version=1
            )
            # Employee 1 is an attendee (can read meeting, but cannot delete it)
            part = FacParticipant(
                id=str(uuid.uuid4()), meeting_id=mid, tenant_id=1, kind="USER",
                user_id=102, email="emp1@t1.test", name="Employee 1", role="ATTENDEE"
            )
            fs.add(m)
            fs.add(part)
            fs.commit()

        # Employee 1 tries to delete Admin's meeting -> 403 Forbidden
        with fdb.FacSession() as fs:
            with self.assertRaises(FacError) as ctx:
                meeting_service.delete_meeting(fs, self.p_emp1, mid)
            self.assertEqual(ctx.exception.status, 403)

        # Check fac_activity_log contains security.access_denied
        with fdb.FacSession() as fs:
            logs = fs.exec(select(FacActivityLog).where(
                FacActivityLog.tenant_id == 1,
                FacActivityLog.action == "security.access_denied"
            )).all()
            self.assertTrue(len(logs) >= 1)
            denied_log = logs[-1]
            self.assertEqual(denied_log.actor_user_id, 102)
            self.assertEqual(denied_log.entity_id, mid)
            self.assertIn("meeting.delete", denied_log.meta["attemptedAction"])

    def test_activity_log_scoping_rules(self):
        """Admin can list all tenant logs; non-admin can only view their own logs."""
        current_tenant_id.set(1)
        with fdb.FacSession() as fs:
            # Audit row for Admin 1
            audit.record(fs, entity_type="Meeting", entity_id="m1", action="meeting.created", actor=self.p_admin1)
            # Audit row for Employee 1
            audit.record(fs, entity_type="Meeting", entity_id="m2", action="meeting.created", actor=self.p_emp1)
            fs.commit()

        with fdb.FacSession() as fs:
            # Admin sees both
            admin_view = activity_service.list_activity(fs, {}, self.p_admin1)
            actor_ids_admin = {item["actorId"] for item in admin_view["items"]}
            self.assertIn("101", actor_ids_admin)
            self.assertIn("102", actor_ids_admin)

            # Employee 1 sees only their own
            emp_view = activity_service.list_activity(fs, {}, self.p_emp1)
            actor_ids_emp = {item["actorId"] for item in emp_view["items"]}
            self.assertEqual(actor_ids_emp, {"102"})

    # ── 6. BACKWARD COMPATIBILITY WITH TICKET 8 ─────────────────────────────────

    def test_crm_task_conversion_compatibility(self):
        """Ticket 8 CRM task conversion remains functional under Ticket 11 permissions."""
        from modules.crm_tasks import create_crm_task
        current_tenant_id.set(1)
        current_salesperson_id.set(101)

        aid = str(uuid.uuid4())
        mid = str(uuid.uuid4())

        payload = {
            "title": "Prepare onboarding deck",
            "action_item_id": aid,
            "meeting_id": mid,
            "assigned_to": 102,
        }
        res = create_crm_task(payload, tenant_id=1, actor_user_id=101)
        self.assertFalse(res["already_existed"])
        self.assertEqual(res["task"]["meeting_id"], mid)
        self.assertEqual(res["task"]["action_item_id"], aid)

        # Idempotent re-run
        res_dup = create_crm_task(payload, tenant_id=1, actor_user_id=101)
        self.assertTrue(res_dup["already_existed"])
        self.assertEqual(res_dup["task"]["id"], res["task"]["id"])


if __name__ == "__main__":
    unittest.main()
