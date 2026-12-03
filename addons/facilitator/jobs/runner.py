"""The worker loop (separate process: ``python -m addons.facilitator.worker``) and the optional in-process
thread (FAC_WORKER_IN_PROCESS=true), started by a startup hook on the add-on's base router - main.py is
not edited. Tests never start it: the hook refuses under unittest and when FAC_WORKER_IN_PROCESS is off."""
import logging
import sys
import threading
import time
from typing import Optional

from .. import config
from . import queue

log = logging.getLogger("facilitator.worker")


class Worker:
    def __init__(self, worker_id: Optional[str] = None, poll_seconds: Optional[float] = None, batch: int = 10,
                 run_schedules: Optional[bool] = None):
        self.worker_id = worker_id or queue.default_worker_id()
        self.poll_seconds = poll_seconds if poll_seconds is not None else config.worker_poll_seconds()
        self.batch = batch
        self.run_schedules = config.schedulers_enabled() if run_schedules is None else run_schedules
        self._last_maintenance = 0.0

    def tick(self) -> int:
        """One pass: maintenance (every 30 s), then every due job. Returns how many jobs ran."""
        now = time.monotonic()
        if now - self._last_maintenance >= 30:
            self._last_maintenance = now
            queue.reap_stale()
            if self.run_schedules:
                queue.ensure_schedules()
        return queue.run_pending(self.worker_id, batch=self.batch)

    def run_forever(self, stop: threading.Event) -> None:
        log.info("Facilitator worker %s started", self.worker_id)
        while not stop.is_set():
            try:
                ran = self.tick()
            except Exception as exc:  # noqa: BLE001 - DB hiccups must not kill the loop
                log.warning("Facilitator worker tick failed: %s", type(exc).__name__)
                ran = 0
            if not ran:
                stop.wait(self.poll_seconds)
        log.info("Facilitator worker %s stopped", self.worker_id)


# ───────────────────────── in-process thread ─────────────────────────

_thread: Optional[threading.Thread] = None
_stop: Optional[threading.Event] = None


def running_under_tests() -> bool:
    argv0 = sys.argv[0] if sys.argv else ""
    return "unittest" in argv0 or "pytest" in argv0 or "unittest" in " ".join(sys.argv[:2])


def start_in_process() -> bool:
    """Start the worker thread when FAC_WORKER_IN_PROCESS=true (never under tests). Idempotent."""
    global _thread, _stop
    if not config.worker_in_process() or running_under_tests():
        return False
    if not config.database_url():
        print("[facilitator] FAC_WORKER_IN_PROCESS is on but FAC_DATABASE_URL is not set; worker not started")
        return False
    if _thread is not None and _thread.is_alive():
        return True
    _stop = threading.Event()
    _thread = threading.Thread(target=Worker().run_forever, args=(_stop,), name="facilitator-worker", daemon=True)
    _thread.start()
    print("[facilitator] in-process job worker started")
    return True


def stop_in_process(timeout: float = 5.0) -> None:
    global _thread, _stop
    if _stop is not None:
        _stop.set()
    if _thread is not None:
        _thread.join(timeout)
    _thread, _stop = None, None


def is_running() -> bool:
    return _thread is not None and _thread.is_alive()
