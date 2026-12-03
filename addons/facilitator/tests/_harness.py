"""
Facilitator test harness.

  * CRM side: the CRM's own test support (tests/_support.py) - the real main.app with its middleware, an
    in-memory SQLite CRM database, TestClient without lifespan (no startup hooks, no worker).
  * Facilitator side: a local Postgres test database (default
    postgresql://facilitator:facilitator@host.docker.internal:5433/fac_py_test, override with
    FAC_TEST_DATABASE_URL). Its schema is dropped and re-created by the real migrator once per test run;
    every test starts with empty fac_* tables.
  * No real email (FAC_EMAIL_MODE=fake), no paid AI (FAC_AI_FAKE=true), no in-process worker.

Factories create CRM tenants/users the CRM way (rows + signed session tokens) and fac rows directly in the
facilitator DB, so later area tests don't depend on each other's endpoints.
"""
import os
import unittest
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

FAC_TEST_URL = os.environ.get("FAC_TEST_DATABASE_URL",
                              "postgresql://facilitator:facilitator@host.docker.internal:5433/fac_py_test")
if "test" not in (urlsplit(FAC_TEST_URL).path or ""):
    raise RuntimeError("Facilitator tests only run against a database whose name contains 'test'")

os.environ.setdefault("PYTHON_DOTENV_DISABLED", "1")
os.environ["FAC_DATABASE_URL"] = FAC_TEST_URL
os.environ["FAC_DIRECT_URL"] = FAC_TEST_URL
os.environ["FAC_EMAIL_MODE"] = "fake"
os.environ["FAC_AI_FAKE"] = "true"
os.environ["FAC_WORKER_IN_PROCESS"] = "false"
os.environ["FAC_SCHEDULERS_ENABLED"] = "false"

from sqlalchemy.pool import NullPool  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from tests import _support as S  # noqa: E402  (CRM test support: SQLite CRM DB, main.app)

from database import Tenant, User  # noqa: E402
from addons.facilitator import db as fdb  # noqa: E402
from addons.facilitator import migrate  # noqa: E402
from addons.facilitator.models import FacMeeting, FacParticipant  # noqa: E402
from addons.facilitator.routes.base import PREFIX  # noqa: E402

_prepared = False


def scratch_engine(url: str = FAC_TEST_URL):
    return fdb.make_engine(url, poolclass=NullPool)


def prepare_fac_db() -> None:
    """Drop and re-create the test database schema with the real migrations (once per run)."""
    global _prepared
    if _prepared:
        return
    fdb.reset_engine()
    engine = scratch_engine()
    with engine.begin() as conn:
        name = conn.exec_driver_sql("SELECT current_database()").scalar()
        assert "test" in name, name
        conn.exec_driver_sql("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    engine.dispose()
    migrate.run(FAC_TEST_URL, verbose=False)
    _prepared = True


def fac_tables():
    return sorted(t for t in fdb.FAC_METADATA.tables)


def truncate_fac() -> None:
    with fdb.get_engine().begin() as conn:
        conn.exec_driver_sql("TRUNCATE " + ", ".join(fac_tables()) + " CASCADE")


class FacTestCase(unittest.TestCase):
    """Base class: fresh CRM SQLite DB + empty facilitator tables + a TestClient on the real CRM app."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        prepare_fac_db()

    def setUp(self):
        super().setUp()
        S.reset_db()
        truncate_fac()
        self.client = S.main_client(self)
        self.main = S.load_main()
        from modules import features, tenant_settings
        features.invalidate()
        tenant_settings.invalidate()
        from addons.facilitator.emails import fake_mailer
        fake_mailer().clear()
        self._next_tenant = 1

    # ── CRM fixtures ──
    def make_tenant(self, name: str = None, facilitator: bool = True, tenant_id: int = None, **fields) -> int:
        tid = tenant_id or self._next_tenant
        self._next_tenant = max(self._next_tenant, tid) + 1
        with Session(S.ENGINE) as s:
            s.add(Tenant(id=tid, name=name or f"Company {tid}", **fields))
            s.commit()
        if facilitator is not None:
            self.set_feature(tid, facilitator)
        return tid

    def set_feature(self, tenant_id: int, enabled: bool) -> None:
        from modules import features
        with Session(S.ENGINE) as s:
            features.set_features(s, tenant_id, {"facilitator": bool(enabled)})

    def set_tenant_setting(self, tenant_id: int, **values) -> None:
        from modules import tenant_settings
        with Session(S.ENGINE) as s:
            tenant_settings.update_settings(s, tenant_id, values)
        tenant_settings.invalidate()

    def make_user(self, tenant_id: int, role: str = "Admin", name: str = None, email: str = None,
                  timezone_name: str = None, active: bool = True) -> User:
        with Session(S.ENGINE) as s:
            idx = len(s.exec(select(User).execution_options(skip_tenant=True)).all()) + 1
            user = User(email=email or f"{role.lower()}{idx}@t{tenant_id}.test", password=f"hash-{idx}",
                        name=name or f"{role} {idx}", role=role, tenant_id=tenant_id, timezone=timezone_name,
                        is_active=active)
            s.add(user)
            s.commit()
            s.refresh(user)
            s.expunge(user)
            return user

    def token(self, user: User) -> str:
        from modules import auth_tokens
        return auth_tokens.issue_token(user.id, user.password)

    def auth(self, user: User) -> dict:
        return {"Authorization": f"Bearer {self.token(user)}"}

    def api(self, method: str, path: str, user: User = None, **kw):
        headers = dict(kw.pop("headers", {}) or {})
        if user is not None:
            headers.update(self.auth(user))
        return self.client.request(method, PREFIX + path, headers=headers, **kw)

    def get(self, path, user=None, **kw):
        return self.api("GET", path, user, **kw)

    def patch(self, path, user=None, **kw):
        return self.api("PATCH", path, user, **kw)

    def post(self, path, user=None, **kw):
        return self.api("POST", path, user, **kw)

    def assertError(self, response, status: int, code: str):
        self.assertEqual(response.status_code, status, response.text)
        body = response.json()
        self.assertEqual(body.get("code"), code, body)
        self.assertIsInstance(body.get("message"), str)
        return body

    # ── facilitator factories (direct DB writes) ──
    def make_meeting(self, tenant_id: int, owner_id: int, **fields) -> FacMeeting:
        start = fields.pop("start_at", datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=1))
        duration = fields.pop("duration_min", 30)
        values = dict(title="Discovery call", start_at=start, end_at=start + timedelta(minutes=duration),
                      duration_min=duration, timezone="UTC", location_type="ONLINE", platform="ZOOM",
                      meeting_url="https://zoom.us/j/1", owner_user_id=owner_id, created_by_user_id=owner_id)
        values.update(fields)
        with fdb.tenant_context(tenant_id), fdb.session_scope() as s:
            meeting = FacMeeting(**values)
            fdb.add(s, meeting)
            s.flush()
            s.expunge(meeting)
        return meeting

    def add_participant(self, tenant_id: int, meeting_id: str, *, user_id: int = None, contact_id: int = None,
                        email: str = None, name: str = "Guest", kind: str = None, role: str = "REQUIRED",
                        **fields) -> FacParticipant:
        kind = kind or ("INTERNAL" if user_id else "EXTERNAL")
        with fdb.tenant_context(tenant_id), fdb.session_scope() as s:
            p = FacParticipant(meeting_id=meeting_id, user_id=user_id, contact_id=contact_id, email=email,
                               name=name, kind=kind, role=role, **fields)
            fdb.add(s, p)
            s.flush()
            s.expunge(p)
        return p
