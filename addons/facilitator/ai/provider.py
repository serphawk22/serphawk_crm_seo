"""
The only place that talks to a model vendor (TS ai-provider.ts). Model names come from env only
(FAC_OPENAI_SUMMARY_MODEL / FAC_OPENAI_TRANSCRIBE_MODEL); nothing here logs prompt, notes or transcript
content. ``FAC_AI_FAKE=true`` (always in tests) swaps in a deterministic fake, so development and tests never
make paid calls.

Interface:
  summarize(system, user) -> SummaryResult(output: MeetingSummary dict, usage, model)
  transcribe(path, filename, prompt=None, keywords=None) -> TranscriptionResult(text, language)
"""
from dataclasses import dataclass
from datetime import date, timedelta
import re
from typing import List, Optional

from .. import config


class AiNotConfiguredError(RuntimeError):
    def __init__(self):
        super().__init__("AI is not configured on this server (OPENAI_API_KEY / FAC_OPENAI_SUMMARY_MODEL)")


@dataclass
class AiUsage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class SummaryResult:
    output: dict
    usage: AiUsage
    model: str


@dataclass
class TranscriptionResult:
    text: str
    language: Optional[str] = None


class AiProvider:
    configured: bool = False
    summary_model: Optional[str] = None
    transcribe_model: str = ""

    def summarize(self, system: str, user: str) -> SummaryResult:  # pragma: no cover - interface
        raise NotImplementedError

    def transcribe(self, path: str, filename: str, prompt: Optional[str] = None,
                   keywords: Optional[List[str]] = None) -> TranscriptionResult:  # pragma: no cover
        raise NotImplementedError


class FakeAiProvider(AiProvider):
    """Deterministic stand-in for OpenAI (TS fake-ai.provider.ts), no network. The summary is derived from the
    prompt: the first listed participant owns an action item due a week after the meeting date."""

    summary_model = "fake-summary-model"
    transcribe_model = "fake-transcribe-model"

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self.configured = True
        self.summarize_calls: List[dict] = []          # {"system", "user"}
        self.transcribe_calls: List[dict] = []         # {"filename", "prompt", "keywords"}
        self.fail_next = False                         # True or an Exception: the next call raises
        self.next_summary: Optional[dict] = None       # fields replacing the next summary's output
        self.transcript_text: Optional[str] = None     # text of every transcribe call ('' = silence)

    @property
    def calls(self) -> list:
        return [("summarize", len(c["system"]), len(c["user"])) for c in self.summarize_calls] + \
               [("transcribe", c["filename"]) for c in self.transcribe_calls]

    def _maybe_fail(self):
        if self.fail_next:
            exc, self.fail_next = self.fail_next, False
            raise exc if isinstance(exc, BaseException) else RuntimeError("upstream 500 (fake)")

    def summarize(self, system: str, user: str) -> SummaryResult:
        self.summarize_calls.append({"system": system, "user": user})
        self._maybe_fail()
        first = re.search(r"Participants:\n- ([^(]+) \(", user)
        first_person = first.group(1).strip() if first else None
        md = re.search(r"Meeting date: (\d{4}-\d{2}-\d{2})", user)
        meeting_date = md.group(1) if md else "2026-01-01"
        merged = "PARTIAL SUMMARIES" in user
        due = (date.fromisoformat(meeting_date) + timedelta(days=7)).isoformat()
        override, self.next_summary = (self.next_summary or {}), None
        output = {
            "summary": "Merged summary of a long meeting." if merged else "The team reviewed pricing and agreed on a pilot.",
            "keyDiscussionPoints": ["Pricing tiers", "Pilot scope"],
            "decisions": [{"text": "Run a 30-day pilot"}],
            "actionItems": [
                {"title": "Send revised pricing", "description": None, "ownerName": first_person, "dueDate": due,
                 "dueDateText": "next week", "priority": "HIGH", "evidence": "I will send the pricing next week"},
                {"title": "Book a follow-up call", "description": None, "ownerName": "Somebody Unknown",
                 "dueDate": None, "dueDateText": None, "priority": None, "evidence": "let us meet again"},
            ],
            "openQuestions": ["Who signs off on budget?"],
            "suggestedOutcome": "POSITIVE",
        }
        output.update(override)
        return SummaryResult(output=output, usage=AiUsage(-(-len(user) // 4), 200), model=self.summary_model)

    def transcribe(self, path: str, filename: str, prompt: Optional[str] = None,
                   keywords: Optional[List[str]] = None) -> TranscriptionResult:
        self.transcribe_calls.append({"filename": filename, "prompt": prompt, "keywords": list(keywords or [])})
        self._maybe_fail()
        text = self.transcript_text if self.transcript_text is not None else \
            f"Transcript of {filename}: we agreed to send pricing."
        return TranscriptionResult(text=text, language="en")


class OpenAiProvider(AiProvider):
    """OpenAI: Responses API structured output (responses.parse + Pydantic) for summaries, audio
    transcriptions (with keyword hints) for recordings. The SDK retries 429/5xx with back-off."""

    def __init__(self):
        self.api_key = config.openai_api_key()
        self.summary_model = config.openai_summary_model()
        self.transcribe_model = config.openai_transcribe_model()

    @property
    def configured(self) -> bool:  # type: ignore[override]
        return bool(self.api_key and self.summary_model)

    def _client(self):
        if not self.api_key:
            raise AiNotConfiguredError()
        from openai import OpenAI
        return OpenAI(api_key=self.api_key, max_retries=3, timeout=180)

    def summarize(self, system: str, user: str) -> SummaryResult:
        if not self.configured:
            raise AiNotConfiguredError()
        from .schemas import MeetingSummary
        res = self._client().responses.parse(
            model=self.summary_model,
            input=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            text_format=MeetingSummary,
        )
        parsed = getattr(res, "output_parsed", None)
        if parsed is None:
            raise RuntimeError("The model returned no structured summary")
        usage = getattr(res, "usage", None)
        return SummaryResult(
            output=parsed.model_dump(),
            usage=AiUsage(int(getattr(usage, "input_tokens", 0) or 0), int(getattr(usage, "output_tokens", 0) or 0)),
            model=getattr(res, "model", None) or self.summary_model)

    def transcribe(self, path: str, filename: str, prompt: Optional[str] = None,
                   keywords: Optional[List[str]] = None) -> TranscriptionResult:
        client = self._client()
        params = {"model": self.transcribe_model}
        if prompt:
            params["prompt"] = prompt
        if keywords:
            params["keywords"] = list(keywords)[:50]     # names/products help recognition
        with open(path, "rb") as fh:
            res = client.audio.transcriptions.create(file=(filename, fh), **params)
        text = getattr(res, "text", None) or ""
        language = getattr(res, "language", None)
        if not language:
            langs = getattr(res, "languages", None) or []
            first = langs[0] if langs else None
            language = (first.get("code") if isinstance(first, dict) else getattr(first, "code", None)) if first else None
        return TranscriptionResult(text=text, language=language)


_fake = FakeAiProvider()
_override: Optional[AiProvider] = None


def get_provider() -> AiProvider:
    if _override is not None:
        return _override
    return _fake if config.ai_fake() else OpenAiProvider()


def fake_provider() -> FakeAiProvider:
    return _fake


def set_provider(provider: Optional[AiProvider]) -> None:
    global _override
    _override = provider
