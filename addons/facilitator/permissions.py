"""
Facilitator role rules on CRM roles - the same semantics as the TS AbilityFactory (server/authz) with the
CRM mapping of server/auth/crm/crm-provisioner.ts (mapCrmRole):

  * Admin, Demo                                   -> ORG_ADMIN: everything in the tenant
  * SalesManager / Sales / Employee               -> MEMBER (the CRM has no teams; TS default CRM_MANAGER_ROLE)
  * Intern / ProjectMember / Developer /
    Instructor / Admissions                       -> MEMBER: own meetings (owner or creator) + meetings
                                                     they participate in
  * Client / Student / Supplier / SuperAdmin /
    anything unknown                              -> no access (403)

The directory (companies = CRM clients/leads, contacts, users) is read-only in Facilitator: people and CRM
records are managed in the CRM, so non-admin rules carry no create/update for Company/Contact.

``client_rules()`` returns the CASL rule list the frontend expects in MeResponse.permissions (the format of
AbilityFactory.toClientRules: {action, subject, conditions?, fields?, inverted?}). The server never
evaluates those dicts; it uses the explicit helpers below.
"""
import re
from typing import List, Optional, Sequence

from sqlalchemy import exists, false, or_, select, true

ORG_ADMIN, MANAGER, MEMBER, VIEWER = "ORG_ADMIN", "MANAGER", "MEMBER", "VIEWER"

_ROLE_MAP = {
    "admin": ORG_ADMIN, "demo": ORG_ADMIN,
    "salesmanager": MEMBER, "sales": MEMBER, "employee": MEMBER,
    "intern": MEMBER, "projectmember": MEMBER, "developer": MEMBER, "instructor": MEMBER, "admissions": MEMBER,
}


def _key(role: Optional[str]) -> str:
    return re.sub(r"[\s_-]+", "", role or "").lower()


def map_crm_role(crm_role: Optional[str]) -> Optional[str]:
    """CRM role -> Facilitator role, or None (no access to Facilitator)."""
    return _ROLE_MAP.get(_key(crm_role))


def is_admin(principal) -> bool:
    return principal.role == ORG_ADMIN


# ───────────────────────── client rules (MeResponse.permissions) ─────────────────────────

def _rule(action, subject, conditions=None, fields=None, inverted=False) -> dict:
    out = {"action": action, "subject": subject}
    if fields:
        out["fields"] = list(fields)
    if conditions is not None:
        out["conditions"] = conditions
    if inverted:
        out["inverted"] = True
    return out


def client_rules(principal) -> List[dict]:
    uid = str(principal.user_id)
    rules = [
        _rule("read", "User"),
        _rule("read", "Team"),
        _rule("read", "OrgSettings"),
        _rule("read", "Organization"),
        _rule("update", "User", {"id": uid}, ["name", "timezone"]),
        _rule("read", "Company"),
        _rule("read", "Contact"),
    ]
    own_meeting = [{"ownerId": uid}, {"createdById": uid}]
    attending = {"participants": {"some": {"userId": uid}}}
    if principal.role == ORG_ADMIN:
        rules += [
            _rule("manage", "all"),
            _rule("update", "User", {"id": uid}, ["role", "status"], inverted=True),
            _rule("delete", "User", {"id": uid}, inverted=True),
        ]
    elif principal.role == MANAGER:
        rules += [_rule("read", "Report"), _rule("read", "ActivityLog", {"actorId": uid}), _rule("create", "Meeting")]
        rules += [_rule(["read", "update", "delete"], "Meeting", c) for c in own_meeting]
        rules += [_rule("read", "Meeting", attending), _rule("create", "Task"),
                  _rule(["read", "update", "delete"], "Task", {"assigneeId": uid}),
                  _rule(["read", "update", "delete"], "Task", {"createdById": uid})]
    elif principal.role == MEMBER:
        rules += [_rule("read", "Report"), _rule("read", "ActivityLog", {"actorId": uid}), _rule("create", "Meeting")]
        rules += [_rule(["read", "update"], "Meeting", c) for c in own_meeting]
        rules += [_rule("read", "Meeting", attending), _rule("create", "Task"),
                  _rule(["read", "update"], "Task", {"assigneeId": uid}),
                  _rule(["read", "update", "delete"], "Task", {"createdById": uid})]
    return rules


# ───────────────────────── server-side checks ─────────────────────────

def can_manage_settings(principal) -> bool:
    return principal.role == ORG_ADMIN


def can_read_settings(principal) -> bool:
    return principal.role in (ORG_ADMIN, MANAGER, MEMBER, VIEWER)


def can_read_reports(principal) -> bool:
    return principal.role in (ORG_ADMIN, MANAGER, MEMBER, VIEWER)


def can_create_meeting(principal) -> bool:
    return principal.role in (ORG_ADMIN, MANAGER, MEMBER)


def owns_meeting(principal, meeting) -> bool:
    return principal.user_id in (meeting.owner_user_id, meeting.created_by_user_id)


def can_read_meeting(principal, meeting, participant_user_ids: Sequence[int] = ()) -> bool:
    """Unreadable => answer 404 (not 403), like the TS services."""
    if principal.role in (ORG_ADMIN, VIEWER):
        return True
    return owns_meeting(principal, meeting) or principal.user_id in set(participant_user_ids or ())


def can_edit_meeting(principal, meeting) -> bool:
    """Readable-but-not-editable => 403. Participants read but do not edit."""
    if principal.role == ORG_ADMIN:
        return True
    return principal.role in (MANAGER, MEMBER) and owns_meeting(principal, meeting)


def can_delete_meeting(principal, meeting) -> bool:
    """Members cancel rather than delete."""
    if principal.role == ORG_ADMIN:
        return True
    return principal.role == MANAGER and owns_meeting(principal, meeting)


def can_edit_minutes(principal, meeting) -> bool:
    return can_edit_meeting(principal, meeting)


def meeting_scope_filter(principal, meeting_model=None, participant_model=None):
    """WHERE clause for meeting lists: everything for admins, else own (owner/creator) + participating."""
    if meeting_model is None or participant_model is None:
        from .models import FacMeeting, FacParticipant
        meeting_model, participant_model = meeting_model or FacMeeting, participant_model or FacParticipant
    if principal.role in (ORG_ADMIN, VIEWER):
        return true()
    if principal.role not in (MANAGER, MEMBER):
        return false()
    uid = principal.user_id
    attending = exists(select(participant_model.id).where(
        participant_model.meeting_id == meeting_model.id, participant_model.user_id == uid))
    return or_(meeting_model.owner_user_id == uid, meeting_model.created_by_user_id == uid, attending)


def can_read_task(principal, task) -> bool:
    if principal.role in (ORG_ADMIN, VIEWER):
        return True
    return principal.user_id in (task.assignee_user_id, task.created_by_user_id)


def can_edit_task(principal, task) -> bool:
    if principal.role == ORG_ADMIN:
        return True
    return principal.role in (MANAGER, MEMBER) and principal.user_id in (task.assignee_user_id, task.created_by_user_id)


def can_delete_task(principal, task) -> bool:
    if principal.role == ORG_ADMIN:
        return True
    if principal.role == MANAGER:
        return principal.user_id in (task.assignee_user_id, task.created_by_user_id)
    return principal.role == MEMBER and principal.user_id == task.created_by_user_id


def task_scope_filter(principal, task_model=None):
    if task_model is None:
        from .models import FacTask as task_model
    if principal.role in (ORG_ADMIN, VIEWER):
        return true()
    if principal.role not in (MANAGER, MEMBER):
        return false()
    return or_(task_model.assignee_user_id == principal.user_id, task_model.created_by_user_id == principal.user_id)
