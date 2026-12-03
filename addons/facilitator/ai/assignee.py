"""Resolve an owner named by the model ("Riya", "Riya R.", "riya@acme.test") to a CRM user, with a confidence
(TS assignee-matcher.ts). Callers leave low-confidence matches unassigned and the UI asks to confirm."""
import re
import unicodedata
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class Candidate:
    id: str            # CRM user id as a string (API form)
    name: str
    email: str
    participant: bool  # internal participants of the meeting rank above other users


@dataclass
class Match:
    user_id: Optional[str]
    confidence: Optional[float]


_GENERIC = {"we", "us", "team", "everyone", "all", "they", "client", "customer"}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = re.sub(r"[^a-z0-9@. ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _round(x: float) -> float:
    return round(x * 100) / 100


def match_assignee(owner_name: Optional[str], candidates: List[Candidate]) -> Match:
    if not owner_name or not candidates:
        return Match(None, None)
    q = _norm(owner_name)
    if not q or q in _GENERIC:
        return Match(None, None)
    scored = []
    q_parts = q.split(" ")
    for c in candidates:
        name = _norm(c.name)
        email = (c.email or "").lower()
        local = email.split("@")[0]
        parts = name.split(" ")
        base = 0.0
        if q == email or q == name:
            base = 1.0
        elif local and q == local:
            base = 0.95
        elif (len(q_parts) > 1 and len(parts) > 1 and q_parts[0] == parts[0]
              and parts[-1].startswith(q_parts[-1].replace(".", "", 1))):
            base = 0.9      # "Riya R."
        elif q in parts:
            base = 0.8 if q == parts[0] else 0.7
        elif name.startswith(q) and len(q) >= 3:
            base = 0.6
        if base:
            scored.append((c, base))
    if not scored:
        return Match(None, 0.0)
    scored.sort(key=lambda x: -x[1])
    top_c, top_base = scored[0]
    if len(scored) > 1 and scored[1][1] == top_base:     # two equally good matches: don't guess
        return Match(None, round(top_base * 50) / 100)
    confidence = min(1.0, top_base + (0.1 if top_c.participant else 0.0))
    return Match(top_c.id, _round(confidence))
