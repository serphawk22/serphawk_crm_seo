"""Dashboard widgets: GET /dashboard (TS DashboardController)."""
from fastapi import Depends, Request

from ..context import Principal, current_principal
from ..db import get_fac_session
from ..errors import FacError
from ..permissions import can_read_settings
from ..services import dashboard as service
from ..services.meetings_schemas import DashboardQuery, parse_query
from .base import fac_router

router = fac_router()


@router.get("/dashboard")
def get_dashboard(request: Request, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    if not can_read_settings(p):
        raise FacError.forbidden()
    return service.dashboard(session, p, parse_query(DashboardQuery, request.query_params))
