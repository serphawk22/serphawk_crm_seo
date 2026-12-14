"""AI admission counsellor calls and AI call report sharing.

Two Superadmin-controlled sub-options of the ``calls`` module (see ``modules/features.py``):

* ``ai_student_counsellor`` - the AI call to a lead becomes an admission-counselling conversation:
  it asks about the student's course interest and background, talks about the tenant's active
  courses (``addons.institute`` catalog) and answers questions only from that catalog and the
  knowledge base. After the call a structured student profile is extracted from the transcript.
* ``ai_call_report_share`` - after every AI call the summary, outcome, next steps, follow-up,
  student profile, recording and full transcript are emailed and pushed as in-app notifications
  to the lead's assigned team member and the tenant admins.

Nothing here places calls: the existing voice agent stack (auto-calling on lead creation, live
two-way Twilio conversation, recording, summary, follow-up) is reused unchanged.
"""
from __future__ import annotations

import html
import json
import os
from typing import Any, Dict, List, Optional

from sqlmodel import Session, select

from modules import features

COUNSELLOR_KEY = "ai_student_counsellor"
REPORT_KEY = "ai_call_report_share"
MAX_COURSES = 25


def counsellor_enabled(tenant_id: Optional[int]) -> bool:
    return bool(tenant_id) and features.effective_features(tenant_id).get(COUNSELLOR_KEY, False)


def report_share_enabled(tenant_id: Optional[int]) -> bool:
    return bool(tenant_id) and features.effective_features(tenant_id).get(REPORT_KEY, False)


# ─────────────────────────────────────────────────────────────────────────────
# Live call: counselling brief + opener
# ─────────────────────────────────────────────────────────────────────────────

def course_catalog_text(session: Session, tenant_id: Optional[int]) -> str:
    """Active courses of the tenant as short spoken-friendly facts."""
    try:
        from addons.institute.models import Course
    except Exception:
        return ""
    try:
        rows = session.exec(
            select(Course).where(Course.tenant_id == tenant_id, Course.is_active == True)  # noqa: E712
            .limit(MAX_COURSES)
        ).all()
    except Exception as exc:  # institute tables may not exist on non-institute deployments
        print(f"[student_counsellor] course lookup failed for tenant {tenant_id}: {exc}")
        session.rollback()
        return ""
    lines = []
    for c in rows:
        bits = [c.title]
        if c.category:
            bits.append(f"category {c.category}")
        if c.duration_weeks:
            bits.append(f"{c.duration_weeks} weeks")
        elif c.duration_hours:
            bits.append(f"{c.duration_hours} hours")
        if c.price:
            bits.append(f"fee {c.price:,.0f}")
        if c.advance_amount:
            bits.append(f"advance {c.advance_amount:,.0f}")
        if c.prerequisites:
            bits.append(f"prerequisites: {c.prerequisites[:150]}")
        desc = (c.description or "").strip().replace("\n", " ")[:250]
        lines.append("- " + "; ".join(bits) + (f". {desc}" if desc else ""))
    return "\n".join(lines)


def counselling_brief(session: Session, tenant_id: Optional[int]) -> str:
    """Instructions appended to the lead context so the live AI acts as an admission counsellor."""
    catalog = course_catalog_text(session, tenant_id) or "(no courses configured - use the knowledge base only)"
    return f"""
CALL MODE: STUDENT ADMISSION COUNSELLING (overrides any sales-pitch wording above).
The person is a prospective STUDENT who just enquired. Be a warm, patient admission counsellor.
Goals, one short question at a time, never re-asking what they already told you:
1. Confirm their interest: which course/skill they want and why.
2. Learn their background: current education/qualification, working or studying, experience in the field.
3. Learn their goals and constraints: career goal, preferred mode (online/offline) and timing, when they want to start, budget.
4. Recommend the best-fitting course(s) from the catalog below and explain them briefly.
5. Answer their questions ONLY from the catalog and knowledge base; if unsure, say a counsellor will follow up.
6. Offer the next step: a counselling session/demo class/campus visit and ask for a convenient date and time.
COURSE CATALOG:
{catalog}"""


def opening_line(info: Dict[str, Any], profile: Any) -> str:
    """Short, deterministic opener (no LLM latency) for counselling calls."""
    from modules import tenant_voice
    ctx = tenant_voice.prompt_context(profile)
    agent = (getattr(profile, "agent_name", "") or "").strip()
    who = f"This is {agent} from {ctx['company_name']}" if agent and agent != "the AI assistant" else f"I'm calling from {ctx['company_name']}"
    name = (info.get("name") or "").strip()
    hello = f"Hello {name}!" if name and len(name) < 40 else "Hello!"
    return (f"{hello} {who}. Thanks for your enquiry about our courses. "
            "I'd love to understand what you're looking to learn so I can guide you to the right course. "
            "Do you have a couple of minutes to talk?")


# ─────────────────────────────────────────────────────────────────────────────
# After the call: student profile + report sharing
# ─────────────────────────────────────────────────────────────────────────────

def extract_student_profile(transcript: List[dict]) -> Dict[str, Any]:
    talk = [t for t in (transcript or []) if t.get("role") in ("ai", "client", "agent")]
    if not any(t.get("role") == "client" for t in talk):
        return {}
    from modules import voice_agent as va
    prompt = f"""From this admission-counselling phone call, extract what the STUDENT said. Use null when unknown; never invent.
Transcript:
{va._format_history(talk, max_turns=200)}

Return JSON:
{{"course_interest": "...", "education_background": "...", "current_status": "studying|working|job seeking|other",
"experience": "...", "career_goal": "...", "preferred_mode": "online|offline|hybrid", "preferred_timing": "...",
"start_timeline": "...", "budget": "...", "questions_asked": ["..."], "recommended_courses": ["..."],
"interest_level": "hot|warm|cold"}}"""
    try:
        resp = va._openai().chat.completions.create(
            model=va.CONVERSATION_MODEL, messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"}, temperature=0.2, max_tokens=500,
        )
        data = json.loads(resp.choices[0].message.content or "{}")
        return {k: v for k, v in data.items() if v not in (None, "", [], "null")}
    except Exception as exc:
        print(f"[student_counsellor] profile extraction failed: {exc}")
        return {}


def _label(key: str) -> str:
    return key.replace("_", " ").capitalize()


def _recipients(session: Session, call, lead) -> List[Any]:
    from database import User
    tid = call.tenant_id
    users: Dict[int, Any] = {}
    for uid in (getattr(lead, "owner_id", None), call.started_by):
        u = session.get(User, uid) if uid else None
        if u and u.tenant_id == tid and u.is_active:
            users[u.id] = u
    if call.assigned_to:  # assignee stored by name/email on the call record
        for u in session.exec(select(User).where(User.tenant_id == tid, User.is_active == True)).all():  # noqa: E712
            if call.assigned_to in (u.email, u.name):
                users[u.id] = u
    for u in session.exec(select(User).where(User.tenant_id == tid, User.is_active == True)).all():  # noqa: E712
        if (u.role or "").lower() == "admin":
            users[u.id] = u
    return list(users.values())


def _report_html(call, lead, profile: Dict[str, Any], lead_url: str) -> str:
    e = lambda v: html.escape(str(v or ""))  # noqa: E731
    rows = [("Lead", call.entity_name or (lead.company_name if lead else "")), ("Phone", call.to_number),
            ("Status", call.status), ("Duration", f"{call.duration_seconds or 0}s"), ("Outcome", call.outcome),
            ("Next steps", call.next_steps),
            ("Follow-up", call.follow_up_at.strftime("%d %b %Y %H:%M UTC") if call.follow_up_at else
             ("Needed" if call.followup_needed else "Not required")),
            ("Notes", call.important_notes)]
    rows += [(_label(k), ", ".join(map(str, v)) if isinstance(v, list) else v) for k, v in profile.items()]
    table = "".join(f"<tr><td style='padding:4px 10px;color:#555'><b>{e(k)}</b></td><td style='padding:4px 10px'>{e(v)}</td></tr>"
                    for k, v in rows if v)
    who = {"ai": "AI", "agent": "Agent", "client": "Lead"}
    transcript = "".join(f"<p style='margin:2px 0'><b>{who.get(t.get('role'), t.get('role'))}:</b> {e(t.get('text'))}</p>"
                         for t in (call.transcript or []) if t.get("role") in who)
    rec = f"<p><a href='{e(call.recording_url)}'>Listen to the recording</a></p>" if call.recording_url else ""
    link = f"<p><a href='{e(lead_url)}'>Open the lead in the CRM</a></p>" if lead_url.startswith("http") else ""
    return f"""<div style="font-family:Arial,sans-serif;font-size:14px;color:#222">
<h2 style="margin:0 0 8px">AI call report</h2>
<p>{e(call.summary)}</p><table>{table}</table>{rec}{link}
<h3>Transcript</h3>{transcript or '<p>No conversation.</p>'}</div>"""


def share_call_report(call_id: int, tenant_id: Optional[int]) -> int:
    """Store the student profile (counsellor mode) and share the report. Returns recipients notified."""
    from database import AICall, ActivityLog, Lead, Notification, engine
    from sqlalchemy.orm.attributes import flag_modified
    from modules import notification_dispatcher as nd

    counsellor = counsellor_enabled(tenant_id)
    share = report_share_enabled(tenant_id)
    if not (counsellor or share):
        return 0
    with Session(engine) as session:
        call = session.get(AICall, call_id)
        if not call:
            return 0
        lead = session.get(Lead, call.lead_id) if call.lead_id else None
        profile: Dict[str, Any] = dict((call.context or {}).get("student_profile") or {})
        if counsellor and not profile:
            profile = extract_student_profile(call.transcript or [])
            if profile:
                call.context = {**(call.context or {}), "student_profile": profile}
                flag_modified(call, "context")
                if lead:
                    lines = "\n".join(f"{_label(k)}: {', '.join(map(str, v)) if isinstance(v, list) else v}"
                                      for k, v in profile.items())
                    lead.notes = ((lead.notes or "") + f"\n\n[AI counselling call #{call.id}]\n{lines}").strip()
                    session.add(lead)
                session.add(call)
                session.commit()
        if not share:
            return 0

        base = (os.getenv("FRONTEND_URL") or "").rstrip("/")
        path = f"/leads/{lead.id}" if lead else "/calls"
        lead_url = f"{base}{path}" if base else path
        recipients = _recipients(session, call, lead)
        title = f"AI call report: {call.entity_name or call.to_number} ({call.outcome or call.status})"
        short = (call.summary or "").strip()[:900]
        for u in recipients:
            session.add(Notification(tenant_id=tenant_id, user_id=u.id, title=title[:255],
                                     message=short or "AI call finished.", type="info", link=path))
        if lead:
            names = ", ".join(u.name or u.email or str(u.id) for u in recipients)
            session.add(ActivityLog(tenant_id=tenant_id, lead_id=lead.id, userId=call.started_by,
                                    action="AI call report shared", method="AI Voice Call",
                                    content=f"Call {call.id} report shared with: {names or 'nobody'}"[:2000]))
        session.commit()

        smtp = nd.get_tenant_smtp_config(session, tenant_id)
        emails = [u.email for u in recipients if u.email]
        body = _report_html(call, lead, profile, lead_url)

    if smtp and emails:
        from modules.email_sender import send_email_outlook
        for to in emails:
            try:
                send_email_outlook(to_email=to, subject=title, body=body, sender_email=smtp["sender"],
                                   sender_password=smtp["password"], smtp_server=smtp["host"],
                                   smtp_port=smtp["port"], from_name=smtp.get("from_name"))
            except Exception as exc:
                print(f"[student_counsellor] report email to {to} failed for call {call_id}: {exc}")
    elif emails:
        print(f"[student_counsellor] no SMTP configured for tenant {tenant_id}; in-app notifications only")
    return len(recipients)
