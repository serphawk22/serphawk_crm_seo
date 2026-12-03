"""
Who is calling: the CRM's request context, never a Facilitator login.

The CRM middleware (main.py, APIIntelligenceMiddleware) verifies the CRM session token and sets
``current_salesperson_id`` (user id), ``current_tenant_id`` (the user's company) and ``sales_access.actor``
((uid, normalized role, name, email)). ``current_principal`` turns that into a Facilitator principal and
refuses roles without Facilitator access. The feature switch (key ``facilitator``) is enforced by the CRM
middleware already; it is re-checked here so a disabled module also answers MODULE_DISABLED to direct calls.
"""
from dataclasses import dataclass
from typing import Optional

from fastapi import Request

from modules.api_tracker import current_salesperson_id
from modules.tenant_scope import current_tenant_id

from . import directory
from .errors import ErrorCode, FacError
from .permissions import map_crm_role

FEATURE_KEY = "facilitator"


@dataclass(frozen=True)
class Principal:
    user_id: int
    tenant_id: int
    crm_role: str
    role: str          # Facilitator role: ORG_ADMIN | MANAGER | MEMBER
    name: str
    email: str
    timezone: str

    @property
    def id_str(self) -> str:
        return str(self.user_id)


def _actor():
    from modules import sales_access
    return sales_access.actor.get()


def feature_enabled(tenant_id: int, crm_role: str = "") -> bool:
    from modules import sales_access
    try:
        return bool(sales_access.effective_modules(tenant_id, crm_role).get(FEATURE_KEY, False))
    except Exception:
        from modules import features
        return features.is_enabled(tenant_id, FEATURE_KEY)


def resolve_principal(check_feature: bool = True) -> Principal:
    uid = current_salesperson_id.get()
    if not uid:
        raise FacError.unauthenticated()
    tid = current_tenant_id.get()
    if tid is None or int(tid) < 1:
        raise FacError.forbidden("Sign in with a company account to use Meetings.")
    tid = int(tid)
    user = directory.get_user(int(uid), tid)
    if not user or not user.get("isActive", True):
        raise FacError.unauthenticated()
    actor = _actor()
    crm_role = (actor[1] if actor and actor[0] == uid else None) or user.get("role") or ""
    role = map_crm_role(crm_role)
    if not role:
        raise FacError.forbidden("Your CRM role doesn't include access to Meetings.")
    if check_feature and not feature_enabled(tid, crm_role):
        raise FacError(403, ErrorCode.MODULE_DISABLED, "Meetings is not switched on for your company in the CRM.")
    tz = user.get("timezone") or directory.tenant_info(tid)["timezone"]
    return Principal(user_id=int(uid), tenant_id=tid, crm_role=crm_role, role=role,
                     name=user.get("name") or user.get("email") or "", email=user.get("email") or "", timezone=tz)


def current_principal() -> Principal:
    """FastAPI dependency for every authenticated Facilitator endpoint."""
    return resolve_principal()


def optional_principal() -> Optional[Principal]:
    """For endpoints that also work anonymously (none in phase 0)."""
    try:
        return resolve_principal()
    except FacError:
        return None


@dataclass(frozen=True)
class RequestMeta:
    ip: Optional[str]
    user_agent: Optional[str]
    request_id: Optional[str]


def request_meta(request: Request) -> RequestMeta:
    """Audit metadata for fac_activity_log."""
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    ip = forwarded or (request.client.host if request.client else None)
    return RequestMeta(ip=ip, user_agent=(request.headers.get("user-agent") or "")[:500] or None,
                       request_id=request.headers.get("x-request-id"))
