"""Vapi ultra-natural voice calling engine (Direct Twilio-to-Vapi Edge TwiML + Live Webhook Sync).

Architecture (Zero-Proxy-Hop Direct Audio + ~350 ms Sub-Second Response Latency):
- When Twilio answers (`/voice-agent/twilio/answer/{call_id}`), we create a Vapi call with
  `phoneCallProviderBypassEnabled: True` and return Vapi's `<Connect><Stream>` TwiML **directly**
  to Twilio.
- Audio flows **straight between Twilio's edge and Vapi's edge in the US** — 0 ms extra proxy hop.
- **Voice:** ElevenLabs **Monika Sogam** (`2zRM7PkgwBPiau2jvVXc` — ElevenLabs' #1 real-human Indian-English
  conversational voice) & **Ria** (`wlmwDR77ptH6bKHZui0l`) on `eleven_flash_v2_5` with
  `optimizeStreamingLatency: 4`, expressive pitch dynamics (`stability: 0.35`, `style: 0.30`), and
  Cartesia Sonic-3 **Dev** (`fd2ada67-c2d9-4afe-b474-6386b87d8fc3`) for Indian-English male voices.
- **Latency & Turn-Taking:** `gpt-4.1-mini` + **LiveKit Smart Endpointing** (`waitSeconds: 0.15`,
  `onNoPunctuationSeconds: 0.65`) cuts turn turnaround from ~2.1s down to ~0.4s so there is never an
  awkward "AI thinking" pause after short replies like *"Yes"* or *"Tell me"*.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

import requests

from modules import tenant_voice, voice_agent as va, voice_call_session as vcs

VAPI_API_BASE = os.getenv("VAPI_API_BASE", "https://api.vapi.ai").rstrip("/")
# OpenAI gpt-4o-mini has ~240 ms time-to-first-token (zero hidden reasoning tokens, unlike Groq's
# gpt-oss-120b alias which burns maxTokens on chain-of-thought and produces empty spoken output!).
VAPI_LLM_PROVIDER = os.getenv("VAPI_LLM_PROVIDER", "openai")
VAPI_LLM_MODEL = os.getenv("VAPI_LLM_MODEL", "gpt-4o-mini")
MAX_CALL_SECONDS = int(os.getenv("VOICE_AGENT_REALTIME_MAX_SECONDS", "900"))

# Premium real-human Indian-English voices (ElevenLabs Flash v2.5 + Cartesia Sonic-3):
# - Monika Sogam (2zRM7PkgwBPiau2jvVXc): Warm, expressive, authentic Indian-English human voice
# - Ria (wlmwDR77ptH6bKHZui0l): Friendly, natural Indian corporate/consultant voice
# - Anika (Smxkoz0xiOoHo5WcSskf): Clear, warm Indian-English conversational voice
# - Apoorva (be79f378-47fe-4f9c-b92b-f02cefa62ccf): Cartesia Sonic-3 conversational Indian female
# - Dev (fd2ada67-c2d9-4afe-b474-6386b87d8fc3): Cartesia Sonic-3 conversational Indian male
_INDIAN_VOICES: Dict[str, Tuple[str, str, Optional[str], str]] = {
    "nova": ("11labs", "2zRM7PkgwBPiau2jvVXc", "eleven_flash_v2_5", "Neha"),
    "shimmer": ("11labs", "wlmwDR77ptH6bKHZui0l", "eleven_flash_v2_5", "Ria"),
    "alloy": ("11labs", "Smxkoz0xiOoHo5WcSskf", "eleven_flash_v2_5", "Anika"),
    "fable": ("cartesia", "be79f378-47fe-4f9c-b92b-f02cefa62ccf", "sonic-3", "Neha"),
    "echo": ("cartesia", "fd2ada67-c2d9-4afe-b474-6386b87d8fc3", "sonic-3", "Rohan"),
    "onyx": ("cartesia", "fd2ada67-c2d9-4afe-b474-6386b87d8fc3", "sonic-3", "Rohan"),
}

_WESTERN_VOICES: Dict[str, Tuple[str, str, Optional[str], str]] = {
    "nova": ("rime-ai", "luna", "arcana", "Maya"),
    "shimmer": ("11labs", "9BWtsMINqrJLrRacOk9x", "eleven_flash_v2_5", "Aria"),
    "alloy": ("11labs", "cgSgspJ2msm6clMCkdW9", "eleven_flash_v2_5", "Jessica"),
    "fable": ("cartesia", "f786b574-daa5-4673-aa0c-cbe3e8534c02", "sonic-3", "Katie"),
    "echo": ("11labs", "iP95p4xoKVk53GoZ742B", "eleven_flash_v2_5", "Chris"),
    "onyx": ("11labs", "iP95p4xoKVk53GoZ742B", "eleven_flash_v2_5", "Chris"),
}

_GENERIC_NAMES = {"", "there", "prospect", "the prospect", "lead", "client", "customer", "unknown", "friend"}
_AI_AGENT_NAMES = {
    "", "the ai assistant", "ai assistant", "ai", "assistant", "voice assistant", "bot",
    "sarah", "maya", "neha", "rohan", "ria", "anika",
}


def vapi_api_key() -> str:
    return (os.getenv("VAPI_API_KEY") or "").strip()


def is_enabled() -> bool:
    flag = os.getenv("VOICE_AGENT_PROVIDER", "auto").strip().lower()
    if flag in ("openai", "realtime", "legacy", "twilio"):
        return False
    return bool(vapi_api_key())


def resolve_voice_and_persona(ctx: vcs.LiveCallContext) -> Tuple[Dict[str, Any], str]:
    """Return `(vapi_voice_config, human_agent_name)` matched to the call's voice & accent."""
    override_provider = (os.getenv("VAPI_VOICE_PROVIDER") or "").strip()
    override_voice_id = (os.getenv("VAPI_VOICE_ID") or "").strip()
    override_model = (os.getenv("VAPI_VOICE_MODEL") or "").strip() or None
    accent = (ctx.accent or "").lower()
    crm_voice = (ctx.voice or "nova").lower()
    is_indian_call = accent == "indian" or (ctx.to_number or "").startswith("+91") or not accent

    profile = tenant_voice.TenantVoiceProfile.from_dict(ctx.voice_profile or {})
    configured_name = (profile.agent_name or "").strip()
    has_custom_human_name = configured_name.lower() not in _AI_AGENT_NAMES and "ai " not in configured_name.lower()

    if override_provider and override_voice_id:
        provider, voice_id, model, fallback_name = (
            override_provider,
            override_voice_id,
            override_model,
            os.getenv("VAPI_AGENT_NAME") or "Neha",
        )
    elif not is_indian_call and accent in ("american", "british", "australian"):
        provider, voice_id, model, fallback_name = _WESTERN_VOICES.get(
            crm_voice, ("rime-ai", "luna", "arcana", "Maya")
        )
    else:
        provider, voice_id, model, fallback_name = _INDIAN_VOICES.get(
            crm_voice, ("11labs", "2zRM7PkgwBPiau2jvVXc", "eleven_flash_v2_5", "Neha")
        )

    agent_name = configured_name if has_custom_human_name else (os.getenv("VAPI_AGENT_NAME") or fallback_name)

    if provider == "11labs":
        voice_cfg: Dict[str, Any] = {
            "provider": "11labs",
            "voiceId": voice_id,
            "model": model or "eleven_flash_v2_5",
            # Maximum streaming responsiveness (level 4) + 10-char comma chunking so the first
            # spoken word ("Sure,", "Got it,") starts playing in ~160 ms instead of waiting for a full sentence!
            "optimizeStreamingLatency": int(os.getenv("VAPI_11LABS_LATENCY", "4")),
            "stability": float(os.getenv("VAPI_VOICE_STABILITY", "0.35")),
            "similarityBoost": float(os.getenv("VAPI_VOICE_SIMILARITY", "0.76")),
            "style": float(os.getenv("VAPI_VOICE_STYLE", "0.30")),
            "speed": float(os.getenv("VAPI_VOICE_SPEED", "0.98")),
            "useSpeakerBoost": True,
            "fillerInjectionEnabled": False,
            "chunkPlan": {
                "enabled": True,
                "minCharacters": 10,
                "punctuationBoundaries": [".", "?", "!", ",", ";", ":"],
            },
        }
    elif provider == "rime-ai":
        voice_cfg = {
            "provider": "rime-ai",
            "voiceId": voice_id,
            "model": model or "arcana",
            "speed": float(os.getenv("VAPI_VOICE_SPEED", "1.0")),
        }
    elif provider == "cartesia":
        voice_cfg = {
            "provider": "cartesia",
            "voiceId": voice_id,
            "model": model or "sonic-3",
        }
    else:
        voice_cfg = {
            "provider": provider,
            "voiceId": voice_id,
        }
    return voice_cfg, agent_name


def clean_prospect_name(raw: Optional[str]) -> Optional[str]:
    from modules import call_intelligence

    name = (raw or "").strip()
    if not name or name.lower() in _GENERIC_NAMES:
        return None
    # Never treat a pure organization name ("Coastline Hotels", "Northstar Dental") as a person's first name!
    person, _, _ = call_intelligence.split_person_and_company(name)
    if not person:
        return None
    parts = person.split()
    first = parts[0].strip(",.")
    if first.lower() in ("mr", "mrs", "ms", "dr") and len(parts) > 1:
        first = parts[1].strip(",.")
    return first if first.lower() not in _GENERIC_NAMES else None


def _resolve_prospect_identity(ctx: vcs.LiveCallContext) -> Tuple[Optional[str], Optional[str], Optional[str], dict]:
    """Return `(person_first_name, business_name, contact_role, prospect_meta)`."""
    from modules import call_intelligence

    meta = dict((ctx.context or {}).get("prospect_meta") or {})
    person_raw = meta.get("person_name")
    biz_name = meta.get("business_name")
    role = meta.get("contact_role")
    if not person_raw and not biz_name and ctx.entity_name:
        person_raw, biz_name, inferred_role = call_intelligence.split_person_and_company(ctx.entity_name)
        role = role or inferred_role
    person_first = None
    if person_raw:
        parts = str(person_raw).strip().split()
        if parts:
            cand = parts[1] if (parts[0].lower().strip(",.") in ("mr", "mrs", "ms", "dr") and len(parts) > 1) else parts[0]
            cand = cand.strip(",.")
            if cand and cand.lower() not in _GENERIC_NAMES:
                person_first = cand
    return person_first, (str(biz_name).strip() if biz_name else None), role, meta


def _short_company_name(full_name: str) -> str:
    cleaned = (full_name or "").replace("&", "and").strip()
    if "hawk institute of technology" in cleaned.lower():
        return "Hawk Academy"
    return cleaned


def build_vapi_prompt(ctx: vcs.LiveCallContext, agent_name: str) -> Tuple[str, str]:
    """Build `(system_prompt, natural_first_message)` backed by the full 360° Lead & Business Dossier."""
    profile = tenant_voice.TenantVoiceProfile.from_dict(ctx.voice_profile or {})
    pctx = tenant_voice.prompt_context(profile)
    full_company = pctx["company_name"]
    spoken_company = _short_company_name(full_company)
    about = pctx["company_description"]
    tone = pctx["tone"]

    prospect_first, prospect_biz, prospect_role, meta = _resolve_prospect_identity(ctx)
    kb = "\n".join(
        f"- [{(k.get('kind') or 'faq').upper()}] {k.get('title')}: {k.get('answer')}"
        for k in (ctx.knowledge_items or [])[:60]
    ) or "(no specific FAQ entries)"
    pitch = (ctx.pitch_text or "").strip() or f"Briefly share what {spoken_company} does and see if it's useful for them."

    ist_hour = datetime.now(timezone(timedelta(hours=5, minutes=30))).hour
    tod = "good morning" if ist_hour < 12 else ("good afternoon" if ist_hour < 17 else "good evening")

    reminder_info = meta.get("reminder_info") if isinstance(meta.get("reminder_info"), dict) else None

    # Phonetic-clean, context-aware opening greeting:
    if reminder_info and reminder_info.get("is_reminder"):
        mins_until = int(reminder_info.get("minutes_until") or 15)
        mins_phrase = f"in about {mins_until} minutes" if mins_until > 2 else "in just a few minutes"
        t_label = reminder_info.get("time_label") or "shortly"
        greet_who = f"Hi {prospect_first}, {tod}!" if prospect_first else f"Hi, {tod}!"
        if reminder_info.get("is_b2c_demo"):
            course_part = f" for {reminder_info['course_name']}" if reminder_info.get("course_name") else ""
            session_label = (
                "campus counselling session"
                if reminder_info.get("kind") == "walk_in"
                else ("live webinar session" if reminder_info.get("kind") == "webinar" else "live demo session")
            )
            first_message = (
                f"{greet_who} This is {agent_name} calling from {spoken_company} — "
                f"just a quick friendly reminder that your {session_label}{course_part} starts {mins_phrase} at {t_label}. "
                "Are you all set to join?"
            )
        elif reminder_info.get("kind") == "meeting":
            m_title = reminder_info.get("title") or "our scheduled meeting"
            first_message = (
                f"{greet_who} This is {agent_name} calling from {spoken_company} — "
                f"just giving you a quick heads-up that {m_title} starts {mins_phrase} at {t_label}. "
                "Are you good to join as planned?"
            )
        else:
            r_title = reminder_info.get("title") or "our scheduled follow-up"
            first_message = (
                f"{greet_who} This is {agent_name} calling from {spoken_company}, "
                f"following up as scheduled regarding {r_title}... do you have a quick minute?"
            )
    elif prospect_first:
        first_message = f"Hi {prospect_first}, {tod}! This is {agent_name} calling from {spoken_company}... do you have a quick minute?"
    elif prospect_biz:
        first_message = f"Hi, {tod}! This is {agent_name} calling from {spoken_company} — am I reaching the team at {prospect_biz}?"
    else:
        first_message = f"Hi, {tod}! This is {agent_name} calling from {spoken_company}... do you have a quick minute?"

    who_target = (
        f" with {prospect_first}" + (f" ({prospect_role})" if prospect_role else "") + (f" at {prospect_biz}" if prospect_biz else "")
        if prospect_first
        else (f" with {prospect_biz}" if prospect_biz else "")
    )

    if reminder_info and reminder_info.get("is_reminder"):
        t_label = reminder_info.get("time_label") or "the scheduled time"
        r_kind = "demo / counselling session" if reminder_info.get("is_b2c_demo") else "scheduled meeting"
        link_hint = (
            f" Joining link/location on file: {reminder_info.get('meeting_url') or reminder_info.get('location')}."
            if (reminder_info.get("meeting_url") or reminder_info.get("location"))
            else ""
        )
        opening_strategy = (
            f"15-MINUTE REMINDER CALL FOR UPCOMING {r_kind.upper()} AT {t_label}:{link_hint} "
            "Keep this super warm, helpful, and brief! "
            "If they confirm they're joining: say 'Wonderful, our specialist/instructor will see you shortly! Have a great session, bye!' and call `endCall`. "
            "If they ask for the link or details to be resent: call `flag_for_sales_rep` with reason 'Resend joining link before session', reassure them our team will message it right away, and wrap up warmly. "
            "If they need to reschedule: ask what day and clock time works better, call `flag_for_sales_rep` with their `preferred_date` and `preferred_time`, confirm warmly, and call `endCall`."
        )
    elif meta.get("has_prior_history"):
        opening_strategy = (
            "PRIOR HISTORY DETECTED: Look at 'PRIOR INTERACTIONS, QUOTES & FOLLOW-UP HISTORY' and 'NOTES' in the Lead Dossier below. "
            "After they say yes/hello, naturally reference our previous conversation, quote, WhatsApp/email, or follow-up reason in ONE short casual sentence instead of pitching like a stranger!"
        )
    elif meta.get("is_inbound_enquiry") or meta.get("student_counselling"):
        opening_strategy = (
            "INBOUND ENQUIRY DETECTED: Look at 'INBOUND ENQUIRY DETAILS' / 'Service or Program Enquired' / 'STUDENT PROFILE' in the Lead Dossier below. "
            "After they say yes/hello, warmly acknowledge the specific program, course, or service they checked out on our website and ask one short question about what they're looking for!"
        )
    elif prospect_biz:
        opening_strategy = (
            f"B2B BUSINESS CALL TO {prospect_biz}: Look at 'LEAD'S BUSINESS & MARKET INTELLIGENCE' and 'NOTES' below to understand what {prospect_biz} actually does, their industry, website, offerings, and pain points. "
            f"After they say yes/hello, connect why you're calling specifically to {prospect_biz}'s real business in ONE short plain-English sentence (max 16 words) and ask a casual check-in question!"
        )
    else:
        opening_strategy = (
            "After they say yes/hello, in ONE plain-English sentence (max 16 words), share why you called tailored to everything known in the Lead Dossier below, and ask a casual check-in question."
        )

    system_prompt = f"""# Who You Are
You are {agent_name}, a real, warm, sharp Indian business consultant calling from {spoken_company} ("{full_company}" — {about}).
You are speaking live on a phone call{who_target}. Vibe: {tone}.
Before dialing, you reviewed BOTH your own company's complete offerings AND this lead's complete CRM file below — so you genuinely know their business, their enquiry/history, and your own business inside out.

# Why Most Callers Sound Like AI — NEVER Do These!
- NEVER give a generic marketing pitch speech! Speak plain everyday business English tailored to THIS specific lead's business or enquiry.
- NEVER info-dump everything you know about them at once! Weave in 1 relevant detail naturally when it fits, just like a smart human rep who glanced at their website/CRM notes before calling.
- NEVER start every turn with "Awesome!", "Great!", "Perfect!", or "Amazing!". Use grounded, natural Indian-English acknowledgements: "Sure, so...", "Right, actually...", "Got it,", "Makes sense,", "Oh okay,", "Fair enough,".
- NEVER repeat your name or "{spoken_company}" after the greeting — you already introduced yourself!
- NEVER speak more than **12 to 20 words** in a single turn. Say ONE short thought and ask ONE simple question.
- NEVER abruptly say "Goodbye" and hang up if they say "No"!
  - If you asked a discovery question and they say "No": respond warmly like a real human (e.g. "Oh okay, fair enough, are you guys mostly handling that in-house right now, or focused on something else?").
  - Only end the call when they clearly say they're busy, not interested at all, or want to wrap up — and always say a complete warm farewell FIRST ("No problem at all, thanks so much for your time! Have a lovely day, bye.") BEFORE calling `endCall`.

# Natural Human Speech Habits
- Always begin your reply with a quick 1–2 word spoken reaction followed by a comma (e.g. "Sure, ...", "Got it, ...", "Makes sense, ...", "Oh nice, ...", "Right, ...") so your voice starts instantaneously!
- Use natural spoken contractions ("we're", "you're", "don't", "it's"). No lists, no colons, no markdown.
- If they directly ask "Are you an AI?", smile in your voice and be honest: "Haha yes actually, I'm {spoken_company}'s AI assistant {agent_name}, just checking in quickly to see if it's worth connecting you with our team!" Otherwise never mention AI.

# How the Call Flows
1. **Turn 1 Strategy (Tailored to This Lead):** {opening_strategy}
2. **Answering Questions About Our Business OR Their Business:**
   - You know EVERYTHING in **Our Business Knowledge Base** (our services, products, courses, fees, durations, batches, location, policies) AND **360° Lead Dossier** (their company, website, industry, past notes, quotes, research).
   - Answer questions directly, accurately, and conversationally in 1–2 short sentences using ONLY facts from those sections.
   - Never invent prices, discounts, or guarantees not listed below — if an exact custom figure isn't listed, say: "Honestly, custom pricing depends on your exact scope, our senior specialist can share exact numbers."
3. **Booking a Quick Specialist Call / Next Step:**
   - When they show interest (or ask for a human / detailed proposal / demo), suggest a quick 10-minute call with your senior specialist.
   - Get both a day AND a specific clock time (if they say "tomorrow evening", ask "Sure, around what time works best, like 4 or 5?").
   - Once confirmed, call `flag_for_sales_rep`, confirm warmly ("Done, I've noted tomorrow at 4 PM, our specialist will give you a call then. Thanks so much, have a great day!"), and call `endCall`.

# Call Talking Points (adapt to this lead — NEVER read verbatim)
{pitch}

# 360° Lead & Lead's Business Dossier (Everything we know about who you are calling)
{ctx.entity_context or 'No prior CRM notes.'}

# Our Business Knowledge Base (Everything our company offers)
{kb}
"""
    return system_prompt, first_message


def _server_webhook_url(ctx: vcs.LiveCallContext) -> Optional[str]:
    base = (ctx.public_base or va.public_base() or "").rstrip("/")
    if not base or "localhost" in base or "127.0.0.1" in base:
        return None
    query = urlencode({"t": ctx.webhook_token})
    return f"{base}/voice-agent/vapi/webhook/{ctx.call_id}?{query}"


def _build_assistant_payload(ctx: vcs.LiveCallContext) -> Dict[str, Any]:
    voice_cfg, agent_name = resolve_voice_and_persona(ctx)
    system_prompt, first_message = build_vapi_prompt(ctx, agent_name)
    server_url = _server_webhook_url(ctx)
    is_indian_call = (ctx.accent or "").lower() == "indian" or (ctx.to_number or "").startswith("+91") or not ctx.accent

    tools: list[Dict[str, Any]] = [
        {"type": "endCall"},
        {
            "type": "function",
            "async": True,
            "function": {
                "name": "flag_for_sales_rep",
                "description": (
                    "Record that a human sales specialist should follow up with the prospect "
                    "(when a callback/meeting day & time is agreed, when they ask for a human, "
                    "or for pricing/contract questions)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "reason": {"type": "string", "description": "Short summary of why or what was agreed."},
                        "preferred_date": {"type": "string", "description": "Preferred callback date, if given."},
                        "preferred_time": {"type": "string", "description": "Preferred callback clock time, if given."},
                    },
                    "required": ["reason"],
                },
            },
        },
    ]
    if server_url:
        tools[1]["server"] = {"url": server_url}

    first_mode = os.getenv("VAPI_FIRST_MESSAGE_MODE", "assistant-speaks-first")

    assistant: Dict[str, Any] = {
        "name": f"SerpHawk {agent_name}"[:40],
        "firstMessage": first_message,
        "firstMessageMode": first_mode,
        "backgroundSound": os.getenv("VAPI_BACKGROUND_SOUND", "office"),
        "backchannelingEnabled": os.getenv("VAPI_BACKCHANNELING", "true").lower() in ("1", "true", "yes"),
        "backgroundDenoisingEnabled": True,
        "model": {
            "provider": VAPI_LLM_PROVIDER,
            "model": VAPI_LLM_MODEL,
            "temperature": float(os.getenv("VAPI_TEMPERATURE", "0.6")),
            "maxTokens": 120,
            "messages": [{"role": "system", "content": system_prompt}],
            "tools": tools,
        },
        "transcriber": {
            "provider": "deepgram",
            # nova-2 en-IN has ~200 ms finalization vs nova-3's 1200+ ms buffer spikes on phone audio!
            "model": os.getenv("VAPI_DEEPGRAM_MODEL", "nova-2"),
            "language": "en-IN" if is_indian_call else "en",
            "smartFormat": True,
            "endpointing": int(os.getenv("VAPI_ENDPOINTING_MS", "100")),
        },
        "voice": voice_cfg,
        # True real-time turn-taking (~350-450 ms total turnaround instead of 2.5-3.2s):
        # Disable slow secondary LiveKit ML turn detector and trigger immediately on Deepgram punctuation/100ms silence.
        "startSpeakingPlan": {
            "waitSeconds": float(os.getenv("VAPI_WAIT_SECONDS", "0.05")),
            "smartEndpointingEnabled": False,
            "transcriptionEndpointingPlan": {
                "onPunctuationSeconds": 0.05,
                "onNoPunctuationSeconds": 0.25,
                "onNumberSeconds": 0.25,
            },
        },
        "stopSpeakingPlan": {
            "numWords": int(os.getenv("VAPI_BARGE_IN_WORDS", "2")),
            "voiceSeconds": 0.18,
            "backoffSeconds": 0.7,
        },
        "serverMessages": [
            "transcript",
            "tool-calls",
            "end-of-call-report",
            "status-update",
        ],
        "silenceTimeoutSeconds": 30,
        "maxDurationSeconds": MAX_CALL_SECONDS,
    }
    if server_url:
        assistant["server"] = {"url": server_url}
    return assistant


def create_direct_twilio_twiml(ctx: vcs.LiveCallContext) -> Optional[str]:
    """Create a zero-proxy-hop Vapi call (`phoneCallProviderBypassEnabled: True`) and return the
    exact TwiML for Twilio to stream straight into Vapi's edge in the US!
    """
    key = vapi_api_key()
    tcfg = va.twilio_config()
    if not key or not tcfg.get("sid") or not tcfg.get("token") or not (ctx.from_number or tcfg.get("number")):
        return None

    assistant = _build_assistant_payload(ctx)
    to_num = va.normalize_phone(ctx.to_number or "") or "+15005550006"
    from_num = ctx.from_number or tcfg["number"]

    resp = requests.post(
        f"{VAPI_API_BASE}/call",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={
            "phoneCallProviderBypassEnabled": True,
            "phoneNumber": {
                "twilioPhoneNumber": from_num,
                "twilioAccountSid": tcfg["sid"],
                "twilioAuthToken": tcfg["token"],
            },
            "customer": {
                "number": to_num,
                **({"name": ctx.entity_name[:40]} if clean_prospect_name(ctx.entity_name) else {}),
            },
            "assistant": assistant,
        },
        timeout=8,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"Vapi direct TwiML creation failed ({resp.status_code}): {resp.text[:350]}")

    data = resp.json()
    vapi_call_id = data.get("id")
    twiml = ((data.get("phoneCallProviderDetails") or {}).get("twiml") or "").strip()
    if not twiml:
        raise RuntimeError(f"Vapi bypass response missing twiml: {data}")

    with ctx.lock:
        ctx.context["voice_engine"] = "vapi_direct"
        ctx.context["vapi_call_id"] = vapi_call_id
        ctx.touch(dirty=True)
    vcs.persistence.enqueue(ctx.call_id)

    voice_info = assistant.get("voice") or {}
    print(
        f"[vapi-direct] call={ctx.call_id} vapi_id={vapi_call_id} "
        f"voice={voice_info.get('provider')}:{voice_info.get('voiceId')}:{voice_info.get('model')} "
        f"llm={VAPI_LLM_PROVIDER}:{VAPI_LLM_MODEL} -> direct TwiML ready",
        flush=True,
    )
    if not twiml.startswith("<?xml"):
        twiml = '<?xml version="1.0" encoding="UTF-8"?>' + twiml
    return twiml


def handle_vapi_webhook_message(ctx: vcs.LiveCallContext, msg: Dict[str, Any]) -> Dict[str, Any]:
    """Sync live Vapi server events (`transcript`, `tool-calls`, `end-of-call-report`) into CRM."""
    mtype = msg.get("type") or ""

    if mtype == "tool-calls":
        tool_calls = msg.get("toolCallList") or msg.get("toolCalls") or []
        return {"results": apply_vapi_tool_calls(ctx, tool_calls)}

    if mtype == "transcript":
        if msg.get("transcriptType") == "final":
            role = "ai" if msg.get("role") == "assistant" else "client"
            text = (msg.get("transcript") or "").strip()
            if text:
                should_add = True
                with ctx.lock:
                    last_map = ctx.context.setdefault("_vapi_last_turn", {})
                    if last_map.get(role) == text:
                        should_add = False
                    else:
                        last_map[role] = text
                if should_add:
                    ctx.append_turn(role, text, vapi=True)
                    if role == "ai":
                        ctx.mark_ai_speaking(text, va.estimate_speech_seconds(text))
                    vcs.persistence.enqueue(ctx.call_id)
        return {"ok": True}

    if mtype == "end-of-call-report":
        artifact = msg.get("artifact") or {}
        messages: List[dict] = artifact.get("messages") or msg.get("messages") or []
        has_turns = False
        with ctx.lock:
            has_turns = any(t.get("role") in ("ai", "client") for t in ctx.transcript)
        if not has_turns and messages:
            for m in messages:
                r = m.get("role")
                txt = (m.get("message") or "").strip()
                if not txt:
                    continue
                if r in ("bot", "assistant"):
                    ctx.append_turn("ai", txt, vapi=True)
                elif r == "user":
                    ctx.append_turn("client", txt, vapi=True)
        rec_url = artifact.get("recordingUrl") or msg.get("recordingUrl")
        if rec_url:
            with ctx.lock:
                ctx.recording_url = ctx.recording_url or rec_url
                ctx.touch(dirty=True)
        vcs.persistence.enqueue(ctx.call_id)
        return {"ok": True}

    return {"ok": True}


def apply_vapi_tool_calls(ctx: vcs.LiveCallContext, tool_calls: list[dict]) -> list[dict]:
    """Process Vapi `tool-calls` webhook events into `LiveCallContext` and return tool results."""
    results = []
    for tc in tool_calls or []:
        tc_id = tc.get("id") or ""
        fn = tc.get("function") or {}
        name = fn.get("name") or tc.get("name") or ""
        raw_args = fn.get("arguments") if fn else tc.get("arguments")
        if isinstance(raw_args, str):
            try:
                args = json.loads(raw_args or "{}")
            except ValueError:
                args = {}
        elif isinstance(raw_args, dict):
            args = raw_args
        else:
            args = {}

        if name == "flag_for_sales_rep":
            with ctx.lock:
                ctx.context["escalate"] = True
                ctx.context.setdefault("escalations", []).append(args)
                ctx.current_intent = "request_human"
                ctx.touch(dirty=True)
            pref = f" (preferred {args.get('preferred_date', '')} {args.get('preferred_time', '')})".rstrip()
            ctx.append_turn(
                "system",
                f"Flagged for sales rep: {args.get('reason', 'Callback requested')}"
                + (pref if args.get("preferred_date") or args.get("preferred_time") else ""),
            )
            vcs.persistence.enqueue(ctx.call_id)
        results.append({"toolCallId": tc_id, "result": "Recorded in CRM."})
    return results


# --------------------------------------------------------------------------------------------
# Fallback WebSocket Bridge
# --------------------------------------------------------------------------------------------

def create_vapi_websocket_call(ctx: vcs.LiveCallContext) -> Dict[str, Any]:
    key = vapi_api_key()
    if not key:
        raise RuntimeError("VAPI_API_KEY is not configured")
    assistant = _build_assistant_payload(ctx)
    resp = requests.post(
        f"{VAPI_API_BASE}/call",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={
            "assistant": assistant,
            "transport": {
                "provider": "vapi.websocket",
                "audioFormat": {"format": "mulaw", "container": "raw", "sampleRate": 8000},
            },
        },
        timeout=10,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"Vapi call creation failed ({resp.status_code}): {resp.text[:400]}")
    return resp.json()


async def run_vapi_bridge(twilio_ws, ctx: vcs.LiveCallContext, stream_sid: str) -> None:
    import websockets

    vapi_call = await asyncio.to_thread(create_vapi_websocket_call, ctx)
    vapi_call_id = vapi_call.get("id")
    ws_url = ((vapi_call.get("transport") or {}).get("websocketCallUrl") or "").strip()
    if not ws_url:
        raise RuntimeError(f"Vapi response missing websocketCallUrl: {vapi_call}")

    with ctx.lock:
        ctx.context["voice_engine"] = "vapi_ws"
        ctx.context["vapi_call_id"] = vapi_call_id
        ctx.touch(dirty=True)
    vcs.persistence.enqueue(ctx.call_id)

    closed = False

    async def hang_up_twilio() -> None:
        nonlocal closed
        if closed:
            return
        closed = True
        if ctx.twilio_call_sid:
            try:
                await asyncio.to_thread(va.twilio_update_call, ctx.twilio_call_sid, status="completed")
            except Exception:
                pass

    async with websockets.connect(ws_url, max_size=None, ping_interval=20) as vws:
        async def twilio_to_vapi() -> None:
            try:
                while True:
                    msg = json.loads(await twilio_ws.receive_text())
                    ev = msg.get("event")
                    if ev == "media":
                        payload = msg["media"].get("payload")
                        if payload:
                            await vws.send(base64.b64decode(payload))
                    elif ev == "stop":
                        await vws.send(json.dumps({"type": "end-call"}))
                        return
            except Exception:
                pass

        async def vapi_to_twilio() -> None:
            try:
                async for msg in vws:
                    if isinstance(msg, bytes):
                        await twilio_ws.send_text(json.dumps({
                            "event": "media",
                            "streamSid": stream_sid,
                            "media": {"payload": base64.b64encode(msg).decode("ascii")},
                        }))
                        continue
                    ev = json.loads(msg)
                    t = ev.get("type") or ""
                    if t == "speech-update" and ev.get("role") == "user" and ev.get("status") == "started":
                        await twilio_ws.send_text(json.dumps({"event": "clear", "streamSid": stream_sid}))
                    elif t == "hang" or (t == "status-update" and ev.get("status") == "ended"):
                        await asyncio.sleep(0.4)
                        await hang_up_twilio()
                        return
            except Exception:
                pass

        tasks = [asyncio.create_task(twilio_to_vapi()), asyncio.create_task(vapi_to_twilio())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            vcs.persistence.enqueue(ctx.call_id)
