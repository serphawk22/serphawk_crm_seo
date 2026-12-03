"""
The small public RSVP page guests see when they open the link from an invitation email (served by
routes/rsvp.py as text/html through the CRM frontend proxy). Shows the meeting and, while it is open, an
Accept / Decline form that POSTs back to the same URL - nothing is ever recorded on GET.
"""
from typing import Optional

from .templates import FONT, e

_STATUS_LINE = {
    "ACCEPTED": "You accepted this invitation.",
    "DECLINED": "You declined this invitation.",
    "PENDING": "You haven't responded yet.",
}


def _fmt(dto: dict) -> dict:
    from ..services import notifications_core as core
    m = dto["meeting"]
    tz = m.get("timezone") or "UTC"
    start, end = core.parse_iso(m["startAt"]), core.parse_iso(m["endAt"])
    zone = core._zone(tz)
    when = core.fmt_date_long(start, tz)
    time = f"{core._time(start.astimezone(zone))} – {core._time(end.astimezone(zone))} {core.zone_label(start, tz)}"
    if m.get("locationType") == "ONLINE":
        where = core.PLATFORM_LABELS.get(m.get("platform") or "", "Online meeting")
    elif m.get("location"):
        where = f"Phone: {m['location']}" if m.get("locationType") == "PHONE" else m["location"]
    else:
        where = core.LOCATION_TYPE_LABELS.get(m.get("locationType") or "", "")
    return {"when": when, "time": time, "where": where}


def page_html(dto: Optional[dict], *, message: Optional[str] = None, preselect: Optional[str] = None,
              error: Optional[str] = None, org_name: str = "Facilitator", color: str = "#2563eb") -> str:
    """Full HTML document. ``dto`` = PublicRsvpDto, or None with ``error`` for invalid/expired links."""
    if dto is not None:
        org_name = dto["org"].get("name") or org_name
        color = dto["org"].get("primaryColor") or color
    title = "Meeting invitation"
    body = []
    if dto is None:
        body.append(f'<h1>{e(error or "This invitation link is not valid.")}</h1>')
        body.append('<p class="muted">Ask the organizer to send you a new invitation.</p>')
    else:
        m, part, state = dto["meeting"], dto["participant"], dto["state"]
        f = _fmt(dto)
        title = m["title"]
        body.append(f'<p class="muted">Hi {e(part["name"])}, {e(m["organizer"])} invited you to</p>')
        body.append(f'<h1>{e(m["title"])}</h1>')
        rows = [("When", f'{e(f["when"])}<br />{e(f["time"])}')]
        if f["where"]:
            where = e(f["where"])
            if m.get("meetingUrl"):
                where += (f'<br /><a href="{e(m["meetingUrl"])}" rel="noopener noreferrer" referrerpolicy="no-referrer">'
                          f'{e(m["meetingUrl"])}</a>')
            rows.append(("Where", where))
        rows.append(("Organizer", e(m["organizer"])))
        body.append('<div class="box">' + "".join(f'<p class="label">{k}</p><p class="value">{v}</p>' for k, v in rows)
                    + "</div>")
        if message:
            body.append(f'<p class="notice">{e(message)}</p>')
        if error:
            body.append(f'<p class="error">{e(error)}</p>')
        if state == "cancelled":
            body.append('<p class="error">This meeting was cancelled.</p>')
        elif state == "expired":
            body.append('<p class="muted">This meeting has already taken place.</p>')
        else:
            body.append(f'<p class="status">{e(_STATUS_LINE.get(part["inviteStatus"], ""))}</p>')
            if preselect in ("ACCEPTED", "DECLINED") and part["inviteStatus"] != preselect:
                body.append('<p class="muted">Confirm your answer below.</p>')
            acc = "primary" if preselect == "ACCEPTED" or (preselect is None and part["inviteStatus"] != "DECLINED") else "secondary"
            dec = "primary" if preselect == "DECLINED" else "secondary"
            # No action attribute: the form posts back to this exact URL (through the CRM proxy).
            body.append('<form method="post" class="actions">'
                        f'<button type="submit" name="response" value="ACCEPTED" class="{acc}">Accept</button> '
                        f'<button type="submit" name="response" value="DECLINED" class="{dec}">Decline</button>'
                        '</form>')
    css = (
        f"body{{background:#f1f5f9;font-family:{FONT};margin:0;padding:24px 12px;color:#334155}}"
        ".wrap{max-width:560px;margin:0 auto}"
        f".brand{{font-size:16px;font-weight:600;color:#0f172a;margin:0 4px 16px}}"
        f".card{{background:#fff;border-radius:12px;border:1px solid #e2e8f0;border-top:4px solid {e(color)};padding:28px}}"
        "h1{font-size:20px;line-height:28px;font-weight:600;color:#0f172a;margin:0 0 12px}"
        ".muted{font-size:13px;color:#64748b;margin:0 0 8px}"
        ".box{background:#f8fafc;border-radius:10px;padding:16px 18px;margin:8px 0 20px}"
        ".label{font-size:12px;color:#64748b;margin:0;text-transform:uppercase;letter-spacing:.04em}"
        ".value{font-size:15px;color:#0f172a;margin:0 0 12px;word-break:break-word}"
        ".value a{color:#2563eb;font-size:13px}"
        ".status{font-size:15px;color:#0f172a;margin:0 0 12px}"
        ".notice{background:#ecfdf5;color:#065f46;border-radius:8px;padding:10px 12px;font-size:14px}"
        ".error{background:#fef2f2;color:#991b1b;border-radius:8px;padding:10px 12px;font-size:14px}"
        "button{font-size:14px;font-weight:600;border-radius:8px;padding:11px 18px;cursor:pointer;margin-right:6px}"
        f"button.primary{{background:{e(color)};color:#fff;border:1px solid {e(color)}}}"
        "button.secondary{background:#fff;color:#0f172a;border:1px solid #cbd5e1}"
        ".foot{font-size:12px;color:#64748b;margin:16px 4px}"
    )
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8" />'
        '<meta name="viewport" content="width=device-width, initial-scale=1" />'
        '<meta name="robots" content="noindex,nofollow" />'
        f"<title>{e(title)} · {e(org_name)}</title><style>{css}</style></head>"
        f'<body><div class="wrap"><p class="brand">{e(org_name)}</p><div class="card">{"".join(body)}</div>'
        f'<p class="foot">Sent by {e(org_name)} via Facilitator.</p></div></body></html>'
    )


__all__ = ["page_html"]
