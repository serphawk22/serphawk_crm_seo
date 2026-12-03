"""Pure text helpers (TS transcript-text.ts + minutes/tiptap-text.ts): transcript normalisation (WebVTT/SRT
cues and timestamps removed, voice tags kept as "Speaker: text"), chunking for map-reduce, TipTap -> text."""
import re
from typing import Any, List, Optional

_CAPTION_FILE = re.compile(r"\.(vtt|srt)$", re.I)
_WEBVTT = re.compile(r"^WEBVTT", re.M)
_TIMING = re.compile(r"-->\s*\d{2}:\d{2}")
_VOICE = re.compile(r"<v\s+([^>]+)>")
_TAG = re.compile(r"</?[^>]+>")


def _collapse(s: str) -> str:
    s = "\n".join(line.rstrip() for line in s.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def normalize_transcript(raw: str, filename: Optional[str] = None) -> str:
    text = (raw or "").lstrip("\ufeff")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    is_captions = bool(_CAPTION_FILE.search(filename or "") or _WEBVTT.search(text) or _TIMING.search(text))
    if not is_captions:
        return _collapse(text)
    out: List[str] = []
    last = ""
    for line in text.split("\n"):
        l = line.strip()
        if not l or l == "WEBVTT" or re.match(r"^NOTE\b", l) or re.match(r"^(STYLE|REGION)\b", l):
            continue
        if re.fullmatch(r"\d+", l):      # SRT cue number
            continue
        if "-->" in l:                    # timing line
            continue
        cleaned = _TAG.sub("", _VOICE.sub(r"\1: ", l)).strip()
        if cleaned and cleaned != last:   # caption tools often repeat lines
            out.append(cleaned)
        last = cleaned
    return _collapse("\n".join(out))


def chunk_text(text: str, max_chars: int) -> List[str]:
    """Split into chunks of at most ``max_chars``, preferring paragraph/line/sentence breaks."""
    if len(text) <= max_chars:
        return [text]
    chunks: List[str] = []
    rest = text
    while len(rest) > max_chars:
        window = rest[:max_chars]
        cut = max(window.rfind("\n\n"), window.rfind("\n"), window.rfind(". "))
        at = cut + 1 if cut > max_chars * 0.5 else max_chars
        chunks.append(rest[:at].strip())
        rest = rest[at:]
    if rest.strip():
        chunks.append(rest.strip())
    return chunks


# One implementation, shared with the notes/minutes service.
from ..services.tiptap_text import tiptap_to_text  # noqa: E402,F401

