"""All Facilitator routers (prefix /facilitator/api/v1). Each area owns one module; later phases fill in
meetings, calendar, dashboard, participants, rsvp, notifications, minutes, tasks, ai, reports, directory."""
from . import (activity, ai, calendar, dashboard, directory, health, me, meetings, minutes, notifications, participants,
               recall, reports, rsvp, settings, tasks)
from .base import PREFIX, lifecycle_router

AREA_MODULES = (health, me, settings, meetings, calendar, dashboard, participants, rsvp, notifications, minutes,
                tasks, ai, recall, reports, directory, activity)

routers = [lifecycle_router, *(m.router for m in AREA_MODULES)]

__all__ = ["PREFIX", "routers", "AREA_MODULES"]
