import unittest
from datetime import datetime, timezone

from sqlmodel import Session, select

from database import ClientProfile, Contact, FollowUp, Lead, Meeting, User
from modules.lead_assignment import assign_lead
from tests._fixtures import TenantIsolationBase
from tests import _support as S


class TeamDeactivationTests(TenantIsolationBase):
    def test_deactivation_transfers_selected_counts_to_active_salespeople(self):
        with Session(S.ENGINE) as session:
            active_reps = [
                User(tenant_id=2, email=f"active-{i}@alpha.test", password="x", name=f"Active {i}", role="Sales")
                for i in (1, 2)
            ]
            departing_rep = User(
                tenant_id=2,
                email="transfer-source@alpha.test",
                password="x",
                name="Transfer Source",
                role="Sales",
            )
            session.add_all([*active_reps, departing_rep])
            session.commit()
            for rep in [*active_reps, departing_rep]:
                session.refresh(rep)

            assigned_leads = [
                Lead(tenant_id=2, company_name=f"Transfer Lead {i}", owner_id=departing_rep.id)
                for i in range(2)
            ]
            assigned_contacts = [
                Contact(tenant_id=2, first_name=f"Transfer Contact {i}", owner_id=departing_rep.id)
                for i in range(3)
            ]
            assigned_followups = [
                FollowUp(
                    tenant_id=2,
                    title=f"Transfer Follow-up {i}",
                    due_at=datetime.now(timezone.utc),
                    assigned_to=departing_rep.id,
                )
                for i in range(2)
            ]
            assigned_clients = [
                ClientProfile(
                    tenant_id=2,
                    companyName=f"Transfer Client {i}",
                    assignedEmployeeId=departing_rep.id,
                )
                for i in range(2)
            ]
            session.add_all([*assigned_leads, *assigned_contacts, *assigned_followups, *assigned_clients])
            session.commit()
            for record in [*assigned_leads, *assigned_contacts, *assigned_followups, *assigned_clients]:
                session.refresh(record)
            lead_ids = [record.id for record in assigned_leads]
            contact_ids = [record.id for record in assigned_contacts]
            followup_ids = [record.id for record in assigned_followups]
            client_ids = [record.id for record in assigned_clients]
            active_rep_ids = {rep.id for rep in active_reps}
            departing_rep_id = departing_rep.id

        response = self.client.post(
            f"/users/{departing_rep_id}/deactivate",
            headers=self.as_tenant(2),
            json={
                "transfer_assignments": True,
                "transfer_counts": {"leads": 1, "contacts": 2, "followups": 1, "clients": 1},
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json()["transferred_counts"],
            {"leads": 1, "contacts": 2, "followups": 1, "clients": 1},
        )

        with Session(S.ENGINE) as session:
            leads = [session.get(Lead, record_id, execution_options={"skip_tenant": True}) for record_id in lead_ids]
            contacts = [session.get(Contact, record_id, execution_options={"skip_tenant": True}) for record_id in contact_ids]
            followups = [session.get(FollowUp, record_id, execution_options={"skip_tenant": True}) for record_id in followup_ids]
            clients = [
                session.get(ClientProfile, record_id, execution_options={"skip_tenant": True})
                for record_id in client_ids
            ]
            for records, owner in (
                (leads[:1], "owner_id"),
                (contacts[:2], "owner_id"),
                (followups[:1], "assigned_to"),
                (clients[:1], "assignedEmployeeId"),
            ):
                self.assertIn(getattr(records[0], owner), active_rep_ids)
            self.assertEqual(leads[1].owner_id, departing_rep_id)
            self.assertEqual(contacts[2].owner_id, departing_rep_id)
            self.assertEqual(followups[1].assigned_to, departing_rep_id)
            self.assertEqual(clients[1].assignedEmployeeId, departing_rep_id)

    def test_users_summary_returns_visible_team_card_numbers(self):
        with Session(S.ENGINE) as session:
            rep = User(
                tenant_id=2,
                email="summary-rep@alpha.test",
                password="x",
                name="Summary Rep",
                role="Sales",
            )
            session.add(rep)
            session.commit()
            session.refresh(rep)
            rep_id = rep.id
            session.add_all([
                Lead(tenant_id=2, company_name="Converted lead", owner_id=rep_id, is_converted=True),
                Contact(tenant_id=2, first_name="Assigned contact", owner_id=rep_id),
                Contact(tenant_id=3, first_name="Cross-tenant contact", owner_id=rep_id),
                ClientProfile(tenant_id=2, companyName="Assigned client", assignedEmployeeId=rep_id),
                FollowUp(
                    tenant_id=2,
                    title="Assigned follow-up",
                    due_at=datetime.now(timezone.utc),
                    assigned_to=rep_id,
                ),
                Meeting(tenant_id=2, title="Sales meeting", scheduled_at=datetime.now(timezone.utc), host_id=rep_id),
            ])
            session.commit()

        response = self.client.get("/users?include_summary=true", headers=self.as_tenant(2))
        self.assertEqual(response.status_code, 200, response.text)
        row = next(item for item in response.json()["users"] if item["id"] == rep_id)
        self.assertEqual(
            {
                "assigned": row["stats"]["total_assigned"],
                "leads": row["stats"]["leads_count"],
                "contacts": row["stats"]["contacts_count"],
                "clients": row["stats"]["clients_count"],
                "converted": row["stats"]["converted_count"],
                "meetings": row["stats"]["meetings_count"],
                "followups": row["stats"]["followups_count"],
            },
            {
                "assigned": 3,
                "leads": 1,
                "contacts": 1,
                "clients": 1,
                "converted": 1,
                "meetings": 1,
                "followups": 1,
            },
        )

    def test_deactivation_preserves_assignments_and_excludes_user_from_future_assignment(self):
        with Session(S.ENGINE) as session:
            active_rep = User(
                tenant_id=2,
                email="active-rep@alpha.test",
                password="x",
                name="Active Rep",
                role="Sales",
            )
            departing_rep = User(
                tenant_id=2,
                email="inactive-rep@alpha.test",
                password="x",
                name="Inactive Rep",
                role="Sales",
            )
            session.add_all([active_rep, departing_rep])
            session.commit()
            session.refresh(active_rep)
            session.refresh(departing_rep)

            assigned_lead = Lead(
                tenant_id=2,
                company_name="Historical assignment",
                owner_id=departing_rep.id,
            )
            assigned_contact = Contact(
                tenant_id=2,
                first_name="Historical",
                owner_id=departing_rep.id,
            )
            session.add_all([assigned_lead, assigned_contact])
            session.commit()
            session.refresh(assigned_lead)
            session.refresh(assigned_contact)
            lead_id, contact_id = assigned_lead.id, assigned_contact.id
            active_rep_id, departing_rep_id = active_rep.id, departing_rep.id

        response = self.client.post(
            f"/users/{departing_rep_id}/deactivate",
            headers=self.as_tenant(2),
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()["user"]["is_active"])

        with Session(S.ENGINE) as session:
            preserved_lead = session.get(Lead, lead_id, execution_options={"skip_tenant": True})
            preserved_contact = session.get(Contact, contact_id, execution_options={"skip_tenant": True})
            self.assertEqual(preserved_lead.owner_id, departing_rep_id)
            self.assertEqual(preserved_contact.owner_id, departing_rep_id)

            future_lead = Lead(tenant_id=2, company_name="Future assignment")
            assign_lead(session, future_lead, 2, strategy="roundrobin")
            self.assertEqual(future_lead.owner_id, active_rep_id)

        active_users = self.client.get("/users", headers=self.as_tenant(2))
        self.assertEqual(active_users.status_code, 200, active_users.text)
        self.assertNotIn(departing_rep_id, {row["id"] for row in active_users.json()["users"]})
        self.assertIn(active_rep_id, {row["id"] for row in active_users.json()["users"]})

        all_users = self.client.get("/users?include_deleted=true", headers=self.as_tenant(2))
        self.assertEqual(all_users.status_code, 200, all_users.text)
        status_by_id = {row["id"]: row["is_active"] for row in all_users.json()["users"]}
        self.assertIs(status_by_id[departing_rep_id], False)
        self.assertIs(status_by_id[active_rep_id], True)

    def test_deactivation_is_tenant_scoped_and_inactive_list_requires_admin(self):
        cross_tenant = self.client.post(
            f"/users/{self.users[3]}/deactivate",
            headers=self.as_tenant(2),
        )
        self.assertEqual(cross_tenant.status_code, 404, cross_tenant.text)

        with Session(S.ENGINE) as session:
            salesperson = User(
                tenant_id=2,
                email="sales-user@alpha.test",
                password="x",
                role="Sales",
            )
            session.add(salesperson)
            session.commit()
            session.refresh(salesperson)

        response = self.client.get(
            "/users?include_deleted=true",
            headers={"X-User-ID": str(salesperson.id)},
        )
        self.assertEqual(response.status_code, 403, response.text)

    def test_cannot_deactivate_own_account(self):
        response = self.client.post(
            f"/users/{self.users[2]}/deactivate",
            headers=self.as_tenant(2),
        )
        self.assertEqual(response.status_code, 409, response.text)
        with Session(S.ENGINE) as session:
            admin = session.exec(select(User).where(User.id == self.users[2]).execution_options(skip_tenant=True)).first()
            self.assertTrue(admin.is_active)


if __name__ == "__main__":
    unittest.main()
