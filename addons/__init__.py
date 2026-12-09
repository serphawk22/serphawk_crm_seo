"""
Add-on modules: product capabilities that only some clients have, kept out of main.py.

An add-on is a package with its own models and routers. Importing this package registers its tables with
SQLModel (so create_all builds them and the tenant filter / RLS cover them); ``register(app)`` mounts its routers.
Each add-on is gated per tenant by feature keys declared in modules/features.py, so mounting it for everyone is
safe: a tenant that does not have the feature gets 403 and no menu entry.

To add one for a new client request: create ``addons/<name>/`` with ``models.py`` and ``routes.py``
(exporting ``routers``), add its feature keys (with path prefixes) to modules/features.py, add it to a preset
in modules/presets.py, and list it below.
"""
from addons.business_suite import models as _business_suite_models  # noqa: F401  (registers the tables)
from addons.business_suite.routes import routers as _business_suite_routers
from addons.institute import models as _institute_models  # noqa: F401  (registers the tables)
from addons.institute.routes import router as _institute_router
from addons.institute.reports import router as _institute_reports_router
from addons.institute.admissions import router as _admissions_router

ROUTERS = [*_business_suite_routers, _admissions_router, _institute_router, _institute_reports_router]
from addons.lead_capture import models as _lead_capture_models
from addons.lead_capture.routes import routers as _lead_capture_routers
ROUTERS.extend(_lead_capture_routers)


from addons.recruitment import files as _recruitment_files, imports as _recruitment_imports
from addons.recruitment import reporting as _recruitment_reporting, workflow as _recruitment_workflow
from addons.recruitment.routes import router as _recruitment_router

ROUTERS.append(_recruitment_router)
from addons.hrms import changes as _hrms_changes, documents as _hrms_documents, lifecycle as _hrms_lifecycle
from addons.hrms.routes import router as _hrms_router

ROUTERS.append(_hrms_router)


def register(app) -> None:
    for router in ROUTERS:
        app.include_router(router)

# Facilitator (meetings) add-on: its own database and registry, gated by the `facilitator` feature key.
# Guarded so a Facilitator import error can never stop the CRM from starting.
try:
    from addons.facilitator import routers as _facilitator_routers
    ROUTERS.extend(_facilitator_routers)
except Exception as _facilitator_error:  # noqa: BLE001
    print(f"[addons] WARNING: Facilitator add-on not loaded: {type(_facilitator_error).__name__}: {_facilitator_error}")
