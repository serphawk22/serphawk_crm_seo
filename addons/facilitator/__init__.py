"""
Facilitator: meetings add-on (Python rewrite of the TS Facilitator backend), mounted under
/facilitator/api/v1 and gated by the CRM feature key ``facilitator``.

Its data lives in the separate ``facilitator`` database (FAC_DATABASE_URL) with its own SQLAlchemy
registry (``db.FAC_METADATA``) - nothing is created in or written to the CRM database. Identity, tenant and
role come from the CRM request context (context.py). See D:/CRM/facilitator-python-backend-plan.md.

Importing this package never connects to a database (engines are created lazily).
"""
from . import models  # noqa: F401  (registers the fac_* tables on the Facilitator registry only)
from . import jobs  # noqa: F401  (job handlers + schedules)
from .routes import routers

__all__ = ["routers"]
