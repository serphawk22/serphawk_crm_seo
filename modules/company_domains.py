"""Validated host context shared by login, CRM requests and public lead intake."""
import hashlib
import hmac
import os
import re
import time
from contextvars import ContextVar

from fastapi import HTTPException
from sqlmodel import Session, select

import database
from database import TenantDomain

request_company = ContextVar("request_company", default=None)
RESERVED = set("www api app mail smtp imap admin superadmin support static assets cdn status autodiscover".split())
PLATFORM_HOST = "crm.serphawk.in"
PLATFORM_ORIGIN = f"https://{PLATFORM_HOST}"
LEGACY_BASE = "serphawk.in"
LEGACY_PLATFORM_HOSTS = {LEGACY_BASE, *(f"{label}.{LEGACY_BASE}" for label in ("www", "crm-seo", "app"))}
TENANT_LABEL = r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]"


def base_domain():
    return PLATFORM_HOST


def platform_host(host):
    return host == PLATFORM_HOST


def tenant_slug_for_host(host):
    suffix = f".{PLATFORM_HOST}"
    if host.endswith(suffix):
        slug = host[:-len(suffix)]
        if re.fullmatch(TENANT_LABEL, slug) and slug not in RESERVED:
            return slug
    return None


def browser_origin_pattern():
    return rf"https://(?:{TENANT_LABEL}\.)?{re.escape(PLATFORM_HOST)}"


def platform_origin():
    origin = (os.getenv("FRONTEND_URL") or PLATFORM_ORIGIN).strip().rstrip("/")
    if origin in {f"https://{host}" for host in LEGACY_PLATFORM_HOSTS}:
        return PLATFORM_ORIGIN
    return origin


def configured():
    """Signed company routing activates when its required credential is present."""
    return bool(os.getenv("COMPANY_PROXY_SECRET", "").strip())


def validate_slug(value):
    if not isinstance(value, str) or not re.fullmatch(TENANT_LABEL, value) or value in RESERVED:
        raise ValueError("Use 3–63 lowercase letters, digits or hyphens; this name may be reserved")
    return value


def domain_info(row):
    if not row:
        return {"company_url": None, "login_url": None, "lead_form_url": None, "domain_status": "unassigned"}
    url = f"https://{row.slug}.{base_domain()}"
    ready = configured()
    return {"slug": row.slug, "company_url": url, "login_url": url + "/login", "lead_form_url": url + "/leadformpage",
            "domain_status": "retired" if row.retired else "active" if ready else "pending_setup"}


def canonical_origin(tenant_id):
    with Session(database.engine) as session:
        row = session.exec(select(TenantDomain).where(TenantDomain.tenant_id == tenant_id, TenantDomain.retired == False)
                           .execution_options(skip_tenant=True)).first()
        if row and configured():
            return domain_info(row)["company_url"]
    return platform_origin()


_DOMAIN_CACHE: dict = {}
_DOMAIN_TTL_PG = 60.0


def invalidate_domain_cache(slug: str | None = None) -> None:
    if slug is None:
        _DOMAIN_CACHE.clear()
    else:
        _DOMAIN_CACHE.pop(slug, None)


def active_tenant_id(slug):
    is_pg = getattr(getattr(database.engine, "dialect", None), "name", "") == "postgresql"
    if is_pg:
        now = time.monotonic()
        hit = _DOMAIN_CACHE.get(slug)
        if hit and (now - hit[0]) < _DOMAIN_TTL_PG:
            return hit[1]
    with Session(database.engine) as session:
        row = session.exec(select(TenantDomain).where(TenantDomain.slug == slug, TenantDomain.retired == False)
                           .execution_options(skip_tenant=True)).first()
        tid = row.tenant_id if row else None
    if is_pg:
        _DOMAIN_CACHE[slug] = (time.monotonic(), tid)
    return tid


def signature(method, target, host, timestamp, body, ip=""):
    secret = os.getenv("COMPANY_PROXY_SECRET", "")
    if not secret:
        raise HTTPException(503, "Company routing is not configured")
    message = "\n".join((method.upper(), target, host, timestamp, hashlib.sha256(body).hexdigest(), ip))
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


def is_local_dev_request(request) -> bool:
    """Strictly identifies genuine local development requests.

    Requires explicit local development configuration and never bypasses
    verification in deployment environments or across arbitrary private IPs.
    """
    from modules.runtime_env import is_deployment
    if is_deployment():
        return False

    if os.getenv("COMPANY_LOCAL_DEVELOPMENT", "").strip().lower() not in ("1", "true", "yes"):
        return False

    loopback_hosts = {"localhost", "127.0.0.1", "::1", "[::1]"}
    req_host = (request.url.hostname or "").lower()
    client_host = (request.client.host if request.client else "").lower()

    is_client_loopback = not client_host or client_host in loopback_hosts or client_host == "testclient"
    is_target_loopback = req_host in loopback_hosts or req_host.endswith(".localhost")

    return is_client_loopback and is_target_loopback


async def resolve_request(request):
    request_company.set(None)
    host = request.headers.get("x-company-host")
    required = configured()
    # Provider webhooks retain their independently authenticated contracts.
    exempt = request.url.path.startswith(("/webhook/", "/voice-agent/twilio/", "/voice-agent/vapi/", "/static/")) or request.url.path in {
        "/health", "/leads/webhook", "/api/leads/webhook", "/leads/intake", "/auth/google/callback"}
    local_development = is_local_dev_request(request)
    if not host:
        if required and not exempt and not local_development:
            raise HTTPException(403, "Verified company host context is required")
        return
    stamp = request.headers.get("x-company-time", "")
    sig = request.headers.get("x-company-signature", "")
    try:
        if abs(time.time() - int(stamp)) > 60:
            if not (local_development and not stamp):
                raise ValueError()
    except ValueError:
        raise HTTPException(403, "Expired host context")
    if host != host.lower() or not re.fullmatch(r"[a-z0-9.-]+", host):
        raise HTTPException(403, "Invalid company host")
    body = await request.body()
    # Some ASGI adapters include the query in raw_path despite exposing it separately.
    raw_path = request.scope.get("raw_path", request.url.path.encode()).partition(b"?")[0]
    target = raw_path.decode("ascii") + ("?" + request.url.query if request.url.query else "")
    if not (local_development and not sig):
        expected = signature(request.method, target, host, stamp, body, request.headers.get("x-company-ip", ""))
        if not hmac.compare_digest(expected, sig):
            raise HTTPException(403, "Invalid host signature")
    if platform_host(host):
        return
    slug = tenant_slug_for_host(host)
    if not slug:
        raise HTTPException(404, "Company unavailable")
    if request.url.path in {"/register", "/signup"}:
        raise HTTPException(403, "Create new workspaces on the platform domain")
    # Keep blocking database work off the event loop. Its lookup transaction is
    # closed before a scoped business transaction can begin.
    from starlette.concurrency import run_in_threadpool
    tid = await run_in_threadpool(active_tenant_id, slug)
    if tid is None:
        raise HTTPException(404, "Company unavailable")
    request_company.set({"tenant_id": tid, "host": host})


def check_user(user, *, login=False):
    company = request_company.get()
    if company and (str(user.role).lower() == "superadmin" or user.tenant_id != company["tenant_id"]):
        message = "Sign in with an account belonging to this company"
        if login:
            raise HTTPException(403, {"code": "wrong_company", "message": message})
        raise HTTPException(403, message)
