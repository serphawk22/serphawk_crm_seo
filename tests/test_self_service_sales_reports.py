import csv
import io
from datetime import datetime

from sqlmodel import Session

from addons.business_suite.ai_reports import _resolve_self_report_period
from database import CallLog, Deal, Lead, Meeting, User
from modules import features, tenant_settings
from tests import _support as S
from tests._fixtures import TenantIsolationBase


class SelfServiceSalesReports(TenantIsolationBase):
    def setUp(self):
        super().setUp()
        features.invalidate()
        tenant_settings.invalidate()
        self.addCleanup(features.invalidate)
        self.addCleanup(tenant_settings.invalidate)
        with Session(S.ENGINE) as session:
            features.set_features(session, 2, {"reports": False, "task_sheet": True})
            tenant_settings.update_settings(
                session, 2, {"sales_module_access": {"reports": False, "task_sheet": True}}
            )
            self.rep = User(
                tenant_id=2,
                email="self-report@tenant.test",
                password="x",
                name="Self Report Rep",
                role="Sales",
            )
            coworker = User(
                tenant_id=2,
                email="coworker@tenant.test",
                password="x",
                name="Coworker",
                role="Sales",
            )
            other_tenant_rep = User(
                tenant_id=3,
                email="other-report@tenant.test",
                password="x",
                name="Other Tenant Rep",
                role="Sales",
            )
            session.add_all([self.rep, coworker, other_tenant_rep])
            session.commit()
            for rep in (self.rep, coworker, other_tenant_rep):
                session.refresh(rep)
            self.rep_id = self.rep.id
            self.coworker_id = coworker.id
            self.other_tenant_rep_id = other_tenant_rep.id

            june_14 = datetime(2025, 6, 14, 10)
            june_30 = datetime(2025, 6, 30, 11)
            july_1 = datetime(2025, 7, 1, 11)
            for tenant_id, rep, workday, phone in (
                (2, self.rep, june_14, "+10000000001"),
                (2, self.rep, june_30, "+10000000002"),
                (2, coworker, june_14, "+10000000003"),
                (3, other_tenant_rep, june_14, "+10000000004"),
            ):
                session.add(
                    CallLog(
                        tenant_id=tenant_id,
                        phone_number=phone,
                        assigned_to=str(rep.id),
                        created_by=rep.id,
                        createdAt=workday,
                    )
                )
            session.add_all(
                [
                    Lead(
                        tenant_id=2,
                        owner_id=self.rep.id,
                        company_name="Self report lead",
                        source="Referral",
                        is_converted=True,
                        created_at=june_14,
                        updated_at=june_14,
                    ),
                    Lead(
                        tenant_id=2,
                        owner_id=self.rep.id,
                        company_name="Older conversion",
                        source="Referral",
                        is_converted=True,
                        created_at=datetime(2025, 5, 30, 10),
                        updated_at=june_14,
                    ),
                    Lead(
                        tenant_id=2,
                        owner_id=coworker.id,
                        company_name="Coworker lead",
                        created_at=june_14,
                    ),
                    Lead(
                        tenant_id=3,
                        owner_id=other_tenant_rep.id,
                        company_name="Other tenant lead",
                        created_at=june_14,
                    ),
                    Meeting(
                        tenant_id=2,
                        title="Self report meeting",
                        host_id=self.rep.id,
                        scheduled_at=june_14,
                    ),
                    Deal(
                        tenant_id=2,
                        title="Self report win",
                        value=800,
                        final_value=750,
                        stage="Closed Won",
                        assigned_to=self.rep.id,
                        client_id=self.clients[2],
                        created_at=june_14,
                        updated_at=june_14,
                        won_at=june_14,
                    ),
                    Deal(
                        tenant_id=2,
                        title="Self report July deal",
                        value=300,
                        stage="Negotiation",
                        assigned_to=self.rep.id,
                        client_id=self.clients[2],
                        created_at=july_1,
                        updated_at=july_1,
                    ),
                ]
            )
            session.commit()

    def post_report(self, prompt, path="/task-sheet/my-sales-report", **extra):
        return self.client.post(
            path,
            headers={"X-User-ID": str(self.rep_id)},
            json={"prompt": prompt, **extra},
        )

    def test_salesperson_can_use_task_sheet_reports_without_general_reports_access(self):
        response = self.client.get(
            "/me/features", headers={"X-User-ID": str(self.rep_id)}
        )
        self.assertEqual(response.status_code, 200, response.text)
        enabled = response.json()["features"]
        self.assertFalse(enabled["reports"])
        self.assertTrue(enabled["task_sheet"])

    def test_self_report_is_scoped_to_logged_in_salesperson_and_tenant(self):
        response = self.post_report(
            "Daily report for 2025-06-14",
            path="/task-sheet/my-sales-report",
            user_id=self.coworker_id,
            rep_id=self.other_tenant_rep_id,
        )
        self.assertEqual(response.status_code, 200, response.text)
        report = response.json()
        self.assertEqual(report["salesperson"], "Self Report Rep")
        self.assertEqual(report["metrics"]["calls_count"], 1)
        self.assertEqual(report["metrics"]["new_leads_count"], 1)
        self.assertEqual(report["metrics"]["converted_leads_count"], 1)
        self.assertEqual(report["lead_sources"], [
            {"source": "Referral", "leads": 1, "converted": 1, "conversion_rate": 100.0}
        ])
        self.assertEqual(report["metrics"]["meetings_count"], 1)
        self.assertEqual(report["metrics"]["won_deals_count"], 1)
        self.assertEqual(report["metrics"]["won_revenue"], 750)
        self.assertNotIn("Coworker", response.text)
        self.assertNotIn("Other tenant", response.text)

    def test_sales_instance_dashboard_applies_selected_dates_and_source_cohort(self):
        response = self.client.get(
            "/analytics/salesperson/dashboard",
            headers={"X-User-ID": str(self.rep_id)},
            params={"start_date": "2025-06-14", "end_date": "2025-06-14"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        report = response.json()
        self.assertEqual(report["kpis"]["assigned_leads"], 1)
        self.assertEqual(report["kpis"]["converted_leads"], 1)
        self.assertEqual(report["lead_sources_report"][0]["source"], "Referral")
        self.assertEqual(report["lead_sources_report"][0]["total_leads"], 1)
        self.assertEqual(report["report_period"]["start_date"], "2025-06-14")
        self.assertEqual(report["report_period"]["end_date"], "2025-06-14")

    def test_prompt_selects_daily_and_monthly_calendar_periods(self):
        daily = self.post_report("My daily sales report for 2025-06-14").json()
        self.assertEqual(daily["report_type"], "daily")
        self.assertEqual(daily["period_start"], "2025-06-14")
        self.assertEqual(daily["period_end"], "2025-06-14")

        monthly = self.post_report("Generate my monthly sales report for 2025-06").json()
        self.assertEqual(monthly["report_type"], "monthly")
        self.assertEqual(monthly["period_start"], "2025-06-01")
        self.assertEqual(monthly["period_end"], "2025-06-30")
        self.assertEqual(monthly["metrics"]["calls_count"], 2)

    def test_prompt_period_parser_supports_relative_daily_and_monthly_requests(self):
        self.assertEqual(
            _resolve_self_report_period("today's daily report", today=datetime(2025, 6, 14).date()),
            ("daily", datetime(2025, 6, 14).date(), datetime(2025, 6, 14).date()),
        )
        self.assertEqual(
            _resolve_self_report_period("monthly report", today=datetime(2025, 6, 14).date()),
            ("monthly", datetime(2025, 6, 1).date(), datetime(2025, 6, 30).date()),
        )
        self.assertEqual(
            _resolve_self_report_period("sales report for June 2025"),
            ("monthly", datetime(2025, 6, 1).date(), datetime(2025, 6, 30).date()),
        )
        self.assertEqual(
            _resolve_self_report_period("last week's sales report", today=datetime(2025, 6, 14).date()),
            ("weekly", datetime(2025, 6, 2).date(), datetime(2025, 6, 8).date()),
        )
        self.assertEqual(
            _resolve_self_report_period("report for 2025-06-01 to 2025-06-14"),
            ("custom", datetime(2025, 6, 1).date(), datetime(2025, 6, 14).date()),
        )
        invalid = self.post_report("Daily report for 2025-02-31")
        self.assertEqual(invalid.status_code, 422)
        invalid_range = self.post_report("Report for 2025-06-14 to 2025-06-01")
        self.assertEqual(invalid_range.status_code, 422)
        unsupported = self.post_report("My yearly report")
        self.assertEqual(unsupported.status_code, 422)

    def test_legacy_call_assignment_by_name_is_not_treated_as_self(self):
        workday = datetime(2025, 6, 14, 10)
        with Session(S.ENGINE) as session:
            session.add(CallLog(
                tenant_id=2,
                phone_number="+10000000005",
                assigned_to="Self Report Rep",
                created_by=None,
                createdAt=workday,
            ))
            session.commit()

        report = self.post_report("Daily report for 2025-06-14").json()
        self.assertEqual(report["metrics"]["calls_count"], 1)

    def test_export_is_downloadable_csv_with_period_and_metrics(self):
        response = self.post_report(
            "Monthly report for 2025-06",
            path="/task-sheet/my-sales-report/export",
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.headers["content-type"].startswith("text/csv"))
        self.assertIn('attachment; filename="sales-report-monthly-2025-06-01.csv"', response.headers["content-disposition"])
        rows = list(csv.reader(io.StringIO(response.text)))
        self.assertIn(["Period start", "2025-06-01"], rows)
        self.assertIn(["Period end", "2025-06-30"], rows)
        self.assertIn(["Calls logged", "2"], rows)
        self.assertIn(["Deals won", "1"], rows)
        self.assertIn(["Won revenue", "750.0"], rows)


if __name__ == "__main__":
    import unittest

    unittest.main()
