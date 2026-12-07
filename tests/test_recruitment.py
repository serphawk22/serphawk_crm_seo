import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest import mock
from zipfile import ZipFile

from sqlmodel import Session

from addons.recruitment.models import utcnow
from database import Tenant, User
from modules import auth_tokens, features
from tests import _support as S
from tests._fixtures import TenantIsolationBase


class RecruitmentTest(TenantIsolationBase):
    def setUp(self):
        dispatch = mock.patch("modules.auto_calling._enqueue")
        dispatch.start()
        self.addCleanup(dispatch.stop)
        super().setUp()
        self.addCleanup(features.invalidate)
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict("os.environ", {"RECRUITMENT_LOCAL_FILES": folder.name})
        env.start()
        self.addCleanup(env.stop)
        with Session(S.ENGINE) as session:
            features.set_features(session, 2, {"recruitment": True})
            features.set_features(session, 3, {"recruitment": True})
        self.headers = self.token(self.users[2], "x")
        self.other = self.token(self.users[3], "x")

    @staticmethod
    def token(user_id, password_hash):
        return {"Authorization": "Bearer " + auth_tokens.issue_token(user_id, password_hash)}

    def call(self, method, path, status=200, body=None, headers=None, **kwargs):
        response = self.client.request(method, "/recruitment" + path, headers=headers or self.headers,
                                       json=body, **kwargs)
        self.assertEqual(response.status_code, status, response.text)
        return response

    def member(self, role):
        with Session(S.ENGINE) as session:
            user = User(tenant_id=2, email=role.lower().replace(" ", ".") + "@t2.test", password="fixture", role="Employee")
            session.add(user)
            session.commit()
            user_id = user.id
        self.call("PUT", "/staff/" + str(user_id), body={"role": role})
        return user_id, self.token(user_id, "fixture")

    def job(self, code, manager=None):
        job = self.call("POST", "/jobs", 201, {"code": code, "title": code, "department": "Finance",
                        "recruiter_id": self.users[2], "manager_id": manager or self.users[2], "vacancies": 1}).json()
        self.call("POST", f"/jobs/{job['id']}/decision", body={"status": "Open"})
        return job["id"]

    def candidate(self, email="ari@example.test"):
        return self.call("POST", "/candidates", 201, {"name": "Ari Doe", "email": email, "phone": "+91 1234567890",
                                                               "source": "Referral", "current_ctc": 12345}).json()["id"]

    def application(self, job, candidate):
        return self.call("POST", "/applications", 201, {"requisition_id": job, "candidate_id": candidate}).json()["id"]

    def test_signed_identity_entitlement_and_cross_tenant(self):
        self.call("GET", "/me", 401, headers=self.as_tenant(2))
        self.call("GET", "/me", 403, headers=self.token(self.users[1], "x"))
        cid = self.candidate()
        self.call("GET", f"/candidates/{cid}", 404, headers=self.other)
        self.assertEqual(self.call("GET", "/candidates?q=ari", headers=self.other).json(), [])
        self.assertEqual(self.call("GET", "/dashboard", headers=self.other).json()["total_candidates"], 0)

    def test_recruitment_workflow_and_joining_retry(self):
        cid = self.candidate()
        first = self.application(self.job("Accounts Receivable"), cid)
        hiring_manager, manager_token = self.member("Hiring Manager")
        second_job = self.job("Senior Finance", hiring_manager)
        second = self.application(second_job, cid)
        self.call("POST", f"/applications/{first}/stage", body={"status": "Rejected", "reason": "Seniority"})
        self.call("POST", f"/applications/{second}/stage", body={"status": "Shortlisted"})
        self.assertEqual(self.call("GET", "/candidates?status=Rejected").json()[0]["id"], cid)
        interviewer_id, interviewer = self.member("Interviewer")
        start = utcnow() - timedelta(days=3)
        payload = {"round_name": "HR screening", "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=1)).isoformat(),
                   "timezone": "UTC", "mode": "Online", "destination": "https://meet.example.test/finance", "panel_ids": [interviewer_id]}
        interview = self.call("POST", f"/applications/{second}/interviews", 201, payload).json()["id"]
        current = {**payload, "round_name": "Technical round 1", "reason": "Panel change"}
        self.call("PATCH", f"/interviews/{interview}", body=current)
        self.assertIn("BEGIN:VCALENDAR", self.call("GET", f"/interviews/{interview}/calendar.ics", headers=interviewer).text)
        self.call("POST", f"/interviews/{interview}/decision", body={"status": "Completed"})
        self.call("PUT", f"/interviews/{interview}/feedback", headers=interviewer, body={
            "recommendation": "Proceed to Next Round", "overall": 4, "ratings": {"Role skills": 4, "Communication": 5},
            "comments": "Confidential ledger experience",
        })
        self.call("GET", f"/candidates/{cid}", 404, headers=interviewer)
        self.call("POST", f"/applications/{second}/stage", body={"status": "Next Round"})
        round_two = self.call("POST", f"/applications/{second}/interviews", 201, {**payload, "round_name": "Final HR round"}).json()["id"]
        self.call("POST", f"/interviews/{round_two}/decision", body={"status": "Completed"})
        self.call("PUT", f"/interviews/{round_two}/feedback", headers=interviewer, body={
            "recommendation": "Proceed to Next Round", "overall": 5, "ratings": {"Role skills": 5, "Communication": 5},
            "comments": "Final round",
        })
        self.call("POST", f"/applications/{second}/stage", body={"status": "Selected"})
        today = utcnow().date()
        offer = {"designation": "Senior Finance", "department": "Finance", "location": "Kochi", "proposed_ctc": 123456,
                 "offer_date": today.isoformat(), "expires_on": (today + timedelta(days=5)).isoformat(),
                 "expected_joining_date": today.isoformat()}
        self.call("POST", f"/applications/{second}/offers", 201, offer)
        revision = self.call("POST", f"/applications/{second}/offers", 201, {**offer, "revision_reason": "Correct CTC"}).json()
        self.assertEqual(revision["revision"], 2)
        self.call("PUT", "/settings", body={"offer_approval": True})
        decision = f"/applications/{second}/offers/{revision['id']}/decision"
        self.call("POST", decision, 409, {"status": "Released"})
        self.call("POST", decision, body={"status": "Pending Approval"})
        self.call("POST", decision, headers=manager_token, body={"status": "Approved"})
        self.call("POST", decision, body={"status": "Released"})
        self.call("POST", decision, body={"status": "Accepted", "reason": "Confirmed in writing"})
        join = f"/applications/{second}/joining"
        result = self.call("POST", join, body={"joined_on": today.isoformat()}).json()
        self.assertEqual(result, self.call("POST", join, body={"joined_on": today.isoformat()}).json())
        profile = self.call("GET", f"/candidates/{cid}").json()
        self.assertEqual({row["stage"] for row in profile["applications"]}, {"Joined", "Rejected"})
        self.assertEqual(len(profile["feedback"]), 2)
        self.assertTrue(any(row["action"] == "interview_rescheduled" for row in profile["timeline"]))
        report = self.call("GET", "/dashboard").json()
        self.assertEqual(report["offers_accepted"], 1)
        self.assertEqual(report["stages"], {"Joined": 1, "Rejected": 1})
        self.assertTrue(self.call("GET", "/reports/export?format=xlsx").content.startswith(b"PK"))
        self.assertTrue(any(item["action"] == "report_exported" for item in self.call("GET", "/audit").json()))

    def test_configurable_approval_levels_and_approver_scope(self):
        manager_id, manager = self.member("Hiring Manager")
        hr_id, hr = self.member("HR Manager")
        self.call("PUT", "/settings", body={"job_approval": True, "additional_job_approvers": [hr_id]})
        job = self.call("POST", "/jobs", 201, {
            "code": "FIN-002", "title": "Finance Associate", "department": "Finance",
            "recruiter_id": self.users[2], "manager_id": manager_id, "vacancies": 1,
        }).json()["id"]
        decision = f"/jobs/{job}/decision"
        self.call("POST", decision, 409, {"status": "Open"})
        self.call("POST", decision, body={"status": "Pending Approval"})
        self.call("POST", decision, 403, {"status": "Open"}, headers=hr)
        halfway = self.call("POST", decision, body={"status": "Open"}, headers=manager).json()
        self.assertEqual((halfway["status"], halfway["approval_step"]), ("Pending Approval", 1))
        self.call("POST", decision, 403, {"status": "Open"}, headers=manager)
        final = self.call("POST", decision, body={"status": "Open"}, headers=hr).json()
        self.assertEqual((final["status"], final["approval_step"]), ("Open", 2))

    def test_spreadsheet_preview_duplicate_and_retry(self):
        cid = self.candidate()
        spreadsheet = b"name,email,phone,source\nExisting,ARI@example.test,,Referral\nNew One,new@example.test,,Website\nBad,bad,,Other\nTwice,new@example.test,,Other\n"
        file = {"file": ("candidates.csv", spreadsheet, "text/csv")}
        preview = self.call("POST", "/candidate-import", files=file).json()
        self.assertEqual([row["status"] for row in preview["rows"]], ["Duplicate", "Ready", "Invalid", "Duplicate"])
        self.assertEqual(preview["rows"][0]["message"]["matches"][0]["id"], cid)
        commit = {"commit": "true", "selected": "3"}
        self.assertEqual(self.call("POST", "/candidate-import", files=file, data=commit).json()["imported"], 1)
        self.assertEqual(self.call("POST", "/candidate-import", files=file, data=commit).json()["imported"], 0)
        workbook = __import__("openpyxl").Workbook()
        workbook.active.append(["name", "email"])
        workbook.active.append(["Excel Candidate", "excel@example.test"])
        stream = BytesIO()
        workbook.save(stream)
        preview = self.call("POST", "/candidate-import", files={"file": ("test.xlsx", stream.getvalue())}).json()
        self.assertEqual(preview["rows"][0]["status"], "Ready")

    def test_private_storage_extraction_search_audit_and_erasure(self):
        cid = self.candidate()
        stream = BytesIO()
        with ZipFile(stream, "w") as archive:
            archive.writestr("word/document.xml", "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
                             "<w:body><w:p><w:r><w:t>Skills: post-merger reconciliation</w:t></w:r></w:p></w:body></w:document>")
        payload = stream.getvalue()
        preview = self.call("POST", "/resumes/preview", files={"file": ("resume.docx", payload)}).json()
        self.assertEqual(preview["suggestions"]["skills"], ["post-merger reconciliation"])
        data = self.call("POST", f"/candidates/{cid}/documents", 201, files={"file": ("resume.docx", payload)}).json()
        self.assertEqual(data["parse_status"], "Needs review")
        self.assertNotIn("object_key", data)
        path = f"/candidates/{cid}/documents/{data['id']}"
        self.assertEqual(self.call("GET", path + "/download").content, payload)
        self.call("GET", path + "/download", 404, headers=self.other)
        results = self.call("GET", "/candidates?q=reconciliation").json()
        self.assertEqual(results[0]["id"], cid)
        self.assertIn("reconciliation", results[0]["snippet"])
        manager_id, manager = self.member("Hiring Manager")
        self.application(self.job("Finance", manager_id), cid)
        self.assertEqual(self.call("GET", "/candidates?q=reconciliation", headers=manager).json(), [])
        self.call("GET", path + "/download", 403, headers=manager)
        self.assertTrue(any(item["action"] == "document_downloaded" for item in self.call("GET", "/audit").json()))
        self.call("POST", f"/candidates/{cid}/purge", 409, {"text": "Approved request"})
        fresh = self.call("POST", "/candidates", 201, {"name": "Erase Me"}).json()["id"]
        self.call("POST", f"/candidates/{fresh}/purge", body={"text": "Consent withdrawn"})
        self.call("GET", f"/candidates/{fresh}", 404)

    def test_pdf_text_and_scanned_resume(self):
        from PIL import Image, ImageDraw, ImageFont
        from reportlab.pdfgen import canvas

        native = BytesIO()
        pdf = canvas.Canvas(native)
        pdf.drawString(40, 750, "Skills: Digital ledger reconciliation")
        pdf.save()
        result = self.call("POST", "/resumes/preview", files={"file": ("text.pdf", native.getvalue())}).json()
        self.assertEqual(result["suggestions"]["skills"], ["Digital ledger reconciliation"])

        image = Image.new("RGB", (1100, 240), "white")
        font = ImageFont.truetype("DejaVuSans.ttf", 55)
        ImageDraw.Draw(image).text((30, 55), "Skills: Financial analysis", fill="black", font=font)
        scanned = BytesIO()
        image.save(scanned, "PDF")
        result = self.call("POST", "/resumes/preview", files={"file": ("scan.pdf", scanned.getvalue())}).json()
        self.assertEqual(result["suggestions"]["skills"], ["Financial analysis"])


@unittest.skipUnless(os.getenv("TEST_POSTGRES_URL"), "Requires disposable Compose Postgres")
class RecruitmentConcurrency(unittest.TestCase):
    def test_parallel_candidate_import_and_screening_transition(self):
        from sqlalchemy import create_engine, text
        from sqlalchemy.engine import make_url
        from sqlmodel import SQLModel

        base = make_url(os.environ["TEST_POSTGRES_URL"])
        database_name = "crm_recruitment_" + uuid4().hex[:12]
        management = create_engine(base, isolation_level="AUTOCOMMIT")
        self.addCleanup(management.dispose)
        with management.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{database_name}"'))

        def drop_test_db():
            with management.connect() as connection:
                connection.execute(text(f'DROP DATABASE "{database_name}"'))

        self.addCleanup(drop_test_db)
        engine = create_engine(base.set(database=database_name))
        self.addCleanup(engine.dispose)
        SQLModel.metadata.create_all(engine)
        self.addCleanup(features.invalidate)
        S.reset_context()
        client = S.main_client(self, engine)
        self.addCleanup(client.close)
        with Session(engine) as session:
            session.add(Tenant(id=2, name="Recruitment test"))
            session.commit()
            user = User(tenant_id=2, role="Admin", email="admin@recruitment.test", password="fixture")
            session.add(user)
            session.commit()
            uid = user.id
            features.set_features(session, 2, {"recruitment": True})
        headers = RecruitmentTest.token(uid, "fixture")

        def upload(_):
            return client.post("/recruitment/candidate-import", headers=headers, data={"commit": "true", "selected": "2"},
                               files={"file": ("candidates.csv", b"name,email\nConcurrent Person,parallel@example.test\n")})

        with ThreadPoolExecutor(max_workers=4) as workers:
            responses = list(workers.map(upload, range(4)))
        self.assertEqual([reply.status_code for reply in responses], [200] * 4, [reply.text for reply in responses])
        self.assertEqual(sum(reply.json()["imported"] for reply in responses), 1)
        candidate = client.get("/recruitment/candidates", headers=headers).json()[0]["id"]
        response = client.post("/recruitment/jobs", headers=headers, json={
            "code": "PG-1", "title": "Parallel screening", "department": "Test",
            "recruiter_id": uid, "manager_id": uid, "vacancies": 1,
        })
        self.assertEqual(response.status_code, 201, response.text)
        job = response.json()["id"]
        response = client.post(f"/recruitment/jobs/{job}/decision", headers=headers, json={"status": "Open"})
        self.assertEqual(response.status_code, 200, response.text)
        response = client.post("/recruitment/applications", headers=headers, json={"requisition_id": job, "candidate_id": candidate})
        self.assertEqual(response.status_code, 201, response.text)
        application = response.json()["id"]

        def screen(_):
            return client.post(f"/recruitment/applications/{application}/stage", headers=headers, json={"status": "Screening"})

        with ThreadPoolExecutor(max_workers=2) as workers:
            answers = list(workers.map(screen, range(2)))
        self.assertEqual(sorted(reply.status_code for reply in answers), [200, 409], [reply.text for reply in answers])
