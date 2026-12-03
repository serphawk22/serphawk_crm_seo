"""
Comprehensive test suite for Ticket 9:
CRM Profile Timeline Integration with AI Meeting Facilitator.

Tests verify:
A. CRM Timeline Integration (Client and Lead timelines include meetings with correct serialization and links).
B. Preservation of Existing CRM Events (ActivityLog, SentEmail, ClientNote, etc.).
C. Multi-Tenant Isolation (Tenant A vs Tenant B client/lead and meeting isolation).
D. Role-Based Access Scoping (Admin tenant-wide, Employee self/participant scoped, SalesManager MEMBER scoping).
E. Module Entitlement (Enabled tenant sees meetings, Disabled tenant receives no meetings but preserves CRM timeline).
F. Graceful Degradation (Facilitator database failure does not break CRM timeline).
"""
import os
import unittest
import uuid
from datetime import datetime, timedelta, timezone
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
from database import ActivityLog, ClientNote, ClientProfile, Lead, SentEmail, Tenant, User
from modules.api_tracker import current_salesperson_id
from modules.tenant_scope import current_tenant_id

from addons.facilitator import db as fdb, directory
from addons.facilitator.context import Principal
from addons.facilitator.models import (
    FAC_METADATA,
    FacActionItem,
    FacAiSummary,
    FacMeeting,
    FacMeetingCompany,
    FacNote,
    FacParticipant,
    FacSettings,
)
from main import client_timeline, get_lead_timeline


class CustomerTimelineIntegrationTests(unittest.TestCase):
    def setUp(self):
        # 1. Prevent background auto_calling threads and external network
        from modules import auto_calling
        p_ac = mock.patch.object(auto_calling, "_enqueue")
        p_ac.start()
        self.addCleanup(p_ac.stop)

        p_wa = mock.patch("modules.whatsapp.send_ai_polished_whatsapp_message")
        p_wa.start()
        self.addCleanup(p_wa.stop)

        from modules import features as crm_features
        p_sa = mock.patch(
            "modules.sales_access.effective_modules",
            side_effect=lambda tid, _role="": {"facilitator": crm_features.is_enabled(tid, "facilitator")},
        )
        p_sa.start()
        self.addCleanup(p_sa.stop)

        # 2. Isolated in-memory SQLite database for CRM
        self.crm_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        database.engine = self.crm_engine
        SQLModel.metadata.create_all(self.crm_engine)

        # 3. Isolated in-memory SQLite database for Facilitator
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

        # 4. Seed CRM Data
        with Session(self.crm_engine) as s:
            s.add_all([Tenant(id=1, name="Tenant 1"), Tenant(id=2, name="Tenant 2")])
            s.commit()

            # Tenant 1 Users
            self.u_admin1 = User(id=101, email="admin1@t1.test", password="pass", name="Admin 1", role="Admin", tenant_id=1, is_active=True)
            self.u_emp1 = User(id=102, email="emp1@t1.test", password="pass", name="Employee 1", role="Employee", tenant_id=1, is_active=True)
            self.u_emp2 = User(id=103, email="emp2@t1.test", password="pass", name="Employee 2", role="Employee", tenant_id=1, is_active=True)
            self.u_sm1 = User(id=104, email="sm1@t1.test", password="pass", name="Sales Mgr 1", role="SalesManager", tenant_id=1, is_active=True)
            self.u_super = User(id=999, email="super@platform.test", password="pass", name="Platform Super", role="SuperAdmin", tenant_id=None, is_active=True)

            # Tenant 2 Users
            self.u_admin2 = User(id=201, email="admin2@t2.test", password="pass", name="Admin 2", role="Admin", tenant_id=2, is_active=True)
            self.u_emp202 = User(id=202, email="emp2@t2.test", password="pass", name="Employee 202", role="Employee", tenant_id=2, is_active=True)

            s.add_all([self.u_admin1, self.u_emp1, self.u_emp2, self.u_sm1, self.u_super, self.u_admin2, self.u_emp202])
            s.commit()

            # Seed CRM Clients and Leads
            self.client1 = ClientProfile(id=11, companyName="Acme Corp", tenant_id=1)
            self.client2 = ClientProfile(id=12, companyName="Beta LLC", tenant_id=2)
            self.lead1 = Lead(id=21, company_name="Globex Lead", email="lead@globex.test", tenant_id=1, owner_id=101)
            self.lead2 = Lead(id=22, company_name="Initech Lead", email="lead@initech.test", tenant_id=2, owner_id=201)
            s.add_all([self.client1, self.client2, self.lead1, self.lead2])
            s.commit()

            # Seed standard CRM timeline events
            now = datetime.now(timezone.utc)
            s.add(ActivityLog(id=1, tenant_id=1, clientId=11, action="Initial outreach", createdAt=now - timedelta(days=2)))
            s.add(SentEmail(id=1, tenant_id=1, client_id=11, subject="Welcome to Acme", to_email="client@acme.test", sent_at=now - timedelta(days=1)))
            s.add(ActivityLog(id=2, tenant_id=1, lead_id=21, action="Lead qualified", createdAt=now - timedelta(days=3)))
            s.add(ClientNote(id=1, tenant_id=1, lead_id=21, content="Interested in Enterprise plan", author_name="Admin 1", created_at=now - timedelta(days=1)))
            s.commit()

        # Seed Facilitator settings
        with fdb.system_context(), fdb.FacSession() as fs:
            fs.add(FacSettings(tenant_id=1, default_duration_min=30, ai_enabled=True, recording_enabled=True))
            fs.add(FacSettings(tenant_id=2, default_duration_min=45, ai_enabled=True, recording_enabled=True))
            fs.commit()

        # Seed Facilitator Meetings
        now = datetime.now(timezone.utc)
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            # Meeting 1: Owned by Emp 1, linked to Acme (Client 11)
            m1 = FacMeeting(
                id="m_client_emp1", tenant_id=1, title="Acme Project Kickoff",
                start_at=now - timedelta(hours=2), end_at=now - timedelta(hours=1),
                duration_min=60, timezone="UTC", location_type="ONLINE",
                owner_user_id=102, status="COMPLETED", outcome="Positive discussion",
            )
            fs.add(m1)
            fs.add(FacMeetingCompany(meeting_id="m_client_emp1", tenant_id=1, client_id=11))
            fs.add(FacParticipant(meeting_id="m_client_emp1", tenant_id=1, user_id=102, name="Employee 1", role="ORGANIZER", kind="INTERNAL"))
            fs.add(FacNote(meeting_id="m_client_emp1", tenant_id=1, content_text="Agreed to proceed with phase 1."))

            # Meeting 2: Owned by Emp 2, linked to Acme (Client 11), Emp 1 is NOT a participant
            m2 = FacMeeting(
                id="m_client_emp2", tenant_id=1, title="Acme Budget Review",
                start_at=now - timedelta(hours=1), end_at=now,
                duration_min=60, timezone="UTC", location_type="ONLINE",
                owner_user_id=103, status="COMPLETED", outcome="Budget approved",
            )
            fs.add(m2)
            fs.add(FacMeetingCompany(meeting_id="m_client_emp2", tenant_id=1, client_id=11))
            fs.add(FacParticipant(meeting_id="m_client_emp2", tenant_id=1, user_id=103, name="Employee 2", role="ORGANIZER", kind="INTERNAL"))

            # Meeting 3: Upcoming meeting linked to Globex Lead (Lead 21), owned by Emp 1
            m3 = FacMeeting(
                id="m_lead_emp1", tenant_id=1, title="Globex Product Demo",
                start_at=now + timedelta(days=1), end_at=now + timedelta(days=1, hours=1),
                duration_min=60, timezone="UTC", location_type="ONLINE",
                owner_user_id=102, status="SCHEDULED",
            )
            fs.add(m3)
            fs.add(FacMeetingCompany(meeting_id="m_lead_emp1", tenant_id=1, lead_id=21))
            fs.add(FacParticipant(meeting_id="m_lead_emp1", tenant_id=1, user_id=102, name="Employee 1", role="ORGANIZER", kind="INTERNAL"))
            fs.add(FacParticipant(meeting_id="m_lead_emp1", tenant_id=1, user_id=104, name="Sales Mgr 1", role="REQUIRED", kind="INTERNAL"))
            fs.commit()

        # Seed Tenant 2 Meeting: Linked to Beta LLC (Client 12)
        with fdb.tenant_context(2), fdb.FacSession() as fs:
            m_t2 = FacMeeting(
                id="m_t2_beta", tenant_id=2, title="Beta Confidential Strategy",
                start_at=now - timedelta(hours=3), end_at=now - timedelta(hours=2),
                duration_min=60, timezone="UTC", location_type="ONLINE",
                owner_user_id=202, status="COMPLETED",
            )
            fs.add(m_t2)
            fs.add(FacMeetingCompany(meeting_id="m_t2_beta", tenant_id=2, client_id=12))
            fs.add(FacParticipant(meeting_id="m_t2_beta", tenant_id=2, user_id=202, name="Employee 202", role="ORGANIZER", kind="INTERNAL"))
            fs.commit()

    def tearDown(self):
        current_tenant_id.set(None)
        current_salesperson_id.set(None)

    # ── A. CRM TIMELINE INTEGRATION ──────────────────────────────────────────

    def test_client_timeline_includes_authorized_meetings(self):
        """Tenant Admin sees all meetings linked to the client profile in the unified timeline."""
        current_tenant_id.set(1)
        current_salesperson_id.set(101)  # Admin 1
        with mock.patch("modules.features.is_enabled", return_value=True):
            with Session(self.crm_engine) as session:
                res = client_timeline(client_id=11, session=session)

        timeline = res["timeline"]
        meeting_events = [e for e in timeline if e["type"] == "meeting"]
        self.assertEqual(len(meeting_events), 2)

        # Verify fields and links
        m1_event = next(e for e in meeting_events if e["id"] == "m_client_emp1")
        self.assertEqual(m1_event["title"], "Meeting: Acme Project Kickoff")
        self.assertIn("Agreed to proceed with phase 1", m1_event["detail"])
        self.assertEqual(m1_event["link"], "/facilitator/meetings/m_client_emp1")
        self.assertEqual(m1_event["user"], "Employee 1")

        m2_event = next(e for e in meeting_events if e["id"] == "m_client_emp2")
        self.assertEqual(m2_event["title"], "Meeting: Acme Budget Review")
        self.assertEqual(m2_event["link"], "/facilitator/meetings/m_client_emp2")

    def test_lead_timeline_includes_authorized_meetings(self):
        """Lead timeline includes scheduled meeting events linked to the lead."""
        current_tenant_id.set(1)
        current_salesperson_id.set(101)  # Admin 1
        with mock.patch("modules.features.is_enabled", return_value=True):
            with Session(self.crm_engine) as session:
                res = get_lead_timeline(lead_id=21, session=session)

        timeline = res["timeline"]
        meeting_events = [e for e in timeline if e["type"] == "meeting"]
        self.assertEqual(len(meeting_events), 1)
        m3_event = meeting_events[0]
        self.assertEqual(m3_event["id"], "m_lead_emp1")
        self.assertEqual(m3_event["title"], "Meeting: Globex Product Demo")
        self.assertEqual(m3_event["link"], "/facilitator/meetings/m_lead_emp1")

    def test_existing_crm_events_preserved(self):
        """Existing CRM activities, emails, and notes remain intact in client and lead timelines."""
        current_tenant_id.set(1)
        current_salesperson_id.set(101)
        with mock.patch("modules.features.is_enabled", return_value=True):
            with Session(self.crm_engine) as session:
                client_res = client_timeline(client_id=11, session=session)
                lead_res = get_lead_timeline(lead_id=21, session=session)

        # Client timeline checks
        client_types = [e["type"] for e in client_res["timeline"]]
        self.assertIn("activity", client_types)
        self.assertIn("email", client_types)
        self.assertIn("meeting", client_types)

        # Lead timeline checks
        lead_types = [e["type"] for e in lead_res["timeline"]]
        self.assertIn("activity", lead_types)
        self.assertIn("note", lead_types)
        self.assertIn("meeting", lead_types)

    # ── B. TENANT ISOLATION ──────────────────────────────────────────────────

    def test_tenant_cross_access_prevented(self):
        """Tenant 1 user cannot access Tenant 2 client or lead timeline (404 Not Found)."""
        from fastapi import HTTPException
        current_tenant_id.set(1)
        current_salesperson_id.set(101)
        with mock.patch("modules.features.is_enabled", return_value=True):
            with Session(self.crm_engine) as session:
                with self.assertRaises(HTTPException) as ctx:
                    client_timeline(client_id=12, session=session)
                self.assertEqual(ctx.exception.status_code, 404)

                with self.assertRaises(HTTPException) as ctx:
                    get_lead_timeline(lead_id=22, session=session)
                self.assertEqual(ctx.exception.status_code, 404)

    def test_no_cross_tenant_meetings_in_timeline(self):
        """Tenant 2 meetings never appear in Tenant 1 timeline even if requested."""
        current_tenant_id.set(1)
        current_salesperson_id.set(101)
        with mock.patch("modules.features.is_enabled", return_value=True):
            with Session(self.crm_engine) as session:
                res = client_timeline(client_id=11, session=session)

        meeting_ids = [e["id"] for e in res["timeline"] if e["type"] == "meeting"]
        self.assertNotIn("m_t2_beta", meeting_ids)

    # ── C. ROLE-BASED ACCESS ─────────────────────────────────────────────────

    def test_ordinary_employee_scoped_to_permitted_meetings(self):
        """Employee 1 only sees their own meeting (m1), and NOT Employee 2's private meeting (m2)."""
        current_tenant_id.set(1)
        current_salesperson_id.set(102)  # Employee 1
        with mock.patch("modules.features.is_enabled", return_value=True):
            with Session(self.crm_engine) as session:
                res = client_timeline(client_id=11, session=session)

        meeting_ids = [e["id"] for e in res["timeline"] if e["type"] == "meeting"]
        self.assertIn("m_client_emp1", meeting_ids)
        self.assertNotIn("m_client_emp2", meeting_ids)

    def test_participant_employee_sees_meeting(self):
        """SalesManager 1 (participant in m_lead_emp1) can see the lead meeting."""
        current_tenant_id.set(1)
        current_salesperson_id.set(104)  # Sales Mgr 1 (participant)
        with mock.patch("modules.features.is_enabled", return_value=True):
            with Session(self.crm_engine) as session:
                res = get_lead_timeline(lead_id=21, session=session)

        meeting_ids = [e["id"] for e in res["timeline"] if e["type"] == "meeting"]
        self.assertIn("m_lead_emp1", meeting_ids)

    def test_sales_manager_member_scoping(self):
        """SalesManager 1 is NOT in m_client_emp1 or m_client_emp2, so sees zero client meetings."""
        current_tenant_id.set(1)
        current_salesperson_id.set(104)  # Sales Mgr 1
        with mock.patch("modules.features.is_enabled", return_value=True):
            with Session(self.crm_engine) as session:
                res = client_timeline(client_id=11, session=session)

        meeting_ids = [e["id"] for e in res["timeline"] if e["type"] == "meeting"]
        self.assertEqual(meeting_ids, [])
        # Core CRM events are still returned
        self.assertTrue(len(res["timeline"]) > 0)

    def test_superadmin_no_automatic_tenant_meeting_bypass(self):
        """SuperAdmin caller without tenant context gets no ordinary meeting leak."""
        current_tenant_id.set(None)
        current_salesperson_id.set(999)  # SuperAdmin
        with mock.patch("modules.features.is_enabled", return_value=True):
            with Session(self.crm_engine) as session:
                res = client_timeline(client_id=11, session=session)

        meeting_ids = [e["id"] for e in res["timeline"] if e["type"] == "meeting"]
        self.assertEqual(meeting_ids, [])

    # ── D. MODULE ENTITLEMENT ────────────────────────────────────────────────

    def test_disabled_module_returns_no_meetings_and_preserves_crm_events(self):
        """When facilitator feature is disabled, zero meetings appear, but core CRM events remain."""
        current_tenant_id.set(1)
        current_salesperson_id.set(101)  # Admin 1
        with mock.patch("modules.features.is_enabled", return_value=False):
            with Session(self.crm_engine) as session:
                client_res = client_timeline(client_id=11, session=session)
                lead_res = get_lead_timeline(lead_id=21, session=session)

        # Zero meetings
        self.assertEqual([e for e in client_res["timeline"] if e["type"] == "meeting"], [])
        self.assertEqual([e for e in lead_res["timeline"] if e["type"] == "meeting"], [])

        # Non-meeting CRM events still present
        self.assertTrue(len(client_res["timeline"]) >= 2)
        self.assertTrue(len(lead_res["timeline"]) >= 2)

    # ── E. GRACEFUL DEGRADATION ──────────────────────────────────────────────

    def test_facilitator_db_failure_does_not_break_crm_timeline(self):
        """If Facilitator database is down or raises, CRM timeline succeeds with core events."""
        current_tenant_id.set(1)
        current_salesperson_id.set(101)
        with mock.patch("modules.features.is_enabled", return_value=True), \
             mock.patch("addons.facilitator.services.reports_timeline.timeline", side_effect=RuntimeError("DB unreachable")):
            with Session(self.crm_engine) as session:
                res = client_timeline(client_id=11, session=session)

        self.assertEqual([e for e in res["timeline"] if e["type"] == "meeting"], [])
        self.assertTrue(len(res["timeline"]) >= 2)


if __name__ == "__main__":
    unittest.main()
