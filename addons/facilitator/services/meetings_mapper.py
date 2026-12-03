"""
Meeting DTOs (TS meetings/meeting.mapper.ts): MeetingListItemDto, MeetingDto, ParticipantDto.

CRM data (owner/creator names, company names, a contact's company) is looked up in batches through
directory.py; CRM ids are exposed as strings, companies as "client:N" / "lead:N".
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional, Sequence

from sqlalchemy import func
from sqlmodel import select

from .. import directory
from ..models import FacMeeting, FacMeetingCompany, FacParticipant
from ..permissions import MANAGER, ORG_ADMIN, can_delete_meeting, can_edit_meeting

ROLE_ORDER = {"ORGANIZER": 0, "REQUIRED": 1, "OPTIONAL": 2}

AUDITED_FIELDS = ("title", "description", "meetingType", "startAt", "endAt", "durationMin", "timezone", "status",
                  "locationType", "location", "platform", "meetingUrl", "ownerId", "outcome", "outcomeNotes",
                  "cancelReason", "reminderOffsets")


def iso(dt: Optional[datetime]) -> Optional[str]:
    """JS Date.toISOString(): UTC, milliseconds, trailing Z."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def company_ref(row: FacMeetingCompany) -> str:
    return f"client:{row.client_id}" if row.client_id else f"lead:{row.lead_id}"


def sort_participants(rows: Iterable[FacParticipant]) -> List[FacParticipant]:
    return sorted(rows, key=lambda p: (ROLE_ORDER.get(p.role, 9), p.created_at, p.id))


@dataclass
class MeetingBundle:
    meeting: FacMeeting
    participants: List[FacParticipant] = field(default_factory=list)
    companies: List[FacMeetingCompany] = field(default_factory=list)

    @property
    def participant_user_ids(self) -> List[int]:
        return [p.user_id for p in self.participants if p.user_id]


def load_bundle(session, meeting_id: str, *, for_update: bool = False) -> Optional[MeetingBundle]:
    stmt = select(FacMeeting).where(FacMeeting.id == meeting_id, FacMeeting.deleted_at.is_(None))
    if for_update:
        stmt = stmt.with_for_update()
    meeting = session.exec(stmt).first()
    if meeting is None:
        return None
    participants = session.exec(select(FacParticipant).where(FacParticipant.meeting_id == meeting_id)).all()
    companies = session.exec(select(FacMeetingCompany).where(FacMeetingCompany.meeting_id == meeting_id)
                             .order_by(FacMeetingCompany.created_at, FacMeetingCompany.id)).all()
    return MeetingBundle(meeting, sort_participants(participants), list(companies))


def audit_snapshot(m: FacMeeting) -> dict:
    return {"title": m.title, "description": m.description, "meetingType": m.meeting_type, "startAt": m.start_at,
            "endAt": m.end_at, "durationMin": m.duration_min, "timezone": m.timezone, "status": m.status,
            "locationType": m.location_type, "location": m.location, "platform": m.platform,
            "meetingUrl": m.meeting_url, "ownerId": str(m.owner_user_id), "outcome": m.outcome,
            "outcomeNotes": m.outcome_notes, "cancelReason": m.cancel_reason,
            "reminderOffsets": list(m.reminder_offsets or [])}


def _user_ref(users: Dict[int, dict], uid: Optional[int]) -> Optional[dict]:
    if uid is None:
        return None
    u = users.get(int(uid))
    return {"id": str(uid), "name": (u or {}).get("name") or f"User #{uid}"}


def _company_names(rows: Iterable[FacMeetingCompany]) -> Dict[str, dict]:
    return directory.companies_by_refs([company_ref(r) for r in rows])


def _companies_dto(rows: Sequence[FacMeetingCompany], names: Dict[str, dict]) -> List[dict]:
    out = []
    for r in rows:
        ref = company_ref(r)
        found = names.get(ref)
        out.append({"id": ref, "name": found["name"] if found else ref})
    return out


def participant_dto(p: FacParticipant, contact_companies: Dict[int, Optional[dict]]) -> dict:
    return {"id": p.id, "kind": p.kind, "userId": str(p.user_id) if p.user_id else None,
            "contactId": str(p.contact_id) if p.contact_id else None, "name": p.name, "email": p.email,
            "company": contact_companies.get(p.contact_id) if p.contact_id else None, "role": p.role,
            "sendInvite": p.send_invite, "inviteStatus": p.invite_status, "invitedAt": iso(p.invited_at),
            "respondedAt": iso(p.responded_at)}


def contact_companies(participants: Iterable[FacParticipant]) -> Dict[int, Optional[dict]]:
    """contact id -> {id, name} of the contact's CRM company (client or lead), or None."""
    ids = [p.contact_id for p in participants if p.contact_id]
    if not ids:
        return {}
    contacts = directory.contacts_by_ids(ids)
    refs = {cid: c.get("companyId") for cid, c in contacts.items()}
    names = directory.companies_by_refs([r for r in refs.values() if r])
    out = {}
    for cid in ids:
        ref = refs.get(cid)
        co = names.get(ref) if ref else None
        out[cid] = {"id": co["id"], "name": co["name"]} if co else None
    return out


def participants_dto(participants: Sequence[FacParticipant]) -> List[dict]:
    cc = contact_companies(participants)
    return [participant_dto(p, cc) for p in participants]


def _base_item(m: FacMeeting, users: Dict[int, dict], companies: List[dict]) -> dict:
    return {"id": m.id, "title": m.title, "status": m.status, "startAt": iso(m.start_at), "endAt": iso(m.end_at),
            "durationMin": m.duration_min, "timezone": m.timezone, "locationType": m.location_type,
            "location": m.location, "platform": m.platform, "meetingUrl": m.meeting_url,
            "meetingType": m.meeting_type, "owner": _user_ref(users, m.owner_user_id), "companies": companies}


def can_reinstate(principal) -> bool:
    return principal.role in (ORG_ADMIN, MANAGER)


def meeting_dto(b: MeetingBundle, principal) -> dict:
    m = b.meeting
    users = directory.users_by_ids([m.owner_user_id, m.created_by_user_id])
    item = _base_item(m, users, _companies_dto(b.companies, _company_names(b.companies)))
    update = can_edit_meeting(principal, m)
    item.update({
        "participantCount": len(b.participants),
        "description": m.description,
        "platformMeetingId": m.platform_meeting_id,
        "passcode": m.passcode,
        "createdBy": _user_ref(users, m.created_by_user_id),
        "participants": participants_dto(b.participants),
        "outcome": m.outcome,
        "outcomeNotes": m.outcome_notes,
        "cancelReason": m.cancel_reason,
        "completedAt": iso(m.completed_at),
        "cancelledAt": iso(m.cancelled_at),
        "sequence": m.sequence,
        "version": m.version,
        "reminderOffsets": list(m.reminder_offsets or []),
        "createdAt": iso(m.created_at),
        "updatedAt": iso(m.updated_at),
        "can": {"update": update, "delete": can_delete_meeting(principal, m),
                "reinstate": update and can_reinstate(principal)},
    })
    return item


def list_context(session, meetings: Sequence[FacMeeting]):
    """Batch data for list items: (users, companies per meeting, company names, participant counts)."""
    ids = [m.id for m in meetings]
    if not ids:
        return {}, {}, {}, {}
    comp_rows = session.exec(select(FacMeetingCompany).where(FacMeetingCompany.meeting_id.in_(ids))
                             .order_by(FacMeetingCompany.created_at, FacMeetingCompany.id)).all()
    by_meeting: Dict[str, List[FacMeetingCompany]] = {}
    for r in comp_rows:
        by_meeting.setdefault(r.meeting_id, []).append(r)
    counts = dict(session.exec(select(FacParticipant.meeting_id, func.count(FacParticipant.id))
                               .where(FacParticipant.meeting_id.in_(ids)).group_by(FacParticipant.meeting_id)).all())
    users = directory.users_by_ids({m.owner_user_id for m in meetings})
    names = _company_names(comp_rows)
    return users, by_meeting, names, counts


def list_items(session, meetings: Sequence[FacMeeting]) -> List[dict]:
    users, by_meeting, names, counts = list_context(session, meetings)
    out = []
    for m in meetings:
        item = _base_item(m, users, _companies_dto(by_meeting.get(m.id, []), names))
        item["participantCount"] = int(counts.get(m.id, 0))
        out.append(item)
    return out
