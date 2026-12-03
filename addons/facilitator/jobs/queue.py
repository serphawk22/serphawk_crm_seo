"""
Postgres job queue in fac_jobs (replaces BullMQ/Redis of the TS app).

  enqueue(type, payload, run_at=/delay_seconds=, dedupe_key=, tenant_id=)   -> job id
      * pass ``session=`` (a FacSession) to enqueue inside the caller's transaction (outbox: the job exists
        only if the mutation commits);
      * ``dedupe_key``: at most one QUEUED job per key (partial unique index). A duplicate is ignored, or
        with ``replace=True`` it moves the pending job's run_at/payload (debounce).
  register(type, fn) / @handler(type)  - fn(payload: dict, job: JobInfo); runs inside tenant_context(job
      tenant) or, for tenant_id NULL, system_context(). Raise PermanentJobError to fail without retrying.
  schedule(name, type, every_seconds= | daily_at="HH:MM")  - recurring jobs (system jobs, tenant NULL);
      the worker keeps exactly one pending occurrence per schedule.
  run_pending()  - claim and run every due job now (tests, CLI).

Claiming uses ``FOR UPDATE SKIP LOCKED`` so any number of workers (separate process or in-process thread)
can run side by side. Failed attempts are retried with exponential back-off until max_attempts; RUNNING
jobs whose worker died are re-queued after FAC_JOB_LOCK_TIMEOUT_SEC.
"""
import json
import logging
import os
import socket
import traceback
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from .. import db

log = logging.getLogger("facilitator.jobs")

_CURRENT = object()          # "use the current tenant context"
DEFAULT_MAX_ATTEMPTS = 5
BACKOFF_BASE_SECONDS = 5
BACKOFF_MAX_SECONDS = 3600


class PermanentJobError(Exception):
    """Raise from a handler to fail the job without further retries."""


@dataclass(frozen=True)
class JobInfo:
    id: str
    type: str
    tenant_id: Optional[int]
    payload: dict
    attempts: int
    max_attempts: int
    dedupe_key: Optional[str] = None


@dataclass
class _Handler:
    fn: Callable[[dict, JobInfo], Any]
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    backoff_base: int = BACKOFF_BASE_SECONDS


@dataclass
class Schedule:
    name: str
    job_type: str
    every_seconds: Optional[int] = None
    daily_at: Optional[str] = None          # "HH:MM" UTC
    payload: dict = field(default_factory=dict)

    @property
    def dedupe_key(self) -> str:
        return f"schedule:{self.name}"


_HANDLERS: Dict[str, _Handler] = {}
_SCHEDULES: Dict[str, Schedule] = {}


# ───────────────────────── registry ─────────────────────────

def register(job_type: str, fn: Callable[[dict, JobInfo], Any], *, max_attempts: int = DEFAULT_MAX_ATTEMPTS,
             backoff_base: int = BACKOFF_BASE_SECONDS) -> None:
    _HANDLERS[job_type] = _Handler(fn, max_attempts, backoff_base)


def handler(job_type: str, **kw):
    def deco(fn):
        register(job_type, fn, **kw)
        return fn
    return deco


def handlers() -> Dict[str, _Handler]:
    return dict(_HANDLERS)


def schedule(name: str, job_type: str, *, every_seconds: Optional[int] = None, daily_at: Optional[str] = None,
             payload: Optional[dict] = None) -> Schedule:
    if (every_seconds is None) == (daily_at is None):
        raise ValueError("schedule() needs exactly one of every_seconds / daily_at")
    if daily_at is not None:
        hh, mm = daily_at.split(":")
        if not (0 <= int(hh) < 24 and 0 <= int(mm) < 60):
            raise ValueError("daily_at must be HH:MM")
    s = Schedule(name, job_type, every_seconds, daily_at, payload or {})
    _SCHEDULES[name] = s
    return s


def schedules() -> Dict[str, Schedule]:
    return dict(_SCHEDULES)


def unschedule(name: str) -> None:
    _SCHEDULES.pop(name, None)


# ───────────────────────── enqueue ─────────────────────────

_INSERT = """
INSERT INTO fac_jobs (id, tenant_id, type, payload, status, run_at, attempts, max_attempts, dedupe_key, created_at, updated_at)
VALUES (:id, :tid, :type, CAST(:payload AS JSONB), 'QUEUED', COALESCE(CAST(:run_at AS TIMESTAMPTZ), now()), 0, :max, :dk, now(), now())
ON CONFLICT (dedupe_key) WHERE status = 'QUEUED' AND dedupe_key IS NOT NULL
"""


def _exec(sql: str, params: dict, session=None, fetch: Optional[str] = None):
    """Run SQL in the caller's session (its transaction) or in its own short transaction.
    fetch='first' returns the first row, otherwise the rowcount."""
    def _run(target):
        result = target.execute(text(sql), params)
        return result.first() if fetch == "first" else result.rowcount
    if session is not None:
        return _run(session)
    with db.get_engine().begin() as conn:
        return _run(conn)


def enqueue(job_type: str, payload: Optional[dict] = None, *, tenant_id: Any = _CURRENT,
            run_at: Optional[datetime] = None, delay_seconds: Optional[float] = None,
            dedupe_key: Optional[str] = None, max_attempts: Optional[int] = None, replace: bool = False,
            session=None) -> str:
    """Queue a job and return its id (the existing pending job's id when deduplicated)."""
    if tenant_id is _CURRENT:
        tenant_id = None if db.in_system_context() else db.require_tenant()
    if delay_seconds is not None:
        run_at = datetime.now(timezone.utc) + timedelta(seconds=float(delay_seconds))
    if max_attempts is None:
        h = _HANDLERS.get(job_type)
        max_attempts = h.max_attempts if h else DEFAULT_MAX_ATTEMPTS
    conflict = ("DO UPDATE SET payload = EXCLUDED.payload, run_at = EXCLUDED.run_at, updated_at = now()"
                if replace else "DO NOTHING")
    params = {"id": db.new_id(), "tid": tenant_id, "type": job_type, "payload": json.dumps(payload or {}),
              "run_at": run_at, "max": int(max_attempts), "dk": dedupe_key}
    row = _exec(_INSERT + conflict + " RETURNING id", params, session, fetch="first")
    if row:
        return row[0]
    found = _exec("SELECT id FROM fac_jobs WHERE dedupe_key = :dk AND status = 'QUEUED'", {"dk": dedupe_key}, session,
                  fetch="first")
    return found[0] if found else params["id"]


# ───────────────────────── running ─────────────────────────

_CLAIM = """
WITH due AS (
    SELECT id FROM fac_jobs
    WHERE status = 'QUEUED' AND run_at <= now()
    ORDER BY run_at, id
    LIMIT :n
    FOR UPDATE SKIP LOCKED
)
UPDATE fac_jobs j
SET status = 'RUNNING', locked_at = now(), locked_by = :w, attempts = j.attempts + 1, updated_at = now()
FROM due WHERE j.id = due.id
RETURNING j.id, j.type, j.tenant_id, j.payload, j.attempts, j.max_attempts, j.dedupe_key
"""


def default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"


def claim(worker_id: str, limit: int = 10) -> List[JobInfo]:
    with db.get_engine().begin() as conn:
        rows = conn.execute(text(_CLAIM), {"n": int(limit), "w": worker_id}).all()
    out = []
    for r in rows:
        payload = r.payload if isinstance(r.payload, dict) else json.loads(r.payload or "{}")
        out.append(JobInfo(r.id, r.type, r.tenant_id, payload, r.attempts, r.max_attempts, r.dedupe_key))
    return out


def backoff_seconds(attempts: int, base: int = BACKOFF_BASE_SECONDS) -> int:
    return int(min(base * (2 ** max(0, attempts - 1)), BACKOFF_MAX_SECONDS))


def _error_text(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"[:2000]


def _finish(job: JobInfo) -> None:
    _exec("UPDATE fac_jobs SET status = 'DONE', finished_at = now(), locked_at = NULL, last_error = NULL, "
          "updated_at = now() WHERE id = :id", {"id": job.id})


def _fail(job: JobInfo, error: str) -> None:
    _exec("UPDATE fac_jobs SET status = 'FAILED', finished_at = now(), locked_at = NULL, last_error = :e, "
          "updated_at = now() WHERE id = :id", {"id": job.id, "e": error})


def _retry(job: JobInfo, error: str, delay: int) -> None:
    try:
        _exec("UPDATE fac_jobs SET status = 'QUEUED', run_at = now() + make_interval(secs => :d), locked_at = NULL, "
              "locked_by = NULL, last_error = :e, updated_at = now() WHERE id = :id",
              {"id": job.id, "e": error, "d": delay})
    except IntegrityError:
        # A newer job with the same dedupe key is already queued; it will do the work.
        _fail(job, (error + " | superseded by a newer queued job")[:2000])


def run_job(job: JobInfo) -> str:
    """Run one claimed job. Returns 'done' | 'retry' | 'failed'."""
    h = _HANDLERS.get(job.type)
    if h is None:
        _fail(job, f"No handler registered for job type '{job.type}'")
        return "failed"
    try:
        if job.tenant_id is not None:
            try:
                from modules import features
                if not features.is_enabled(job.tenant_id, "facilitator"):
                    log.info("Skipping job %s (%s): facilitator module disabled for tenant %s", job.id, job.type, job.tenant_id)
                    _finish(job)
                    return "done"
            except Exception:
                pass
            with db.tenant_context(job.tenant_id):
                h.fn(job.payload, job)
        else:
            with db.system_context():
                h.fn(job.payload, job)
    except PermanentJobError as exc:
        _fail(job, _error_text(exc))
        return "failed"
    except Exception as exc:  # noqa: BLE001
        log.warning("job %s (%s) attempt %s failed: %s", job.id, job.type, job.attempts, type(exc).__name__)
        if os.getenv("FAC_JOB_TRACEBACKS", "").lower() in ("1", "true"):
            traceback.print_exc()
        if job.attempts >= job.max_attempts:
            _fail(job, _error_text(exc))
            return "failed"
        _retry(job, _error_text(exc), backoff_seconds(job.attempts, h.backoff_base))
        return "retry"
    _finish(job)
    return "done"


def run_pending(worker_id: Optional[str] = None, max_jobs: Optional[int] = None, batch: int = 10) -> int:
    """Claim and run due jobs until none are due (or max_jobs ran). Returns how many ran."""
    worker_id = worker_id or default_worker_id()
    count = 0
    while max_jobs is None or count < max_jobs:
        jobs = claim(worker_id, batch if max_jobs is None else min(batch, max_jobs - count))
        if not jobs:
            break
        for job in jobs:
            run_job(job)
            count += 1
    return count


def reap_stale(lock_timeout_seconds: Optional[int] = None) -> int:
    """Re-queue RUNNING jobs whose worker vanished (or fail them when out of attempts)."""
    timeout = int(lock_timeout_seconds or os.getenv("FAC_JOB_LOCK_TIMEOUT_SEC", "900"))
    params = {"t": timeout}
    stale = ("status = 'RUNNING' AND locked_at < now() - make_interval(secs => :t)")
    with db.get_engine().begin() as conn:
        failed = conn.execute(text(
            f"UPDATE fac_jobs SET status = 'FAILED', finished_at = now(), locked_at = NULL, "
            f"last_error = 'Worker stopped while running the job', updated_at = now() "
            f"WHERE {stale} AND (attempts >= max_attempts OR (dedupe_key IS NOT NULL AND EXISTS ("
            f"SELECT 1 FROM fac_jobs q WHERE q.status = 'QUEUED' AND q.dedupe_key = fac_jobs.dedupe_key)))"), params).rowcount
        requeued = conn.execute(text(
            f"UPDATE fac_jobs SET status = 'QUEUED', run_at = now(), locked_at = NULL, locked_by = NULL, "
            f"last_error = 'Worker stopped while running the job', updated_at = now() WHERE {stale}"), params).rowcount
    return (failed or 0) + (requeued or 0)


# ───────────────────────── schedules ─────────────────────────

def _next_daily(after: datetime, hhmm: str) -> datetime:
    hh, mm = (int(x) for x in hhmm.split(":"))
    candidate = after.astimezone(timezone.utc).replace(hour=hh, minute=mm, second=0, microsecond=0)
    if candidate <= after:
        candidate += timedelta(days=1)
    return candidate


def ensure_schedules() -> int:
    """Make sure every registered schedule has its next occurrence queued. Returns how many were queued."""
    queued = 0
    for s in list(_SCHEDULES.values()):
        with db.get_engine().begin() as conn:
            now, pending, last = conn.execute(text(
                "SELECT now(), "
                "EXISTS (SELECT 1 FROM fac_jobs WHERE dedupe_key = :k AND status = 'QUEUED'), "
                "(SELECT max(run_at) FROM fac_jobs WHERE dedupe_key = :k)"), {"k": s.dedupe_key}).one()
        if pending:
            continue
        if s.every_seconds is not None:
            run_at = now if last is None else max(now, last + timedelta(seconds=s.every_seconds))
        else:
            run_at = _next_daily(last or now, s.daily_at)
        enqueue(s.job_type, s.payload, tenant_id=None, run_at=run_at, dedupe_key=s.dedupe_key)
        queued += 1
    return queued


# ───────────────────────── built-in maintenance ─────────────────────────

def purge_finished(payload: dict, job: JobInfo) -> None:
    days = int(payload.get("days") or os.getenv("FAC_JOB_RETENTION_DAYS", "14"))
    _exec("DELETE FROM fac_jobs WHERE status IN ('DONE','FAILED') AND finished_at < now() - make_interval(days => :d)",
          {"d": days})


register("jobs.purge", purge_finished, max_attempts=3)
schedule("jobs-purge", "jobs.purge", daily_at="03:15")
