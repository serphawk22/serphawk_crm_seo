"""GET /me (and /auth/me, the path the TS frontend SDK calls): the MeResponse contract of
packages/shared/src/schemas/auth.ts - user, CASL permission rules, modules."""
from fastapi import Depends

from .. import directory
from ..context import Principal, current_principal
from ..permissions import client_rules
from .base import fac_router

router = fac_router()


def me_response(p: Principal) -> dict:
    tenant = directory.tenant_info(p.tenant_id)
    return {
        "user": {
            "id": str(p.user_id),
            "email": p.email,
            "name": p.name,
            "role": p.role,
            "teamId": None,
            "timezone": p.timezone,
            "organization": {"id": str(tenant["id"]), "name": tenant["name"], "slug": tenant["slug"]},
        },
        "permissions": client_rules(p),
        "modules": {"meetings": True},
    }


@router.get("/me")
def me(p: Principal = Depends(current_principal)):
    return me_response(p)


@router.get("/auth/me")
def auth_me(p: Principal = Depends(current_principal)):
    return me_response(p)
