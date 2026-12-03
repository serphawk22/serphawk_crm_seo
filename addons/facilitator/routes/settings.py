"""GET/PATCH /org/settings - Facilitator OrgSettings for the caller's CRM company (fac_settings)."""
from fastapi import Depends, Request

from ..context import Principal, current_principal, request_meta
from ..db import get_fac_session
from ..errors import FacError
from ..permissions import can_manage_settings, can_read_settings
from ..services import settings as service
from .base import fac_router

router = fac_router()


@router.get("/org/settings")
def get_org_settings(p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    if not can_read_settings(p):
        raise FacError.forbidden()
    return service.get_settings(session, p.tenant_id)


@router.patch("/org/settings")
def update_org_settings(body: service.UpdateOrgSettingsInput, request: Request,
                        p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    if not can_manage_settings(p):
        raise FacError.forbidden()
    return service.update_settings(session, body, actor=p, meta=request_meta(request))
