"""
Participants resolver (TS meetings/participants.resolver.ts): turns participant inputs into the desired
participant rows (organizer = owner first, de-duplicated by user / contact / email) and diffs them against
the existing rows so people who stay keep their RSVP state.

CRM differences: users are CRM users of the tenant (active, with a Facilitator role); contacts are CRM
contacts; a GUEST is linked to an existing CRM contact with the same email, but ``saveAsContact`` never
creates one (the CRM database is never written).
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from ..errors import FacError
from . import directory_api
from .. import directory

DIFF_FIELDS = ("role", "send_invite", "name", "email", "contact_id", "user_id", "kind")


@dataclass
class Desired:
    kind: str
    user_id: Optional[int]
    contact_id: Optional[int]
    email: Optional[str]
    name: str
    role: str
    send_invite: bool

    def values(self) -> dict:
        return {k: getattr(self, k) for k in DIFF_FIELDS}


@dataclass
class Diff:
    create: List[Desired] = field(default_factory=list)
    update: List[tuple] = field(default_factory=list)     # (participant row, {field: value})
    remove: list = field(default_factory=list)            # participant rows


def keys(p) -> List[str]:
    out = []
    if getattr(p, "user_id", None):
        out.append(f"u:{p.user_id}")
    if getattr(p, "contact_id", None):
        out.append(f"c:{p.contact_id}")
    if getattr(p, "email", None):
        out.append(f"e:{p.email.lower()}")
    return out


def resolve(inputs: list, owner_id: int) -> List[Desired]:
    """Inputs are services.meetings_schemas participant models (kind USER / CONTACT / GUEST)."""
    user_ids = [owner_id] + [p.userId for p in inputs if p.kind == "USER"]
    contact_ids = [p.contactId for p in inputs if p.kind == "CONTACT"]
    users = directory_api.active_internal_users(user_ids)
    contacts = directory.contacts_by_ids(contact_ids)

    owner = users.get(int(owner_id))
    if not owner:
        raise FacError.bad_request("Owner must be an active user")
    result = [Desired("INTERNAL", owner["id"], None, owner["email"], owner["name"], "ORGANIZER", False)]

    for index, p in enumerate(inputs):
        if p.kind == "USER":
            u = users.get(p.userId)
            if not u:
                raise FacError.bad_request("Participant is not an active user", {"index": index, "userId": str(p.userId)})
            result.append(Desired("INTERNAL", u["id"], None, u["email"], u["name"], p.role, p.sendInvite))
        elif p.kind == "CONTACT":
            c = contacts.get(p.contactId)
            if not c:
                raise FacError.bad_request("Contact not found", {"index": index, "contactId": str(p.contactId)})
            email = (c.get("email") or "").strip().lower() or None
            result.append(Desired("EXTERNAL", None, c["id"], email, c["name"] or email or f"Contact #{c['id']}",
                                  p.role, bool(p.sendInvite and email)))
        else:
            contact = directory_api.contact_by_email(p.email)
            result.append(Desired("EXTERNAL", None, contact["id"] if contact else None, p.email,
                                  (contact or {}).get("name") or p.name, p.role, p.sendInvite))

    seen = set()
    out = []
    for d in result:
        k = keys(d)
        if any(x in seen for x in k):
            continue
        seen.update(k)
        out.append(d)
    return out


def diff(existing: list, desired: List[Desired]) -> Diff:
    by_key: Dict[str, object] = {}
    for e in existing:
        for k in keys(e):
            by_key[k] = e
    matched = set()
    out = Diff()
    for d in desired:
        match = next((by_key[k] for k in keys(d) if k in by_key and by_key[k].id not in matched), None)
        if match is None:
            out.create.append(d)
            continue
        matched.add(match.id)
        data = {f: getattr(d, f) for f in DIFF_FIELDS if getattr(d, f) != getattr(match, f)}
        if data:
            out.update.append((match, data))
    out.remove = [e for e in existing if e.id not in matched]
    return out
