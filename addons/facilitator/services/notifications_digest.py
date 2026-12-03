"""
Needs-outcome digest (TS notifications/outcome-digest.service.ts): a recurring job (every 15 minutes) emails
each meeting owner, at 08:00 in their own timezone, the meetings that ended but were not closed out
(SCHEDULED and past) or were completed in the last 30 days without an outcome. One per owner per local day
(dedupe key DIGEST:<userId>:<localDate>).
"""
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import and_, or_
from sqlmodel import select

from .. import directory
from ..db import FacSession, system_context, tenant_context, utcnow
from ..models import FacMeeting
from . import notifications_core as core

DIGEST_HOUR = 8
LOOKBACK_DAYS = 30
MAX_ITEMS = 10


def run(now: Optional[datetime] = None) -> int:
    now = now or utcnow()
    with system_context(), FacSession() as s:
        rows = s.exec(select(FacMeeting).where(
            FacMeeting.deleted_at == None,  # noqa: E711
            or_(and_(FacMeeting.status == "SCHEDULED", FacMeeting.end_at < now),
                and_(FacMeeting.status == "COMPLETED", FacMeeting.outcome == None,  # noqa: E711
                     FacMeeting.completed_at >= now - timedelta(days=LOOKBACK_DAYS))))
            .order_by(FacMeeting.start_at.desc()).limit(5000)).all()
    by_tenant = defaultdict(lambda: defaultdict(list))
    for m in rows:
        by_tenant[m.tenant_id][m.owner_user_id].append(m)

    sent = 0
    for tid, owners in by_tenant.items():
        with tenant_context(tid):
            users = directory.users_by_ids(owners.keys(), tid)
            tenant_tz = directory.tenant_info(tid)["timezone"]
            with FacSession() as s:
                for owner_id, items in owners.items():
                    u = users.get(owner_id)
                    if not u or not u.get("isActive") or not u.get("email"):
                        continue
                    tz = u.get("timezone") or tenant_tz
                    local = core._aware(now).astimezone(core._zone(tz))
                    if local.hour != DIGEST_HOUR:
                        continue
                    if not core.pref_enabled(s, owner_id, "OUTCOME_DIGEST"):
                        continue
                    core.enqueue_email(s, {
                        "dedupe_key": core.dedupe.digest(owner_id, local.date().isoformat()),
                        "type": "OUTCOME_DIGEST",
                        "to": core.recipient(u["email"], u.get("name"), owner_id, None),
                        "digest": {"total": len(items), "items": [
                            {"title": m.title, "when": core.fmt_short(m.start_at, tz),
                             "url": core.app_url(f"/meetings/{m.id}"),
                             "reason": "NOT_CLOSED" if m.status == "SCHEDULED" else "NO_OUTCOME"}
                            for m in items[:MAX_ITEMS]]},
                    })
                    sent += 1
    return sent
