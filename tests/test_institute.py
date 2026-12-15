"""institute add-on (ported from SCM HB): gated, role-checked, tenant-isolated, and working end to end."""
import unittest
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from tests import _support as S
from tests._fixtures import TenantIsolationBase
from database import Lead, LeadSpace, User
from modules import features, presets, tenant_settings


class InstituteBase(TenantIsolationBase):
    def setUp(self):
        super().setUp()
        features.invalidate()
        tenant_settings.invalidate()
        self.addCleanup(features.invalidate)
        self.addCleanup(tenant_settings.invalidate)
        with Session(S.ENGINE) as s:
            presets.apply_preset(s, 2, "institute")
            tenant_settings.update_settings(s, 2, {"lead_intake_api_key": "alpha-intake-key"})
            emp = User(email="emp@t2.test", password="x", name="Emp Two", role="Employee", tenant_id=2)
            sales = User(email="sales@t2.test", password="x", name="Sales Two", role="SalesManager", tenant_id=2)
            s.add(emp)
            s.add(sales)
            s.commit()
            s.refresh(emp)
            s.refresh(sales)
            self.emp, self.sales = emp.id, sales.id

    def h(self, uid=None, tid=2):
        return {"X-User-ID": str(uid or self.users[tid])}

    def get(self, path, uid=None, tid=2):
        return self.client.get(path, headers=self.h(uid, tid))

    def post(self, path, body, uid=None, tid=2):
        return self.client.post(path, json=body, headers=self.h(uid, tid))

    def patch(self, path, body, uid=None, tid=2):
        return self.client.patch(path, json=body, headers=self.h(uid, tid))

    # builders -------------------------------------------------------------------------------
    def make_course(self, title="Python 101", price=1000.0, tid=2):
        r = self.post("/courses", {"title": title, "price": price, "advance_amount": 100.0, "category": "Tech"}, tid=tid)
        self.assertEqual(r.status_code, 200, r.text)
        return self._id(r.json(), "course")

    @staticmethod
    def _id(body, key):
        if isinstance(body, dict):
            if key in body and isinstance(body[key], dict):
                return body[key]["id"]
            if "id" in body:
                return body["id"]
        raise AssertionError(f"no id in {body}")

    def make_instructor(self, name="Ms Rao"):
        r = self.post("/instructors", {"name": name, "email": "rao@x.test", "expertise": "Python"})
        self.assertEqual(r.status_code, 200, r.text)
        return self._id(r.json(), "instructor")

    def make_batch(self, course_id, instructor_id=None, name="Batch A"):
        r = self.post("/batches", {"course_id": course_id, "instructor_id": instructor_id, "batch_name": name,
                                   "start_date": "2026-11-01", "end_date": "2026-12-20", "max_seats": 20})
        self.assertEqual(r.status_code, 200, r.text)
        return self._id(r.json(), "batch")

    def make_student(self, name="Asha Student", **extra):
        r = self.post("/students", {"name": name, "email": "asha@x.test", "phone": "9999999999", **extra})
        self.assertEqual(r.status_code, 200, r.text)
        return self._id(r.json(), "student")


class Gating(InstituteBase):
    def test_tenants_without_the_module_get_403(self):
        for path in ("/courses", "/instructors", "/batches", "/students", "/enrollments", "/institute/analytics",
                     "/student-portal/learning", "/schedule/upcoming"):
            r = self.get(path, tid=3)
            self.assertEqual(r.status_code, 403, path)
            self.assertEqual(r.json()["feature"], "institute", path)

    def test_enabled_tenant_can_list(self):
        for path in ("/courses", "/instructors", "/batches", "/students", "/enrollments"):
            self.assertEqual(self.get(path).status_code, 200, path)


class Roles(InstituteBase):
    def test_only_admin_manages_courses_and_instructors(self):
        self.assertEqual(self.post("/courses", {"title": "X", "price": 1}, uid=self.emp).status_code, 403)
        self.assertEqual(self.post("/instructors", {"name": "X"}, uid=self.sales).status_code, 403)
        cid = self.make_course()
        self.assertEqual(self.client.delete(f"/courses/{cid}", headers=self.h(self.emp)).status_code, 403)
        self.assertEqual(self.client.delete(f"/courses/{cid}", headers=self.h()).status_code, 200)

    def test_a_client_role_cannot_use_the_institute_apis(self):
        with Session(S.ENGINE) as s:
            c = User(email="cl@t2.test", password="x", name="Client", role="Client", tenant_id=2)
            s.add(c)
            s.commit()
            s.refresh(c)
        for path in ("/courses", "/students", "/institute/analytics"):
            self.assertEqual(self.get(path, uid=c.id).status_code, 403, path)


class CoreFlow(InstituteBase):
    def test_course_batch_student_enrollment_payment_attendance(self):
        cid = self.make_course()
        iid = self.make_instructor()
        bid = self.make_batch(cid, iid)
        sid = self.make_student()
        self.assertIn("Python 101", str(self.get("/courses").json()))
        self.assertIn("Batch A", str(self.get("/batches").json()))
        b = self.get(f"/batches/{bid}")
        self.assertEqual(b.status_code, 200, b.text)

        r = self.post("/enrollments", {"student_id": sid, "batch_id": bid, "course_id": cid, "total_fee": 1000.0,
                                       "amount_paid": 100.0, "payment_mode": "Cash"})
        self.assertEqual(r.status_code, 200, r.text)
        enr = self._id(r.json(), "enrollment")
        r = self.post("/payments", {"enrollment_id": enr, "student_id": sid, "amount": 400.0, "payment_mode": "UPI"})
        self.assertEqual(r.status_code, 200, r.text)
        listing = self.get("/enrollments").json()
        self.assertIn("500", str(listing).replace(".0", ""))

        r = self.post("/attendance", {"batch_id": bid, "student_id": sid, "date": "2026-11-02", "status": "Present"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.get(f"/attendance?batch_id={bid}&date=2026-11-02").status_code, 200)

        detail = self.get(f"/students/{sid}")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertIn("Asha Student", str(detail.json()))
        self.assertEqual(self.get("/institute/analytics").status_code, 200)
        self.assertEqual(self.get("/institute/team-performance").status_code, 200)

    def test_class_sessions_attendance_and_progress(self):
        cid = self.make_course()
        iid = self.make_instructor()
        bid = self.make_batch(cid, iid)
        sid = self.make_student()
        self.post(f"/batches/{bid}/students", {"student_ids": [sid]})
        start = datetime.now(timezone.utc) + timedelta(days=1)
        r = self.post(f"/batches/{bid}/sessions", {"title": "Intro", "topic": "Basics", "scheduled_start": start.isoformat(),
                                                   "scheduled_end": (start + timedelta(hours=1)).isoformat()})
        self.assertEqual(r.status_code, 200, r.text)
        sess = r.json()
        sess_id = sess.get("id") or sess.get("session", {}).get("id")
        self.assertTrue(sess_id, sess)
        self.assertEqual(self.get(f"/batches/{bid}/sessions").status_code, 200)
        self.assertEqual(self.post(f"/institute-sessions/{sess_id}/attendance", {"student_id": sid, "status": "Present"}).status_code, 200)
        r = self.post(f"/institute-sessions/{sess_id}/progress", {"student_id": sid, "status": "Completed", "completion_percent": 100})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.patch(f"/institute-sessions/{sess_id}", {"status": "Completed"}).status_code, 200)

    def test_student_notes_and_login_and_portal(self):
        cid = self.make_course()
        bid = self.make_batch(cid, self.make_instructor())
        sid = self.make_student()
        self.post(f"/batches/{bid}/students", {"student_ids": [sid]})
        self.assertEqual(self.post(f"/students/{sid}/notes", {"content": "Called parents"}).status_code, 200)
        self.assertIn("Called parents", str(self.get(f"/students/{sid}/notes").json()))
        r = self.post(f"/students/{sid}/login", {"password": "student-pass-1"})
        self.assertEqual(r.status_code, 200, r.text)
        login = self.client.post("/login", json={"email": "asha@x.test", "password": "student-pass-1"})
        self.assertEqual(login.status_code, 200, login.text)
        self.assertEqual(login.json()["user"]["role"], "Student")
        token = {"Authorization": f"Bearer {login.json()['token']}"}
        portal = self.client.get("/student-portal/learning", headers=token)
        self.assertEqual(portal.status_code, 200, portal.text[:300])
        # a student cannot manage the institute
        self.assertEqual(self.client.post("/courses", json={"title": "Hack", "price": 0}, headers=token).status_code, 403)
        self.assertEqual(self.client.get("/institute/analytics", headers=token).status_code, 403)

    def test_instructor_login_and_teaching_portal(self):
        iid = self.make_instructor()
        r = self.post(f"/instructors/{iid}/login", {"password": "instr-pass-1"})
        self.assertEqual(r.status_code, 200, r.text)
        login = self.client.post("/login", json={"email": "rao@x.test", "password": "instr-pass-1"})
        self.assertEqual(login.status_code, 200, login.text)
        token = {"Authorization": f"Bearer {login.json()['token']}"}
        self.assertEqual(self.client.get("/instructor-portal/teaching", headers=token).status_code, 200)


class Isolation(InstituteBase):
    def test_other_tenants_with_the_module_never_see_these_rows(self):
        with Session(S.ENGINE) as s:
            presets.apply_preset(s, 3, "institute")
        cid = self.make_course("Secret Course")
        sid = self.make_student("Secret Student")
        self.assertNotIn("Secret", str(self.get("/courses", tid=3).json()))
        self.assertNotIn("Secret", str(self.get("/students", tid=3).json()))
        self.assertIn(self.get(f"/students/{sid}", tid=3).status_code, (403, 404))
        self.assertIn(self.client.delete(f"/courses/{cid}", headers=self.h(tid=3)).status_code, (403, 404))
        self.assertIn(self.post("/enrollments", {"student_id": sid, "batch_id": 1, "course_id": cid}, tid=3).status_code, (400, 403, 404))


class LeadAdmissions(InstituteBase):
    def setUp(self):
        super().setUp()
        with Session(S.ENGINE) as s:
            lead = s.exec(select(Lead).where(Lead.id == self.leads[2])).one()
            lead.owner_id = self.sales
            s.add(lead)
            s.commit()

    def test_demo_walkin_webinar_followup_and_schedule(self):
        lid = self.leads[2]
        when = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        for path in ("demo-sessions", "walk-ins", "webinars", "follow-ups"):
            r = self.post(f"/leads/{lid}/{path}", {"scheduled_at": when, "notes": "n"}, uid=self.sales)
            self.assertEqual(r.status_code, 200, (path, r.text[:300]))
        self.assertEqual(self.get(f"/leads/{lid}/demo-sessions", uid=self.sales).status_code, 200)
        r = self.get("/schedule/upcoming", uid=self.sales)
        self.assertEqual(r.status_code, 200, r.text[:300])
        self.assertEqual(self.get("/leads/sources/analytics", uid=self.sales).status_code, 200)

    def test_status_change_and_convert_to_student(self):
        lid = self.leads[2]
        cid = self.make_course()
        bid = self.make_batch(cid, self.make_instructor())
        r = self.patch(f"/leads/{lid}/status", {"status": "Contacted"}, uid=self.sales)
        self.assertEqual(r.status_code, 200, r.text[:300])
        r = self.post(f"/leads/{lid}/convert-to-student", {"batch_id": bid}, uid=self.sales)
        self.assertEqual(r.status_code, 200, r.text[:400])
        with Session(S.ENGINE) as s:
            self.assertIsNotNone(s.exec(select(Lead).where(Lead.id == lid)).one().converted_student_id)

    def test_cannot_touch_another_tenants_lead(self):
        r = self.post(f"/leads/{self.leads[3]}/demo-sessions", {"scheduled_at": datetime.now(timezone.utc).isoformat()}, uid=self.sales)
        self.assertIn(r.status_code, (403, 404))


class Intake(InstituteBase):
    BODY = {
        "name": "Web Lead",
        "email": "web@x.test",
        "phone": "8888888888",
        "course": "Python 101",
        "source_page": "https://scmhub.com/",
    }

    def test_needs_the_tenants_key(self):
        self.make_course()
        # no key, wrong key, other tenant's id: all refused
        self.assertEqual(self.client.post("/leads/intake", json={**self.BODY, "tenant_id": 2}).status_code, 401)
        self.assertEqual(self.client.post("/leads/intake", json={**self.BODY, "tenant_id": 2, "api_key": "nope"}).status_code, 401)
        self.assertEqual(self.client.post("/leads/intake", json={**self.BODY, "api_key": "alpha-intake-key"}).status_code, 400)
        # tenant 3 never configured a key: closed even if the caller guesses
        self.assertEqual(self.client.post("/leads/intake", json={**self.BODY, "tenant_id": 3, "api_key": "alpha-intake-key"}).status_code, 401)

    def test_valid_key_creates_a_lead_in_that_tenant_only(self):
        self.make_course()
        with Session(S.ENGINE) as s:
            default_space = LeadSpace(
                tenant_id=2,
                name="Main Leads Pipeline",
                is_default=True,
                sort_order=0,
            )
            s.add(default_space)
            s.commit()
            s.refresh(default_space)
            default_space_id = default_space.id
        r = self.client.post("/leads/intake", json={**self.BODY, "tenant_id": 2}, headers={"X-API-Key": "alpha-intake-key"})
        self.assertEqual(r.status_code, 200, r.text[:300])
        with Session(S.ENGINE) as s:
            lead = s.exec(select(Lead).where(Lead.email == "web@x.test").execution_options(skip_tenant=True)).one()
            self.assertEqual(lead.tenant_id, 2)
            self.assertEqual(lead.source, "Website")
            self.assertEqual(lead.status, "New")
            self.assertEqual(lead.space_id, default_space_id)
            self.assertIsNone(lead.website)
            self.assertEqual(lead.background_details["source_page"], self.BODY["source_page"])

        second = self.client.post(
            "/leads/intake",
            json={
                **self.BODY,
                "name": "Second Web Lead",
                "email": None,
                "phone": None,
                "tenant_id": 2,
            },
            headers={"X-API-Key": "alpha-intake-key"},
        )
        self.assertEqual(second.status_code, 200, second.text[:300])
        self.assertEqual(second.json()["source_page"], self.BODY["source_page"])
        with Session(S.ENGINE) as s:
            lead = s.exec(
                select(Lead)
                .where(Lead.company_name == "Second Web Lead")
                .execution_options(skip_tenant=True)
            ).one()
            self.assertEqual(lead.background_details["source_page"], self.BODY["source_page"])

    def test_closed_when_the_module_is_switched_off(self):
        with Session(S.ENGINE) as s:
            features.set_features(s, 2, {"institute": False})
        r = self.client.post("/leads/intake", json={**self.BODY, "tenant_id": 2, "api_key": "alpha-intake-key"})
        self.assertEqual(r.status_code, 403)


class ContactsInInstitute(InstituteBase):
    def setUp(self):
        super().setUp()
        with Session(S.ENGINE) as s:
            administrator = User(email="admissions@t2.test", password="x", name="Admissions Admin", role="Admissions", tenant_id=2)
            salesperson = User(email="salesperson@t2.test", password="x", name="Sales Exec", role="Sales", tenant_id=2)
            s.add(administrator)
            s.add(salesperson)
            s.commit()
            s.refresh(administrator)
            s.refresh(salesperson)
            self.administrator = administrator.id
            self.salesperson = salesperson.id

    def test_contacts_enabled_for_admin_administrator_and_salesperson_in_institute(self):
        self.assertIn("contacts", presets.PRESETS["institute"]["features"])
        self.assertIn("contacts", presets.PRESETS["administrator_instance"]["features"])

        for uid in (self.users[2], self.administrator, self.salesperson):
            feats = self.get("/me/features", uid=uid).json()["features"]
            self.assertTrue(feats.get("contacts"), f"contacts disabled for uid={uid}")

        # 1. Admin adds a contact (and also creates a lead from it)
        r_admin = self.post("/contacts", {
            "first_name": "Aarav",
            "last_name": "Sharma",
            "email": "aarav@scmhub.test",
            "mobile_number": "+919876543210",
            "alternate_number": "+919876500000",
            "designation": "Prospective Student",
            "department": "Supply Chain Management",
            "notes": "Weekend batch enquiry",
            "owner_id": self.administrator,
            "create_new_lead": True,
        }, uid=self.users[2])
        self.assertEqual(r_admin.status_code, 200, r_admin.text)
        c_admin = r_admin.json()
        self.assertEqual(c_admin["owner_id"], self.administrator)
        self.assertIsNotNone(c_admin.get("lead_id"))

        # 2. Administrator (Admissions) adds a contact (auto-owned by administrator)
        r_adm = self.post("/contacts", {
            "first_name": "Meera",
            "last_name": "Nair",
            "email": "meera@scmhub.test",
            "mobile_number": "+919812345678",
            "designation": "Parent / Guardian",
            "department": "Logistics & Warehousing",
        }, uid=self.administrator)
        self.assertEqual(r_adm.status_code, 200, r_adm.text)
        self.assertEqual(r_adm.json()["owner_id"], self.administrator)
        self.assertEqual(r_adm.json()["created_by"], self.administrator)

        # 3. Salesperson (Sales) adds a contact (auto-owned by salesperson)
        r_sales = self.post("/contacts", {
            "first_name": "Rohan",
            "last_name": "Verma",
            "email": "rohan@scmhub.test",
            "mobile_number": "+919900112233",
            "designation": "Prospective Student",
            "department": "Procurement",
        }, uid=self.salesperson)
        self.assertEqual(r_sales.status_code, 200, r_sales.text)
        self.assertEqual(r_sales.json()["owner_id"], self.salesperson)
        self.assertEqual(r_sales.json()["created_by"], self.salesperson)

        # Admin and Administrator see all 3 institute contacts; Salesperson sees their own scoped contact
        self.assertEqual(self.get("/contacts", uid=self.users[2]).json()["total"], 3)
        self.assertEqual(self.get("/contacts", uid=self.administrator).json()["total"], 3)
        sales_contacts = self.get("/contacts", uid=self.salesperson).json()
        self.assertEqual(sales_contacts["total"], 1)
        self.assertEqual(sales_contacts["contacts"][0]["first_name"], "Rohan")

    def test_salesperson_and_administrator_can_add_and_view_students(self):
        # 1. Salesperson adds a student -> auto-assigned to salesperson & visible in their /students list
        r_sales = self.post("/students", {
            "name": "Karan Mehta",
            "email": "karan@scmhub.test",
            "phone": "+919888877777",
            "course_interest": "Supply Chain Analytics",
            "source": "Walk-in",
        }, uid=self.salesperson)
        self.assertEqual(r_sales.status_code, 200, r_sales.text)
        sid_sales = r_sales.json()["student"]["id"]
        sales_list = self.get("/students", uid=self.salesperson).json()["students"]
        self.assertIn(sid_sales, [s["id"] for s in sales_list])
        self.assertEqual(self.patch(f"/students/{sid_sales}", {"qualification": "B.Tech"}, uid=self.salesperson).status_code, 200)

        # 2. Administrator (Admissions) adds a student (and can assign the Sales role salesperson)
        r_adm = self.post("/students", {
            "name": "Divya Iyer",
            "email": "divya@scmhub.test",
            "phone": "+919777766666",
            "course_interest": "Global Logistics",
            "assigned_salesperson_id": self.salesperson,
            "source": "Phone Call",
        }, uid=self.administrator)
        self.assertEqual(r_adm.status_code, 200, r_adm.text)
        sid_adm = r_adm.json()["student"]["id"]
        adm_list = self.get("/students", uid=self.administrator).json()["students"]
        self.assertIn(sid_adm, [s["id"] for s in adm_list])
        self.assertEqual(self.get(f"/students/{sid_adm}", uid=self.administrator).status_code, 200)
        self.assertEqual(self.patch(f"/students/{sid_adm}", {"qualification": "MBA"}, uid=self.administrator).status_code, 200)

    def test_salesperson_and_administrator_can_create_and_edit_courses(self):
        # Salesperson can create and update a course, cannot delete
        r_sales = self.post("/courses", {
            "title": "SCM Fundamentals",
            "category": "Business",
            "price": 15000.0,
            "advance_amount": 3000.0,
            "duration_weeks": 8,
            "is_active": True,
        }, uid=self.salesperson)
        self.assertEqual(r_sales.status_code, 200, r_sales.text)
        cid_sales = r_sales.json()["course"]["id"]
        self.assertEqual(self.patch(f"/courses/{cid_sales}", {"price": 16000.0}, uid=self.salesperson).status_code, 200)
        self.assertEqual(self.client.delete(f"/courses/{cid_sales}", headers=self.h(self.salesperson)).status_code, 403)

        # Administrator (Admissions) can create and update a course, cannot delete
        r_adm = self.post("/courses", {
            "title": "Warehouse & Inventory Mastery",
            "category": "Business",
            "price": 20000.0,
            "advance_amount": 5000.0,
            "duration_weeks": 10,
            "is_active": True,
        }, uid=self.administrator)
        self.assertEqual(r_adm.status_code, 200, r_adm.text)
        cid_adm = r_adm.json()["course"]["id"]
        self.assertEqual(self.patch(f"/courses/{cid_adm}", {"duration_weeks": 12}, uid=self.administrator).status_code, 200)
        self.assertEqual(self.client.delete(f"/courses/{cid_adm}", headers=self.h(self.administrator)).status_code, 403)

        # Both courses appear in GET /courses
        titles = [c["title"] for c in self.get("/courses", uid=self.administrator).json()["courses"]]
        self.assertIn("SCM Fundamentals", titles)
        self.assertIn("Warehouse & Inventory Mastery", titles)

    def test_sales_and_administrator_receive_institute_dashboard_routing_and_stats(self):
        # /users/me marks institute accounts with is_institute=True (and False for non-institute tenants)
        for uid in (self.users[2], self.administrator, self.salesperson, self.sales):
            me = self.get("/users/me", uid=uid).json()["user"]
            self.assertTrue(me.get("is_institute"), f"expected is_institute=True for uid={uid}")
            stats = self.get("/dashboard-b2c/stats", uid=uid)
            self.assertEqual(stats.status_code, 200, stats.text)
        non_inst_me = self.get("/users/me", uid=self.users[3], tid=3).json()["user"]
        self.assertFalse(non_inst_me.get("is_institute"))

    def test_salesperson_and_administrator_can_add_and_edit_instructors(self):
        cid = self.make_course(title="Logistics Operations")

        # 1. Salesperson can add and edit an instructor, cannot delete
        r_sales = self.post("/instructors", {
            "name": "Prof. Vikram Rao",
            "course_id": cid,
            "email": "vikram@scmhub.test",
            "phone": "+919800001111",
            "expertise": "Logistics Operations",
            "qualification": "MBA",
            "experience_years": 8,
            "is_active": True,
        }, uid=self.salesperson)
        self.assertEqual(r_sales.status_code, 200, r_sales.text)
        iid_sales = self._id(r_sales.json(), "instructor")
        self.assertEqual(self.patch(f"/instructors/{iid_sales}", {"experience_years": 9}, uid=self.salesperson).status_code, 200)
        self.assertEqual(self.client.delete(f"/instructors/{iid_sales}", headers=self.h(self.salesperson)).status_code, 403)

        # 2. Administrator (Admissions) can add and edit an instructor, cannot delete
        r_adm = self.post("/instructors", {
            "name": "Dr. Anita Menon",
            "course_id": cid,
            "email": "anita@scmhub.test",
            "phone": "+919800002222",
            "expertise": "Procurement & Sourcing",
            "qualification": "PhD",
            "experience_years": 12,
            "is_active": True,
        }, uid=self.administrator)
        self.assertEqual(r_adm.status_code, 200, r_adm.text)
        iid_adm = self._id(r_adm.json(), "instructor")
        self.assertEqual(self.patch(f"/instructors/{iid_adm}", {"qualification": "PhD, CSCP"}, uid=self.administrator).status_code, 200)
        self.assertEqual(self.client.delete(f"/instructors/{iid_adm}", headers=self.h(self.administrator)).status_code, 403)

        names = [i["name"] for i in self.get("/instructors", uid=self.administrator).json()["instructors"]]
        self.assertIn("Prof. Vikram Rao", names)
        self.assertIn("Dr. Anita Menon", names)

    def test_contact_custom_fields_create_edit_search_and_lead_sync(self):
        r_create = self.post("/contacts", {
            "first_name": "Nabeel",
            "last_name": "K",
            "email": "nabeel@scmhub.test",
            "mobile_number": "+919847001122",
            "designation": "Prospective Student",
            "department": "Supply Chain Management",
            "notes": "Evening batch enquiry",
            "custom_fields": {
                "City / Location": "Kochi",
                "Qualification": "BBA Logistics",
                "Preferred Batch": "Weekend Evening",
            },
            "create_new_lead": True,
        }, uid=self.salesperson)
        self.assertEqual(r_create.status_code, 200, r_create.text)
        created = r_create.json()
        cid = created["id"]
        self.assertEqual(created["custom_fields"]["City / Location"], "Kochi")
        self.assertEqual(created["custom_fields"]["Qualification"], "BBA Logistics")

        # Search by custom field value finds the contact
        searched = self.get("/contacts?search=Kochi", uid=self.salesperson).json()
        self.assertEqual(searched["total"], 1)
        self.assertEqual(searched["contacts"][0]["id"], cid)

        # Update custom fields via PUT /contacts/{id}
        r_upd = self.client.put(f"/contacts/{cid}", json={
            "first_name": "Nabeel",
            "custom_fields": {
                "City / Location": "Kozhikode",
                "Work Experience": "2 Years",
            },
        }, headers=self.h(self.salesperson))
        self.assertEqual(r_upd.status_code, 200, r_upd.text)
        self.assertEqual(r_upd.json()["custom_fields"], {
            "City / Location": "Kozhikode",
            "Work Experience": "2 Years",
        })


if __name__ == "__main__":
    unittest.main()
