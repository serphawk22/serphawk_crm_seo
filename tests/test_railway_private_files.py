import os
from unittest import mock

from google.api_core.exceptions import Forbidden, NotFound, PreconditionFailed
from sqlmodel import Session

from database import ClientFileUpload, ClientProfile, User
from modules import auth_tokens, private_client_files
from tests import _support as S
from tests._fixtures import TenantIsolationBase


class RailwayPrivateFilesTests(TenantIsolationBase):
    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ, {
            "CRM_PRIVATE_FILES_GCS_BUCKET": "fixture-private-uploads",
            "SESSION_SECRET": "fixture-session-signing-only",
            "LEGACY_USER_HEADER": "1",
        }))
        super().setUp()
        self.name = "d" * 32 + "_report.pdf"
        self.contents = b"synthetic PDF contents"
        self.bucket = self.enterContext(mock.patch.object(private_client_files, "_storage_client"))
        self.blob = self.bucket.return_value.bucket.return_value.blob.return_value
        self.blob.size = len(self.contents)
        self.blob.content_encoding = None
        self.blob.generation = 5
        self.blob.download_as_bytes.return_value = self.contents

        with Session(S.ENGINE) as session:
            client = session.get(ClientProfile, self.clients[2])
            for email in ("owner@example.test", "other@example.test"):
                session.add(User(email=email, password="x", role="Client", tenant_id=2))
            session.flush()
            from sqlmodel import select
            owner = session.exec(select(User).where(User.email == "owner@example.test")).one()
            other = session.exec(select(User).where(User.email == "other@example.test")).one()
            client.userId = owner.id
            session.add(client)
            self.portal = self.signed(owner.id)
            self.unassigned = self.signed(other.id)
            managed = self.add_file(session, f"/static/uploads/{self.name}")
            legacy = self.add_file(session, "/static/uploads/12345678_old.pdf")
            session.commit()
            self.managed_id, self.legacy_id = managed.id, legacy.id
        self.list_path = f"/clients/{self.clients[2]}/files"
        self.download_path = f"{self.list_path}/{self.managed_id}/content"

    def add_file(self, session, reference):
        rec = ClientFileUpload(tenant_id=2, client_id=self.clients[2], filename="Report ñ.pdf",
                               file_url=reference, file_size=len(self.contents))
        session.add(rec)
        return rec

    @staticmethod
    def signed(user_id):
        return {"Authorization": f"Bearer {auth_tokens.issue_token(user_id, 'x')}"}

    def test_modern_document_download_and_existing_static_reference(self):
        listed = self.client.get(self.list_path, headers=self.portal).json()["files"]
        by_id = {row["id"]: row for row in listed}
        self.assertEqual(by_id[self.managed_id]["download_url"], self.download_path)
        self.assertEqual(by_id[self.legacy_id]["file_url"], "/static/uploads/12345678_old.pdf")
        self.assertIsNone(by_id[self.legacy_id]["download_url"])
        response = self.client.get(self.download_path, headers=self.portal)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, self.contents)
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("Report%20%C3%B1.pdf", response.headers["Content-Disposition"])
        self.bucket.return_value.bucket.assert_called_once_with("fixture-private-uploads")
        self.bucket.return_value.bucket.return_value.blob.assert_called_once_with(
            f"tenants/2/clients/{self.clients[2]}/{self.name}")
        self.blob.download_as_bytes.assert_called_once_with(if_generation_match=5, raw_download=True,
                                                             timeout=12, retry=None)
        self.assertEqual(self.client.get(f"{self.list_path}/{self.legacy_id}/content", headers=self.portal).status_code, 404)

    def test_denied_requests_never_touch_gcs(self):
        for headers, code in (({}, 401), (self.as_tenant(2), 401), (self.signed(self.users[3]), 404),
                              (self.unassigned, 404)):
            with self.subTest(code=code):
                self.assertEqual(self.client.get(self.download_path, headers=headers).status_code, code)
        self.bucket.assert_not_called()

    def test_legacy_listing_keeps_legacy_links_without_disclosing_new_files(self):
        response = self.client.get(self.list_path, headers=self.as_tenant(2))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in response.json()["files"]], [self.legacy_id])
        self.bucket.assert_not_called()

    def test_missing_object_and_provider_failures_do_not_expose_storage_details(self):
        self.blob.reload.side_effect = NotFound("internal object name")
        self.assertEqual(self.client.get(self.download_path, headers=self.portal).status_code, 404)
        self.blob.reload.side_effect = Forbidden("internal service account name")
        result = self.client.get(self.download_path, headers=self.portal)
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("internal", result.text)
        self.blob.reload.side_effect = None
        self.blob.download_as_bytes.side_effect = PreconditionFailed("object replaced")
        self.assertEqual(self.client.get(self.download_path, headers=self.portal).status_code, 503)

    def test_rejects_size_mismatch_and_non_managed_paths(self):
        self.blob.size += 1
        self.assertEqual(self.client.get(self.download_path, headers=self.portal).status_code, 404)
        self.blob.download_as_bytes.assert_not_called()
        self.assertIsNone(private_client_files.managed_name(f"/static/uploads/../{self.name}"))
        self.assertIsNone(private_client_files.managed_name(f"https://example.test/static/uploads/{self.name}"))
