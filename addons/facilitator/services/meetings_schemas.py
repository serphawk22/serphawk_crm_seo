"""
Input contracts of the meetings area (packages/shared/src/schemas/meetings.ts, calendar.ts, minutes.ts
UpdateOutcomeInput, notifications.ts RsvpInput) and the meeting-link validator (meeting-links.ts).

Differences from the TS contracts: CRM ids are strings of positive integers (users, contacts) and companies
are "client:<id>" / "lead:<id>". Facilitator row ids stay UUIDs.

Bodies/queries are validated with ``parse_body`` / ``parse_query``, which raise FacError 400
VALIDATION_FAILED with ``details: [{path, message}]`` (zod-style paths such as "meetingUrl" or
"participants.0.userId").
"""
import re
from datetime import datetime, timezone
from typing import Annotated, Any, List, Literal, Optional, Union
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from pydantic_core import PydanticCustomError

from ..errors import FacError

MAX_PARTICIPANTS = 100
MAX_COMPANIES = 10
REMINDER_OFFSETS = (15, 30, 60)
CALENDAR_MAX_RANGE_DAYS = 62
CALENDAR_MAX_EVENTS = 2000
STATUSES = ("SCHEDULED", "COMPLETED", "CANCELLED")
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_COMPANY = re.compile(r"^(client|lead):([1-9][0-9]{0,9})$")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$")


def _err(message: str):
    return PydanticCustomError("custom", message)


# ───────────────────────── scalar helpers ─────────────────────────

def parse_iso(value: Any) -> datetime:
    """ISO-8601 instant with Z or an offset (zod z.iso.datetime({offset: true})), truncated to ms (the DB
    stores TIMESTAMPTZ(3))."""
    if not isinstance(value, str) or not _ISO.match(value.strip()):
        raise _err("Invalid ISO datetime")
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        raise _err("Invalid ISO datetime")
    dt = dt.astimezone(timezone.utc)
    return dt.replace(microsecond=(dt.microsecond // 1000) * 1000)


def valid_tz(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > 64:
        raise _err("Invalid IANA timezone")
    try:
        ZoneInfo(value)
    except Exception:
        raise _err("Invalid IANA timezone")
    return value


def crm_id(value: Any) -> int:
    """A CRM row id: positive int or its string form."""
    if isinstance(value, bool):
        raise _err("Invalid id")
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str) and value.strip().isdigit() and int(value.strip()) > 0 and len(value.strip()) <= 10:
        return int(value.strip())
    raise _err("Invalid id")


def company_id(value: Any) -> str:
    if not isinstance(value, str) or not _COMPANY.match(value.strip()):
        raise _err("Company id must look like client:<id> or lead:<id>")
    return value.strip()


def trim(v):
    return v.strip() if isinstance(v, str) else v


def is_uuid(value: Optional[str]) -> bool:
    return bool(value) and bool(UUID_RE.match(value))


def require_uuid(*values: str) -> None:
    """Path ids are UUIDs (TS router `uuid: [...]`): otherwise 400."""
    for v in values:
        if not is_uuid(v):
            raise FacError.bad_request("Validation failed (uuid is expected)")


# ───────────────────────── meeting links ─────────────────────────

PLATFORMS = ("GOOGLE_MEET", "ZOOM", "TEAMS", "CUSTOM")
PLATFORM_LABELS = {"GOOGLE_MEET": "Google Meet", "ZOOM": "Zoom", "TEAMS": "Microsoft Teams", "CUSTOM": "Custom link"}
MAX_URL_LENGTH = 2048
_MEET_PATH = re.compile(r"^/([a-z]{3}-[a-z]{4}-[a-z]{3})/?$")
_ZOOM_HOST = re.compile(r"^([a-z0-9-]+\.)?(zoom\.us|zoomgov\.com)$")
_ZOOM_PATH = re.compile(r"^/(j|w|my|s)/([A-Za-z0-9.\-_]+)/?$")
_TEAMS_HOST = re.compile(r"^teams\.(microsoft|live)\.com$")
_TEAMS_PATH = re.compile(r"^/(l/meetup-join/.+|meet/([A-Za-z0-9]+))/?$")
_V4 = re.compile(r"^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$")


def _is_private_host(host: str) -> bool:
    h = host.lower().strip("[]")
    if h == "localhost" or h.endswith(".localhost") or h.endswith(".local") or h.endswith(".internal"):
        return True
    if h in ("::1", "::") or h.startswith(("fc", "fd", "fe80")):
        return ":" in h
    m = _V4.match(h)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return (a == 0 or a == 10 or a == 127 or (a == 169 and b == 254) or (a == 172 and 16 <= b <= 31)
                or (a == 192 and b == 168) or (a == 100 and 64 <= b <= 127))
    return False


class _Url:
    def __init__(self, raw: str):
        parts = urlsplit(raw)
        if not parts.scheme or not parts.netloc or parts.hostname is None or re.search(r"\s", raw):
            raise ValueError("unparseable")
        try:
            port = parts.port
        except ValueError:
            raise ValueError("bad port")
        self.protocol = parts.scheme.lower() + ":"
        self.username, self.password = parts.username, parts.password
        self.hostname = parts.hostname.lower()
        self.pathname = parts.path or "/"
        self.query = parts.query
        self.fragment = parts.fragment
        host = f"[{self.hostname}]" if ":" in self.hostname else self.hostname
        self.host = host + (f":{port}" if port is not None and not (self.protocol == "https:" and port == 443) else "")

    def param(self, name: str) -> Optional[str]:
        vals = parse_qs(self.query, keep_blank_values=True).get(name)
        return vals[0] if vals else None

    def __str__(self) -> str:
        out = f"{self.protocol}//{self.host}{self.pathname}"
        if self.query:
            out += f"?{self.query}"
        if self.fragment:
            out += f"#{self.fragment}"
        return out


def _parse_url(raw: str) -> Optional[_Url]:
    try:
        return _Url(raw.strip())
    except Exception:
        return None


def detect_platform(raw: str) -> Optional[str]:
    url = _parse_url(raw)
    if not url:
        return None
    host = url.hostname
    if host == "meet.google.com":
        return "GOOGLE_MEET"
    if _ZOOM_HOST.match(host):
        return "ZOOM"
    if _TEAMS_HOST.match(host):
        return "TEAMS"
    return "CUSTOM"


def validate_meeting_link(raw: str, expected: Optional[str] = None) -> dict:
    """{"ok": True, platform, url, meetingId, passcode} or {"ok": False, "error": message}."""
    value = (raw or "").strip()
    if not value:
        return {"ok": False, "error": "Enter a meeting link"}
    if len(value) > MAX_URL_LENGTH:
        return {"ok": False, "error": "Link is too long"}
    url = _parse_url(value)
    if not url:
        return {"ok": False, "error": "Enter a valid URL, e.g. https://meet.google.com/abc-defg-hij"}
    if url.protocol != "https:":
        return {"ok": False, "error": "Meeting links must start with https://"}
    if url.username or url.password:
        return {"ok": False, "error": "Links must not contain credentials"}
    if _is_private_host(url.hostname):
        return {"ok": False, "error": "Links to local or private addresses are not allowed"}
    detected = detect_platform(value)
    platform = expected if expected and expected != "CUSTOM" else detected
    if expected and expected != "CUSTOM" and detected != expected:
        return {"ok": False, "error": f"This doesn't look like a {PLATFORM_LABELS.get(expected, expected)} link"}
    if platform == "GOOGLE_MEET":
        m = _MEET_PATH.match(url.pathname)
        if not m:
            return {"ok": False, "error": "Google Meet links look like https://meet.google.com/abc-defg-hij"}
        return {"ok": True, "platform": platform, "url": str(url), "meetingId": m.group(1), "passcode": None}
    if platform == "ZOOM":
        m = _ZOOM_PATH.match(url.pathname)
        if not m:
            return {"ok": False, "error": "Zoom links look like https://zoom.us/j/1234567890"}
        mid = m.group(2) if m.group(1) in ("j", "w", "s") else None
        return {"ok": True, "platform": platform, "url": str(url), "meetingId": mid, "passcode": url.param("pwd")}
    if platform == "TEAMS":
        m = _TEAMS_PATH.match(url.pathname)
        if not m:
            return {"ok": False, "error": "Teams links look like https://teams.microsoft.com/l/meetup-join/…"}
        return {"ok": True, "platform": platform, "url": str(url), "meetingId": m.group(2), "passcode": url.param("p")}
    return {"ok": True, "platform": "CUSTOM", "url": str(url), "meetingId": None, "passcode": None}


# ───────────────────────── participants ─────────────────────────

class _ParticipantCommon(BaseModel):
    model_config = ConfigDict(extra="ignore")
    role: Literal["REQUIRED", "OPTIONAL"] = "REQUIRED"
    sendInvite: bool = Field(default=True, strict=True)


class UserParticipantIn(_ParticipantCommon):
    kind: Literal["USER"]
    userId: int

    _uid = field_validator("userId", mode="before")(lambda v: crm_id(v))


class ContactParticipantIn(_ParticipantCommon):
    kind: Literal["CONTACT"]
    contactId: int

    _cid = field_validator("contactId", mode="before")(lambda v: crm_id(v))


class GuestParticipantIn(_ParticipantCommon):
    kind: Literal["GUEST"]
    email: str
    name: str = Field(min_length=1, max_length=200)
    saveAsContact: bool = Field(default=False, strict=True)   # accepted, ignored: CRM contacts are never written
    companyId: Optional[str] = None

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, v):
        v = v.strip().lower() if isinstance(v, str) else v
        if not isinstance(v, str) or not _EMAIL.match(v) or len(v) > 320:
            raise _err("Invalid email address")
        return v

    _trim = field_validator("name", mode="before")(lambda v: trim(v))

    @field_validator("companyId", mode="before")
    @classmethod
    def _company(cls, v):
        return None if v is None else company_id(v)


ParticipantIn = Annotated[Union[UserParticipantIn, ContactParticipantIn, GuestParticipantIn],
                          Field(discriminator="kind")]


class ParticipantInput(BaseModel):
    """Body of POST /meetings/{id}/participants."""
    item: ParticipantIn


# ───────────────────────── meetings ─────────────────────────

def _offsets(v):
    if v is None:
        return v
    if not isinstance(v, list):
        raise _err("Expected an array")
    if len(v) > 3:
        raise _err("At most 3 reminders")
    for n in v:
        if isinstance(n, bool) or n not in REMINDER_OFFSETS:
            raise _err("Reminder offsets must be 15, 30 or 60 minutes")
    return sorted(set(int(n) for n in v), reverse=True)


class _MeetingFields(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: Optional[str] = None
    description: Optional[str] = Field(default=None, max_length=5000)
    meetingType: Optional[str] = Field(default=None, max_length=40)
    startAt: Optional[datetime] = None
    durationMin: Optional[int] = Field(default=None, strict=True)
    timezone: Optional[str] = None
    locationType: Optional[Literal["IN_PERSON", "ONLINE", "PHONE"]] = None
    location: Optional[str] = Field(default=None, max_length=500)
    platform: Optional[Literal["GOOGLE_MEET", "ZOOM", "TEAMS", "CUSTOM"]] = None
    meetingUrl: Optional[str] = Field(default=None, max_length=2048)
    ownerId: Optional[int] = None
    companyIds: Optional[List[str]] = Field(default=None, max_length=MAX_COMPANIES)
    reminderOffsets: Optional[List[int]] = None
    participants: Optional[List[ParticipantIn]] = Field(default=None, max_length=MAX_PARTICIPANTS)

    _trim = field_validator("description", "meetingType", "location", "meetingUrl", mode="before")(lambda v: trim(v))

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v):
        if v is None:
            return v
        if not isinstance(v, str):
            raise _err("Expected a string")
        v = v.strip()
        if not v:
            raise _err("Title is required")
        if len(v) > 200:
            raise _err("At most 200 characters")
        return v

    @field_validator("startAt", mode="before")
    @classmethod
    def _start(cls, v):
        return None if v is None else parse_iso(v)

    @field_validator("durationMin")
    @classmethod
    def _duration(cls, v):
        if v is None:
            return v
        if v < 5:
            raise _err("At least 5 minutes")
        if v > 24 * 60:
            raise _err("At most 24 hours")
        return v

    @field_validator("timezone", mode="before")
    @classmethod
    def _tz(cls, v):
        return None if v is None else valid_tz(v)

    @field_validator("ownerId", mode="before")
    @classmethod
    def _owner(cls, v):
        return None if v is None else crm_id(v)

    @field_validator("companyIds", mode="before")
    @classmethod
    def _companies(cls, v):
        if v is None:
            return v
        if not isinstance(v, list):
            raise _err("Expected an array")
        return [company_id(x) for x in v]

    _rem = field_validator("reminderOffsets", mode="before")(lambda v: _offsets(v))

    def link_issues(self) -> List[dict]:
        """refineLink: a given meetingUrl must be a valid link for the chosen platform."""
        if self.meetingUrl:
            result = validate_meeting_link(self.meetingUrl, self.platform)
            if not result["ok"]:
                return [{"path": "meetingUrl", "message": result["error"]}]
        return []


class CreateMeetingInput(_MeetingFields):
    title: str
    startAt: datetime
    durationMin: int = Field(strict=True)
    timezone: str
    locationType: Literal["IN_PERSON", "ONLINE", "PHONE"]


class UpdateMeetingInput(_MeetingFields):
    version: int = Field(strict=True, gt=0)

    def null_issues(self) -> List[dict]:
        """Fields that may be omitted but not set to null (zod .partial() without .nullable())."""
        out = []
        for k in ("title", "startAt", "durationMin", "timezone", "locationType", "ownerId", "companyIds",
                  "reminderOffsets", "participants"):
            if k in self.model_fields_set and getattr(self, k) is None:
                out.append({"path": k, "message": "Expected a value, received null"})
        return out


class CompleteMeetingInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    version: int = Field(strict=True, gt=0)
    outcome: Optional[str] = Field(default=None, max_length=40)
    outcomeNotes: Optional[str] = Field(default=None, max_length=5000)
    _trim = field_validator("outcome", "outcomeNotes", mode="before")(lambda v: trim(v))


class CancelMeetingInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    version: int = Field(strict=True, gt=0)
    reason: str

    @field_validator("reason", mode="before")
    @classmethod
    def _reason(cls, v):
        if not isinstance(v, str):
            raise _err("Please give a reason")
        v = v.strip()
        if not v:
            raise _err("Please give a reason")
        if len(v) > 500:
            raise _err("At most 500 characters")
        return v


class VersionInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    version: int = Field(strict=True, gt=0)


class UpdateOutcomeInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    outcome: Optional[str] = Field(max_length=40)          # required key, may be null
    outcomeNotes: Optional[str] = Field(default=None, max_length=5000)
    version: int = Field(strict=True, gt=0)
    _trim = field_validator("outcome", "outcomeNotes", mode="before")(lambda v: trim(v))


class RsvpInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    response: Literal["ACCEPTED", "DECLINED"]


# ───────────────────────── queries ─────────────────────────

def _status_list(v):
    if v in (None, ""):
        return None
    items = [s for s in str(v).split(",") if s]
    for s in items:
        if s not in STATUSES:
            raise _err(f"Invalid status {s}")
    return items or None


def _bool_param(v):
    if v in (None, ""):
        return False
    if v not in ("true", "false"):
        raise _err("Expected 'true' or 'false'")
    return v == "true"


def _opt_iso(v):
    return None if v in (None,) else parse_iso(v)


class MeetingListQuery(BaseModel):
    model_config = ConfigDict(extra="ignore")
    from_: Optional[datetime] = Field(default=None, alias="from")
    to: Optional[datetime] = None
    status: Optional[List[str]] = None
    scope: Literal["upcoming", "past", "all"] = "all"
    ownerId: Optional[int] = None
    companyId: Optional[str] = None
    contactId: Optional[int] = None
    q: Optional[str] = Field(default=None, max_length=100)
    mine: bool = False
    cursor: Optional[str] = None
    limit: int = Field(default=25, ge=1, le=100)

    _iso = field_validator("from_", "to", mode="before")(lambda v: _opt_iso(v))
    _st = field_validator("status", mode="before")(lambda v: _status_list(v))
    _mine = field_validator("mine", mode="before")(lambda v: _bool_param(v))
    _owner = field_validator("ownerId", "contactId", mode="before")(lambda v: None if v is None else crm_id(v))
    _company = field_validator("companyId", mode="before")(lambda v: None if v is None else company_id(v))
    _q = field_validator("q", mode="before")(lambda v: trim(v) or None)


class CalendarQuery(BaseModel):
    model_config = ConfigDict(extra="ignore")
    from_: datetime = Field(alias="from")
    to: datetime
    status: Optional[List[str]] = None
    ownerId: Optional[int] = None
    teamId: Optional[str] = None
    companyId: Optional[str] = None
    q: Optional[str] = Field(default=None, max_length=100)
    mine: bool = False

    _iso = field_validator("from_", "to", mode="before")(lambda v: parse_iso(v))
    _st = field_validator("status", mode="before")(lambda v: _status_list(v))
    _mine = field_validator("mine", mode="before")(lambda v: _bool_param(v))
    _owner = field_validator("ownerId", mode="before")(lambda v: None if v is None else crm_id(v))
    _company = field_validator("companyId", mode="before")(lambda v: None if v is None else company_id(v))
    _q = field_validator("q", mode="before")(lambda v: trim(v) or None)

    def range_issues(self) -> List[dict]:
        span = (self.to - self.from_).total_seconds()
        if span <= 0:
            return [{"path": "to", "message": "`to` must be after `from`"}]
        if span > CALENDAR_MAX_RANGE_DAYS * 86400:
            return [{"path": "to", "message": f"Range can be at most {CALENDAR_MAX_RANGE_DAYS} days"}]
        return []


class DashboardQuery(BaseModel):
    model_config = ConfigDict(extra="ignore")
    scope: Literal["mine", "all"] = "mine"


# ───────────────────────── parsing ─────────────────────────

_TAGS = {"USER", "CONTACT", "GUEST", "item"}


def issues_of(exc: ValidationError) -> List[dict]:
    out = []
    for e in exc.errors(include_url=False):
        loc = [str(p) for p in e.get("loc", ()) if str(p) not in _TAGS]
        loc = ["from" if p == "from_" else p for p in loc]
        msg = str(e.get("msg", "Invalid value"))
        if e.get("type") == "missing":
            msg = "Required"
        out.append({"path": ".".join(loc), "message": msg})
    return out


def fail(details: List[dict]):
    raise FacError.bad_request("Validation failed", details)


def parse_body(model, data: Any):
    if model is ParticipantInput:
        data = {"item": data}
    elif not isinstance(data, dict):
        fail([{"path": "", "message": "Expected an object"}])
    try:
        obj = model.model_validate(data)
    except ValidationError as exc:
        fail(issues_of(exc))
    if model is ParticipantInput:
        return obj.item
    return obj


def parse_query(model, params) -> Any:
    data = {k: v for k, v in dict(params).items()}
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        fail(issues_of(exc))
