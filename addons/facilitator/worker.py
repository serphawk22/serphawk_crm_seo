"""Facilitator job worker process:  python -m addons.facilitator.worker

Runs the fac_jobs queue (and recurring schedules) until SIGINT/SIGTERM. Safe to run next to the
in-process worker or other worker processes (FOR UPDATE SKIP LOCKED)."""
import logging
import signal
import sys
import threading


def main() -> int:
    import database  # noqa: F401  (loads the local .env the same way the CRM does)
    import addons.facilitator  # noqa: F401  (registers every job handler and schedule)
    from addons.facilitator import config
    from addons.facilitator.jobs import Worker

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    if not config.database_url():
        print("[facilitator.worker] FAC_DATABASE_URL is not set", file=sys.stderr)
        return 2
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    Worker().run_forever(stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
