import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from sqlmodel import Session

from tests import _support as S
from tests._fixtures import TenantIsolationBase
from database import Lead, LeadSpace, Meeting, User


class LeadPipelineAiNormalization(unittest.TestCase):
    def test_ai_recommendations_include_calendar_actions_and_terminal_stages(self):
        from modules.lead_pipeline_ai import recommend_stages

        payload = {
            "industry": "B2B SaaS",
            "summary": "Subscription software sales.",
            "calendar_guidance": "Book discovery after fit is confirmed.",
            "stages": [
                {"name": "Closed Won", "color": "#10B981", "is_won": True, "calendar_action": "none"},
                {"name": "Qualification", "color": "#F59E0B", "calendar_action": "meeting", "calendar_reason": "Confirm fit"},
                {"name": "Closed Lost", "color": "#EF4444", "is_lost": True, "calendar_action": "none"},
                {"name": "Proposal", "color": "#6366F1", "calendar_action": "followup"},
            ],
        }
        response = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
        )
        fake_client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=mock.Mock(return_value=response))
            )
        )
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "SERPER_API_KEY": ""}):
            with mock.patch("modules.llm_engine.get_openai_client", return_value=fake_client):
                result = recommend_stages(
                    business_name="Acme",
                    industry="B2B SaaS",
                    business_description="Subscription software",
                    website=None,
                )

        self.assertEqual([stage["name"] for stage in result["stages"]][-2:], ["Closed Won", "Closed Lost"])
        qualification = next(stage for stage in result["stages"] if stage["name"] == "Qualification")
        self.assertEqual(qualification["calendar_action"], "meeting")
        self.assertFalse(result["web_search_used"])
        self.assertFalse(result["web_search_configured"])


class LeadPipelineRecommendations(TenantIsolationBase):
    def test_team_list_includes_assigned_won_and_meeting_counts(self):
        with Session(S.ENGINE) as session:
            owner = User(
                tenant_id=2,
                email="rep@pipeline.test",
                password="x",
                name="Pipeline Rep",
                role="SalesManager",
            )
            pipeline = LeadSpace(
                tenant_id=2,
                name="Consulting",
                stages=[{"name": "Engagement Signed", "is_won": True, "is_lost": False}],
            )
            session.add_all([owner, pipeline])
            session.commit()
            session.refresh(owner)
            session.refresh(pipeline)
            session.add(
                Lead(
                    tenant_id=2,
                    owner_id=owner.id,
                    space_id=pipeline.id,
                    company_name="Won prospect",
                    status="Engagement Signed",
                )
            )
            session.add(
                Meeting(
                    tenant_id=2,
                    title="Discovery",
                    host_id=owner.id,
                    status="Scheduled",
                )
            )
            session.commit()
            owner_id = owner.id

        response = self.client.get("/users?include_stats=true", headers=self.as_tenant(2))
        self.assertEqual(response.status_code, 200, response.text)
        member = next(user for user in response.json()["users"] if user["id"] == owner_id)
        self.assertEqual(member["stats"]["total_assigned"], 1)
        self.assertEqual(member["stats"]["converted_count"], 1)
        self.assertEqual(member["stats"]["meetings_count"], 1)

    def test_pipeline_create_and_update_preserve_calendar_actions(self):
        headers = self.as_tenant(2)
        response = self.client.post(
            "/lead-spaces",
            headers=headers,
            json={
                "name": "New sales pipeline",
                "stages": [
                    {"id": "discovery", "name": "Discovery", "calendar_action": "meeting"},
                    {"id": "followup", "name": "Follow-up", "calendar_action": "followup"},
                ],
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        space_id = response.json()["id"]
        self.assertEqual(
            [stage["calendar_action"] for stage in response.json()["stages"]],
            ["meeting", "followup"],
        )

        response = self.client.put(
            f"/lead-spaces/{space_id}",
            headers=headers,
            json={"stages": [{"name": "Proposal", "calendar_action": "meeting"}]},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["stages"][0]["calendar_action"], "meeting")

    def test_ai_recommendation_endpoint_is_admin_controlled_and_returns_research(self):
        expected = {
            "industry": "B2B SaaS",
            "summary": "A short sales cycle.",
            "calendar_guidance": "Schedule discovery after qualification.",
            "stages": [],
            "sources": [],
            "web_search_used": False,
            "web_search_configured": False,
        }
        with mock.patch("modules.lead_pipeline_ai.recommend_stages", return_value=expected) as recommend:
            response = self.client.post(
                "/lead-spaces/recommend-stages",
                headers=self.as_tenant(2),
                json={
                    "business_name": "Acme",
                    "industry": "B2B SaaS",
                    "website": "https://acme.example",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), expected)
        recommend.assert_called_once_with(
            business_name="Acme",
            industry="B2B SaaS",
            business_description="",
            website="https://acme.example",
        )

        with Session(S.ENGINE) as session:
            rep = User(
                tenant_id=2,
                email="rep2@pipeline.test",
                password="x",
                name="Sales Rep",
                role="Sales",
            )
            session.add(rep)
            session.commit()
            session.refresh(rep)
            rep_id = rep.id
        denied = self.client.post(
            "/lead-spaces/recommend-stages",
            headers={"X-User-ID": str(rep_id)},
            json={"industry": "B2B SaaS"},
        )
        self.assertEqual(denied.status_code, 403, denied.text)


if __name__ == "__main__":
    unittest.main()
