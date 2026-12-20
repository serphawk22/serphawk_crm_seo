from datetime import datetime

from sqlmodel import Session, select

from database import CallLog, Lead, Meeting, Notification, SalesDailyReport, User
from tests import _support as S
from tests._fixtures import TenantIsolationBase


class SalesDailyReports(TenantIsolationBase):
    def setUp(self):
        super().setUp()
        self.work_date = "2025-06-14"
        with Session(S.ENGINE) as session:
            self.salesperson = User(
                tenant_id=2,
                email="rep@reports.test",
                password="x",
                name="Report Rep",
                role="Sales",
            )
            session.add(self.salesperson)
            session.commit()
            session.refresh(self.salesperson)
            work_day = datetime(2025, 6, 14, 10, 0)
            session.add_all(
                [
                    CallLog(
                        tenant_id=2,
                        phone_number="+10000000000",
                        assigned_to=str(self.salesperson.id),
                        created_by=self.salesperson.id,
                        createdAt=work_day,
                    ),
                    Lead(
                        tenant_id=2,
                        owner_id=self.salesperson.id,
                        company_name="Report lead",
                        source="Referral",
                        is_converted=True,
                        created_at=work_day,
                        updated_at=work_day,
                    ),
                    Lead(
                        tenant_id=2,
                        owner_id=self.salesperson.id,
                        company_name="Older conversion",
                        is_converted=True,
                        created_at=datetime(2025, 6, 13, 10, 0),
                        updated_at=work_day,
                    ),
                    Meeting(
                        tenant_id=2,
                        title="Report demo",
                        host_id=self.salesperson.id,
                        scheduled_at=work_day,
                    ),
                ]
            )
            session.commit()
            self.salesperson_id = self.salesperson.id

    def test_salesperson_submits_crm_counts_and_admin_is_notified(self):
        response = self.client.post(
            "/task-sheet/reports",
            headers={"X-User-ID": str(self.salesperson_id)},
            json={"work_date": self.work_date, "user_id": self.users[3]},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        report = payload["report"]
        self.assertEqual(report["user_id"], self.salesperson_id)
        self.assertEqual(report["metrics"]["calls_count"], 1)
        self.assertEqual(report["metrics"]["meetings_count"], 1)
        self.assertEqual(report["metrics"]["new_leads_count"], 1)
        self.assertEqual(report["metrics"]["converted_leads_count"], 1)
        self.assertEqual(report["metrics"]["enrollments_count"], 0)
        self.assertEqual(report["details"]["conversion_basis"],
                         "Current conversion status among leads created on work_date; conversion timestamps are not tracked for CRM leads.")
        self.assertEqual(report["details"]["leads"][0]["source"], "Referral")
        self.assertEqual(payload["admin_notifications_sent"], 1)

        repeated = self.client.post(
            "/task-sheet/reports",
            headers={"X-User-ID": str(self.salesperson_id)},
            json={"work_date": self.work_date},
        )
        self.assertEqual(repeated.status_code, 200, repeated.text)

        with Session(S.ENGINE) as session:
            saved = session.exec(
                select(SalesDailyReport).where(
                    SalesDailyReport.user_id == self.salesperson_id,
                    SalesDailyReport.work_date == self.work_date,
                )
            ).all()
            notification = session.exec(
                select(Notification).where(
                    Notification.user_id == self.users[2],
                    Notification.title == "Sales daily report submitted",
                )
            ).first()
        self.assertEqual(len(saved), 1)
        self.assertIsNotNone(notification)
        self.assertIn("daily-reports", notification.link)
        self.assertIn("1 converted leads in that cohort", notification.message)

        activity = self.client.get(
            "/task-sheet/today-activity",
            headers={"X-User-ID": str(self.salesperson_id)},
            params={"work_date": self.work_date},
        )
        self.assertEqual(activity.status_code, 200, activity.text)
        self.assertEqual(activity.json()["metrics"]["converted_leads_count"], 1)
        self.assertIn("scheduled in CRM", activity.json()["summary"])
        self.assertNotIn("Conducted 1 meeting", activity.json()["summary"])

        admin_response = self.client.get(
            "/task-sheet/reports",
            headers=self.as_tenant(2),
            params={"work_date": self.work_date, "user_id": self.salesperson_id},
        )
        self.assertEqual(admin_response.status_code, 200, admin_response.text)
        self.assertEqual(len(admin_response.json()["reports"]), 1)

    def test_salesperson_cannot_read_another_users_reports_and_tenants_are_isolated(self):
        submitted = self.client.post(
            "/task-sheet/reports",
            headers={"X-User-ID": str(self.salesperson_id)},
            json={"work_date": self.work_date},
        )
        self.assertEqual(submitted.status_code, 200, submitted.text)

        own_view = self.client.get(
            "/task-sheet/reports",
            headers={"X-User-ID": str(self.salesperson_id)},
            params={"work_date": self.work_date, "user_id": self.users[2]},
        )
        self.assertEqual(own_view.status_code, 200, own_view.text)
        self.assertEqual(
            [report["user_id"] for report in own_view.json()["reports"]],
            [self.salesperson_id],
        )

        other_tenant_view = self.client.get(
            "/task-sheet/reports",
            headers=self.as_tenant(3),
            params={"work_date": self.work_date},
        )
        self.assertEqual(other_tenant_view.status_code, 200, other_tenant_view.text)
        self.assertEqual(other_tenant_view.json()["reports"], [])

    def test_invalid_report_date_is_rejected(self):
        response = self.client.post(
            "/task-sheet/reports",
            headers={"X-User-ID": str(self.salesperson_id)},
            json={"work_date": "not-a-date"},
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    import unittest

    unittest.main()
