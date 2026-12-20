"""AI calling: 15-minute reminders (B2B meetings, B2C demos), the reminder sweep, and auto-call dedupe."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import tests._support as S  # noqa: F401

import database as db
from modules import auto_calling, call_reminders
from sqlmodel import Session, select

PHONE = "+919876543210"


def _now():
    return datetime.now(timezone.utc)


class CallingFlowTests(unittest.TestCase):
    def setUp(self):
        S.reset_db()
        S.use_engine(self)
        # Inserting a Lead triggers the auto-call listener, which spawns a worker thread that would race
        # with this test on the shared in-memory DB; these tests exercise the logic directly instead.
        patcher = mock.patch("modules.auto_calling._enqueue")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.s = Session(S.ENGINE)
        self.addCleanup(self.s.close)
        self.tenant = db.Tenant(name="acme")
        self.s.add(self.tenant)
        self.s.commit()
        self.tid = self.tenant.id
        self.user = db.User(email="rep@acme.test", name="Rep", role="Admin", tenant_id=self.tid, is_active=True, password="x")
        self.s.add(self.user)
        self.lead = db.Lead(company_name="Globex", phone=PHONE, tenant_id=self.tid)
        self.s.add(self.lead)
        self.s.commit()
        self.s.refresh(self.lead)
        self.s.refresh(self.user)

    def _meeting(self, minutes_ahead):
        m = db.Meeting(title="Intro", tenant_id=self.tid, lead_id=self.lead.id, host_id=self.user.id,
                       scheduled_at=(_now() + timedelta(minutes=minutes_ahead)).replace(tzinfo=None))
        self.s.add(m)
        self.s.commit()
        self.s.refresh(m)
        return m

    def _call(self, status, age_minutes, lead_id=None):
        c = db.AICall(tenant_id=self.tid, lead_id=lead_id, to_number=PHONE, status=status,
                      created_at=(_now() - timedelta(minutes=age_minutes)).replace(tzinfo=None))
        self.s.add(c)
        self.s.commit()

    # --- Issue: a second automatic call never happened -------------------------------------------------
    def test_completed_call_to_same_number_does_not_block_a_new_lead(self):
        other = db.Lead(company_name="Initech", phone=PHONE, tenant_id=self.tid)
        self.s.add(other)
        self.s.commit()
        self._call("completed", 1, lead_id=self.lead.id)
        self.assertIsNone(auto_calling._already_called(self.s, self.tid, other.id, PHONE))

    def test_live_call_just_started_still_blocks_a_duplicate(self):
        self._call("in-progress", 1)
        self.assertIn("active", auto_calling._already_called(self.s, self.tid, 999, PHONE))

    def test_stuck_in_progress_row_does_not_block_forever(self):
        self._call("in-progress", 120)
        self.assertIsNone(auto_calling._already_called(self.s, self.tid, 999, PHONE))

    # --- Issue: reminders 15 min before ---------------------------------------------------------------
    def test_b2b_meeting_gets_reminder_15_min_before(self):
        m = self._meeting(60)
        rem = call_reminders.upsert_for_meeting(self.s, m, enabled=True, offset_minutes=15, commit=True)
        self.assertEqual(rem.status, "pending")
        gap = call_reminders.as_utc(rem.event_at) - call_reminders.as_utc(rem.remind_at)
        self.assertEqual(gap, timedelta(minutes=15))

    def test_cancelling_meeting_cancels_reminder(self):
        m = self._meeting(60)
        rem = call_reminders.upsert_for_meeting(self.s, m, commit=True)
        m.status = "Cancelled"
        call_reminders.upsert_for_meeting(self.s, m, commit=True)
        self.s.refresh(rem)
        self.assertEqual(rem.status, "cancelled")

    def test_b2c_demo_gets_reminder_15_min_before(self):
        from addons.institute.models import LeadDemoSession
        demo = LeadDemoSession(tenant_id=self.tid, lead_id=self.lead.id,
                               scheduled_at=(_now() + timedelta(minutes=90)).replace(tzinfo=None))
        self.s.add(demo)
        self.s.commit()
        rem = call_reminders.upsert_for_institute_session(
            self.s, source_type="demo_session", record=demo, lead=self.lead, commit=True)
        gap = call_reminders.as_utc(rem.event_at) - call_reminders.as_utc(rem.remind_at)
        self.assertEqual(gap, timedelta(minutes=15))

    def test_sweep_places_reminder_call_when_due(self):
        m = self._meeting(10)  # event in 10 min -> 15-min reminder is already due
        call_reminders.upsert_for_meeting(self.s, m, commit=True)
        fake_call = mock.Mock(id=77)
        flags = {"calls": True, "calling_reminders": True}
        with mock.patch("modules.call_reminders.features.effective_features", return_value=flags), \
             mock.patch("routers.voice_agent.start_quick_call", return_value=(mock.Mock(), fake_call)) as dial, \
             mock.patch("modules.call_reminders._notify_crm_team"):
            out = call_reminders.sweep_due_reminders(engine=S.ENGINE)
        self.assertEqual(out["processed"], 1)
        self.assertEqual(out["calls_placed"], 1)
        kwargs = dial.call_args.kwargs
        self.assertEqual(kwargs["to_number"], PHONE)
        self.assertTrue(kwargs["reminder_info"]["is_reminder"])
        # A second sweep must not call again.
        with mock.patch("modules.call_reminders.features.effective_features", return_value=flags), \
             mock.patch("routers.voice_agent.start_quick_call") as dial2:
            self.assertEqual(call_reminders.sweep_due_reminders(engine=S.ENGINE)["processed"], 0)
            dial2.assert_not_called()

    def test_sweeper_thread_is_skipped_on_test_engine(self):
        call_reminders._SWEEPER_STARTED = False
        call_reminders.start_background_sweeper()
        self.assertFalse(call_reminders._SWEEPER_STARTED)


if __name__ == "__main__":
    unittest.main()
