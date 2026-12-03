"""Shared router factory: every Facilitator router has the /facilitator/api/v1 prefix and the FacRoute
class (Facilitator error bodies on Facilitator routes only)."""
from fastapi import APIRouter

from ..errors import FacRoute

PREFIX = "/facilitator/api/v1"


def fac_router(**kw) -> APIRouter:
    kw.setdefault("tags", ["facilitator"])
    return APIRouter(prefix=PREFIX, route_class=FacRoute, **kw)


def _startup() -> None:
    from ..jobs import start_in_process
    try:
        start_in_process()
    except Exception as exc:  # never block the CRM from starting
        print(f"[facilitator] in-process worker not started: {type(exc).__name__}")


def _shutdown() -> None:
    from ..jobs import stop_in_process
    stop_in_process()


# Carries the in-process worker hooks: FastAPI copies a router's on_startup/on_shutdown handlers into the
# app when the router is included, so main.py needs no change. TestClient without a context manager (the
# CRM test style) never runs startup, and start_in_process() refuses under unittest anyway.
lifecycle_router = APIRouter(on_startup=[_startup], on_shutdown=[_shutdown])
