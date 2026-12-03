"""GET /health - public check of the facilitator database (no data, no secrets)."""
from fastapi.responses import JSONResponse

from .. import db
from .base import fac_router

router = fac_router()


@router.get("/health")
def health():
    try:
        db.ping()
        check = "ok"
    except Exception:
        check = "error"
    healthy = check == "ok"
    return JSONResponse(status_code=200 if healthy else 503,
                        content={"status": "ok" if healthy else "degraded", "checks": {"db": check}})
