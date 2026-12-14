"""Tests for 360° Business & Lead Intelligence Dossier in AI Voice Calling."""
import unittest

import tests._support as S  # noqa: F401

import database as db
from modules import call_intelligence, vapi_voice, voice_call_session as vcs
from routers import voice_agent as router


class CallIntelligenceDossierTests(unittest.TestCase):
    def setUp(self):
        S.reset_db()
        S.use_engine(self)
        call_intelligence._TENANT_BIZ_CACHE.clear()
        call_intelligence._WEB_CACHE.clear()
        from sqlmodel import Session

        self.session = Session(S.ENGINE)
        self.addCleanup(self.session.close)

    def test_splits_person_role_and_company_accurately(self):
        # Pure company name -> never mistaken for a person's given name
        p, c, r = call_intelligence.split_person_and_company("Coastline Hotels")
        self.assertIsNone(p)
        self.assertEqual(c, "Coastline Hotels")
        self.assertIsNone(vapi_voice.clean_prospect_name("Coastline Hotels"))

        # Person name + Opportunity company in custom_fields
        p2, c2, _ = call_intelligence.split_person_and_company(
            "vadim potorac",
            custom_fields={"Opportunity name": "eight freight Pvt Ltd"},
        )
        self.assertEqual(p2, "Vadim Potorac")
        self.assertEqual(c2, "eight freight Pvt Ltd")

        # Combined "Name Role Company" string
        p3, c3, r3 = call_intelligence.split_person_and_company(
            "Ashish Uppal Director Ectrade Netherlands"
        )
        self.assertEqual(p3, "Ashish Uppal")
        self.assertEqual(r3, "Director")
        self.assertEqual(c3, "Ectrade Netherlands")

    def test_full_lead_dossier_includes_business_research_notes_quotes_and_history(self):
        lead = db.Lead(
            tenant_id=1,
            company_name="vadim potorac",
            industry="Logistics & Freight",
            website="https://eightfreight.example",
            email="vadim@eightfreight.example",
            phone="+15550109988",
            city="Rotterdam",
            country="Netherlands",
            deal_value=12000,
            status="Qualified",
            source="LinkedIn",
            notes="Looking to outsource freight documentation and 24/7 invoicing.",
            swot_analysis="Strength: 40 trucks across EU. Weakness: manual billing backlog.",
            ai_analysis_results={
                "summary": "European road-freight operator specializing in cold-chain cargo.",
                "pain_points": ["High back-office documentation cost", "Delayed POD invoicing"],
                "key_value_props": ["Temperature-controlled EU freight", " Customs clearance"],
            },
            custom_fields={
                "Opportunity name": "eight freight Pvt Ltd",
                "pipeline": "Enterprise BPO",
                "Fleet Size": "40 trucks",
                "Pipeline Stage ID": "noisy-uuid-should-be-filtered",
            },
            follow_up_reason="Discuss 5-seat pilot pricing",
        )
        self.session.add(lead)
        self.session.commit()
        self.session.refresh(lead)

        self.session.add(db.LeadNote(
            tenant_id=1, lead_id=lead.id, author_name="Sandesh",
            content="Spoke on WhatsApp, very interested in night-shift bill-of-lading team.",
        ))
        self.session.add(db.ClientResearch(
            tenant_id=1, lead_id=lead.id,
            company_overview="B2B refrigerated logistics carrier in Rotterdam.",
            competitors="Kuehne+Nagel, DHL Freight",
            business_goals="Cut back-office cost by 50% in Q2",
        ))
        self.session.add(db.CRMQuote(
            tenant_id=1, quote_number="QT-104", title="5-FTE Logistics Back-Office Pilot",
            lead_id=lead.id, grand_total=4500, currency="USD", status="Sent",
        ))
        self.session.add(db.ConversationLog(
            tenant_id=1, lead_id=lead.id, title="Discovery Chat", type="whatsapp",
            ai_summary="Client confirmed need for 5 documentation specialists starting next month.",
            requirements=["24/7 coverage", "CargoWise experience"],
            objections=["Data security SLA needed"],
        ))
        self.session.add(db.AICall(
            tenant_id=1, lead_id=lead.id, to_number="+15550109988", from_number="+15550001111",
            status="completed", outcome="interested",
            summary="AI Call - Vadim asked for a 5-seat pilot quote.",
            important_notes="Must support CargoWise ERP",
        ))
        self.session.commit()

        info = router._entity_info(self.session, "lead", lead.id, tenant_id=1)
        ctx_text = info["context"]

        self.assertEqual(info["person_name"], "Vadim Potorac")
        self.assertEqual(info["business_name"], "eight freight Pvt Ltd")
        self.assertIn("Company: eight freight Pvt Ltd", ctx_text)
        self.assertIn("Contact person: Vadim Potorac", ctx_text)
        self.assertIn("Fleet Size: 40 trucks", ctx_text)
        self.assertNotIn("noisy-uuid-should-be-filtered", ctx_text)
        self.assertIn("European road-freight operator", ctx_text)
        self.assertIn("Delayed POD invoicing", ctx_text)
        self.assertIn("manual billing backlog", ctx_text)
        self.assertIn("Cut back-office cost by 50% in Q2", ctx_text)
        self.assertIn("night-shift bill-of-lading team", ctx_text)
        self.assertIn("QT-104", ctx_text)
        self.assertIn("CargoWise experience", ctx_text)
        self.assertIn("Data security SLA needed", ctx_text)
        self.assertIn("Must support CargoWise ERP", ctx_text)

    def test_tenant_business_knowledge_includes_products_marketplace_and_company_overview(self):
        self.session.add(db.Tenant(id=77, name="ApexAgency", business_name="Apex Growth Partners"))
        self.session.add(db.Product(
            tenant_id=77, name="Local SEO Accelerator", category="SEO",
            unit_price=25000, currency="INR", is_active=True,
            description="Rank in top 3 Google Maps pack within 90 days.",
        ))
        self.session.add(db.MarketplaceService(
            tenant_id=77, service_name="Meta Lead Generation Ads", category="PPC",
            estimated_cost=18000, is_active=True,
            description="High-converting Instagram and Facebook lead campaigns.",
        ))
        self.session.commit()

        kb = router._knowledge_items(self.session, tenant_id=77)
        titles = " | ".join(k["title"] for k in kb)
        answers = " | ".join(k["answer"] for k in kb)
        self.assertIn("About Apex Growth Partners", titles)
        self.assertIn("Local SEO Accelerator", titles)
        self.assertIn("25000 INR", answers)
        self.assertIn("Meta Lead Generation Ads", titles)

    def test_b2b_company_greeting_does_not_treat_company_word_as_first_name(self):
        ctx = vcs.LiveCallContext(
            call_id=501, tenant_id=1, started_by=1, webhook_token="tok", public_base="https://crm.example",
            entity_type="lead", entity_id=10, entity_name="Coastline Hotels",
            entity_context="Company: Coastline Hotels\nIndustry: Hospitality",
            knowledge_items=[],
            context={"prospect_meta": {"person_name": None, "business_name": "Coastline Hotels"}},
        )
        prompt, first_msg = vapi_voice.build_vapi_prompt(ctx, "Neha")
        self.assertNotIn("Hi Coastline,", first_msg)
        self.assertIn("am I reaching the team at Coastline Hotels?", first_msg)
        self.assertIn("B2B BUSINESS CALL TO Coastline Hotels", prompt)


if __name__ == "__main__":
    unittest.main()
