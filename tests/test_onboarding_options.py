"""Platform onboarding choices remain reachable with a signed operator session."""
from sqlmodel import Session

from database import User
from modules import auth_tokens, onboarding
from tests import _support as S
from tests._fixtures import TenantIsolationBase


class OnboardingOptions(TenantIsolationBase):
    def setUp(self):
        super().setUp()
        with Session(S.ENGINE) as session:
            operator = User(email="options@platform.test", password="test-hash", role="SuperAdmin")
            session.add(operator)
            session.commit()
            session.refresh(operator)
            self.operator_headers = {"Authorization": f"Bearer {auth_tokens.issue_token(operator.id, operator.password)}"}

    def test_operator_choices_recommend_one_of_the_current_setups(self):
        response = self.client.get("/superadmin/onboarding/options", headers=self.operator_headers)
        self.assertEqual(response.status_code, 200, response.text)
        options = response.json()
        self.assertEqual(options["countries"], onboarding.options()["countries"])
        recommendations = {item["key"]: item["preset"] for item in options["industries"]}
        self.assertEqual(recommendations["education"], "institute")
        self.assertEqual(recommendations["logistics"], "serphawk")

    def test_catalog_exposes_only_three_client_setups(self):
        response = self.client.get("/superadmin/features/catalog", headers=self.operator_headers)
        self.assertEqual(response.status_code, 200, response.text)
        setups = response.json()["presets"]
        self.assertEqual([item["label"] for item in setups], ["SerpHawk Flagship", "Institute", "Everything"])
        flagship, institute, everything = (set(item["features"]) for item in setups)
        self.assertTrue({"leads", "clients", "command_center"} <= flagship)
        self.assertFalse({"institute", "dashboard_b2c"} & flagship)
        self.assertTrue({"institute", "dashboard_b2c", "leads", "invoices", "followup_board"} <= institute)
        self.assertFalse({"command_center", "clients", "proposals", "inventory"} & institute)
        self.assertTrue(flagship | institute <= everything)

    def test_admissions_login_requires_a_setup_with_institute(self):
        body = {"name": "academy", "account_role": "Admissions",
                "admin_email": "admissions@academy.test", "admin_name": "Admissions"}
        url = "/superadmin/tenants"
        blocked = self.client.post(url, headers=self.operator_headers, json={**body, "preset": "serphawk"})
        self.assertEqual(blocked.status_code, 422, blocked.text)
        created = self.client.post(url, headers=self.operator_headers, json={**body, "preset": "institute"})
        self.assertEqual(created.status_code, 200, created.text)
        login = self.client.post("/login", json={"email": body["admin_email"],
                                                 "password": created.json()["generated_admin_password"]})
        self.assertEqual(login.status_code, 200, login.text)
        self.assertEqual(login.json()["user"]["role"], "Admissions")
        headers = {"Authorization": "Bearer " + login.json()["token"]}
        self.assertEqual(self.client.get("/admissions/students", headers=headers).status_code, 200)

    def test_options_require_platform_authorization(self):
        self.assertEqual(self.client.get("/superadmin/onboarding/options").status_code, 401)
        self.assertEqual(self.client.get("/superadmin/onboarding/options", headers=self.as_tenant(2)).status_code, 403)
