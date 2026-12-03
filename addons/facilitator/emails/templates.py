"""
Email templates (HTML + plain text + subject), ported from the TS package packages/emails (react-email):
same wording, same branded layout (logo/org name, white card with the primary-colour top border, footer
"Sent by <org> via Facilitator."). Pure functions, no template dependency: every value is HTML-escaped.

``render(kind, props) -> Rendered(subject, html, text)`` with ``kind`` one of
invite | cancellation | reminder | confirmation | rsvpResponse | outcomeDigest | taskAssigned |
minutesReady | exportReady.

``props`` mirror the TS template props (camelCase keys): ``brand`` = {orgName, logoUrl, primaryColor,
accentColor, footer}; ``meeting`` = MeetingSummary {title, when, time, duration, where, platform, joinUrl,
passcode, organizer, companies, description, appUrl} (already formatted for the recipient).
"""
from dataclasses import dataclass
from html import escape
from typing import Callable, Dict, List, Optional

FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif'
H1 = "font-size:20px;line-height:28px;font-weight:600;color:#0f172a;margin:0 0 12px"
P = "font-size:15px;line-height:24px;color:#334155;margin:0 0 12px"
MUTED = "font-size:13px;line-height:20px;color:#64748b;margin:0 0 8px"
LABEL = "font-size:12px;line-height:18px;color:#64748b;margin:0;text-transform:uppercase;letter-spacing:0.04em"
VALUE = "font-size:15px;line-height:22px;color:#0f172a;margin:0 0 12px"
BOX = "background-color:#f8fafc;border-radius:10px;padding:16px 18px;margin:8px 0 20px"

DEFAULT_BRAND = {"orgName": "Facilitator", "logoUrl": None, "primaryColor": "#2563eb", "accentColor": "#0f172a",
                 "footer": None}


@dataclass
class Rendered:
    subject: str
    html: str
    text: str


def e(value) -> str:
    return escape("" if value is None else str(value), quote=True)


def _brand(props: dict) -> dict:
    b = dict(DEFAULT_BRAND)
    b.update({k: v for k, v in (props.get("brand") or {}).items() if v is not None or k in ("logoUrl", "footer")})
    return b


# ───────────────────────── HTML building blocks ─────────────────────────

def _p(inner_html: str, style: str = P) -> str:
    return f'<p style="{style}">{inner_html}</p>'


def _link(href: str, label: str, style: str = "color:#2563eb") -> str:
    return f'<a href="{e(href)}" style="{style}">{e(label)}</a>'


def primary_button(brand: dict, href: str, label: str) -> str:
    return (f'<a href="{e(href)}" style="background-color:{e(brand["primaryColor"])};color:#ffffff;font-size:14px;'
            f'font-weight:600;border-radius:8px;padding:11px 18px;text-decoration:none;display:inline-block">'
            f'{e(label)}</a>')


def secondary_button(href: str, label: str) -> str:
    return (f'<a href="{e(href)}" style="background-color:#ffffff;color:#0f172a;font-size:14px;font-weight:600;'
            f'border-radius:8px;padding:10px 17px;border:1px solid #cbd5e1;text-decoration:none;display:inline-block">'
            f'{e(label)}</a>')


def divider() -> str:
    return '<hr style="border:none;border-top:1px solid #e2e8f0;margin:20px 0 12px" />'


def layout(brand: dict, preview: str, body_html: str) -> str:
    """Branded shell shared by every email (TS EmailLayout)."""
    if brand.get("logoUrl"):
        header = (f'<img src="{e(brand["logoUrl"])}" alt="{e(brand["orgName"])}" height="32" '
                  f'style="height:32px;width:auto;border:0" />')
    else:
        header = f'<p style="font-size:16px;font-weight:600;color:{e(brand["accentColor"])};margin:0">{e(brand["orgName"])}</p>'
    footer = ""
    if brand.get("footer"):
        footer += f'<p style="{MUTED};white-space:pre-line">{e(brand["footer"])}</p>'
    footer += f'<p style="{MUTED};font-size:12px">Sent by {e(brand["orgName"])} via Facilitator.</p>'
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8" />'
        '<meta name="viewport" content="width=device-width, initial-scale=1" /></head>'
        f'<body style="background-color:#f1f5f9;font-family:{e(FONT)};margin:0;padding:24px 12px">'
        f'<div style="display:none;overflow:hidden;line-height:1px;opacity:0;max-height:0;max-width:0">{e(preview)}</div>'
        '<div style="max-width:560px;margin:0 auto">'
        f'<div style="padding:0 4px 16px">{header}</div>'
        '<div style="background-color:#ffffff;border-radius:12px;border:1px solid #e2e8f0;'
        f'border-top:4px solid {e(brand["primaryColor"])};padding:28px 28px 20px">{body_html}</div>'
        f'<div style="padding:16px 4px">{footer}</div>'
        '</div></body></html>'
    )


def meeting_details(meeting: dict, strike: bool = False) -> str:
    """When / where / organizer block used by every meeting email (TS MeetingDetails)."""
    deco = ";text-decoration:line-through;color:#64748b" if strike else ""
    out = [f'<div style="{BOX}">',
           f'<p style="{LABEL}">When</p>',
           f'<p style="{VALUE}{deco}">{e(meeting.get("when"))}<br />{e(meeting.get("time"))} · {e(meeting.get("duration"))}</p>']
    if meeting.get("where"):
        out.append(f'<p style="{LABEL}">{"Where" if meeting.get("platform") else "Location"}</p>')
        inner = e(meeting.get("platform") or meeting.get("where"))
        if meeting.get("platform") and meeting.get("joinUrl"):
            inner += "<br />" + _link(meeting["joinUrl"], meeting["joinUrl"], "color:#2563eb;font-size:13px;word-break:break-all")
        if meeting.get("passcode"):
            inner += f'<br /><span style="font-size:13px;color:#64748b">Passcode: {e(meeting["passcode"])}</span>'
        out.append(f'<p style="{VALUE}{deco}">{inner}</p>')
    companies = meeting.get("companies") or []
    out.append(f'<p style="{LABEL}">Organizer</p>')
    out.append(f'<p style="{VALUE};margin-bottom:{"12px" if companies else "0"}">{e(meeting.get("organizer"))}</p>')
    if companies:
        out.append(f'<p style="{LABEL}">Company</p>')
        out.append(f'<p style="{VALUE};margin-bottom:0">{e(", ".join(companies))}</p>')
    out.append("</div>")
    return "".join(out)


# ───────────────────────── plain-text building blocks ─────────────────────────

def _text_layout(brand: dict, lines: List[str]) -> str:
    out = [brand["orgName"], ""]
    out += [line for line in lines if line is not None]
    out += ["", "--"]
    if brand.get("footer"):
        out.append(brand["footer"])
    out.append(f"Sent by {brand['orgName']} via Facilitator.")
    text = "\n".join(out)
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text.strip() + "\n"


def meeting_details_text(meeting: dict) -> List[str]:
    out = ["When: " + f"{meeting.get('when')}, {meeting.get('time')} · {meeting.get('duration')}"]
    if meeting.get("where"):
        label = "Where" if meeting.get("platform") else "Location"
        out.append(f"{label}: {meeting.get('platform') or meeting.get('where')}")
        if meeting.get("platform") and meeting.get("joinUrl"):
            out.append(f"Join link: {meeting['joinUrl']}")
        if meeting.get("passcode"):
            out.append(f"Passcode: {meeting['passcode']}")
    out.append(f"Organizer: {meeting.get('organizer')}")
    if meeting.get("companies"):
        out.append(f"Company: {', '.join(meeting['companies'])}")
    return out + [""]


# ───────────────────────── subjects (TS subjectOf) ─────────────────────────

def _hours(n: int) -> str:
    v = n / 60
    return str(int(v)) if v == int(v) else str(v)


def subject_of(kind: str, props: dict) -> str:
    if kind == "invite":
        m, mode = props["meeting"], props.get("mode")
        prefix = "Updated" if mode == "update" else "Back on" if mode == "reinstated" else "Invitation"
        return f"{prefix}: {m['title']} — {m['when']}, {m['time']}"
    if kind == "cancellation":
        return f"{'Removed' if props.get('mode') == 'removed' else 'Cancelled'}: {props['meeting']['title']} — {props['meeting']['when']}"
    if kind == "reminder":
        n = int(props["minutesBefore"])
        return f"Reminder: {props['meeting']['title']} starts in {_hours(n) + ' h' if n >= 60 else str(n) + ' min'}"
    if kind == "confirmation":
        return f"Scheduled: {props['meeting']['title']} — {props['meeting']['when']}, {props['meeting']['time']}"
    if kind == "rsvpResponse":
        verb = "accepted" if props["response"] == "ACCEPTED" else "declined"
        return f"{props['responderName']} {verb}: {props['meeting']['title']}"
    if kind == "outcomeDigest":
        t = int(props["total"])
        return f"{t} meeting{'' if t == 1 else 's'} need{'s' if t == 1 else ''} an outcome"
    if kind == "taskAssigned":
        return f"New task: {props['task']['title']}"
    if kind == "minutesReady":
        return f"Minutes ready to review: {props['meetingTitle']}"
    if kind == "exportReady":
        return f"Your {props['reportName']} export is ready"
    if kind == "aiFailure":
        return f"AI processing failed: {props['meetingTitle']}"
    raise ValueError(f"Unknown email template '{kind}'")


# ───────────────────────── templates ─────────────────────────

_INVITE_HEADLINE = {
    "invite": "You're invited: {}",
    "update": "Updated: {}",
    "reinstated": "Back on the calendar: {}",
}


def _invite(brand: dict, p: dict):
    m, mode = p["meeting"], p.get("mode") or "invite"
    name, changes, rsvp = p["recipientName"], p.get("changes") or [], p.get("rsvp")
    intro = {"invite": f"{m['organizer']} has invited you to a meeting.",
             "update": f"{m['organizer']} changed this meeting. Your calendar entry has been updated.",
             "reinstated": "This meeting was cancelled earlier and is now back on."}[mode]
    h = [_p(e(_INVITE_HEADLINE[mode].format(m["title"])), H1), _p(f"Hi {e(name)},"), _p(e(intro))]
    t = [_INVITE_HEADLINE[mode].format(m["title"]), "", f"Hi {name},", "", intro, ""]
    if mode == "update" and changes:
        h.append(_p(f"<strong>What changed:</strong> {e(', '.join(changes))}", P + ";color:#0f172a"))
        t += [f"What changed: {', '.join(changes)}", ""]
    h.append(meeting_details(m))
    t += meeting_details_text(m)
    if m.get("description"):
        h.append(_p(e(m["description"]), P + ";white-space:pre-line"))
        t += [m["description"], ""]
    buttons = []
    if m.get("joinUrl"):
        buttons.append(primary_button(brand, m["joinUrl"], f"Join {m.get('platform') or 'meeting'}"))
        t.append(f"Join {m.get('platform') or 'meeting'}: {m['joinUrl']}")
    if rsvp:
        buttons += [secondary_button(rsvp["acceptUrl"], "Accept"), secondary_button(rsvp["declineUrl"], "Decline")]
        t += [f"Accept: {rsvp['acceptUrl']}", f"Decline: {rsvp['declineUrl']}"]
    if buttons:
        h.append(f'<div style="margin:4px 0 8px">{" ".join(buttons)}</div>')
        t.append("")
    if m.get("appUrl"):
        h.append(_p(_link(m["appUrl"], "Open in Facilitator"), MUTED))
        t += [f"Open in Facilitator: {m['appUrl']}", ""]
    note = "A calendar invitation (.ics) is attached. Opening it adds or updates the event in your calendar."
    h += [divider(), _p(e(note), MUTED)]
    t.append(note)
    return f"{m['when']}, {m['time']}", h, t


def _cancellation(brand: dict, p: dict):
    m, removed, reason = p["meeting"], p.get("mode") == "removed", p.get("reason")
    title = f"{'Removed' if removed else 'Cancelled'}: {m['title']}"
    body = ("You're no longer a participant in this meeting, so it has been removed from your calendar."
            if removed else f"{m['organizer']} cancelled this meeting.")
    h = [_p(e(title), H1), _p(f"Hi {e(p['recipientName'])},"), _p(e(body))]
    t = [title, "", f"Hi {p['recipientName']},", "", body, ""]
    if reason:
        h.append(_p(f"<strong>Reason:</strong> {e(reason)}", P + ";color:#0f172a"))
        t += [f"Reason: {reason}", ""]
    h.append(meeting_details(m, strike=True))
    t += meeting_details_text(m)
    note = "The attached calendar update (.ics) removes the event from your calendar."
    h.append(_p(e(note), MUTED))
    t.append(note)
    return ("You were removed from this meeting" if removed else f"{m['title']} was cancelled"), h, t


def _reminder(brand: dict, p: dict):
    m, n = p["meeting"], int(p["minutesBefore"])
    lead = f"{_hours(n)} hour{'' if n == 60 else 's'}" if n >= 60 else f"{n} minutes"
    h = [_p(f"Starting in {e(lead)}: {e(m['title'])}", H1),
         _p(f"Hi {e(p['recipientName'])}, this is a reminder for your upcoming meeting."), meeting_details(m)]
    t = [f"Starting in {lead}: {m['title']}", "", f"Hi {p['recipientName']}, this is a reminder for your upcoming meeting.",
         ""] + meeting_details_text(m)
    buttons = []
    if m.get("joinUrl"):
        buttons.append(primary_button(brand, m["joinUrl"], f"Join {m.get('platform') or 'meeting'}"))
        t.append(f"Join {m.get('platform') or 'meeting'}: {m['joinUrl']}")
    if m.get("appUrl"):
        buttons.append(secondary_button(m["appUrl"], "View meeting"))
        t.append(f"View meeting: {m['appUrl']}")
    if buttons:
        h.append(f'<div style="margin:4px 0 8px">{" ".join(buttons)}</div>')
    return f"Starts in {lead}", h, t


def _join_names(names: List[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _confirmation(brand: dict, p: dict):
    m, invited = p["meeting"], p.get("invited") or []
    line = "No invitations were sent." if not invited else f"Invitations sent to {_join_names(invited)}."
    h = [_p(f"Scheduled: {e(m['title'])}", H1), _p(f"Hi {e(p['recipientName'])}, your meeting is on the calendar."),
         meeting_details(m), _p(e(line))]
    t = [f"Scheduled: {m['title']}", "", f"Hi {p['recipientName']}, your meeting is on the calendar.", ""]
    t += meeting_details_text(m) + [line, ""]
    if m.get("appUrl"):
        h.append(f'<div style="margin:4px 0 8px">{primary_button(brand, m["appUrl"], "View meeting")}</div>')
        t.append(f"View meeting: {m['appUrl']}")
    return f"{m['when']}, {m['time']}", h, t


def _rsvp_response(brand: dict, p: dict):
    m, who = p["meeting"], p["responderName"]
    verb = "accepted" if p["response"] == "ACCEPTED" else "declined"
    h = [_p(f"{e(who)} {verb}", H1),
         _p(f"Hi {e(p['recipientName'])}, {e(who)} {verb} your invitation to <strong>{e(m['title'])}</strong>."),
         meeting_details(m)]
    t = [f"{who} {verb}", "", f"Hi {p['recipientName']}, {who} {verb} your invitation to {m['title']}.", ""]
    t += meeting_details_text(m)
    if m.get("appUrl"):
        h.append(primary_button(brand, m["appUrl"], "View responses"))
        t.append(f"View responses: {m['appUrl']}")
    return f"{who} {verb}", h, t


def _task_assigned(brand: dict, p: dict):
    task, assigner, mt = p["task"], p["assignerName"], p.get("meetingTitle")
    frm_h = f" from <strong>{e(mt)}</strong>" if mt else ""
    frm_t = f" from {mt}" if mt else ""
    h = [_p(f"New task: {e(task['title'])}", H1),
         _p(f"Hi {e(p['recipientName'])}, {e(assigner)} assigned you a follow-up{frm_h}.")]
    box = [f'<div style="{BOX}">', f'<p style="{LABEL}">Due</p>', f'<p style="{VALUE}">{e(task.get("due") or "No due date")}</p>',
           f'<p style="{LABEL}">Priority</p>',
           f'<p style="{VALUE};margin-bottom:{"12px" if task.get("description") else "0"}">{e(task.get("priority"))}</p>']
    t = [f"New task: {task['title']}", "", f"Hi {p['recipientName']}, {assigner} assigned you a follow-up{frm_t}.", "",
         f"Due: {task.get('due') or 'No due date'}", f"Priority: {task.get('priority')}"]
    if task.get("description"):
        box += [f'<p style="{LABEL}">Details</p>',
                f'<p style="{VALUE};margin-bottom:0;white-space:pre-line">{e(task["description"])}</p>']
        t += [f"Details: {task['description']}"]
    box.append("</div>")
    h += ["".join(box), primary_button(brand, task["url"], "Open task")]
    t += ["", f"Open task: {task['url']}"]
    return f"{assigner} assigned you a task", h, t


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _minutes_ready(brand: dict, p: dict):
    c, filled, title = p.get("counts") or {}, bool(p.get("notesFilled")), p["meetingTitle"]
    lines = [_plural(int(c.get("discussionPoints", 0)), "discussion point", "discussion points"),
             _plural(int(c.get("decisions", 0)), "decision", "decisions"),
             _plural(int(c.get("actionItems", 0)), "action item", "action items")]
    if filled:
        lines.append("A summary in the meeting notes")
    box = "".join(f'<p style="{VALUE};margin-bottom:{"0" if i == len(lines) - 1 else "6px"}">{e(x)}</p>'
                  for i, x in enumerate(lines))
    note = 'Everything is marked "AI" and can be edited or removed. Tasks are only created when you confirm an action item.'
    h = [_p("Your minutes are ready to review", H1),
         _p(f"Hi {e(p['recipientName'])}, AI has written up <strong>{e(title)}</strong> ({e(p.get('when'))}) "
            f"from the recording and notes."),
         f'<div style="{BOX}">{box}</div>', _p(e(note)), primary_button(brand, p["url"], "Review minutes")]
    t = ["Your minutes are ready to review", "",
         f"Hi {p['recipientName']}, AI has written up {title} ({p.get('when')}) from the recording and notes.", ""]
    t += [f"- {x}" for x in lines] + ["", note, "", f"Review minutes: {p['url']}"]
    return f"AI filled in the minutes of {title}", h, t


def _outcome_digest(brand: dict, p: dict):
    items, total = p.get("items") or [], int(p["total"])
    head = f"{total} meeting{'' if total == 1 else 's'} need{'s' if total == 1 else ''} an outcome"
    intro = "these meetings have ended but haven't been closed out yet:"
    rows, t = [], [head, "", f"Hi {p['recipientName']}, {intro}", ""]
    for i in items:
        why = "not marked complete" if i.get("reason") == "NOT_CLOSED" else "no outcome recorded"
        rows.append(_p(f'{_link(i["url"], i["title"], "color:#0f172a;font-weight:600")}<br />'
                       f'<span style="font-size:13px;color:#64748b">{e(i.get("when"))} · {why}</span>', P + ";margin:0 0 8px"))
        t += [f"- {i['title']} ({i.get('when')} · {why})", f"  {i['url']}"]
    if total > len(items):
        rows.append(_p(f"…and {total - len(items)} more.", MUTED))
        t.append(f"…and {total - len(items)} more.")
    h = [_p(e(head), H1), _p(f"Hi {e(p['recipientName'])}, {e(intro)}"),
         f'<div style="margin:4px 0 16px">{"".join(rows)}</div>',
         primary_button(brand, p["dashboardUrl"], "Open dashboard")]
    t += ["", f"Open dashboard: {p['dashboardUrl']}"]
    return f"{total} meeting{'' if total == 1 else 's'} need an outcome", h, t


def _export_ready(brand: dict, p: dict):
    rows = f"{int(p.get('rows') or 0):,}"
    body = f"the {p['reportName']} report ({rows} rows) is ready to download. The link works for 7 days."
    h = [_p("Your export is ready", H1),
         _p(f"Hi {e(p['recipientName'])}, the <strong>{e(p['reportName'])}</strong> report ({rows} rows) is ready to "
            f"download. The link works for 7 days."),
         f'<div style="margin:8px 0 16px">{primary_button(brand, p["url"], "Download")}</div>']
    t = ["Your export is ready", "", f"Hi {p['recipientName']}, {body}", "", f"Download: {p['url']}"]
    return f"Your {p['reportName']} export is ready", h, t


def _ai_failure(brand: dict, p: dict):
    stage = p.get("stage") or "processing"
    title = p.get("meetingTitle") or "Meeting"
    error = p.get("error") or "Unknown error"
    h = [
        _p(f"AI {e(stage.capitalize())} Failed", H1),
        _p(f"Hi {e(p.get('recipientName') or 'there')},"),
        _p(f"The automated AI {e(stage)} for meeting <strong>{e(title)}</strong> encountered an error and could not complete."),
        f'<div style="background:#fef2f2;border:1px solid #fee2e2;border-radius:6px;padding:12px;margin:12px 0;font-family:monospace;font-size:13px;color:#991b1b;">{e(error)}</div>',
    ]
    if p.get("url"):
        h.append(f'<div style="margin:16px 0">{primary_button(brand, p["url"], "Open Meeting")}</div>')
    t = [
        f"AI {stage.capitalize()} Failed",
        "",
        f"Hi {p.get('recipientName') or 'there'},",
        f"The automated AI {stage} for meeting '{title}' encountered an error and could not complete.",
        "",
        f"Error: {error}",
    ]
    if p.get("url"):
        t += ["", f"Open Meeting: {p['url']}"]
    return f"AI processing failed: {title}", h, t


_TEMPLATES: Dict[str, Callable] = {
    "invite": _invite,
    "cancellation": _cancellation,
    "reminder": _reminder,
    "confirmation": _confirmation,
    "rsvpResponse": _rsvp_response,
    "taskAssigned": _task_assigned,
    "minutesReady": _minutes_ready,
    "outcomeDigest": _outcome_digest,
    "exportReady": _export_ready,
    "aiFailure": _ai_failure,
}


def render(kind: str, props: dict) -> Rendered:
    """Subject + HTML + plain text for one email (TS renderEmail)."""
    fn = _TEMPLATES.get(kind)
    if fn is None:
        raise ValueError(f"Unknown email template '{kind}'")
    brand = _brand(props)
    preview, html_parts, text_lines = fn(brand, props)
    return Rendered(subject=subject_of(kind, props), html=layout(brand, preview, "".join(html_parts)),
                    text=_text_layout(brand, text_lines))


def kinds() -> List[str]:
    return list(_TEMPLATES)


__all__ = ["Rendered", "render", "subject_of", "kinds", "layout", "meeting_details", "primary_button",
           "secondary_button", "DEFAULT_BRAND", "e"]
