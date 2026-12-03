"""Shared fixtures for the meetings-area tests (CRM clients/leads/contacts rows + API shortcuts)."""
from datetime import datetime, timedelta, timezone
from unittest import mock

from sqlmodel import Session, select

from tests import _support as S

from database import ClientProfile, Contact, Lead
from addons.facilitator import db as fdb
from addons.facilitator import events
from addons.facilitator.models import FacActivityLog, FacMeeting, FacParticipant
from addons.facilitator.tests._harness import FacTestCase


def in_days(days: float, hour: int = 10) -> str:
    d = datetime.now(timezone.utc) + timedelta(days=days)
    return d.replace(hour=hour, minute=0, second=0, microsecond=0).isoformat().replace("+00:00", "Z")


def at(delta: timedelta) -> str:
    return (datetime.now(timezone.utc) + delta).isoformat().replace("+00:00", "Z")


class MeetingTestCase(FacTestCase):
    def setUp(self):
        super().setUp()
        events.clear_recent()
        from modules import auto_calling, sales_access
        sales_access.actor.set(None)   # a previous request's actor can linger in the test thread's context
        # new CRM leads schedule an auto-call worker thread that shares the SQLite test connection (like the
        # CRM's own tests, don't let it run)
        patcher = mock.patch.object(auto_calling, "_enqueue")
        patcher.start()
        self.addCleanup(patcher.stop)

    # ── CRM rows ──
    def _crm_session(self) -> Session:
        s = Session(S.ENGINE)
        s.info["skip_duplicate_validation"] = True   # the CRM's duplicate check would drop look-alike fixtures
        return s

    def make_client(self, tenant_id: int, name: str, **fields) -> int:
        with self._crm_session() as s:
            row = ClientProfile(tenant_id=tenant_id, companyName=name, **fields)
            s.add(row)
            s.flush()
            row_id = row.id   # read before commit: a refresh would apply the CRM's sales-visibility criteria
            s.commit()
            return row_id

    def make_lead(self, tenant_id: int, name: str, **fields) -> int:
        with self._crm_session() as s:
            row = Lead(tenant_id=tenant_id, company_name=name, **fields)
            s.add(row)
            s.flush()
            row_id = row.id   # read before commit: a refresh would apply the CRM's sales-visibility criteria
            s.commit()
            return row_id

    def make_contact(self, tenant_id: int, first: str, last: str = None, email: str = None, **fields) -> int:
        with self._crm_session() as s:
            row = Contact(tenant_id=tenant_id, first_name=first, last_name=last, email=email,
                          full_name=" ".join(x for x in (first, last) if x), **fields)
            s.add(row)
            s.flush()
            row_id = row.id   # read before commit: a refresh would apply the CRM's sales-visibility criteria
            s.commit()
            return row_id

    # ── API shortcuts ──
    def delete(self, path, user=None, **kw):
        return self.api("DELETE", path, user, **kw)

    def create(self, user, expect: int = 201, **body):
        payload = {"title": "Discovery call", "startAt": in_days(3), "durationMin": 30, "timezone": "Asia/Kolkata",
                   "locationType": "ONLINE"}
        payload.update(body)
        r = self.post("/meetings", user, json=payload)
        if expect is not None:
            self.assertEqual(r.status_code, expect, r.text)
        return r

    def created(self, user, **body) -> dict:
        return self.create(user, **body).json()["meeting"]

    def events_for(self, meeting_id: str):
        return [e for e in events.recent if e.get("meetingId") == meeting_id]

    def activity(self, tenant_id: int, entity_id: str):
        with fdb.tenant_context(tenant_id), fdb.session_scope() as s:
            rows = s.exec(select(FacActivityLog).where(FacActivityLog.entity_id == entity_id)
                          .order_by(FacActivityLog.created_at)).all()
            for r in rows:
                s.expunge(r)
        return rows

    def set_participant(self, tenant_id: int, participant_id: str, **values):
        with fdb.tenant_context(tenant_id), fdb.session_scope() as s:
            row = s.exec(select(FacParticipant).where(FacParticipant.id == participant_id)).one()
            for k, v in values.items():
                setattr(row, k, v)
            s.add(row)

    def meeting_row(self, tenant_id: int, meeting_id: str) -> FacMeeting:
        with fdb.tenant_context(tenant_id), fdb.session_scope() as s:
            row = s.exec(select(FacMeeting).where(FacMeeting.id == meeting_id)).first()
            if row is not None:
                s.expunge(row)
            return row
