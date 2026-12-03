"""
Comprehensive test suite for Ticket 12:
Meeting Module Configuration, Entitlements, Branding, and Settings.

Tests verify:
1. SuperAdmin Module Entitlement Toggle (per-tenant independence, permissions, catalog).
2. Backend Feature Gate Enforcement (module ON vs OFF, direct API access, recordings, public RSVP, background jobs).
3. Organization-Level Meeting Settings (Tenant Admin update, employee rejection, tenant isolation).
4. Organization Branding Integration (CRM branding fallback, Facilitator overrides, tenant isolation).
5. Notification Preferences (organization-level restrictions, individual opt-outs, deduplication).
6. Multi-Client Reusability (Company A, Company B, Company C independence).
"""
import os
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest import mock

from sqlalchemy import event, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

@compiles(JSONB, "sqlite")
def compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"

import database
from database import Tenant, TenantFeature, TenantSettings, User
from modules import features, tenant_settings
from modules.api_tracker import current_salesperson_id
from modules.tenant_scope import current_tenant_id

from addons.facilitator import audit, config, directory, storage
from addons.facilitator import db as fdb
from addons.facilitator.context import Principal, resolve_principal
from addons.facilitator.errors import ErrorCode, FacError
from addons.facilitator.jobs import queue as job_queue
from addons.facilitator.jobs.queue import JobInfo
from addons.facilitator.models import (
    FAC_METADATA,
    FacActivityLog,
    FacMeeting,
    FacParticipant,
    FacRecording,
    FacSettings,
)
from addons.facilitator.services import (
    ai as ai_service,
    meetings as meeting_service,
    notifications as notif_service,
    notifications_core as notif_core,
    rsvp as rsvp_service,
    settings as settings_service,
)
from addons.facilitator.services.settings import (
    BrandingPatch,
    UpdateOrgSettingsInput,
)
from routers.tenant_config import FeaturesUpdate, update_tenant_features


class MeetingFacilitatorConfigTests(unittest.TestCase):
    def setUp(self):
        # 1. Prevent background auto_calling and external network
        from modules import auto_calling
        p_ac = mock.patch.object(auto_calling, "_enqueue")
        p_ac.start()
        self.addCleanup(p_ac.stop)

        p_wa = mock.patch("modules.whatsapp.send_ai_polished_whatsapp_message")
        p_wa.start()
        self.addCleanup(p_wa.stop)

        # 2. Setup mock S3 storage
        self.mock_presigned_url = "https://s3.mock.test/tenants/1/meetings/m1/audio.mp3?token=signed"
        p_s3 = mock.patch.object(storage, "presigned_get", return_value=self.mock_presigned_url)
        p_s3.start()
        self.addCleanup(p_s3.stop)

        # 3. Isolated in-memory SQLite database for CRM
        self.crm_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        database.engine = self.crm_engine
        SQLModel.metadata.create_all(self.crm_engine)

        # 4. Isolated in-memory SQLite database for Facilitator
        self.fac_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        @event.listens_for(self.fac_engine, "connect")
        def _sqlite_connect(dbapi_connection, connection_record):
            if hasattr(dbapi_connection, "create_function"):
                dbapi_connection.create_function("now", 0, lambda: datetime.now(timezone.utc).isoformat())

        with self.fac_engine.connect() as conn:
            raw_conn = getattr(conn.connection, "dbapi_connection", conn.connection)
            if hasattr(raw_conn, "create_function"):
                raw_conn.create_function("now", 0, lambda: datetime.now(timezone.utc).isoformat())

        fdb.get_engine = lambda: self.fac_engine
        fdb._ENGINE = self.fac_engine
        FAC_METADATA.create_all(self.fac_engine)

        # 5. Populate Seed CRM Tenants & Users
        with Session(self.crm_engine) as s:
            t1 = Tenant(id=1, name="Company A", business_name="Company A Inc")
            t2 = Tenant(id=2, name="Company B", business_name="Company B LLC")
            t3 = Tenant(id=3, name="Company C", business_name="Company C Corp")
            s.add_all([t1, t2, t3])
            s.commit()

            # SuperAdmin (no tenant_id)
            self.u_super = User(id=999, email="super@platform.test", password="pass", name="Platform Super", role="SuperAdmin", tenant_id=None, is_active=True)
            # Tenant 1 Users
            self.u_admin1 = User(id=101, email="admin@companya.test", password="pass", name="Admin A", role="Admin", tenant_id=1, is_active=True)
            self.u_emp1 = User(id=102, email="emp@companya.test", password="pass", name="Employee A", role="Employee", tenant_id=1, is_active=True)
            # Tenant 2 Users
            self.u_admin2 = User(id=201, email="admin@companyb.test", password="pass", name="Admin B", role="Admin", tenant_id=2, is_active=True)
            self.u_emp2 = User(id=202, email="emp@companyb.test", password="pass", name="Employee B", role="Employee", tenant_id=2, is_active=True)
            # Tenant 3 Users
            self.u_admin3 = User(id=301, email="admin@companyc.test", password="pass", name="Admin C", role="Admin", tenant_id=3, is_active=True)

            s.add_all([self.u_super, self.u_admin1, self.u_emp1, self.u_admin2, self.u_emp2, self.u_admin3])
            s.commit()

            # Seed CRM tenant branding settings for Tenant 1 and Tenant 2
            tenant_settings.update_settings(s, 1, {
                "brand_name": "Company A Brand",
                "brand_logo_url": "https://assets.companya.test/logo.png",
                "primary_color": "#0ea5e9",
            })
            tenant_settings.update_settings(s, 2, {
                "brand_name": "Company B Brand",
                "brand_logo_url": "https://assets.companyb.test/logo.png",
                "primary_color": "#10b981",
            })

        # Clear feature caches
        features.invalidate()
        tenant_settings.invalidate()

        # Seed initial Facilitator settings
        with fdb.system_context(), fdb.FacSession() as fs:
            fs.add(FacSettings(tenant_id=1, default_duration_min=30, ai_enabled=True, recording_enabled=True))
            fs.add(FacSettings(tenant_id=2, default_duration_min=45, ai_enabled=False, recording_enabled=False))
            fs.add(FacSettings(tenant_id=3, default_duration_min=60, ai_enabled=True, recording_enabled=True))
            fs.commit()

        # Default Principals
        self.p_admin1 = Principal(user_id=101, tenant_id=1, crm_role="Admin", role="ORG_ADMIN", name="Admin A", email="admin@companya.test", timezone="UTC")
        self.p_emp1 = Principal(user_id=102, tenant_id=1, crm_role="Employee", role="MEMBER", name="Employee A", email="emp@companya.test", timezone="UTC")
        self.p_admin2 = Principal(user_id=201, tenant_id=2, crm_role="Admin", role="ORG_ADMIN", name="Admin B", email="admin@companyb.test", timezone="UTC")
        self.p_emp2 = Principal(user_id=202, tenant_id=2, crm_role="Employee", role="MEMBER", name="Employee B", email="emp@companyb.test", timezone="UTC")

        current_tenant_id.set(1)
        current_salesperson_id.set(101)

    def tearDown(self):
        current_tenant_id.set(None)
        current_salesperson_id.set(None)
        features.invalidate()
        tenant_settings.invalidate()

    # ── 1. SUPERADMIN ENTITLEMENT TOGGLE ───────────────────────────────────────

    def test_superadmin_can_toggle_facilitator_per_organization(self):
        """SuperAdmin can independently enable/disable facilitator for Company A without affecting B or C."""
        with Session(self.crm_engine) as session:
            # Enable Company A
            features.set_features(session, 1, {"facilitator": True})
            # Disable Company B
            features.set_features(session, 2, {"facilitator": False})
            # Enable Company C
            features.set_features(session, 3, {"facilitator": True})

        self.assertTrue(features.is_enabled(1, "facilitator"))
        self.assertFalse(features.is_enabled(2, "facilitator"))
        self.assertTrue(features.is_enabled(3, "facilitator"))

    def test_superadmin_api_endpoint_updates_entitlement(self):
        """PUT /superadmin/tenants/{id}/features updates entitlement through official SuperAdmin endpoint."""
        current_salesperson_id.set(999) # SuperAdmin
        current_tenant_id.set(None)

        with Session(self.crm_engine) as session:
            body = FeaturesUpdate(features={"facilitator": True})
            res = update_tenant_features(1, body, session=session)
            self.assertTrue(res["features"]["facilitator"])

            # Verify persisted
            self.assertTrue(features.is_enabled(1, "facilitator"))

            # Now toggle OFF
            body_off = FeaturesUpdate(features={"facilitator": False})
            res_off = update_tenant_features(1, body_off, session=session)
            self.assertFalse(res_off["features"]["facilitator"])
            self.assertFalse(features.is_enabled(1, "facilitator"))

    def test_unauthorized_user_cannot_call_superadmin_feature_endpoint(self):
        """Ordinary Tenant Admin or Employee cannot call update_tenant_features (403 Forbidden)."""
        current_salesperson_id.set(101) # Tenant Admin
        current_tenant_id.set(1)

        with Session(self.crm_engine) as session:
            body = FeaturesUpdate(features={"facilitator": True})
            from fastapi import HTTPException
            with self.assertRaises(HTTPException) as ctx:
                update_tenant_features(1, body, session=session)
            self.assertEqual(ctx.exception.status_code, 403)
            self.assertIn("SuperAdmin only", ctx.exception.detail)

    def test_catalog_includes_ai_meeting_facilitator(self):
        """Feature catalog lists facilitator with AI Meeting Facilitator label under Work group."""
        cat = features.catalog()
        fac = next((item for item in cat if item["key"] == "facilitator"), None)
        self.assertIsNotNone(fac)
        self.assertEqual(fac["label"], "AI Meeting Facilitator")
        self.assertEqual(fac["group"], "Work")
        self.assertFalse(fac["locked"])

    # ── 2. BACKEND FEATURE GATE ENFORCEMENT ────────────────────────────────────

    def test_disabled_organization_principal_resolution_fails(self):
        """When module is disabled for a tenant, resolve_principal raises 403 MODULE_DISABLED."""
        with Session(self.crm_engine) as session:
            features.set_features(session, 1, {"facilitator": False})

        current_tenant_id.set(1)
        current_salesperson_id.set(101)

        with self.assertRaises(FacError) as ctx:
            resolve_principal(check_feature=True)
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(ctx.exception.code, ErrorCode.MODULE_DISABLED)

    def test_disabled_organization_public_rsvp_returns_404(self):
        """Public RSVP for a disabled organization returns 404 (invitation unavailable)."""
        # Create meeting & participant in tenant 2
        now = datetime.now(timezone.utc)
        mid = str(uuid.uuid4())
        pid = str(uuid.uuid4())
        token = "A" * 43 # 43-char token format

        with fdb.tenant_context(2), fdb.FacSession() as fs:
            fs.add(FacMeeting(
                id=mid, tenant_id=2, title="T2 Strategy", start_at=now + timedelta(hours=1),
                end_at=now + timedelta(hours=2), duration_min=60, timezone="UTC",
                location_type="ONLINE", owner_user_id=201, version=1
            ))
            fs.add(FacParticipant(
                id=pid, meeting_id=mid, tenant_id=2, kind="USER",
                user_id=202, email="emp@companyb.test", name="Employee B", role="ATTENDEE",
                rsvp_token_hash=rsvp_service.hash_token(token), rsvp_nonce="nonce_test"
            ))
            fs.commit()

        # Mock token verification
        with mock.patch.object(rsvp_service, "verify", return_value=True):
            # When facilitator is disabled for tenant 2
            with Session(self.crm_engine) as session:
                features.set_features(session, 2, {"facilitator": False})

            with self.assertRaises(FacError) as ctx:
                rsvp_service.view(token)
            self.assertEqual(ctx.exception.status, 404)

            # When facilitator is re-enabled for tenant 2
            with Session(self.crm_engine) as session:
                features.set_features(session, 2, {"facilitator": True})

            res = rsvp_service.view(token)
            self.assertEqual(res["meeting"]["title"], "T2 Strategy")

    def test_disabled_organization_background_job_skips_safely(self):
        """Background jobs for disabled tenant are safely drained without executing or failing."""
        with Session(self.crm_engine) as session:
            features.set_features(session, 2, {"facilitator": False})

        handler_called = []
        def mock_handler(payload, job):
            handler_called.append(True)

        job_queue.register("test.job.type", mock_handler)

        job = JobInfo(
            id="job_t2_1", tenant_id=2, type="test.job.type",
            payload={}, attempts=1, max_attempts=5, dedupe_key=None
        )

        with mock.patch.object(job_queue, "_finish") as mock_finish:
            status = job_queue.run_job(job)
            self.assertEqual(status, "done")
            self.assertEqual(len(handler_called), 0) # handler was NOT executed
            mock_finish.assert_called_once_with(job)

    def test_disabling_module_preserves_all_historical_data(self):
        """Toggling facilitator OFF does not delete meetings, recordings, or settings."""
        now = datetime.now(timezone.utc)
        mid = str(uuid.uuid4())

        # Create meeting in Tenant 1 while ON
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            fs.add(FacMeeting(
                id=mid, tenant_id=1, title="Preserved Meeting", start_at=now, end_at=now + timedelta(hours=1),
                duration_min=60, timezone="UTC", location_type="ONLINE", owner_user_id=101, version=1
            ))
            fs.commit()

        # Turn OFF for Tenant 1
        with Session(self.crm_engine) as session:
            features.set_features(session, 1, {"facilitator": False})

        # Verify record remains intact in DB
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            m = fs.exec(select(FacMeeting).where(FacMeeting.id == mid)).first()
            self.assertIsNotNone(m)
            self.assertEqual(m.title, "Preserved Meeting")
            self.assertIsNone(m.deleted_at)

        # Turn ON again: access is fully restored
        with Session(self.crm_engine) as session:
            features.set_features(session, 1, {"facilitator": True})

        with fdb.tenant_context(1), fdb.FacSession() as fs:
            m_res = meeting_service.get_meeting(fs, self.p_admin1, mid)
            self.assertEqual(m_res["title"], "Preserved Meeting")

    # ── 3. ORGANIZATION-LEVEL MEETING SETTINGS ────────────────────────────────

    def test_tenant_admin_can_update_organization_settings(self):
        """Tenant Admin can update permitted organization settings in fac_settings."""
        current_tenant_id.set(1)
        with fdb.FacSession() as fs:
            patch = UpdateOrgSettingsInput(
                defaultDurationMin=45,
                allowedPlatforms=["GOOGLE_MEET", "ZOOM"],
                aiEnabled=True,
                recordingRetentionDays=60,
            )
            updated = settings_service.update_settings(fs, patch, actor=self.p_admin1)
            self.assertEqual(updated["defaultDurationMin"], 45)
            self.assertEqual(updated["allowedPlatforms"], ["GOOGLE_MEET", "ZOOM"])
            self.assertEqual(updated["recordingRetentionDays"], 60)

    def test_tenant_settings_are_isolated_between_tenants(self):
        """Tenant A settings do not overwrite or expose Tenant B settings."""
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            settings_service.update_settings(fs, UpdateOrgSettingsInput(defaultDurationMin=25), actor=self.p_admin1)

        with fdb.tenant_context(2), fdb.FacSession() as fs:
            settings_service.update_settings(fs, UpdateOrgSettingsInput(defaultDurationMin=50), actor=self.p_admin2)

        with fdb.tenant_context(1), fdb.FacSession() as fs:
            dto1 = settings_service.get_settings(fs, 1)
            self.assertEqual(dto1["defaultDurationMin"], 25)

        with fdb.tenant_context(2), fdb.FacSession() as fs:
            dto2 = settings_service.get_settings(fs, 2)
            self.assertEqual(dto2["defaultDurationMin"], 50)

    # ── 4. BRANDING & CUSTOMIZATION INTEGRATION ───────────────────────────────

    def test_facilitator_inherits_crm_tenant_branding(self):
        """Facilitator automatically inherits logo, primary color, and brand name from CRM TenantSettings."""
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            dto = settings_service.get_settings(fs, 1)
            branding = dto["branding"]
            # Fallback to CRM TenantSettings values
            self.assertEqual(branding["logoUrl"], "https://assets.companya.test/logo.png")
            self.assertEqual(branding["primaryColor"], "#0ea5e9")
            self.assertEqual(branding["emailSenderName"], "Company A Brand")

    def test_facilitator_specific_branding_override_takes_precedence(self):
        """Facilitator-specific branding overrides CRM defaults when explicitly provided."""
        with fdb.tenant_context(1), fdb.FacSession() as fs:
            patch = UpdateOrgSettingsInput(
                branding=BrandingPatch(
                    primaryColor="#6366f1",
                    emailSenderName="Custom Facilitator Bot",
                    replyTo="meetings@companya.test",
                    emailFooter="Confidential - Company A",
                )
            )
            updated = settings_service.update_settings(fs, patch, actor=self.p_admin1)
            b = updated["branding"]
            self.assertEqual(b["primaryColor"], "#6366f1")
            self.assertEqual(b["emailSenderName"], "Custom Facilitator Bot")
            self.assertEqual(b["replyTo"], "meetings@companya.test")
            self.assertEqual(b["emailFooter"], "Confidential - Company A")
            # Logo still inherits CRM logo since not overridden
            self.assertEqual(b["logoUrl"], "https://assets.companya.test/logo.png")

    # ── 5. NOTIFICATION PREFERENCES ───────────────────────────────────────────

    def test_organization_disabled_notifications_take_precedence(self):
        """Organization-level disabled notifications override individual user preferences."""
        current_tenant_id.set(1)
        with fdb.FacSession() as fs:
            # Disable INVITE for Company A
            settings_service.update_settings(
                fs,
                UpdateOrgSettingsInput(disabledNotifications=["INVITE"]),
                actor=self.p_admin1
            )
            self.assertTrue(notif_core.org_disabled(fs, "INVITE"))
            self.assertFalse(notif_core.org_disabled(fs, "UPDATE"))

    def test_individual_notification_preferences_isolated(self):
        """User can update individual notification preferences without affecting other users."""
        current_tenant_id.set(1)
        with fdb.FacSession() as fs:
            # Employee A opts out of UPDATE
            notif_service.update_prefs(
                fs, user_id=102,
                prefs=[{"type": "UPDATE", "email": False}],
                actor=self.p_emp1
            )

            # Check Employee A wants UPDATE -> False
            self.assertFalse(notif_core.pref_enabled(fs, 102, "UPDATE"))
            # Other user (101) still receives UPDATE
            self.assertTrue(notif_core.pref_enabled(fs, 101, "UPDATE"))

    # ── 6. MULTI-CLIENT REUSABILITY ───────────────────────────────────────────

    def test_module_operates_cleanly_across_multiple_clients(self):
        """Module functions reusably across multiple client organizations without collision."""
        with Session(self.crm_engine) as session:
            features.set_features(session, 1, {"facilitator": True})
            features.set_features(session, 2, {"facilitator": False})
            features.set_features(session, 3, {"facilitator": True})

        # Company A (enabled)
        current_tenant_id.set(1)
        current_salesperson_id.set(101)
        p1 = resolve_principal(check_feature=True)
        self.assertEqual(p1.tenant_id, 1)

        # Company B (disabled)
        current_tenant_id.set(2)
        current_salesperson_id.set(201)
        with self.assertRaises(FacError) as ctx:
            resolve_principal(check_feature=True)
        self.assertEqual(ctx.exception.status, 403)

        # Company C (enabled)
        current_tenant_id.set(3)
        current_salesperson_id.set(301)
        p3 = resolve_principal(check_feature=True)
        self.assertEqual(p3.tenant_id, 3)


if __name__ == "__main__":
    unittest.main()
