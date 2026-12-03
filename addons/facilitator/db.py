"""
The Facilitator database: a second engine (FAC_DATABASE_URL, the separate Neon database ``facilitator``),
its own SQLAlchemy registry/metadata, and tenant-scoped sessions.

Separation from the CRM
  * ``fac_registry`` / ``FAC_METADATA`` are NOT ``SQLModel.metadata``: the CRM's ``create_all`` and its
    tenant hook (modules/tenant_scope.py walks ``SQLModel._sa_registry``) never see a fac_* table.
  * The engine is created lazily on first use, never at import, so the CRM (and its test suite, which has
    no FAC_* variables) imports this add-on without connecting anywhere.
  * The CRM registers listeners on the SQLAlchemy ``Session`` class itself (main.py), so they also fire for
    our sessions. ``FacSession`` neutralises the ones that would write CRM rows: it is marked as
    "auditing" (the CRM's audit_logs hook returns early) and skips the CRM's duplicate validation. The
    CRM's loader criteria name only CRM entities and are no-ops on fac statements.

Tenancy (same contract as the CRM's ORM hook, applied to fac models only)
  * every ORM SELECT / UPDATE / DELETE on a fac tenant model gets ``tenant_id = <current tenant>``;
  * inserts are stamped with the current tenant; a row of another tenant can't be inserted, moved or deleted;
  * with no tenant context (``current_tenant_id`` unset or < 1) any of this raises ``TenantContextMissing``.
  The current tenant is the CRM's own contextvar (modules.tenant_scope.current_tenant_id), set by the CRM
  middleware per request; jobs set it with ``tenant_context(tid)``. Cross-tenant system work (sweeps)
  must opt out explicitly with ``system_context()``.
"""
import contextvars
import secrets
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from typing import Iterator, Optional, Tuple

from sqlalchemy import event, inspect as sa_inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import registry as sa_registry, with_loader_criteria
from sqlmodel import Session, SQLModel, create_engine

from modules.tenant_scope import current_tenant_id

from . import config

# ───────────────────────── registry / metadata ─────────────────────────

fac_registry = sa_registry()


class FacModel(SQLModel, registry=fac_registry):
    """Base class of every fac_* table. Its metadata is FAC_METADATA, never SQLModel.metadata."""


FAC_METADATA = fac_registry.metadata

# fac tables that carry tenant_id but are deliberately not auto-scoped (cross-tenant system tables).
UNSCOPED_TABLES = frozenset({"fac_jobs"})


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    """Time-ordered UUID (version 7), like Prisma's uuid(7) in the TS schema."""
    ms = int(time.time() * 1000)
    rand = int.from_bytes(secrets.token_bytes(10), "big")
    value = (ms & ((1 << 48) - 1)) << 80
    value |= 0x7 << 76
    value |= ((rand >> 62) & 0xFFF) << 64
    value |= 0b10 << 62
    value |= rand & ((1 << 62) - 1)
    return str(uuid.UUID(int=value))


# ───────────────────────── engine ─────────────────────────

class FacConfigError(RuntimeError):
    pass


_engine: Optional[Engine] = None
_engine_url: Optional[str] = None


def normalize_url(url: str) -> str:
    """Same treatment as the CRM's database.py: psycopg2 driver, direct Neon host instead of the pooler
    (the pooler rejects startup options and cold-wake connections through it can hang)."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = url.replace("-pooler.", ".").replace("postgresql://", "postgresql+psycopg2://", 1)
    return url


def make_engine(url: str, **kw) -> Engine:
    url = normalize_url(url)
    connect_args = {}
    if url.startswith("postgresql"):
        connect_args = {"connect_timeout": 10, "keepalives": 1, "keepalives_idle": 30, "keepalives_interval": 10,
                        "keepalives_count": 5, "options": "-c statement_timeout=90000 -c lock_timeout=20000"}
    opts = dict(echo=False, pool_pre_ping=True, connect_args=connect_args)
    if "poolclass" not in kw:
        opts.update(pool_size=5, max_overflow=10, pool_recycle=280)
    opts.update(kw)
    return create_engine(url, **opts)


def get_engine() -> Engine:
    """The facilitator DB engine, created on first use (and re-created if FAC_DATABASE_URL changed)."""
    global _engine, _engine_url
    url = config.database_url()
    if not url:
        raise FacConfigError("FAC_DATABASE_URL is not set")
    if _engine is None or url != _engine_url:
        if _engine is not None:
            _engine.dispose()
        _engine, _engine_url = make_engine(url), url
    return _engine


def reset_engine() -> None:
    global _engine, _engine_url
    if _engine is not None:
        _engine.dispose()
    _engine, _engine_url = None, None


# ───────────────────────── tenant context ─────────────────────────

class TenantContextMissing(RuntimeError):
    """A fac tenant table was used without a tenant (TS: TenantContextMissingError)."""


class TenantMismatch(RuntimeError):
    """A write tried to touch another tenant's row."""


_system = contextvars.ContextVar("fac_system_context", default=False)


def require_tenant() -> int:
    tid = current_tenant_id.get()
    if tid is None or int(tid) < 1:
        raise TenantContextMissing("No tenant context for a Facilitator query")
    return int(tid)


def optional_tenant() -> Optional[int]:
    tid = current_tenant_id.get()
    return int(tid) if tid is not None and int(tid) >= 1 else None


@contextmanager
def tenant_context(tenant_id: int) -> Iterator[int]:
    """Run code (jobs, scripts, tests) as one tenant. Also scopes CRM reads made meanwhile."""
    if tenant_id is None or int(tenant_id) < 1:
        raise TenantContextMissing("tenant_context needs a tenant id >= 1")
    token = current_tenant_id.set(int(tenant_id))
    try:
        yield int(tenant_id)
    finally:
        current_tenant_id.reset(token)


@contextmanager
def system_context() -> Iterator[None]:
    """Explicit cross-tenant access (sweeps, maintenance). Inserts must set tenant_id themselves."""
    token = _system.set(True)
    try:
        yield
    finally:
        _system.reset(token)


def in_system_context() -> bool:
    return _system.get()


def tenant_models() -> Tuple[type, ...]:
    found = []
    for mapper in fac_registry.mappers:
        table = getattr(mapper.class_, "__table__", None)
        if table is not None and "tenant_id" in table.c and table.name not in UNSCOPED_TABLES:
            found.append(mapper.class_)
    return tuple(found)


@lru_cache(maxsize=4096)
def _criteria(tenant_id: int):
    return tuple(with_loader_criteria(m, m.tenant_id == tenant_id, include_aliases=True) for m in tenant_models())


def _is_tenant_obj(obj) -> bool:
    table = getattr(type(obj), "__table__", None)
    return table is not None and "tenant_id" in table.c and table.name not in UNSCOPED_TABLES


# ───────────────────────── sessions ─────────────────────────

class FacSession(Session):
    """Session bound to the facilitator DB with automatic tenant scoping (see module docstring)."""

    def __init__(self, bind=None, **kw):
        kw.setdefault("expire_on_commit", False)
        super().__init__(bind=bind if bind is not None else get_engine(), **kw)
        self._is_auditing = True          # CRM main.py audit hook: never write CRM audit_logs from here
        self.info["skip_duplicate_validation"] = True
        self.info["facilitator"] = True


@event.listens_for(FacSession, "do_orm_execute")
def _fac_tenant_filter(state):
    if state.execution_options.get("fac_system") or _system.get():
        return
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if not getattr(state, "is_orm_statement", True):
        return  # Core/text statements filter tenant_id themselves (same rule as the CRM)
    state.statement = state.statement.options(*_criteria(require_tenant()))


@event.listens_for(FacSession, "before_flush")
def _fac_before_flush(session, flush_context, instances):
    system = _system.get()
    now = utcnow()
    for obj in session.new:
        if not _is_tenant_obj(obj):
            continue
        if system:
            if getattr(obj, "tenant_id", None) is None:
                raise TenantContextMissing(f"{type(obj).__name__} needs an explicit tenant_id in system context")
            continue
        tid = require_tenant()
        if getattr(obj, "tenant_id", None) is None:
            obj.tenant_id = tid
        elif int(obj.tenant_id) != tid:
            raise TenantMismatch("Record must belong to the current company")
    for obj in session.dirty:
        if not session.is_modified(obj, include_collections=False):
            continue
        if hasattr(obj, "updated_at") and not sa_inspect(obj).attrs.updated_at.history.has_changes():
            obj.updated_at = now
        if not _is_tenant_obj(obj):
            continue
        hist = sa_inspect(obj).attrs.tenant_id.history
        if hist.has_changes() and hist.deleted:
            raise TenantMismatch("Records cannot move between companies")
        if not system and int(obj.tenant_id) != require_tenant():
            raise TenantMismatch("Record must belong to the current company")
    if not system:
        for obj in session.deleted:
            if _is_tenant_obj(obj) and int(obj.tenant_id) != require_tenant():
                raise TenantMismatch("Record must belong to the current company")


def get_fac_session():
    """FastAPI dependency: one FacSession per request."""
    with FacSession() as session:
        yield session


@contextmanager
def session_scope() -> Iterator[FacSession]:
    """Non-request code: commit on success, roll back on error."""
    session = FacSession()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# ───────────────────────── explicit helpers (defence in depth) ─────────────────────────

def scoped(model, *where):
    """select(model) WHERE tenant_id = current tenant AND <where>. The automatic filter adds the same
    condition; spelling it out keeps queries correct even when read outside a FacSession."""
    return select(model).where(model.tenant_id == require_tenant(), *where)


def tenant_get(session: Session, model, row_id):
    """Row by primary key within the current tenant, else None."""
    return session.exec(scoped(model, model.id == row_id)).first()


def add(session: Session, obj):
    """Stamp the current tenant on a new row and add it to the session."""
    if _is_tenant_obj(obj):
        tid = require_tenant()
        if getattr(obj, "tenant_id", None) is None:
            obj.tenant_id = tid
        elif int(obj.tenant_id) != tid:
            raise TenantMismatch("Record must belong to the current company")
    session.add(obj)
    return obj


def ping(engine: Optional[Engine] = None) -> bool:
    with (engine or get_engine()).connect() as conn:
        conn.execute(text("SELECT 1"))
    return True
