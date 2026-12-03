"""Activity feed (port of the TS routes/activity.ts): GET /activity -> Paginated<ActivityDto>.
Used by the meeting detail page's Activity card (entityType=Meeting&entityId=<id>)."""
from fastapi import Depends, Request

from ..context import Principal, current_principal
from ..db import get_fac_session
from ..services import activity as service
from .base import fac_router

router = fac_router()


@router.get("/activity")
def list_activity(request: Request, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.list_activity(session, request.query_params, p)
