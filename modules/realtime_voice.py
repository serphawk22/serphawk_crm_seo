"""Real-time, speech-to-speech AI calling (Twilio Media Streams <-> OpenAI Realtime API).

Instead of the turn-based <Gather> -> STT -> LLM -> TTS -> <Play> loop, the caller's raw audio is
streamed over a WebSocket straight into OpenAI's Realtime model and its spoken audio is streamed
straight back. This gives ~300 ms replies, natural barge-in (the caller can interrupt at any
moment), back-channel sounds and a voice whose tone follows the conversation.

Enabled with ``VOICE_AGENT_REALTIME=true`` (default). The legacy <Gather> pipeline is still used
when it is disabled or for voicemail.

Transcript turns are written into the same in-memory ``LiveCallContext`` the legacy flow uses, so
persistence, summarisation, follow-ups and the live UI keep working unchanged.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import time
from typing import Optional
from xml.sax.saxutils import quoteattr

from modules import tenant_voice, voice_agent as va, voice_call_session as vcs

REALTIME_ENABLED = os.getenv("VOICE_AGENT_REALTIME", "true").lower() in ("1", "true", "yes", "on")
REALTIME_MODEL = os.getenv("VOICE_AGENT_REALTIME_MODEL", "gpt-realtime")
REALTIME_URL = os.getenv("VOICE_AGENT_REALTIME_URL", "wss://api.openai.com/v1/realtime")
TRANSCRIBE_MODEL = os.getenv("VOICE_AGENT_REALTIME_TRANSCRIBE_MODEL", "gpt-4o-mini-transcribe")
# semantic_vad waits for the caller to actually finish a thought (not just a breath) before replying.
VAD_TYPE = os.getenv("VOICE_AGENT_REALTIME_VAD", "semantic_vad")
VAD_EAGERNESS = os.getenv("VOICE_AGENT_REALTIME_EAGERNESS", "auto")
MAX_CALL_SECONDS = int(os.getenv("VOICE_AGENT_REALTIME_MAX_SECONDS", "900"))

# The legacy TTS voices -> the most natural Realtime voice of the same character.
_VOICE_MAP = {
    "nova": "marin", "shimmer": "shimmer", "alloy": "alloy", "echo": "echo",
    "fable": "ballad", "onyx": "cedar", "coral": "coral", "sage": "sage",
    "ash": "ash", "verse": "verse", "marin": "marin", "cedar": "cedar", "ballad": "ballad",
}


def realtime_voice(voice: Optional[str]) -> str:
    override = os.getenv("VOICE_AGENT_REALTIME_VOICE")
    if override:
        return override
    return _VOICE_MAP.get((voice or "nova").lower(), "marin")


def stream_twiml(ctx: vcs.LiveCallContext) -> str:
    """TwiML that connects the answered call to our WebSocket bridge.

    Twilio strips query strings from <Stream> URLs, so the call token travels as a <Parameter>.
    """
    base = ctx.public_base or va.public_base()
    ws_base = base.replace("https://", "wss://", 1).replace("http://", "ws://", 1)
    url = f"{ws_base}/voice-agent/twilio/stream/{ctx.call_id}"
    return (
        '<?xml version="1.0" encoding="UTF-8"?><Response><Connect>'
        f'<Stream url={quoteattr(url)}>'
        f'<Parameter name="token" value={quoteattr(ctx.webhook_token)}/>'
        "</Stream></Connect></Response>"
    )


# --------------------------------------------------------------------------------------------
# Prompt
# --------------------------------------------------------------------------------------------

def build_instructions(ctx: vcs.LiveCallContext) -> str:
    from modules import vapi_voice
    _, agent_name = vapi_voice.resolve_voice_and_persona(ctx)
    system_prompt, first_message = vapi_voice.build_vapi_prompt(ctx, agent_name)
    # Reuse the exact same rich 360° Lead & Business Dossier prompt, swapping `endCall` tool name to `end_call`.
    return (
        system_prompt.replace("`endCall`", "`end_call`")
        + f"\n# Opening Line When Prospect Picks Up\nStart with: \"{first_message}\"\n"
    )


TOOLS = [
    {
        "type": "function",
        "name": "end_call",
        "description": "Hang up the call. Only call this AFTER you have already said goodbye out loud.",
        "parameters": {
            "type": "object",
            "properties": {"reason": {"type": "string", "description": "Why the call is ending."}},
            "required": ["reason"],
        },
    },
    {
        "type": "function",
        "name": "flag_for_sales_rep",
        "description": "Flag that a human sales representative must follow up (human requested, sensitive matter, "
                       "or a meeting/callback was agreed).",
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string"},
                "preferred_date": {"type": "string", "description": "Date the client chose, if any."},
                "preferred_time": {"type": "string", "description": "Time the client chose, if any."},
            },
            "required": ["reason"],
        },
    },
]


# --------------------------------------------------------------------------------------------
# Bridge
# --------------------------------------------------------------------------------------------

async def run_bridge(twilio_ws, ctx_loader) -> None:
    """Pump audio both ways between an accepted Twilio Media Stream and Vapi (preferred) or OpenAI Realtime.

    ``ctx_loader(call_id, token)`` returns the validated ``LiveCallContext`` or None.
    """
    import websockets
    from modules import vapi_voice
    from modules.llm_engine import get_openai_client

    # Wait for Twilio's "start" event to learn the stream SID and the call token.
    stream_sid = None
    ctx: Optional[vcs.LiveCallContext] = None
    while stream_sid is None:
        msg = json.loads(await twilio_ws.receive_text())
        if msg.get("event") == "start":
            start = msg["start"]
            stream_sid = start["streamSid"]
            params = start.get("customParameters") or {}
            call_id = int(twilio_ws.path_params["call_id"])
            ctx = await asyncio.to_thread(ctx_loader, call_id, params.get("token"))
            if ctx is None:
                await twilio_ws.close()
                return
            with ctx.lock:
                ctx.twilio_call_sid = ctx.twilio_call_sid or start.get("callSid")
        elif msg.get("event") == "stop":
            return

    # Prefer Vapi + ElevenLabs Turbo v2.5 + Deepgram Nova-3 when VAPI_API_KEY is configured;
    # seamlessly fall back to OpenAI Realtime if Vapi is disabled or temporarily unavailable.
    if vapi_voice.is_enabled():
        try:
            await vapi_voice.run_vapi_bridge(twilio_ws, ctx, stream_sid)
            return
        except Exception as vapi_err:
            print(f"[vapi] call={ctx.call_id} failed ({vapi_err}); falling back to OpenAI Realtime", flush=True)

    api_key = getattr(get_openai_client(), "api_key", None) or os.getenv("OPENAI_API_KEY")
    url = f"{REALTIME_URL}?model={REALTIME_MODEL}"
    headers = {"Authorization": f"Bearer {api_key}"}

    print(f"[realtime] call={ctx.call_id} stream={stream_sid} connecting to {REALTIME_MODEL}", flush=True)
    async with websockets.connect(url, additional_headers=headers, max_size=None) as oai:
        await oai.send(json.dumps({
            "type": "session.update",
            "session": {
                "type": "realtime",
                "model": REALTIME_MODEL,
                "output_modalities": ["audio"],
                "instructions": build_instructions(ctx),
                "audio": {
                    "input": {
                        "format": {"type": "audio/pcmu"},
                        "noise_reduction": {"type": "near_field"},
                        "transcription": {"model": TRANSCRIBE_MODEL, "language": "en"},
                        "turn_detection": (
                            {"type": "semantic_vad", "eagerness": VAD_EAGERNESS,
                             "create_response": True, "interrupt_response": True}
                            if VAD_TYPE == "semantic_vad" else
                            {"type": "server_vad", "threshold": 0.5, "prefix_padding_ms": 300,
                             "silence_duration_ms": 450, "create_response": True, "interrupt_response": True}
                        ),
                    },
                    "output": {"format": {"type": "audio/pcmu"}, "voice": realtime_voice(ctx.voice)},
                },
                "tools": TOOLS,
                "tool_choice": "auto",
            },
        }))
        # The AI speaks first, like a real outbound caller.
        await oai.send(json.dumps({
            "type": "response.create",
            "response": {"instructions": "The prospect just picked up. Give your short, warm opening and ask if it's an okay time. Then stop and listen."},
        }))

        state = {
            "media_ts": 0,            # latest Twilio media timestamp (ms)
            "item_id": None,          # assistant item currently being spoken
            "item_start_ts": None,    # media_ts when its first audio chunk went out
            "marks": [],
            "hangup_after_audio": False,
            "closed": False,
        }
        started = time.monotonic()

        async def hang_up() -> None:
            if state["closed"]:
                return
            state["closed"] = True
            sid = ctx.twilio_call_sid
            if sid:
                try:
                    await asyncio.to_thread(va.twilio_update_call, sid, status="completed")
                except Exception as e:
                    print(f"[realtime] call={ctx.call_id} hangup failed: {e}", flush=True)

        async def twilio_to_openai() -> None:
            try:
                while True:
                    msg = json.loads(await twilio_ws.receive_text())
                    ev = msg.get("event")
                    if ev == "media":
                        state["media_ts"] = int(msg["media"].get("timestamp") or 0)
                        await oai.send(json.dumps({"type": "input_audio_buffer.append",
                                                   "audio": msg["media"]["payload"]}))
                    elif ev == "mark":
                        if state["marks"]:
                            state["marks"].pop(0)
                        if state["hangup_after_audio"] and not state["marks"]:
                            await asyncio.sleep(0.4)
                            await hang_up()
                            return
                    elif ev == "stop":
                        return
                    if time.monotonic() - started > MAX_CALL_SECONDS:
                        await hang_up()
                        return
            except Exception:
                return

        async def interrupt() -> None:
            """Caller started talking over the AI: cut playback and tell the model what was heard."""
            if state["item_id"] and state["item_start_ts"] is not None and state["marks"]:
                played = max(0, state["media_ts"] - state["item_start_ts"])
                await oai.send(json.dumps({"type": "conversation.item.truncate", "item_id": state["item_id"],
                                           "content_index": 0, "audio_end_ms": played}))
                with ctx.lock:
                    for turn in reversed(ctx.transcript):
                        if turn.get("role") == "ai":
                            turn["interrupted"] = True
                            break
            await twilio_ws.send_text(json.dumps({"event": "clear", "streamSid": stream_sid}))
            state["marks"].clear()
            state["item_id"] = None
            state["item_start_ts"] = None

        async def handle_tool(name: str, call_id: str, raw_args: str) -> None:
            try:
                args = json.loads(raw_args or "{}")
            except ValueError:
                args = {}
            output = {"ok": True}
            if name == "flag_for_sales_rep":
                with ctx.lock:
                    ctx.context["escalate"] = True
                    ctx.context.setdefault("escalations", []).append(args)
                    ctx.current_intent = "request_human"
                    ctx.touch(dirty=True)
                ctx.append_turn("system", f"Flagged for sales rep: {args.get('reason', '')}"
                                + (f" (preferred {args.get('preferred_date', '')} {args.get('preferred_time', '')})"
                                   if args.get("preferred_date") or args.get("preferred_time") else ""))
                vcs.persistence.enqueue(ctx.call_id)
            elif name == "end_call":
                ctx.append_turn("system", f"AI ended the call: {args.get('reason', '')}")
                vcs.persistence.enqueue(ctx.call_id)
                state["hangup_after_audio"] = True
                if not state["marks"]:
                    await asyncio.sleep(1.0)
                    await hang_up()
                return  # no follow-up response needed
            await oai.send(json.dumps({"type": "conversation.item.create", "item": {
                "type": "function_call_output", "call_id": call_id, "output": json.dumps(output)}}))
            await oai.send(json.dumps({"type": "response.create"}))

        async def openai_to_twilio() -> None:
            async for raw in oai:
                ev = json.loads(raw)
                t = ev.get("type", "")
                if t in ("response.output_audio.delta", "response.audio.delta"):
                    if state["item_id"] != ev.get("item_id"):
                        state["item_id"] = ev.get("item_id")
                        state["item_start_ts"] = state["media_ts"]
                    await twilio_ws.send_text(json.dumps({
                        "event": "media", "streamSid": stream_sid, "media": {"payload": ev["delta"]}}))
                    mark = f"m{time.monotonic_ns()}"
                    state["marks"].append(mark)
                    await twilio_ws.send_text(json.dumps({"event": "mark", "streamSid": stream_sid,
                                                          "mark": {"name": mark}}))
                elif t == "input_audio_buffer.speech_started":
                    await interrupt()
                elif t in ("response.output_audio_transcript.done", "response.audio_transcript.done"):
                    text = (ev.get("transcript") or "").strip()
                    if text:
                        ctx.append_turn("ai", text, realtime=True)
                        ctx.mark_ai_speaking(text, va.estimate_speech_seconds(text))
                        vcs.persistence.enqueue(ctx.call_id)
                elif t == "conversation.item.input_audio_transcription.completed":
                    text = (ev.get("transcript") or "").strip()
                    if text:
                        ctx.append_turn("client", text, realtime=True)
                        with ctx.lock:
                            ctx.context["silence_count"] = 0
                        vcs.persistence.enqueue(ctx.call_id)
                elif t == "response.function_call_arguments.done":
                    await handle_tool(ev.get("name"), ev.get("call_id"), ev.get("arguments"))
                elif t == "error":
                    print(f"[realtime] call={ctx.call_id} openai error: {ev.get('error')}", flush=True)

        tasks = [asyncio.create_task(twilio_to_openai()), asyncio.create_task(openai_to_twilio())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            vcs.persistence.enqueue(ctx.call_id)
            print(f"[realtime] call={ctx.call_id} bridge closed after {time.monotonic() - started:.1f}s", flush=True)
