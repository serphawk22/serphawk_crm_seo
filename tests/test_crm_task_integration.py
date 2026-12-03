"""
Comprehensive tests for Ticket 8: CRM Task Integration with AI Meeting Facilitator.
Tests cover:
  A. CRM task creation, field mappings (employee, client, lead, priority, due date, references).
  B. Approval, role authorization, and tenant isolation.
  C. Database idempotency and duplicate prevention (no duplicate rows, no duplicate notifications).
  D. Single and bulk action-item conversion.
  E. Outbox failure handling, job queue retry, and recovery without duplicate creation.
  F. Live CRM task status resolution and graceful fallback on CRM unavailability.
  G. CRM core task regression (list, update, delete, comments).
"""
import os
import unittest
import uuid
from datetime import date, datetime, timezone
from unittest import mock

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

@compiles(JSONB, "sqlite")
def compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"

import database
from database import ClientProfile, Lead, Notification, Task, TaskComment, Tenant, User
from modules import crm_tasks
from modules.crm_tasks import create_crm_task, normalize_task_status
from modules.tenant_scope import current_tenant_id
from modules.api_tracker import current_salesperson_id

from addons.facilitator import db as fdb, directory
from addons.facilitator.context import Principal
from addons.facilitator.models import (
    FAC_METADATA,
    FacActionItem,
    FacMeeting,
    FacMeetingCompany,
    FacParticipant,
)
from addons.facilitator.services import minutes as minutes_service, tasks as tasks_service
from addons.facilitator.services.crm_task_jobs import handle_crm_task_create


class CrmTaskIntegrationTests(unittest.TestCase):
    def setUp(self):
        # 1. Prevent background auto_calling threads
        from modules import auto_calling
        p_ac = mock.patch.object(auto_calling, "_enqueue")
        p_ac.start()
        self.addCleanup(p_ac.stop)

        # 2. Prevent WhatsApp external HTTP calls
        p_wa = mock.patch("modules.whatsapp.send_ai_polished_whatsapp_message")
        self.mock_wa = p_wa.start()
        self.addCleanup(p_wa.stop)

        # 3. Setup isolated in-memory SQLite database for CRM
        self.crm_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        database.engine = self.crm_engine
        SQLModel.metadata.create_all(self.crm_engine)

        # 4. Setup isolated in-memory SQLite database for Facilitator
        self.fac_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        fdb.get_engine = lambda: self.fac_engine
        fdb._ENGINE = self.fac_engine
        FAC_METADATA.create_all(self.fac_engine)

        # 5. Populate seed CRM data: Tenants, Users, Clients, Leads
        self.admin1_id = 101
        self.emp1_id = 102
        self.emp2_id = 103
        self.admin2_id = 201
        self.emp202_id = 202
        self.client1_id = 11
        self.lead1_id = 21

        with Session(self.crm_engine) as s:
            t1 = Tenant(id=1, name="Tenant 1")
            t2 = Tenant(id=2, name="Tenant 2")
            s.add(t1)
            s.add(t2)
            s.commit()

            admin1 = User(id=self.admin1_id, email="admin1@t1.test", password="pass", name="Admin One", role="Admin", tenant_id=1)
            emp1 = User(id=self.emp1_id, email="emp1@t1.test", password="pass", name="Emp One", role="Employee", tenant_id=1)
            emp2 = User(id=self.emp2_id, email="emp2@t1.test", password="pass", name="Emp Two", role="Employee", tenant_id=1)

            admin2 = User(id=self.admin2_id, email="admin2@t2.test", password="pass", name="Admin Two", role="Admin", tenant_id=2)
            emp202 = User(id=self.emp202_id, email="emp202@t2.test", password="pass", name="Emp T2", role="Employee", tenant_id=2)

            s.add_all([admin1, emp1, emp2, admin2, emp202])
            s.commit()

            client1 = ClientProfile(id=self.client1_id, companyName="Acme Corp", tenant_id=1)
            lead1 = Lead(id=self.lead1_id, company_name="Globex Lead", email="info@globex.test", tenant_id=1, owner_id=101)
            s.add_all([client1, lead1])
            s.commit()

        # Set default tenant context
        current_tenant_id.set(1)
        current_salesperson_id.set(101)

        self.principal_t1 = Principal(
            user_id=101, tenant_id=1, crm_role="Admin", role="ORG_ADMIN",
            name="Admin One", email="admin1@t1.test", timezone="UTC"
        )
        self.principal_t2 = Principal(
            user_id=201, tenant_id=2, crm_role="Admin", role="ORG_ADMIN",
            name="Admin Two", email="admin2@t2.test", timezone="UTC"
        )

    def tearDown(self):
        current_tenant_id.set(None)
        current_salesperson_id.set(None)

    # ── A. CRM Task Creation & Field Mappings ──────────────────────────────────
    def test_crm_task_creation_with_all_mapped_fields(self):
        """Verify CRM task creation accurately maps assignee, client, lead, priority, and references."""
        m_id = str(uuid.uuid4())
        a_id = str(uuid.uuid4())
        payload = {
            "title": "Follow up with revised quote",
            "description": "Send PDF proposal and pricing breakdown.",
            "status": "todo",
            "priority": "High",
            "due_date": "2026-12-05",
            "assigned_to": self.emp1_id,
            "client_id": self.client1_id,
            "lead_id": self.lead1_id,
            "meeting_id": m_id,
            "action_item_id": a_id,
        }
        res = create_crm_task(payload, tenant_id=1, actor_user_id=self.admin1_id)
        self.assertFalse(res["already_existed"])
        task = res["task"]

        self.assertEqual(task["title"], payload["title"])
        self.assertEqual(task["status"], "Todo")
        self.assertEqual(task["priority"], "High")
        self.assertEqual(task["due_date"], "2026-12-05")
        self.assertEqual(task["assigned_to"], self.emp1_id)
        self.assertEqual(task["client_id"], self.client1_id)
        self.assertEqual(task["lead_id"], self.lead1_id)
        self.assertEqual(task["meeting_id"], m_id)
        self.assertEqual(task["action_item_id"], a_id)

        # Verify in-app Notification was created for assignee
        with Session(self.crm_engine) as s:
            notif = s.exec(select(Notification).where(Notification.user_id == self.emp1_id)).first()
            self.assertIsNotNone(notif)
            self.assertIn("Follow up with revised quote", notif.message)
            self.assertEqual(notif.link, "/tasks")

    # ── B. Idempotency & Duplicate Prevention ──────────────────────────────────
    def test_duplicate_submission_returns_existing_task_without_duplicate_notification(self):
        """Repeated submission with identical (tenant_id, action_item_id) returns existing task and no new notifications."""
        a_id = str(uuid.uuid4())
        payload = {
            "title": "Review NDA contract",
            "status": "todo",
            "priority": "Urgent",
            "assigned_to": self.emp2_id,
            "action_item_id": a_id,
        }
        # First creation
        res1 = create_crm_task(payload, tenant_id=1, actor_user_id=self.admin1_id)
        self.assertFalse(res1["already_existed"])
        t1_id = res1["task"]["id"]

        # Count notifications
        with Session(self.crm_engine) as s:
            notif_count_1 = len(s.exec(select(Notification).where(Notification.user_id == self.emp2_id)).all())
            task_count_1 = len(s.exec(select(Task).where(Task.tenant_id == 1)).all())

        # Second creation (retry / double submission)
        res2 = create_crm_task(payload, tenant_id=1, actor_user_id=self.admin1_id)
        self.assertTrue(res2["already_existed"])
        self.assertEqual(res2["task"]["id"], t1_id)

        # Verify no duplicate task row and no duplicate notification
        with Session(self.crm_engine) as s:
            notif_count_2 = len(s.exec(select(Notification).where(Notification.user_id == self.emp2_id)).all())
            task_count_2 = len(s.exec(select(Task).where(Task.tenant_id == 1)).all())

        self.assertEqual(task_count_1, task_count_2)
        self.assertEqual(notif_count_1, notif_count_2)

    def test_null_action_item_id_tasks_can_be_created_independently(self):
        """CRM tasks created through normal UI (action_item_id is None) are not restricted by unique index."""
        res1 = create_crm_task({"title": "Regular Task 1", "status": "todo"}, tenant_id=1)
        res2 = create_crm_task({"title": "Regular Task 2", "status": "todo"}, tenant_id=1)
        self.assertFalse(res1["already_existed"])
        self.assertFalse(res2["already_existed"])
        self.assertNotEqual(res1["task"]["id"], res2["task"]["id"])

    def test_different_tenants_can_use_different_action_items(self):
        """Cross-tenant isolation: Tenant 1 and Tenant 2 operate in complete isolation."""
        a_id = str(uuid.uuid4())
        res_t1 = create_crm_task({"title": "T1 Task", "action_item_id": a_id}, tenant_id=1)
        res_t2 = create_crm_task({"title": "T2 Task", "action_item_id": a_id}, tenant_id=2)
        self.assertFalse(res_t1["already_existed"])
        self.assertFalse(res_t2["already_existed"])
        self.assertNotEqual(res_t1["task"]["id"], res_t2["task"]["id"])

    # ── C. Facilitator Action Item Conversion ──────────────────────────────────
    def test_facilitator_action_item_convert_creates_crm_task_and_links_id(self):
        """Single action item approval and conversion creates CRM task and updates FacActionItem."""
        mid = str(uuid.uuid4())
        act_id = str(uuid.uuid4())

        with Session(self.fac_engine) as fs:
            meeting = FacMeeting(
                id=mid, tenant_id=1, title="Executive Sync", start_at=datetime.now(timezone.utc),
                end_at=datetime.now(timezone.utc), duration_min=30, timezone="UTC", location_type="ONLINE",
                owner_user_id=self.admin1_id
            )
            fs.add(meeting)
            company = FacMeetingCompany(meeting_id=mid, tenant_id=1, client_id=self.client1_id)
            fs.add(company)
            action_item = FacActionItem(
                id=act_id, tenant_id=1, meeting_id=mid, title="Deploy v2 update",
                description="Coordinate deployment with operations team.",
                assignee_user_id=self.emp1_id, due_date=date(2026, 12, 10), priority="HIGH",
                status="OPEN", source="AI"
            )
            fs.add(action_item)
            fs.commit()

        # Manager converts action item
        with Session(self.fac_engine) as fs:
            input_data = tasks_service.ConvertActionItemInput(
                title="Deploy v2 update (approved)",
                priority="HIGH",
            )
            converted = tasks_service.convert(fs, mid, act_id, input_data, self.principal_t1)

            self.assertIsNotNone(converted["crmTaskId"])
            self.assertEqual(converted["syncStatus"], "SYNCED")
            self.assertFalse(converted["alreadyExisted"])

            # Verify action item in Facilitator DB now references crm_task_id
            item_reloaded = fs.exec(select(FacActionItem).where(FacActionItem.id == act_id)).one()
            self.assertEqual(item_reloaded.crm_task_id, converted["crmTaskId"])
            self.assertEqual(item_reloaded.crm_sync_status, "SYNCED")

        # Verify real task exists in CRM DB
        with Session(self.crm_engine) as cs:
            crm_task = cs.get(Task, converted["crmTaskId"])
            self.assertIsNotNone(crm_task)
            self.assertEqual(crm_task.title, "Deploy v2 update (approved)")
            self.assertEqual(crm_task.priority, "High")
            self.assertEqual(crm_task.client_id, self.client1_id)
            self.assertEqual(crm_task.meeting_id, mid)
            self.assertEqual(crm_task.action_item_id, act_id)

    def test_repeated_conversion_returns_existing_crm_task_idempotently(self):
        """Repeated conversion returns existing linked CRM task without creating a new row."""
        mid = str(uuid.uuid4())
        act_id = str(uuid.uuid4())

        with Session(self.fac_engine) as fs:
            fs.add(FacMeeting(
                id=mid, tenant_id=1, title="Review", start_at=datetime.now(timezone.utc),
                end_at=datetime.now(timezone.utc), duration_min=30, timezone="UTC", location_type="ONLINE",
                owner_user_id=self.admin1_id
            ))
            fs.add(FacActionItem(
                id=act_id, tenant_id=1, meeting_id=mid, title="Verify security logs",
                assignee_user_id=self.emp2_id, priority="MEDIUM", status="OPEN", source="AI"
            ))
            fs.commit()

        with Session(self.fac_engine) as fs:
            res1 = tasks_service.convert(fs, mid, act_id, tasks_service.ConvertActionItemInput(), self.principal_t1)
            t_id1 = res1["crmTaskId"]

        with Session(self.fac_engine) as fs:
            res2 = tasks_service.convert(fs, mid, act_id, tasks_service.ConvertActionItemInput(), self.principal_t1)
            t_id2 = res2["crmTaskId"]
            self.assertTrue(res2["alreadyExisted"])
            self.assertEqual(t_id1, t_id2)

        # Confirm CRM database only contains 1 task for this action item
        with Session(self.crm_engine) as cs:
            rows = cs.exec(select(Task).where(Task.action_item_id == act_id)).all()
            self.assertEqual(len(rows), 1)

    def test_bulk_conversion_creates_multiple_crm_tasks(self):
        """Bulk conversion converts multiple items and skips/returns already-linked items."""
        mid = str(uuid.uuid4())
        act1 = str(uuid.uuid4())
        act2 = str(uuid.uuid4())

        with Session(self.fac_engine) as fs:
            fs.add(FacMeeting(
                id=mid, tenant_id=1, title="Sprint Planning", start_at=datetime.now(timezone.utc),
                end_at=datetime.now(timezone.utc), duration_min=45, timezone="UTC", location_type="ONLINE",
                owner_user_id=self.admin1_id
            ))
            fs.add(FacActionItem(
                id=act1, tenant_id=1, meeting_id=mid, title="Item 1", assignee_user_id=self.emp1_id, status="OPEN"
            ))
            fs.add(FacActionItem(
                id=act2, tenant_id=1, meeting_id=mid, title="Item 2", assignee_user_id=self.emp2_id, status="OPEN"
            ))
            fs.commit()

        with Session(self.fac_engine) as fs:
            bulk_input = tasks_service.BulkConvertInput(
                actionItemIds=[act1, act2],
                defaults=tasks_service.BulkDefaults(priority="HIGH")
            )
            res = tasks_service.bulk_convert(fs, mid, bulk_input, self.principal_t1)
            self.assertEqual(len(res["created"]), 2)
            self.assertEqual(len(res["skipped"]), 0)

        # Verify both tasks exist in CRM DB
        with Session(self.crm_engine) as cs:
            t1 = cs.exec(select(Task).where(Task.action_item_id == act1)).first()
            t2 = cs.exec(select(Task).where(Task.action_item_id == act2)).first()
            self.assertIsNotNone(t1)
            self.assertIsNotNone(t2)
            self.assertEqual(t1.priority, "High")
            self.assertEqual(t2.priority, "High")

    # ── D. Outbox Failure Handling & Retry ─────────────────────────────────────
    def test_crm_api_failure_enqueues_outbox_job_and_retries_successfully(self):
        """When CRM task creation fails transiently, job is enqueued in fac_jobs and repaired on retry."""
        mid = str(uuid.uuid4())
        act_id = str(uuid.uuid4())

        with Session(self.fac_engine) as fs:
            fs.add(FacMeeting(
                id=mid, tenant_id=1, title="Test Meeting", start_at=datetime.now(timezone.utc),
                end_at=datetime.now(timezone.utc), duration_min=30, timezone="UTC", location_type="ONLINE",
                owner_user_id=self.admin1_id
            ))
            fs.add(FacActionItem(
                id=act_id, tenant_id=1, meeting_id=mid, title="Critical task with transient error",
                status="OPEN"
            ))
            fs.commit()

        # Simulate CRM failure during convert()
        with mock.patch("modules.crm_tasks.create_crm_task", side_effect=RuntimeError("CRM connection timed out")):
            with mock.patch("addons.facilitator.jobs.queue.enqueue") as mock_enqueue:
                with Session(self.fac_engine) as fs:
                    res = tasks_service.convert(fs, mid, act_id, tasks_service.ConvertActionItemInput(), self.principal_t1)
                    self.assertEqual(res["syncStatus"], "PENDING")
                    self.assertIsNone(res["crmTaskId"])

                    # Verify action item is marked PENDING
                    item = fs.exec(select(FacActionItem).where(FacActionItem.id == act_id)).one()
                    self.assertEqual(item.crm_sync_status, "PENDING")
                    self.assertIn("CRM connection timed out", item.crm_sync_error)

                    # Verify job was enqueued
                    mock_enqueue.assert_called_once()
                    self.assertEqual(mock_enqueue.call_args[0][0], "crm.task_create")
                    self.assertEqual(mock_enqueue.call_args.kwargs["payload"]["action_item_id"], act_id)

        # Now simulate the background job retry executing handle_crm_task_create
        job_payload = {
            "tenant_id": 1,
            "action_item_id": act_id,
            "meeting_id": mid,
            "actor_user_id": self.admin1_id,
            "crm_payload": {
                "title": "Critical task with transient error",
                "status": "todo",
                "priority": "Medium",
                "meeting_id": mid,
                "action_item_id": act_id,
            }
        }
        mock_job = mock.Mock(attempts=1, max_attempts=5)
        # Execute retry job
        handle_crm_task_create(job_payload, mock_job)

        # Verify action item is now SYNCED with valid crm_task_id
        with Session(self.fac_engine) as fs:
            item_synced = fs.exec(select(FacActionItem).where(FacActionItem.id == act_id)).one()
            self.assertEqual(item_synced.crm_sync_status, "SYNCED")
            self.assertIsNotNone(item_synced.crm_task_id)
            self.assertIsNone(item_synced.crm_sync_error)

        # Verify task is committed in CRM
        with Session(self.crm_engine) as cs:
            crm_task = cs.exec(select(Task).where(Task.action_item_id == act_id)).first()
            self.assertIsNotNone(crm_task)
            self.assertEqual(crm_task.id, item_synced.crm_task_id)

    # ── E. Live Task Status Resolution ─────────────────────────────────────────
    def test_facilitator_minutes_resolves_live_crm_task_status_updates(self):
        """Action items dynamically display live CRM task status (Todo -> In Progress -> Done)."""
        mid = str(uuid.uuid4())
        act_id = str(uuid.uuid4())

        with Session(self.fac_engine) as fs:
            fs.add(FacMeeting(
                id=mid, tenant_id=1, title="Status Sync", start_at=datetime.now(timezone.utc),
                end_at=datetime.now(timezone.utc), duration_min=30, timezone="UTC", location_type="ONLINE",
                owner_user_id=self.admin1_id
            ))
            item = FacActionItem(
                id=act_id, tenant_id=1, meeting_id=mid, title="Feature task",
                assignee_user_id=self.emp1_id, status="OPEN"
            )
            fs.add(item)
            fs.commit()

            # Convert to CRM task
            res = tasks_service.convert(fs, mid, act_id, tasks_service.ConvertActionItemInput(), self.principal_t1)
            crm_task_id = res["crmTaskId"]

        # 1. Query minutes: status should be "Todo"
        with Session(self.fac_engine) as fs:
            items = fs.exec(select(FacActionItem).where(FacActionItem.id == act_id)).all()
            dtos = minutes_service.action_item_dtos(fs, items)
            self.assertEqual(dtos[0]["task"]["status"], "Todo")

        # 2. Update status in CRM to "In Progress"
        with Session(self.crm_engine) as cs:
            t = cs.get(Task, crm_task_id)
            t.status = "In Progress"
            cs.add(t)
            cs.commit()

        # Query minutes: status should dynamically reflect "In Progress"
        with Session(self.fac_engine) as fs:
            items = fs.exec(select(FacActionItem).where(FacActionItem.id == act_id)).all()
            dtos = minutes_service.action_item_dtos(fs, items)
            self.assertEqual(dtos[0]["task"]["status"], "In Progress")

        # 3. Update status in CRM to "Done"
        with Session(self.crm_engine) as cs:
            t = cs.get(Task, crm_task_id)
            t.status = "Done"
            cs.add(t)
            cs.commit()

        # Query minutes: status should dynamically reflect "Done"
        with Session(self.fac_engine) as fs:
            items = fs.exec(select(FacActionItem).where(FacActionItem.id == act_id)).all()
            dtos = minutes_service.action_item_dtos(fs, items)
            self.assertEqual(dtos[0]["task"]["status"], "Done")

    def test_crm_database_unavailability_does_not_break_minutes(self):
        """When CRM lookup throws, action_item_dtos gracefully marks task as unavailable instead of raising."""
        mid = str(uuid.uuid4())
        act_id = str(uuid.uuid4())

        with Session(self.fac_engine) as fs:
            fs.add(FacMeeting(
                id=mid, tenant_id=1, title="Graceful Fallback", start_at=datetime.now(timezone.utc),
                end_at=datetime.now(timezone.utc), duration_min=30, timezone="UTC", location_type="ONLINE",
                owner_user_id=self.admin1_id
            ))
            item = FacActionItem(
                id=act_id, tenant_id=1, meeting_id=mid, title="Task with CRM outage",
                crm_task_id=99999, crm_sync_status="SYNCED", status="OPEN"
            )
            fs.add(item)
            fs.commit()

            # Mock directory lookup failure
            with mock.patch("addons.facilitator.directory._read_session", side_effect=Exception("Database connection down")):
                items = fs.exec(select(FacActionItem).where(FacActionItem.id == act_id)).all()
                dtos = minutes_service.action_item_dtos(fs, items)
                self.assertEqual(len(dtos), 1)
                self.assertTrue(dtos[0]["task"]["isUnavailable"])
                self.assertEqual(dtos[0]["task"]["status"], "UNAVAILABLE")

    # ── F. Permissions & Cross-Tenant Security ─────────────────────────────────
    def test_cross_tenant_conversion_is_rejected(self):
        """Attempting to convert an action item of Tenant 1 with Tenant 2 principal is rejected."""
        mid = str(uuid.uuid4())
        act_id = str(uuid.uuid4())

        with Session(self.fac_engine) as fs:
            fs.add(FacMeeting(
                id=mid, tenant_id=1, title="T1 Meeting", start_at=datetime.now(timezone.utc),
                end_at=datetime.now(timezone.utc), duration_min=30, timezone="UTC", location_type="ONLINE",
                owner_user_id=self.admin1_id
            ))
            fs.add(FacActionItem(
                id=act_id, tenant_id=1, meeting_id=mid, title="T1 Private Action", status="OPEN"
            ))
            fs.commit()

        # Switch context to Tenant 2
        current_tenant_id.set(2)
        current_salesperson_id.set(201)

        with Session(self.fac_engine) as fs:
            from addons.facilitator.errors import FacError
            with self.assertRaises(FacError) as ctx:
                tasks_service.convert(fs, mid, act_id, tasks_service.ConvertActionItemInput(), self.principal_t2)
            self.assertIn(ctx.exception.status, (403, 404))

    # ── G. CRM Core Task Regression ───────────────────────────────────────────
    def test_crm_task_crud_and_comments_continue_working_normally(self):
        """Verify normal CRM task CRUD, updates, and comments function properly."""
        with Session(self.crm_engine) as cs:
            # 1. Create task
            t = Task(title="Regression Test Task", status="Todo", priority="Medium", tenant_id=1, assigned_to=102)
            cs.add(t)
            cs.commit()
            cs.refresh(t)
            task_id = t.id

            # 2. Add comment
            comment = TaskComment(task_id=task_id, author_id=101, content="Working on this today.", tenant_id=1)
            cs.add(comment)
            cs.commit()

            # 3. Read task and comments
            t_read = cs.get(Task, task_id)
            self.assertEqual(t_read.title, "Regression Test Task")
            self.assertEqual(len(t_read.comments), 1)
            self.assertEqual(t_read.comments[0].content, "Working on this today.")

            # 4. Update task status
            t_read.status = "Done"
            cs.add(t_read)
            cs.commit()
            cs.refresh(t_read)
            self.assertEqual(t_read.status, "Done")

            # 5. Delete comment and task
            cs.delete(comment)
            cs.delete(t_read)
            cs.commit()
            self.assertIsNone(cs.get(Task, task_id))

    # ── H. AI Draft -> FacTask -> CRM Task -> TaskSheetEntry Sync ─────────────
    def test_ai_write_draft_creates_fac_task_and_mirrors_to_crm_task_sheet(self):
        """AI summary write_draft creates FacTask, CRM Task, and TaskSheetEntry when syncCrmTasks=True."""
        from addons.facilitator.ai.schemas import SummaryDraft, SummaryActionItem
        from addons.facilitator.models import FacMeetingCompany, FacSettings, FacTask
        from addons.facilitator.services.ai_auto_minutes import write_draft
        from database import TaskSheetEntry

        mid = str(uuid.uuid4())
        with Session(self.fac_engine) as fs:
            fs.add(FacSettings(tenant_id=1, sync_crm_tasks=True))
            fs.add(FacMeeting(
                id=mid, tenant_id=1, title="AI Sync Meeting", start_at=datetime.now(timezone.utc),
                end_at=datetime.now(timezone.utc), duration_min=30, timezone="UTC", location_type="ONLINE",
                owner_user_id=self.admin1_id,
            ))
            fs.add(FacMeetingCompany(tenant_id=1, meeting_id=mid, client_id=self.client1_id))
            fs.commit()

            draft = SummaryDraft(
                summary="Discussed Q4 SEO deliverables.",
                keyDiscussionPoints=["SEO roadmap"],
                decisions=["Launch audit"],
                openQuestions=[],
                actionItems=[
                    SummaryActionItem(
                        title="Send Q4 SEO audit",
                        description="Email audit PDF",
                        assigneeUserId=str(self.emp1_id),
                        dueDate="2026-12-10",
                        priority="HIGH",
                        include=True,
                    ),
                ],
            )
            write_draft(fs, mid, draft, self.admin1_id, actor=self.principal_t1)
            fs.commit()

            fac_task = fs.exec(select(FacTask).where(FacTask.meeting_id == mid)).first()
            self.assertIsNotNone(fac_task)
            self.assertEqual(fac_task.title, "Send Q4 SEO audit")
            self.assertEqual(fac_task.client_id, self.client1_id)
            self.assertEqual(fac_task.crm_sync_status, "SYNCED")
            self.assertIsNotNone(fac_task.crm_task_id)
            crm_tid = fac_task.crm_task_id
            fac_task_id = fac_task.id

        with Session(self.crm_engine) as cs:
            crm_t = cs.get(Task, crm_tid)
            self.assertIsNotNone(crm_t)
            self.assertEqual(crm_t.client_id, self.client1_id)
            self.assertEqual(crm_t.fac_task_id, fac_task_id)

            ts_entry = cs.exec(select(TaskSheetEntry).where(
                TaskSheetEntry.tenant_id == 1,
                TaskSheetEntry.proof_of_work == f"crm_task_id:{crm_tid}",
            )).first()
            self.assertIsNotNone(ts_entry)
            self.assertEqual(ts_entry.summary, "Send Q4 SEO audit")
            self.assertEqual(ts_entry.user_id, self.emp1_id)

        # Updating FacTask status to DONE must mirror to both CRM Task and TaskSheetEntry
        with Session(self.fac_engine) as fs:
            tasks_service.update_task(
                fs, fac_task_id,
                tasks_service.UpdateTaskInput(version=1, status="DONE"),
                self.principal_t1,
            )

        with Session(self.crm_engine) as cs:
            crm_t = cs.get(Task, crm_tid)
            ts_entry = cs.exec(select(TaskSheetEntry).where(
                TaskSheetEntry.tenant_id == 1,
                TaskSheetEntry.proof_of_work == f"crm_task_id:{crm_tid}",
            )).first()
            self.assertEqual(crm_t.status, "Done")
            self.assertEqual(ts_entry.status, "Done")

    def test_ai_write_draft_respects_sync_crm_tasks_disabled(self):
        """When sync_crm_tasks=False, AI write_draft still creates FacTask but skips CRM Task/TaskSheetEntry."""
        from addons.facilitator.ai.schemas import SummaryDraft, SummaryActionItem
        from addons.facilitator.models import FacSettings, FacTask
        from addons.facilitator.services.ai_auto_minutes import write_draft

        mid = str(uuid.uuid4())
        with Session(self.fac_engine) as fs:
            fs.add(FacSettings(tenant_id=1, sync_crm_tasks=False))
            fs.add(FacMeeting(
                id=mid, tenant_id=1, title="No Sync Meeting", start_at=datetime.now(timezone.utc),
                end_at=datetime.now(timezone.utc), duration_min=30, timezone="UTC", location_type="ONLINE",
                owner_user_id=self.admin1_id,
            ))
            fs.commit()

            draft = SummaryDraft(
                summary="Internal review.",
                keyDiscussionPoints=[],
                decisions=[],
                openQuestions=[],
                actionItems=[
                    SummaryActionItem(title="Internal FacTask only", include=True),
                ],
            )
            write_draft(fs, mid, draft, self.admin1_id, actor=self.principal_t1)
            fs.commit()

            fac_task = fs.exec(select(FacTask).where(FacTask.meeting_id == mid)).first()
            self.assertIsNotNone(fac_task)
            self.assertIsNone(fac_task.crm_task_id)

        with Session(self.crm_engine) as cs:
            crm_t = cs.exec(select(Task).where(Task.meeting_id == mid)).first()
            self.assertIsNone(crm_t)


if __name__ == "__main__":
    unittest.main()
