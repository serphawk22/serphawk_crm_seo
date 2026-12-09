from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest import mock

from sqlmodel import Session

from addons.recruitment.models import Application, Candidate, JoiningHandoff, Offer, Requisition, utcnow
from database import User
from modules import auth_tokens, features
from tests import _support as S
from tests._fixtures import TenantIsolationBase


class HRMS(TenantIsolationBase):
    def setUp(self):
        dispatch = mock.patch("modules.auto_calling._enqueue")
        dispatch.start()
        self.addCleanup(dispatch.stop)
        super().setUp()
        self.addCleanup(features.invalidate)
        with Session(S.ENGINE) as session:
            features.set_features(session, 2, {"hrms": True})
            features.set_features(session, 3, {"hrms": True})
        self.admin = self.token(self.users[2], "x")
        self.other = self.token(self.users[3], "x")
        self.day = utcnow().date()

    @staticmethod
    def token(user_id, password):
        return {"Authorization": "Bearer " + auth_tokens.issue_token(user_id, password)}

    def user(self, name):
        with Session(S.ENGINE) as session:
            row = User(tenant_id=2, email=f"{name}@hrms.test", name=name, password="fixture", role="Employee")
            session.add(row)
            session.commit()
            return row.id, self.token(row.id, "fixture")

    def call(self, method, path, body=None, *, headers=None, status=200, **kwargs):
        response = self.client.request(method, "/hrms" + path, headers=headers or self.admin, json=body, **kwargs)
        self.assertEqual(response.status_code, status, response.text)
        return response.json() if response.headers.get("content-type", "").startswith("application/json") else response

    def employee(self, name, account=None, manager=None):
        units = [self.call("POST", "/organization", {"kind": kind, "name": value}, status=201)["id"]
                 for kind, value in (("Department", "Operations"), ("Designation", "Analyst"), ("Location", "HQ"),
                                     ("Employment type", "Full time"))]
        return self.call("POST", "/employees", {
            "name": name, "account_id": account, "manager_id": manager, "joined_on": str(self.day - timedelta(days=30)),
            **dict(zip(("department_id", "designation_id", "location_id", "employment_type_id"), units)),
        }, status=201)

    def test_signed_entitlement_employee_scope_and_candidate_handoff(self):
        self.call("GET", "/me", headers=self.as_tenant(2), status=401)
        self.call("GET", "/me", headers=self.token(self.users[1], "x"), status=403)
        account, person = self.user("recruitment-hire")
        with Session(S.ENGINE) as session:
            job = Requisition(tenant_id=2, code="FIN-01", title="Finance", department="Operations",
                              manager_id=self.users[2], recruiter_id=self.users[2], vacancies=1)
            candidate = Candidate(tenant_id=2, name="Pat", email="pat@example.test", first_source_date=self.day,
                                  recruiter_id=self.users[2], source="Other")
            session.add_all([job, candidate])
            session.flush()
            application = Application(tenant_id=2, candidate_id=candidate.id, requisition_id=job.id,
                                      recruiter_id=self.users[2], stage="Joined")
            session.add(application)
            session.flush()
            offer = Offer(tenant_id=2, application_id=application.id, status="Accepted", expires_on=self.day,
                          revision=1, terms={"department": "Operations", "designation": "Analyst", "location": "HQ"})
            session.add(offer)
            session.flush()
            handoff = JoiningHandoff(tenant_id=2, application_id=application.id, candidate_id=candidate.id,
                                     requisition_id=job.id, offer_id=offer.id, joined_on=self.day)
            session.add(handoff)
            session.commit()
            handoff_id = handoff.id
        self.assertEqual(self.call("GET", "/handoffs")[0]["id"], handoff_id)
        result = self.call("POST", f"/handoffs/{handoff_id}/convert", {"account_id": account})
        self.assertEqual(self.call("POST", f"/handoffs/{handoff_id}/convert", {}), result)
        self.assertEqual(self.call("GET", "/me", headers=person)["employee_id"], result["id"])
        self.call("GET", f"/employees/{result['id']}", headers=self.other, status=404)
        self.assertEqual(self.call("GET", "/handoffs"), [])

    def test_onboarding_task_assignment_and_non_hr_access(self):
        employee = self.employee("New employee")
        owner_id, owner = self.user("onboarding-owner")
        self.call("GET", "/me", headers=owner, status=403)
        task = self.call("POST", f"/employees/{employee['id']}/onboarding", {
            "owner_id": owner_id, "title": "Acknowledge company policy", "kind": "Policy acknowledgement",
            "due_on": str(self.day),
        }, status=201)
        self.assertEqual(self.call("GET", "/me", headers=owner)["role"], "Task assignee")
        self.call("GET", f"/employees/{employee['id']}", headers=owner, status=404)
        self.assertEqual(self.call("GET", "/onboarding", headers=owner)[0]["id"], task["id"])
        self.assertEqual(self.call("GET", "/reminders", headers=owner)[0]["kind"], "Onboarding due")
        self.call("PATCH", f"/onboarding/{task['id']}", {"completed": True, "remarks": "Policy read"}, headers=owner)
        self.assertEqual(self.call("GET", "/reminders", headers=owner), [])

    def test_attendance_review_and_leave_ledger(self):
        manager_account, manager = self.user("manager")
        manager_row = self.employee("Manager", manager_account)
        uid, person = self.user("analyst")
        row = self.employee("Analyst", uid, manager_row["id"])
        self.call("POST", "/attendance/punch", {"kind": "Out"}, headers=person, status=409)
        self.call("POST", "/attendance/punch", {"kind": "In"}, headers=person)
        self.call("POST", "/attendance/punch", {"kind": "Out"}, headers=person)
        correction = self.call("POST", "/attendance/corrections", {
            "day": str(self.day), "reason": "Correct punch", "punches": [str(self.day) + "T09:00:00Z", str(self.day) + "T17:00:00Z"],
        }, headers=person, status=201)
        self.call("POST", f"/attendance/corrections/{correction['id']}/decision", {"decision": "Approve", "note": "Confirmed"},
                  headers=manager)
        totals = self.call("GET", f"/attendance?start={self.day}&end={self.day}&employee_id={row['id']}", headers=manager)["totals"]
        self.assertEqual(totals["work_minutes"], 480)
        leave_day = self.day + timedelta(days=(7 - self.day.weekday()) % 7)
        leave_type = self.call("PUT", "/leave/types", {"name": "Annual", "paid": True, "approval": "Manager then HR"})
        self.call("POST", f"/employees/{row['id']}/leave-ledger", {
            "type_id": leave_type["id"], "reference": "Opening", "effective_on": str(leave_day), "units": 5,
            "reason": "Opening balance", "kind": "Grant",
        }, status=201)
        request = {"type_id": leave_type["id"], "starts_on": str(leave_day), "ends_on": str(leave_day), "reason": "Personal leave"}
        submitted = self.call("POST", "/leave/requests", request, headers=person, status=201)
        self.call("POST", "/leave/requests", request, headers=person, status=409)
        path = f"/leave/requests/{submitted['id']}/decision"
        self.call("POST", path, {"decision": "Approve", "note": "Manager approved"}, status=403)
        self.call("POST", path, {"decision": "Approve", "note": "Manager approved"}, headers=manager)
        self.assertEqual(self.call("POST", path, {"decision": "Approve", "note": "HR approved"})["status"], "Approved")
        self.assertEqual(self.call("GET", f"/employees/{row['id']}/leave-balances", headers=person)[0]["remaining"], "4.00")
        self.call("POST", path, {"decision": "Cancel", "note": "Cancelled"})
        self.assertEqual(self.call("GET", f"/employees/{row['id']}/leave-balances", headers=person)[0]["remaining"], "5.00")

    def test_effective_changes_and_performance(self):
        manager_id, manager = self.user("reviewer")
        mgr = self.employee("Manager", manager_id)
        uid, person = self.user("reviewee")
        employee = self.employee("Employee", uid, mgr["id"])
        change = self.call("POST", f"/employees/{employee['id']}/changes", {
            "effective_on": str(self.day), "reason": "Contact update", "kind": "Profile update", "changes": {"phone": "5555555"},
        }, status=201, headers=person)
        self.call("POST", f"/changes/{change['id']}/apply", status=409)
        self.call("POST", f"/changes/{change['id']}/decision", {"decision": "Approve"}, headers=manager)
        self.call("POST", f"/changes/{change['id']}/apply")
        self.assertEqual(self.call("GET", f"/employees/{employee['id']}", headers=person)["phone"], "5555555")
        cycle = self.call("POST", "/performance/cycles", {
            "name": "Review", "starts_on": str(self.day), "ends_on": str(self.day), "competencies": ["Skills"],
        }, status=201)
        review = self.call("PUT", "/performance/goals", {
            "employee_id": employee["id"], "cycle_id": cycle["id"], "goals": [{"title": "Quality", "target": "90 percent"}],
        }, headers=person)
        url = f"/performance/reviews/{review['id']}/decision"
        self.call("POST", url, {"action": "Self assessment", "rating": 4, "competencies": {"Skills": 4}}, headers=person)
        self.call("POST", url, {"action": "Manager assessment", "rating": 4, "competencies": {"Skills": 5}}, headers=manager)
        self.assertNotIn("manager_assessment", self.call("GET", "/performance/reviews", headers=person)[0])
        self.call("POST", url, {"action": "Moderate"})
        self.assertEqual(self.call("POST", url, {"action": "Acknowledge"}, headers=person)["status"], "Acknowledged")

    def test_private_files_payroll_and_exit(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        config = mock.patch.dict("os.environ", {"RECRUITMENT_LOCAL_FILES": folder.name})
        config.start()
        self.addCleanup(config.stop)
        uid, person = self.user("payee")
        employee = self.employee("Payee", uid)
        eid = employee["id"]
        admin2, payroll = self.user("payroll")
        self.call("PUT", f"/staff/{admin2}", {"role": "Payroll"})
        document = self.call("POST", f"/employees/{eid}/documents", status=201, headers=person, data={"category": "Bank details"},
                             files={"file": ("test.pdf", b"%PDF-1.5 fixture")})
        self.call("GET", f"/documents/{document['id']}/download", headers=self.other, status=404)
        self.assertEqual(self.call("GET", f"/documents/{document['id']}/download", headers=payroll).content, b"%PDF-1.5 fixture")
        salary = self.call("POST", f"/employees/{eid}/salary", {"effective_on": str(self.day), "currency": "INR",
                                                                "earnings": {"Base": "100.50"}}, status=201, headers=payroll)
        approval = f"/employees/{eid}/salary/{salary['id']}/approve"
        self.call("POST", approval, headers=payroll, status=403)
        self.call("POST", approval)
        run = self.call("POST", "/payroll", {"name": "Local period", "starts_on": str(self.day), "ends_on": str(self.day)},
                        status=201, headers=payroll)
        line = self.call("PUT", f"/payroll/{run['id']}/lines", {"employee_id": eid, "deductions": {"Adjustment": "0.50"}}, headers=payroll)
        self.assertEqual(line["net"], "100.00")
        self.call("GET", f"/payslips/{line['id']}/pdf", headers=person, status=409)
        self.call("GET", f"/payslips/{line['id']}/pdf", headers=self.other, status=404)
        self.call("POST", f"/payroll/{run['id']}/decision", {"decision": "Review"}, headers=payroll)
        self.call("POST", f"/payroll/{run['id']}/decision", {"decision": "Approve"}, headers=payroll, status=403)
        self.call("POST", f"/payroll/{run['id']}/decision", {"decision": "Approve"})
        self.assertTrue(self.call("GET", f"/payslips/{line['id']}/pdf", headers=person).content.startswith(b"%PDF"))
        case = self.call("POST", "/separations", {"employee_id": eid, "last_day": str(self.day),
                                                  "kind": "Resignation", "reason": "Moving"}, headers=person, status=201)
        self.call("POST", f"/separations/{case['id']}/decision", {"action": "Approve"})
        task = self.call("POST", f"/separations/{case['id']}/clearance", {"owner_id": self.users[2],
                         "category": "Access revocation", "title": "Confirm access removal", "due_on": str(self.day)}, status=201)
        completion = {"action": "Complete", "exit_date": str(self.day), "rehire_eligible": True}
        self.call("POST", f"/separations/{case['id']}/decision", completion, status=409)
        self.call("PATCH", f"/clearance/{task['id']}", {"completed": True})
        self.call("POST", f"/separations/{case['id']}/decision", completion)
        self.call("GET", "/me", headers=person, status=403)
        self.assertEqual(self.call("GET", f"/employees/{eid}")["status"], "Exited")
