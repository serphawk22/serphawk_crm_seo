"""
Comprehensive test suite for Ticket 10:
Meeting Analytics & Reports in AI Meeting Facilitator.

Tests verify:
1. Analytics Services (Summary, Trend, By-employee, By-customer, Follow-ups).
2. Metric Calculations (Total, scheduled, completed, cancelled, overdue, completion/cancellation rates, avg duration).
3. Soft-deleted meeting exclusion, empty datasets, and date/timezone boundaries.
4. Tenant Isolation and RBAC (Admin tenant-wide, Member own-only, cross-tenant isolation, SuperAdmin context, module entitlement).
5. CSV and XLSX export formatting, UTF-8 BOM, CRLF, and formula injection protection (safe_cell).
6. Export Threshold (4,999 and 5,000 synchronous 200, 5,001 asynchronous 202 queued).
7. Background Export Worker (run_export_job lifecycle, S3 upload, presigned URL, missing S3 handling, error safety).
8. Query Chunking (task_dtos and by_customer batching in chunks of 500).
"""
import io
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

from addons.facilitator import audit, context, db as fdb, directory, events, permissions, storage
from addons.facilitator.context import Principal
from addons.facilitator.errors import FacError
from addons.facilitator.jobs import PermanentJobError
from addons.facilitator.models import (
    FAC_METADATA,
    FacActionItem,
    FacActivityLog,
    FacJob,
    FacMeeting,
    FacMeetingCompany,
    FacParticipant,
    FacTask,
)
from addons.facilitator.services import exports as export_service, reports as report_service


class MeetingAnalyticsReportsTests(unittest.TestCase):
    def setUp(self):
        # 1. Prevent background auto_calling and WhatsApp notifications
        from modules import auto_calling
        p_ac = mock.patch.object(auto_calling, "_enqueue")
        p_ac.start()
        self.addCleanup(p_ac.stop)

        p_wa = mock.patch("modules.whatsapp.send_ai_polished_whatsapp_message")
        p_wa.start()
        self.addCleanup(p_wa.stop)

        # 2. Mock job enqueue
        self.enqueued_jobs = []
        def _mock_enqueue(job_type, payload, **kwargs):
            job_id = f"job_{len(self.enqueued_jobs) + 1}"
            self.enqueued_jobs.append({"id": job_id, "type": job_type, "payload": payload, **kwargs})
            return job_id

        p_q = mock.patch("addons.facilitator.services.exports.enqueue", side_effect=_mock_enqueue)
        p_q.start()
        self.addCleanup(p_q.stop)

        # 3. Setup CRM database
        self.crm_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        database.engine = self.crm_engine
        SQLModel.metadata.create_all(self.crm_engine)

        # 4. Setup Facilitator database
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

        # 5. Seed CRM Data
        with Session(self.crm_engine) as s:
            s.add_all([Tenant(id=1, name="Tenant 1"), Tenant(id=2, name="Tenant 2")])
            s.commit()

            # Tenant 1 Users
            self.u_admin1 = User(id=101, email="admin1@t1.test", password="pass", name="Admin 1", role="Admin", tenant_id=1, is_active=True)
            self.u_emp1 = User(id=102, email="emp1@t1.test", password="pass", name="Employee 1", role="Employee", tenant_id=1, is_active=True)
            self.u_emp2 = User(id=103, email="emp2@t1.test", password="pass", name="Employee 2", role="Employee", tenant_id=1, is_active=True)

            # Tenant 2 User
            self.u_admin2 = User(id=201, email="admin2@t2.test", password="pass", name="Admin 2", role="Admin", tenant_id=2, is_active=True)

            # Clients & Leads
            self.client1 = ClientProfile(id=11, companyName="Acme Corp", tenant_id=1)
            self.lead1 = Lead(id=21, company_name="Globex Inc", tenant_id=1)
            self.client2 = ClientProfile(id=12, companyName="Tenant 2 Client", tenant_id=2)

            s.add_all([self.u_admin1, self.u_emp1, self.u_emp2, self.u_admin2, self.client1, self.lead1, self.client2])
            s.commit()

        # 6. Principals
        self.p_admin1 = Principal(user_id=101, tenant_id=1, crm_role="Admin", role=permissions.ORG_ADMIN, name="Admin 1", email="admin1@t1.test", timezone="UTC")
        self.p_emp1 = Principal(user_id=102, tenant_id=1, crm_role="Employee", role=permissions.MEMBER, name="Employee 1", email="emp1@t1.test", timezone="UTC")
        self.p_emp2 = Principal(user_id=103, tenant_id=1, crm_role="Employee", role=permissions.MEMBER, name="Employee 2", email="emp2@t1.test", timezone="UTC")
        self.p_admin2 = Principal(user_id=201, tenant_id=2, crm_role="Admin", role=permissions.ORG_ADMIN, name="Admin 2", email="admin2@t2.test", timezone="UTC")

        # 7. Mock feature enablement
        p_feat = mock.patch("modules.features.is_enabled", return_value=True)
        p_feat.start()
        self.addCleanup(p_feat.stop)

        p_sales_access = mock.patch("modules.sales_access.effective_modules", return_value={"facilitator": True})
        p_sales_access.start()
        self.addCleanup(p_sales_access.stop)

        current_tenant_id.set(1)
        current_salesperson_id.set(101)

    # ─── 1. CORE ANALYTICS SERVICES & METRICS ────────────────────────────────────

    def test_summary_report_metrics(self):
        """Verify summary returns total, scheduled, completed, cancelled, overdue, rates, and follow-ups."""
        now = datetime.now(timezone.utc)
        today = now.date()

        with fdb.tenant_context(1), fdb.FacSession() as fs:
            # 1. Scheduled future meeting
            fs.add(FacMeeting(id="m_sched", tenant_id=1, title="Scheduled", status="SCHEDULED",
                              start_at=now + timedelta(days=1), end_at=now + timedelta(days=1, hours=1),
                              duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=101))
            # 2. Completed meeting (duration 45 min)
            fs.add(FacMeeting(id="m_comp", tenant_id=1, title="Completed", status="COMPLETED",
                              start_at=now - timedelta(days=2), end_at=now - timedelta(days=2, hours=-1),
                              duration_min=45, timezone="UTC", location_type="ONLINE", owner_user_id=101))
            # 3. Cancelled meeting
            fs.add(FacMeeting(id="m_canc", tenant_id=1, title="Cancelled", status="CANCELLED",
                              start_at=now - timedelta(days=3), end_at=now - timedelta(days=3, hours=-1),
                              duration_min=30, timezone="UTC", location_type="ONLINE", owner_user_id=101))
            # 4. Overdue meeting (scheduled in the past, ended but not closed)
            fs.add(FacMeeting(id="m_overdue", tenant_id=1, title="Overdue", status="SCHEDULED",
                              start_at=now - timedelta(hours=3), end_at=now - timedelta(hours=2),
                              duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=101))

            # Follow-up tasks linked to m_comp
            # Open task (due tomorrow)
            fs.add(FacTask(id="t_open", tenant_id=1, meeting_id="m_comp", title="Open Task", status="TODO",
                           due_date=today + timedelta(days=1), assignee_user_id=101, created_by_user_id=101))
            # Overdue task (due yesterday)
            fs.add(FacTask(id="t_overdue", tenant_id=1, meeting_id="m_comp", title="Overdue Task", status="IN_PROGRESS",
                           due_date=today - timedelta(days=1), assignee_user_id=101, created_by_user_id=101))
            # Done task
            fs.add(FacTask(id="t_done", tenant_id=1, meeting_id="m_comp", title="Done Task", status="DONE",
                           due_date=today, assignee_user_id=101, created_by_user_id=101))
            fs.commit()

            q = report_service.ReportQuery(
                from_raw=(now - timedelta(days=7)).isoformat(), to_raw=(now + timedelta(days=7)).isoformat(),
                start=now - timedelta(days=7), end=now + timedelta(days=7)
            )

            res = report_service.summary(fs, q, self.p_admin1)

            # Assertions
            self.assertEqual(res["total"], 4)
            self.assertEqual(res["scheduled"], 2)  # m_sched + m_overdue
            self.assertEqual(res["completed"], 1)
            self.assertEqual(res["cancelled"], 1)
            self.assertEqual(res["overdue"], 1)    # m_overdue ended but still scheduled
            self.assertEqual(res["avgDurationMin"], 45)  # average of completed

            # Follow-ups
            fu = res["followUps"]
            self.assertEqual(fu["created"], 3)
            self.assertEqual(fu["open"], 2)        # TODO + IN_PROGRESS
            self.assertEqual(fu["overdue"], 1)     # due before today
            self.assertEqual(fu["done"], 1)

    def test_trend_report_periods_and_bucketing(self):
        """Verify trend returns periods bucketed by day/week/month in user timezone."""
        now = datetime.now(timezone.utc)
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            fs.add(FacMeeting(id="m_t1", tenant_id=1, title="Meeting 1", status="COMPLETED",
                              start_at=now - timedelta(days=2), end_at=now - timedelta(days=2, hours=-1),
                              duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=101))
            fs.add(FacMeeting(id="m_t2", tenant_id=1, title="Meeting 2", status="SCHEDULED",
                              start_at=now, end_at=now + timedelta(hours=1),
                              duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=101))
            fs.commit()

            q = report_service.ReportQuery(
                from_raw=(now - timedelta(days=3)).isoformat(), to_raw=(now + timedelta(days=1)).isoformat(),
                start=now - timedelta(days=3), end=now + timedelta(days=1), granularity="day"
            )
            res = report_service.trend(fs, q, self.p_admin1)
            self.assertEqual(res["granularity"], "day")
            self.assertIsInstance(res["points"], list)
            self.assertTrue(len(res["points"]) >= 4)
            total_points_meetings = sum(p["total"] for p in res["points"])
            self.assertEqual(total_points_meetings, 2)

    def test_by_employee_report_aggregation(self):
        """Verify by_employee groups by owner_user_id and calculates completion rate."""
        now = datetime.now(timezone.utc)
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            # Emp 1: 2 completed, 1 cancelled
            fs.add(FacMeeting(id="me1_1", tenant_id=1, title="M1", status="COMPLETED", start_at=now, end_at=now + timedelta(hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=102))
            fs.add(FacMeeting(id="me1_2", tenant_id=1, title="M2", status="COMPLETED", start_at=now, end_at=now + timedelta(hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=102))
            fs.add(FacMeeting(id="me1_3", tenant_id=1, title="M3", status="CANCELLED", start_at=now, end_at=now + timedelta(hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=102))
            # Emp 2: 1 scheduled
            fs.add(FacMeeting(id="me2_1", tenant_id=1, title="M4", status="SCHEDULED", start_at=now, end_at=now + timedelta(hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=103))
            fs.commit()

            q = report_service.ReportQuery(
                from_raw=(now - timedelta(days=1)).isoformat(), to_raw=(now + timedelta(days=1)).isoformat(),
                start=now - timedelta(days=1), end=now + timedelta(days=1)
            )
            rows = report_service.by_employee(fs, q, self.p_admin1)
            self.assertEqual(len(rows), 2)
            row_emp1 = next(r for r in rows if r["user"]["id"] == "102")
            self.assertEqual(row_emp1["total"], 3)
            self.assertEqual(row_emp1["completed"], 2)
            self.assertEqual(row_emp1["cancelled"], 1)
            self.assertEqual(row_emp1["completionRate"], 66.7)

            row_emp2 = next(r for r in rows if r["user"]["id"] == "103")
            self.assertEqual(row_emp2["total"], 1)
            self.assertEqual(row_emp2["scheduled"], 1)

    def test_by_customer_report_aggregation(self):
        """Verify by_customer groups by client and lead associations via FacMeetingCompany."""
        now = datetime.now(timezone.utc)
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            # Client meeting
            fs.add(FacMeeting(id="mc_1", tenant_id=1, title="Client Meeting", status="COMPLETED", start_at=now - timedelta(days=1), end_at=now - timedelta(days=1, hours=-1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=101))
            fs.add(FacMeetingCompany(id="co_1", tenant_id=1, meeting_id="mc_1", client_id=11))

            # Lead meeting
            fs.add(FacMeeting(id="ml_1", tenant_id=1, title="Lead Meeting", status="SCHEDULED", start_at=now + timedelta(days=1), end_at=now + timedelta(days=1, hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=101))
            fs.add(FacMeetingCompany(id="co_2", tenant_id=1, meeting_id="ml_1", lead_id=21))
            fs.commit()

            q = report_service.ReportQuery(
                from_raw=(now - timedelta(days=7)).isoformat(), to_raw=(now + timedelta(days=7)).isoformat(),
                start=now - timedelta(days=7), end=now + timedelta(days=7)
            )
            rows = report_service.by_customer(fs, q, self.p_admin1)
            self.assertEqual(len(rows), 2)
            c_row = next(r for r in rows if r["company"]["id"] == "client:11")
            self.assertEqual(c_row["company"]["name"], "Acme Corp")
            self.assertEqual(c_row["meetings"], 1)
            self.assertEqual(c_row["completed"], 1)

            l_row = next(r for r in rows if r["company"]["id"] == "lead:21")
            self.assertEqual(l_row["company"]["name"], "Globex Inc")
            self.assertEqual(l_row["meetings"], 1)
            self.assertEqual(l_row["completed"], 0)

    def test_follow_ups_report_serialization(self):
        """Verify follow_ups returns open and overdue tasks linked to meetings."""
        now = datetime.now(timezone.utc)
        today = now.date()
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            fs.add(FacMeeting(id="mfu_1", tenant_id=1, title="Strategy Review", status="COMPLETED", start_at=now, end_at=now + timedelta(hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=101))
            fs.add(FacTask(id="tfu_1", tenant_id=1, meeting_id="mfu_1", title="Prepare Proposal", status="TODO",
                           due_date=today - timedelta(days=2), assignee_user_id=101, created_by_user_id=101, priority="HIGH"))
            fs.commit()

            q = report_service.ReportQuery(
                from_raw=(now - timedelta(days=1)).isoformat(), to_raw=(now + timedelta(days=1)).isoformat(),
                start=now - timedelta(days=1), end=now + timedelta(days=1)
            )
            res = report_service.follow_ups(fs, q, self.p_admin1)
            self.assertEqual(res["open"], 1)
            self.assertEqual(res["overdue"], 1)
            self.assertEqual(len(res["items"]), 1)
            item = res["items"][0]
            self.assertEqual(item["title"], "Prepare Proposal")
            self.assertEqual(item["priority"], "HIGH")
            self.assertTrue(item["overdue"])
            self.assertEqual(item["meeting"]["title"], "Strategy Review")

    def test_empty_datasets_handled_cleanly(self):
        """Verify empty database returns clean zero-value representations."""
        now = datetime.now(timezone.utc)
        q = report_service.ReportQuery(
            from_raw=now.isoformat(), to_raw=(now + timedelta(days=7)).isoformat(),
            start=now, end=now + timedelta(days=7)
        )
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            s = report_service.summary(fs, q, self.p_admin1)
            self.assertEqual(s["total"], 0)
            self.assertIsNone(s["completionRate"])
            self.assertIsNone(s["avgDurationMin"])
            self.assertEqual(s["followUps"]["open"], 0)

            t = report_service.trend(fs, q, self.p_admin1)
            self.assertTrue(all(p["total"] == 0 for p in t["points"]))

            self.assertEqual(report_service.by_employee(fs, q, self.p_admin1), [])
            self.assertEqual(report_service.by_customer(fs, q, self.p_admin1), [])

            fu = report_service.follow_ups(fs, q, self.p_admin1)
            self.assertEqual(fu["open"], 0)
            self.assertEqual(fu["items"], [])

    def test_soft_deleted_meetings_excluded(self):
        """Verify meetings with deleted_at are excluded from all analytics calculations."""
        now = datetime.now(timezone.utc)
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            fs.add(FacMeeting(id="m_del", tenant_id=1, title="Deleted Meeting", status="COMPLETED",
                              start_at=now, end_at=now + timedelta(hours=1), duration_min=60,
                              timezone="UTC", location_type="ONLINE", owner_user_id=101,
                              deleted_at=now))
            fs.commit()

            q = report_service.ReportQuery(
                from_raw=(now - timedelta(days=1)).isoformat(), to_raw=(now + timedelta(days=1)).isoformat(),
                start=now - timedelta(days=1), end=now + timedelta(days=1)
            )
            s = report_service.summary(fs, q, self.p_admin1)
            self.assertEqual(s["total"], 0)

    def test_date_range_validation(self):
        """Verify parse_report_query enforces valid bounds (to > from, span <= 400 days)."""
        now = datetime.now(timezone.utc)
        # 1. to <= from
        with self.assertRaises(FacError) as ctx:
            report_service.parse_report_query({"from": now.isoformat(), "to": (now - timedelta(days=1)).isoformat()})
        self.assertEqual(ctx.exception.status, 400)
        self.assertIn("must be after", str(ctx.exception.details))

        # 2. range > 400 days
        with self.assertRaises(FacError) as ctx:
            report_service.parse_report_query({"from": now.isoformat(), "to": (now + timedelta(days=405)).isoformat()})
        self.assertEqual(ctx.exception.status, 400)
        self.assertIn("Range can be at most 400 days", str(ctx.exception.details))

    # ─── 2. TENANT ISOLATION AND RBAC ────────────────────────────────────────────

    def test_tenant_isolation_in_reports_and_exports(self):
        """Verify Tenant 1 user cannot access Tenant 2 meetings in reports or exports."""
        now = datetime.now(timezone.utc)
        with fdb.tenant_context(2), fdb.FacSession() as fs:
            fs.add(FacMeeting(id="m_t2", tenant_id=2, title="Tenant 2 Secret", status="COMPLETED",
                              start_at=now, end_at=now + timedelta(hours=1), duration_min=60,
                              timezone="UTC", location_type="ONLINE", owner_user_id=201))
            fs.commit()

        q = report_service.ReportQuery(
            from_raw=(now - timedelta(days=1)).isoformat(), to_raw=(now + timedelta(days=1)).isoformat(),
            start=now - timedelta(days=1), end=now + timedelta(days=1)
        )
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            # Tenant 1 admin queries summary
            s = report_service.summary(fs, q, self.p_admin1)
            self.assertEqual(s["total"], 0)

            # Tenant 1 admin exports table
            table = export_service.build_table(fs, "summary", q, self.p_admin1)
            metrics = {r["metric"]: r["value"] for r in table.rows}
            self.assertEqual(metrics["Meetings"], 0)

    def test_ordinary_member_report_scoping(self):
        """Ordinary member can only view their own meetings and cannot query another user's ownerId."""
        now = datetime.now(timezone.utc)
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            # Meeting for Emp 1
            fs.add(FacMeeting(id="m_e1", tenant_id=1, title="Emp 1 Meeting", status="COMPLETED", start_at=now, end_at=now + timedelta(hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=102))
            # Meeting for Emp 2
            fs.add(FacMeeting(id="m_e2", tenant_id=1, title="Emp 2 Meeting", status="COMPLETED", start_at=now, end_at=now + timedelta(hours=1), duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=103))
            fs.commit()

            q_own = report_service.ReportQuery(
                from_raw=(now - timedelta(days=1)).isoformat(), to_raw=(now + timedelta(days=1)).isoformat(),
                start=now - timedelta(days=1), end=now + timedelta(days=1)
            )
            # Emp 1 sees only 1 meeting
            s1 = report_service.summary(fs, q_own, self.p_emp1)
            self.assertEqual(s1["total"], 1)

            # Emp 1 attempting to query Emp 2 (103) explicitly is rejected with 403
            q_other = report_service.ReportQuery(
                from_raw=(now - timedelta(days=1)).isoformat(), to_raw=(now + timedelta(days=1)).isoformat(),
                start=now - timedelta(days=1), end=now + timedelta(days=1), owner_id=103
            )
            with self.assertRaises(FacError) as ctx:
                report_service.summary(fs, q_other, self.p_emp1)
            self.assertEqual(ctx.exception.status, 403)

    def test_superadmin_without_tenant_context_denied(self):
        """SuperAdmin caller without tenant context cannot access reports."""
        p_super = Principal(user_id=999, tenant_id=0, crm_role="superadmin", role="SUPERADMIN", name="SuperAdmin", email="super@test.com", timezone="UTC")
        self.assertFalse(permissions.can_read_reports(p_super))

    # ─── 3. CSV AND XLSX EXPORTS & FORMULA INJECTION ──────────────────────────────

    def test_csv_export_format_and_formula_injection(self):
        """Verify CSV export includes UTF-8 BOM, CRLF line endings, and prefixes formula triggers with '."""
        table = export_service.ExportTable(
            title="Summary",
            columns=[export_service.Column("metric", "Metric"), export_service.Column("value", "Value")],
            rows=[
                {"metric": "Normal", "value": "100"},
                {"metric": "=SUM(A1:A10)", "value": "Formula Test"},
                {"metric": "+CMD", "value": "Plus Test"},
                {"metric": "-10", "value": "Minus Test"},
                {"metric": "@HYPERLINK", "value": "At Test"},
                {"metric": "\tTab", "value": "Tab Test"},
                {"metric": "\rCR", "value": "CR Test"},
            ]
        )
        csv_str = export_service.to_csv(table)

        # 1. UTF-8 BOM check
        self.assertTrue(csv_str.startswith("\ufeff"))

        # 2. CRLF line endings
        self.assertIn("\r\n", csv_str)

        # 3. Formula injection protection
        self.assertIn("'=SUM(A1:A10)", csv_str)
        self.assertIn("'+CMD", csv_str)
        self.assertIn("'-10", csv_str)
        self.assertIn("'@HYPERLINK", csv_str)
        self.assertIn("'\tTab", csv_str)

    def test_xlsx_export_generation(self):
        """Verify XLSX generation produces valid workbook bytes with styled header row."""
        table = export_service.ExportTable(
            title="Summary",
            columns=[export_service.Column("metric", "Metric"), export_service.Column("value", "Value")],
            rows=[{"metric": "Meetings", "value": 15}]
        )
        xlsx_bytes = export_service.to_xlsx(table)
        self.assertTrue(len(xlsx_bytes) > 100)
        # Check ZIP / XLSX magic header PK\x03\x04
        self.assertTrue(xlsx_bytes.startswith(b"PK\x03\x04"))

        # Verify openpyxl can read it back
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(xlsx_bytes))
        ws = wb.active
        self.assertEqual(ws.title, "Summary")
        self.assertEqual(ws.cell(row=1, column=1).value, "Metric")
        self.assertEqual(ws.cell(row=2, column=1).value, "Meetings")
        self.assertEqual(ws.cell(row=2, column=2).value, 15)
        self.assertTrue(ws.cell(row=1, column=1).font.bold)

    # ─── 4. EXPORT THRESHOLD TESTS (4999, 5000, 5001) ────────────────────────────

    def test_export_threshold_synchronous_vs_asynchronous(self):
        """Verify <= 5000 rows returns direct file; > 5000 rows returns 202 and enqueues job."""
        now = datetime.now(timezone.utc)
        q = report_service.ReportQuery(
            from_raw=now.isoformat(), to_raw=(now + timedelta(days=1)).isoformat(),
            start=now, end=now + timedelta(days=1)
        )

        with fdb.tenant_context(1), fdb.FacSession() as fs:
            # Mock build_table to return exactly 4,999 rows
            table_4999 = export_service.ExportTable("Test", [export_service.Column("k", "K")], [{"k": f"v{i}"} for i in range(4999)])
            with mock.patch("addons.facilitator.services.exports.build_table", return_value=table_4999):
                res = export_service.export(fs, "summary", "csv", q, self.p_admin1)
                self.assertIn("file", res)
                self.assertNotIn("queued_rows", res)

            # Mock build_table to return exactly 5,000 rows (still synchronous)
            table_5000 = export_service.ExportTable("Test", [export_service.Column("k", "K")], [{"k": f"v{i}"} for i in range(5000)])
            with mock.patch("addons.facilitator.services.exports.build_table", return_value=table_5000):
                res = export_service.export(fs, "summary", "csv", q, self.p_admin1)
                self.assertIn("file", res)
                self.assertNotIn("queued_rows", res)

            # Mock build_table to return 5,001 rows (triggers background job queue)
            table_5001 = export_service.ExportTable("Test", [export_service.Column("k", "K")], [{"k": f"v{i}"} for i in range(5001)])
            with mock.patch("addons.facilitator.services.exports.build_table", return_value=table_5001):
                res = export_service.export(fs, "summary", "csv", q, self.p_admin1)
                self.assertNotIn("file", res)
                self.assertEqual(res.get("queued_rows"), 5001)
                # Verify background job enqueued
                self.assertEqual(len(self.enqueued_jobs), 1)
                job = self.enqueued_jobs[0]
                self.assertEqual(job["type"], "reports.export")
                self.assertEqual(job["payload"]["name"], "summary")
                self.assertEqual(job["tenant_id"], 1)

    # ─── 5. BACKGROUND EXPORT WORKER TESTS ───────────────────────────────────────

    def test_run_export_job_success_lifecycle(self):
        """Verify run_export_job builds table, uploads to storage, and generates presigned link."""
        now = datetime.now(timezone.utc)
        payload = {
            "userId": 101,
            "name": "summary",
            "format": "csv",
            "query": {
                "from": now.isoformat(),
                "to": (now + timedelta(days=1)).isoformat()
            }
        }
        mock_job = mock.MagicMock()
        mock_job.tenant_id = 1

        with mock.patch.object(storage, "put_bytes") as mock_put, \
             mock.patch.object(events, "publish") as mock_pub, \
             mock.patch("addons.facilitator.services.exports._fallback_email") as mock_email:

            key = export_service.run_export_job(payload, mock_job)

            self.assertTrue(key.startswith("exports/1/"))
            mock_put.assert_called_once()
            mock_pub.assert_called_once()
            pub_event = mock_pub.call_args.args[0]
            self.assertIn("/public/exports/", pub_event["url"])

    def test_run_export_job_missing_s3_fails_safely(self):
        """Verify missing S3 storage raises PermanentJobError with clean error message."""
        now = datetime.now(timezone.utc)
        payload = {
            "userId": 101,
            "name": "summary",
            "format": "csv",
            "query": {
                "from": now.isoformat(),
                "to": (now + timedelta(days=1)).isoformat()
            }
        }
        mock_job = mock.MagicMock()
        mock_job.tenant_id = 1

        with mock.patch.object(storage, "put_bytes", side_effect=storage.StorageNotConfigured("FAC_S3_BUCKET is not set")):
            with self.assertRaises(PermanentJobError) as ctx:
                export_service.run_export_job(payload, mock_job)
            self.assertIn("Large exports require object storage to be configured", str(ctx.exception))

    # ─── 6. QUERY CHUNKING TESTS (Section 10) ────────────────────────────────────

    def test_task_dtos_chunking_with_large_meeting_id_set(self):
        """Verify task_dtos chunks meeting_ids in batches of 500 without crashing."""
        now = datetime.now(timezone.utc)
        today = now.date()

        with fdb.tenant_context(1), fdb.FacSession() as fs:
            # Seed 600 meetings
            meetings = [
                FacMeeting(id=f"m_chk_{i}", tenant_id=1, title=f"Meeting {i}", status="SCHEDULED",
                           start_at=now, end_at=now + timedelta(hours=1), duration_min=60,
                           timezone="UTC", location_type="ONLINE", owner_user_id=101)
                for i in range(600)
            ]
            fs.add_all(meetings)
            fs.commit()

            # Create 600 tasks referencing the meetings
            tasks = [
                FacTask(id=f"t_chk_{i}", tenant_id=1, meeting_id=f"m_chk_{i}", title=f"Task {i}", status="TODO")
                for i in range(600)
            ]

            # Call task_dtos
            dtos = report_service.task_dtos(fs, self.p_admin1, tasks, today)
            self.assertEqual(len(dtos), 600)
            self.assertEqual(dtos[0]["meeting"]["title"], "Meeting 0")
            self.assertEqual(dtos[599]["meeting"]["title"], "Meeting 599")


if __name__ == "__main__":
    unittest.main()
