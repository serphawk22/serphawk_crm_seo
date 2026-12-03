"""
In-process domain events (TS server/events/domain-events.ts). Services publish AFTER their transaction
commits; other areas (notifications, AI, ...) subscribe at import time.

    from addons.facilitator import events
    events.subscribe("meeting.created", handler)      # handler(event: dict) -> None
    events.subscribe("*", handler)                     # every event
    events.publish({"type": "meeting.created", "tenantId": 3, "actorId": 7, "meetingId": "..."})

An event is a plain dict with at least ``type``, ``tenantId`` (CRM tenant id, int), ``actorId`` (CRM user
id, int, or None for system) and ``meetingId``. Handlers run synchronously, in subscription order; a failing
handler is logged and never breaks the publisher or the other handlers. ``recent`` keeps the last 200 events
(handy in tests).

Meeting events published by services/meetings*.py (extra keys besides the base ones):
  meeting.created
  meeting.updated        changed: [camelCase field names], inviteRelevant: bool, previousStartAt: ISO str
  meeting.deleted
  meeting.completed
  meeting.cancelled      reason: str
  meeting.reinstated
  participant.added      participantId
  participant.removed    participantId, email, name, notify (they had been sent an invite)
  participant.responded  participantId, response ("ACCEPTED" | "DECLINED")   (in-app RSVP)
  participant.reinvite   participantId                                        (resend invite)
"""
import logging
import threading
from collections import deque
from typing import Callable, Dict, List

log = logging.getLogger("facilitator.events")

Handler = Callable[[dict], None]

_handlers: Dict[str, List[Handler]] = {}
_lock = threading.Lock()
recent: deque = deque(maxlen=200)


def subscribe(event_type: str, fn: Handler) -> Handler:
    """Register ``fn`` for ``event_type`` ("*" = all events). Registering the same function twice for the
    same type is a no-op. Returns ``fn`` so it can be used as a decorator helper."""
    with _lock:
        lst = _handlers.setdefault(event_type, [])
        if fn not in lst:
            lst.append(fn)
    return fn


def unsubscribe(event_type: str, fn: Handler) -> None:
    with _lock:
        lst = _handlers.get(event_type) or []
        if fn in lst:
            lst.remove(fn)


def publish(*evts: dict) -> None:
    for event in evts:
        recent.append(event)
        with _lock:
            targets = list(_handlers.get(event.get("type"), ())) + list(_handlers.get("*", ()))
        for fn in targets:
            try:
                fn(event)
            except Exception as exc:  # noqa: BLE001 - a subscriber never breaks the publisher
                log.error("Facilitator event handler for %s failed: %s", event.get("type"), type(exc).__name__,
                          exc_info=True)


def clear_recent() -> None:
    recent.clear()
