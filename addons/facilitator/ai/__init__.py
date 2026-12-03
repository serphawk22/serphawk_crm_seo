"""Facilitator AI: provider (OpenAI + deterministic fake), contracts, prompt, text helpers, ffmpeg audio prep.
Services live in services/ai*.py."""
from .provider import (AiNotConfiguredError, AiProvider, AiUsage, FakeAiProvider, OpenAiProvider, SummaryResult,
                       TranscriptionResult, fake_provider, get_provider, set_provider)

__all__ = ["AiNotConfiguredError", "AiProvider", "AiUsage", "FakeAiProvider", "OpenAiProvider", "SummaryResult",
           "TranscriptionResult", "fake_provider", "get_provider", "set_provider"]
