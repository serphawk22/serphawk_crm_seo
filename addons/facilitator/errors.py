"""
Facilitator errors: always rendered as ``{code, message, details?}`` with the same codes and HTTP statuses
as the TypeScript Facilitator (packages/shared/src/errors.ts, server/http/dispatch.ts).

The conversion is done by ``FacRoute`` - the route class of the add-on's routers - so it applies to
Facilitator endpoints only. Nothing is registered on the FastAPI app: the CRM's own error handling
(``{"detail": ...}`` bodies, 422 validation errors, the global 500 handler) is untouched.
"""
import logging
import traceback
from typing import Any, Callable, Optional

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from sqlalchemy.exc import IntegrityError

log = logging.getLogger("facilitator")


class ErrorCode:
    VALIDATION_FAILED = "VALIDATION_FAILED"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    TOKEN_INVALID = "TOKEN_INVALID"
    FORBIDDEN = "FORBIDDEN"
    MODULE_DISABLED = "MODULE_DISABLED"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    VERSION_CONFLICT = "VERSION_CONFLICT"
    INVALID_STATE_TRANSITION = "INVALID_STATE_TRANSITION"
    RATE_LIMITED = "RATE_LIMITED"
    RSVP_EXPIRED = "RSVP_EXPIRED"
    AI_DISABLED = "AI_DISABLED"
    AI_NOT_CONFIGURED = "AI_NOT_CONFIGURED"
    AI_FAILED = "AI_FAILED"
    MANAGED_BY_CRM = "MANAGED_BY_CRM"
    CRM_UNAVAILABLE = "CRM_UNAVAILABLE"
    INTERNAL = "INTERNAL"


STATUS_TO_CODE = {
    400: ErrorCode.VALIDATION_FAILED,
    401: ErrorCode.UNAUTHENTICATED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.NOT_FOUND,
    409: ErrorCode.CONFLICT,
    429: ErrorCode.RATE_LIMITED,
}


class FacError(Exception):
    """Domain error with an HTTP status and a Facilitator error code."""

    def __init__(self, status: int, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details

    def body(self) -> dict:
        out = {"code": self.code, "message": self.message}
        if self.details is not None:
            out["details"] = self.details
        return out

    # Same helpers as AppException in the TS code.
    @classmethod
    def not_found(cls, entity: str = "Resource") -> "FacError":
        return cls(404, ErrorCode.NOT_FOUND, f"{entity} not found")

    @classmethod
    def forbidden(cls, message: str = "You do not have permission to perform this action") -> "FacError":
        return cls(403, ErrorCode.FORBIDDEN, message)

    @classmethod
    def unauthenticated(cls, message: str = "Authentication required") -> "FacError":
        return cls(401, ErrorCode.UNAUTHENTICATED, message)

    @classmethod
    def conflict(cls, message: str, details: Any = None) -> "FacError":
        return cls(409, ErrorCode.CONFLICT, message, details)

    @classmethod
    def bad_request(cls, message: str, details: Any = None) -> "FacError":
        return cls(400, ErrorCode.VALIDATION_FAILED, message, details)

    @classmethod
    def version_conflict(cls, message: str, current_version: int) -> "FacError":
        return cls(409, ErrorCode.VERSION_CONFLICT, message, {"currentVersion": current_version})

    @classmethod
    def invalid_transition(cls, message: str) -> "FacError":
        return cls(422, ErrorCode.INVALID_STATE_TRANSITION, message)

    @classmethod
    def module_disabled(cls, message: str = "The meetings module is disabled for this organization") -> "FacError":
        return cls(403, ErrorCode.MODULE_DISABLED, message)


def validation_details(errors) -> list:
    """Pydantic / FastAPI errors -> [{path, message}] like the TS zodIssues()."""
    out = []
    for e in errors or []:
        loc = [str(p) for p in e.get("loc", ())]
        if loc and loc[0] in {"body", "query", "path", "header", "cookie"}:
            loc = loc[1:]
        out.append({"path": ".".join(loc), "message": str(e.get("msg", "Invalid value"))})
    return out


def to_response(exc: Exception) -> JSONResponse:
    if isinstance(exc, FacError):
        return JSONResponse(status_code=exc.status, content=exc.body())
    if isinstance(exc, RequestValidationError):
        details = validation_details(exc.errors())
        body = {"code": ErrorCode.VALIDATION_FAILED, "message": "Validation failed"}
        if details:
            body["details"] = details
        return JSONResponse(status_code=400, content=body)
    if isinstance(exc, HTTPException):
        detail = exc.detail
        if isinstance(detail, dict) and "code" in detail and "message" in detail:
            return JSONResponse(status_code=exc.status_code, content=detail, headers=exc.headers)
        message = detail if isinstance(detail, str) else (detail or {}).get("message", str(detail)) if isinstance(detail, dict) else str(detail)
        return JSONResponse(status_code=exc.status_code,
                            content={"code": STATUS_TO_CODE.get(exc.status_code, ErrorCode.INTERNAL), "message": message},
                            headers=exc.headers)
    if isinstance(exc, IntegrityError) and getattr(getattr(exc, "orig", None), "pgcode", None) == "23505":
        return JSONResponse(status_code=409, content={"code": ErrorCode.CONFLICT, "message": "This record already exists"})
    log.error("Facilitator unhandled error: %s", type(exc).__name__)
    traceback.print_exc()
    return JSONResponse(status_code=500, content={"code": ErrorCode.INTERNAL, "message": "Internal server error"})


class FacRoute(APIRoute):
    """Route class for every Facilitator router: converts errors raised while handling a Facilitator
    request (including request validation) into Facilitator's error body."""

    def get_route_handler(self) -> Callable:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await original(request)
            except Exception as exc:  # noqa: BLE001 - everything becomes {code, message}
                return to_response(exc)

        return handler


def require(condition: bool, error: Optional[FacError] = None) -> None:
    if not condition:
        raise error or FacError.forbidden()
