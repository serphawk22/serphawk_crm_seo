import io
import sys
import types
import unittest
from unittest import mock

import addons  # noqa: F401
from addons.business_suite.models import LeadSource
from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine, select
from sqlalchemy.pool import StaticPool
from starlette.requests import Request
from fastapi import UploadFile

from database import Contact, ContactLeadLink, Lead, LeadSpace, Tenant, User
from modules.tenant_scope import current_tenant_id
from routers import record_imports


class LeadRecordImportTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.addCleanup(self.engine.dispose)
        SQLModel.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.addCleanup(self.session.close)
        self.session.add(Tenant(id=1, name="Import Test"))
        self.session.commit()
        self.actor = User(
            tenant_id=1,
            email="admin@example.test",
            password="existing-hash",
            name="Import Admin",
            role="Admin",
        )
        self.space = LeadSpace(
            tenant_id=1,
            name="Sales Pipeline",
            is_default=True,
        )
        self.session.add_all([self.actor, self.space])
        self.session.commit()
        self.session.refresh(self.actor)
        self.session.refresh(self.space)
        self.tenant_token = current_tenant_id.set(1)
        self.addCleanup(current_tenant_id.reset, self.tenant_token)

    def import_csv(self, content: str, actor=None):
        request = Request({
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/import/leads/csv",
            "raw_path": b"/import/leads/csv",
            "query_string": b"",
            "headers": [],
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
        })
        upload = UploadFile(filename="leads.csv", file=io.BytesIO(content.encode()))
        fake_main = types.ModuleType("main")
        fake_main._hash_password = lambda password: f"hashed:{password}"
        fake_main._require_roles = lambda _session, _roles: actor or self.actor
        with mock.patch.dict(sys.modules, {"main": fake_main}), \
             mock.patch.object(record_imports.auto_calling, "_enqueue"):
            return record_imports.import_records(
                request=request,
                target="leads",
                file=upload,
                duplicate_mode="merge",
                space_id=self.space.id,
                session=self.session,
            )

    def test_import_adds_stage_source_contact_tags_and_missing_assignee(self):
        result = self.import_csv(
            "company_name,contact_name,email,phone,source,status,tags,assigned_to\n"
            'Acme Corp,Pat Lee,pat@example.test,+14155550123,Trade Show,Awaiting Demo,"VIP,High Intent",Jane Doe\n'
        )

        lead = self.session.exec(select(Lead).where(Lead.company_name == "Acme Corp")).one()
        contact = self.session.exec(select(Contact).where(Contact.lead_id == lead.id)).one()
        link = self.session.exec(select(ContactLeadLink).where(
            ContactLeadLink.lead_id == lead.id,
            ContactLeadLink.contact_id == contact.id,
        )).one()
        assignee = self.session.get(User, lead.owner_id)
        source = self.session.get(LeadSource, lead.lead_source_id)
        space = self.session.get(LeadSpace, self.space.id)

        self.assertEqual(result["created"], 1)
        self.assertEqual(result["created_team_members"], 1)
        self.assertEqual(lead.status, "Awaiting Demo")
        self.assertIn("Awaiting Demo", [stage["name"] for stage in space.stages])
        self.assertEqual(lead.source, "Trade Show")
        self.assertEqual(source.name, "Trade Show")
        self.assertEqual(lead.email, contact.email)
        self.assertEqual(lead.phone, contact.mobile_number)
        self.assertEqual(contact.full_name, "Pat Lee")
        self.assertEqual(lead.custom_fields["tags"], ["VIP", "High Intent"])
        self.assertEqual(contact.tags, ["VIP", "High Intent"])
        self.assertTrue(link.is_primary)
        self.assertEqual((assignee.name, assignee.email, assignee.role), (
            "Jane Doe", "jane.doe@serphawk.in", "Sales"
        ))
        self.assertTrue(assignee.password.startswith("hashed:"))
        self.assertNotEqual(assignee.password, "hashed:password123")

    def test_bulk_import_pairs_generated_contact_ids_with_correct_leads(self):
        result = self.import_csv(
            "company_name,contact_name,email,phone\n"
            "Acme,Pat Lee,pat@example.test,+14155550101\n"
            "Beacon,Sam Ray,sam@example.test,+14155550102\n"
            "Cobalt,Jo Kim,jo@example.test,+14155550103\n"
        )

        leads = self.session.exec(select(Lead).order_by(Lead.company_name)).all()
        contacts = self.session.exec(select(Contact).order_by(Contact.email)).all()
        links = self.session.exec(select(ContactLeadLink)).all()
        linked_pairs = {(link.lead_id, link.contact_id) for link in links}

        self.assertEqual(result["created"], 3)
        self.assertEqual(len(contacts), 3)
        self.assertEqual(len(links), 3)
        for lead in leads:
            contact = next(item for item in contacts if item.email == lead.email)
            self.assertIn((lead.id, contact.id), linked_pairs)

    def test_import_links_existing_contact_and_updates_duplicate_lead_stage(self):
        lead = Lead(
            tenant_id=1,
            space_id=self.space.id,
            company_name="Existing Corp",
            email="sam@example.test",
        )
        contact = Contact(
            tenant_id=1,
            first_name="Sam",
            full_name="Sam Lee",
            email="sam@example.test",
            mobile_number="+1 (415) 555-0123",
            tags=["Existing"],
        )
        self.session.add_all([lead, contact])
        self.session.commit()
        self.session.refresh(lead)
        self.session.refresh(contact)

        result = self.import_csv(
            "company_name,contact_name,email,phone,source,status,tags\n"
            'Existing Corp,Sam Lee,sam@example.test,14155550123,Partner,Priority Review,"Existing,VIP"\n'
        )

        self.session.refresh(lead)
        self.session.refresh(contact)
        linked_contacts = self.session.exec(select(ContactLeadLink).where(
            ContactLeadLink.lead_id == lead.id,
        )).all()
        source = self.session.get(LeadSource, lead.lead_source_id)
        space = self.session.get(LeadSpace, self.space.id)

        self.assertEqual(result["merged"], 1)
        self.assertEqual(lead.status, "Priority Review")
        self.assertIn("Priority Review", [stage["name"] for stage in space.stages])
        self.assertEqual(lead.source, source.name)
        self.assertEqual(contact.id, linked_contacts[0].contact_id)
        self.assertEqual(contact.tags, ["Existing", "VIP"])
        self.assertEqual(len(self.session.exec(select(Contact)).all()), 1)

    def test_non_admin_cannot_create_missing_assignee(self):
        employee = User(
            tenant_id=1,
            email="employee@example.test",
            password="existing-hash",
            name="Employee",
            role="Sales",
        )
        self.session.add(employee)
        self.session.commit()

        result = self.import_csv(
            "company_name,assigned_to\nNew Corp,Unknown Person\n",
            actor=employee,
        )

        self.assertEqual(result["created"], 0)
        self.assertEqual(result["created_team_members"], 0)
        self.assertEqual(result["skipped"], 1)
        self.assertIn("Only an admin or sales manager", result["errors"][0])
        self.assertIsNone(self.session.exec(select(Lead).where(Lead.company_name == "New Corp")).first())

    def test_existing_contact_links_are_loaded_once_for_repeated_rows(self):
        lead = Lead(
            tenant_id=1,
            space_id=self.space.id,
            company_name="Existing Corp",
            email="sam@example.test",
        )
        contact = Contact(
            tenant_id=1,
            first_name="Sam",
            full_name="Sam Lee",
            email="sam@example.test",
        )
        self.session.add_all([lead, contact])
        self.session.commit()
        self.session.refresh(lead)

        link_selects = []

        def count_link_selects(_conn, _cursor, statement, _parameters, _context, _executemany):
            normalized = statement.casefold()
            if normalized.lstrip().startswith("select") and "contact_lead_links" in normalized:
                link_selects.append(statement)

        event.listen(self.engine, "before_cursor_execute", count_link_selects)
        self.addCleanup(event.remove, self.engine, "before_cursor_execute", count_link_selects)
        csv_rows = [
            "Existing Corp,Sam Lee,sam@example.test"
            for _ in range(5)
        ]
        result = self.import_csv(
            "company_name,contact_name,email\n" + "\n".join(csv_rows) + "\n"
        )

        self.assertEqual(result["merged"], 5)
        self.assertEqual(len(link_selects), 1)
