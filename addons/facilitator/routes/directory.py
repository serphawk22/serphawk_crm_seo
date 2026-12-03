"""Read-only CRM directory for the pickers and directory pages (TS routes/directory.ts, routes/users.ts):

  GET /directory/search          typeahead over users, contacts, companies
  GET /users, /users/{id}        CRM users of the tenant (UserDto)
  GET /companies, /companies/{id}  CRM clients + leads ("client:N" / "lead:N", CompanyDto)
  GET /contacts, /contacts/{id}  CRM contacts (ContactDto)
  GET /teams                     [] (the CRM has no teams)

People and CRM records are managed in the CRM: the write endpoints answer 403 MANAGED_BY_CRM."""
import re
from typing import List, Literal, Optional

from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..context import Principal, current_principal
from ..errors import ErrorCode, FacError
from ..services import directory_api as service
from ..services.meetings_schemas import company_id, crm_id, parse_query, trim
from .base import fac_router

router = fac_router()

_COMPANY = re.compile(r"^(client|lead):[1-9][0-9]{0,9}$")


def _managed_by_crm(what: str = "People and CRM records") -> FacError:
    return FacError(403, ErrorCode.MANAGED_BY_CRM, f"{what} are managed in the CRM.")


class SearchQuery(BaseModel):
    model_config = ConfigDict(extra="ignore")
    q: str = Field(min_length=1, max_length=100)
    types: Optional[str] = None
    limit: int = Field(default=8, ge=1, le=20)
    _q = field_validator("q", mode="before")(lambda v: trim(v))

    def type_list(self) -> List[str]:
        return self.types.split(",") if self.types else ["users", "contacts", "companies"]


class ListQuery(BaseModel):
    model_config = ConfigDict(extra="ignore")
    q: Optional[str] = Field(default=None, max_length=100)
    companyId: Optional[str] = None
    cursor: Optional[str] = None
    limit: int = Field(default=50, ge=1, le=100)
    _q = field_validator("q", mode="before")(lambda v: trim(v) or None)
    _company = field_validator("companyId", mode="before")(lambda v: None if v in (None, "") else company_id(v))


class UserListQuery(BaseModel):
    model_config = ConfigDict(extra="ignore")
    q: Optional[str] = None
    role: Optional[Literal["ORG_ADMIN", "MANAGER", "MEMBER", "VIEWER"]] = None
    teamId: Optional[str] = None
    status: Optional[Literal["INVITED", "ACTIVE", "DEACTIVATED"]] = None
    _q = field_validator("q", mode="before")(lambda v: trim(v) or None)


def _int_id(raw: str) -> int:
    try:
        return crm_id(raw)
    except Exception:
        raise FacError.bad_request("Validation failed (id is expected)")


# ── typeahead ──

@router.get("/directory/search")
def directory_search(request: Request, p: Principal = Depends(current_principal)):
    query = parse_query(SearchQuery, request.query_params)
    return service.search(query.q, query.type_list(), query.limit)


# ── users ──

@router.get("/users")
def list_users(request: Request, p: Principal = Depends(current_principal)):
    query = parse_query(UserListQuery, request.query_params)
    if query.teamId:
        return []
    return service.list_users(query.q, query.role, query.status)


@router.get("/users/{user_id}")
def get_user(user_id: str, p: Principal = Depends(current_principal)):
    user = service.get_user(_int_id(user_id))
    if user is None:
        raise FacError.not_found("User")
    return user


@router.post("/users")
@router.post("/users/{user_id}/resend-invite")
@router.patch("/users/{user_id}")
def users_write(p: Principal = Depends(current_principal)):
    raise _managed_by_crm("People and roles")


@router.get("/teams")
def list_teams(p: Principal = Depends(current_principal)):
    return []


# ── companies (CRM clients + leads) ──

@router.get("/companies")
def list_companies(request: Request, p: Principal = Depends(current_principal)):
    query = parse_query(ListQuery, request.query_params)
    return service.list_companies(query.q, query.cursor, query.limit)


@router.get("/companies/{company_ref}")
def get_company(company_ref: str, p: Principal = Depends(current_principal)):
    if not _COMPANY.match(company_ref or ""):
        raise FacError.bad_request("Validation failed (company id like client:<id> or lead:<id> is expected)")
    company = service.get_company(company_ref)
    if company is None:
        raise FacError.not_found("Company")
    return company


@router.post("/companies")
@router.patch("/companies/{company_ref}")
@router.delete("/companies/{company_ref}")
def companies_write(p: Principal = Depends(current_principal)):
    raise _managed_by_crm("Companies")


# ── contacts ──

@router.get("/contacts")
def list_contacts(request: Request, p: Principal = Depends(current_principal)):
    query = parse_query(ListQuery, request.query_params)
    return service.list_contacts(query.q, query.companyId, query.cursor, query.limit)


@router.get("/contacts/{contact_id}")
def get_contact(contact_id: str, p: Principal = Depends(current_principal)):
    contact = service.get_contact(_int_id(contact_id))
    if contact is None:
        raise FacError.not_found("Contact")
    return contact


@router.post("/contacts")
@router.patch("/contacts/{contact_id}")
@router.delete("/contacts/{contact_id}")
def contacts_write(p: Principal = Depends(current_principal)):
    raise _managed_by_crm("Contacts")
