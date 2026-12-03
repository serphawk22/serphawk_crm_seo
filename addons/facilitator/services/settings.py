"""Per-tenant Facilitator settings (TS OrgSettingsService), stored in fac_settings.

Contract: packages/shared/src/schemas/org.ts OrgSettings. ``meetingModuleEnabled`` stays in the response
for the frontend but is always true and ignored on update: switching the module on/off is the CRM feature
key ``facilitator`` (module management), not a Facilitator setting."""
import re
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlmodel import select

from .. import audit
from ..db import require_tenant, utcnow
from ..models import LOCATION_TYPES, MEETING_PLATFORMS, NOTIFICATION_TYPES, FacSettings

DEFAULT_MEETING_TYPES = [
    {"key": "DISCOVERY", "label": "Discovery call"},
    {"key": "DEMO", "label": "Product demo"},
    {"key": "FOLLOW_UP", "label": "Follow-up"},
    {"key": "REVIEW", "label": "Review"},
]
DEFAULT_OUTCOMES = [
    {"key": "POSITIVE", "label": "Positive — moving forward", "color": "#16a34a"},
    {"key": "NEUTRAL", "label": "Neutral — needs follow-up", "color": "#ca8a04"},
    {"key": "NEGATIVE", "label": "Negative — not interested", "color": "#dc2626"},
    {"key": "NO_SHOW", "label": "No-show", "color": "#6b7280"},
]
DEFAULT_BRANDING = {"logoUrl": None, "primaryColor": "#2563eb", "accentColor": "#0f172a",
                    "emailSenderName": None, "replyTo": None, "emailFooter": None}
REMINDER_OFFSETS = (15, 30, 60)

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_KEY = re.compile(r"^[A-Z0-9_]+$")
_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_URL = re.compile(r"^https?://[^\s]+$", re.I)


# ───────────────────────── input contracts ─────────────────────────

class LabeledOption(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=60)
    color: Optional[str] = None

    @field_validator("key", "label", mode="before")
    @classmethod
    def _trim(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("key")
    @classmethod
    def _upper_snake(cls, v):
        if not _KEY.match(v):
            raise ValueError("UPPER_SNAKE_CASE")
        return v

    @field_validator("color")
    @classmethod
    def _hex(cls, v):
        if v is not None and not _HEX.match(v):
            raise ValueError("Must be a hex color like #1a2b3c")
        return v

    def dump(self) -> dict:
        out = {"key": self.key, "label": self.label}
        if self.color is not None:
            out["color"] = self.color
        return out


class BrandingPatch(BaseModel):
    model_config = ConfigDict(extra="ignore")
    logoUrl: Optional[str] = None
    primaryColor: Optional[str] = None
    accentColor: Optional[str] = None
    emailSenderName: Optional[str] = Field(default=None, max_length=80)
    replyTo: Optional[str] = None
    emailFooter: Optional[str] = Field(default=None, max_length=500)

    @field_validator("primaryColor", "accentColor")
    @classmethod
    def _hex(cls, v):
        if v is not None and not _HEX.match(v):
            raise ValueError("Must be a hex color like #1a2b3c")
        return v

    @field_validator("replyTo")
    @classmethod
    def _email(cls, v):
        if v is not None and not _EMAIL.match(v):
            raise ValueError("Invalid email address")
        return v

    @field_validator("logoUrl")
    @classmethod
    def _url(cls, v):
        if v is not None and not _URL.match(v):
            raise ValueError("Invalid URL")
        return v


class UpdateOrgSettingsInput(BaseModel):
    """OrgSettingsSchema.partial() with a partial branding (unknown keys are ignored, like zod)."""
    model_config = ConfigDict(extra="ignore")
    meetingModuleEnabled: Optional[bool] = None   # accepted for compatibility, ignored (CRM feature switch)
    defaultDurationMin: Optional[int] = Field(default=None, ge=5, le=24 * 60, strict=True)
    defaultReminderOffsets: Optional[List[Literal[15, 30, 60]]] = None
    defaultLocationType: Optional[Literal["IN_PERSON", "ONLINE", "PHONE"]] = None
    allowedPlatforms: Optional[List[Literal["GOOGLE_MEET", "ZOOM", "TEAMS", "CUSTOM"]]] = Field(default=None, min_length=1)
    joinWindowMinutes: Optional[int] = Field(default=None, ge=0, le=120, strict=True)
    aiEnabled: Optional[bool] = Field(default=None, strict=True)
    recordingEnabled: Optional[bool] = Field(default=None, strict=True)
    recordingRetentionDays: Optional[int] = Field(default=None, ge=1, le=3650, strict=True)
    aiAutoSummarize: Optional[bool] = Field(default=None, strict=True)
    aiAutoApplyMinutes: Optional[bool] = Field(default=None, strict=True)
    syncCrmTasks: Optional[bool] = Field(default=None, strict=True)
    disabledNotifications: Optional[List[Literal[NOTIFICATION_TYPES]]] = None  # type: ignore[valid-type]
    meetingTypes: Optional[List[LabeledOption]] = None
    outcomeOptions: Optional[List[LabeledOption]] = None
    branding: Optional[BrandingPatch] = None


# camelCase DTO field -> fac_settings column
_FIELDS = {
    "defaultDurationMin": "default_duration_min",
    "defaultReminderOffsets": "default_reminder_offsets",
    "defaultLocationType": "default_location_type",
    "allowedPlatforms": "allowed_platforms",
    "joinWindowMinutes": "join_window_minutes",
    "aiEnabled": "ai_enabled",
    "recordingEnabled": "recording_enabled",
    "recordingRetentionDays": "recording_retention_days",
    "aiAutoSummarize": "ai_auto_summarize",
    "aiAutoApplyMinutes": "ai_auto_apply_minutes",
    "syncCrmTasks": "sync_crm_tasks",
    "disabledNotifications": "disabled_notifications",
    "meetingTypes": "meeting_types",
    "outcomeOptions": "outcome_options",
}


# ───────────────────────── service ─────────────────────────

def _valid_options(value) -> list:
    out = []
    for item in value if isinstance(value, list) else []:
        try:
            out.append(LabeledOption.model_validate(item).dump())
        except Exception:
            return []  # same as the TS toDto: an invalid stored list reads as empty
    return out


def to_dto(row: FacSettings) -> dict:
    branding = dict(DEFAULT_BRANDING)
    module_enabled = True
    try:
        from modules import features, tenant_settings
        module_enabled = bool(features.is_enabled(row.tenant_id, "facilitator"))
        crm_settings = tenant_settings.get_settings(row.tenant_id)
        if crm_settings:
            if crm_settings.get("brand_logo_url"):
                branding["logoUrl"] = crm_settings["brand_logo_url"]
            if crm_settings.get("primary_color"):
                branding["primaryColor"] = crm_settings["primary_color"]
            if crm_settings.get("brand_name"):
                branding["emailSenderName"] = crm_settings["brand_name"]
    except Exception:
        pass
    if isinstance(row.branding, dict):
        branding.update({k: v for k, v in row.branding.items() if k in DEFAULT_BRANDING and v is not None})
    return {
        "meetingModuleEnabled": module_enabled,
        "defaultDurationMin": row.default_duration_min,
        "defaultReminderOffsets": [n for n in (row.default_reminder_offsets or []) if n in REMINDER_OFFSETS],
        "defaultLocationType": row.default_location_type if row.default_location_type in LOCATION_TYPES else "ONLINE",
        "allowedPlatforms": [p for p in (row.allowed_platforms or []) if p in MEETING_PLATFORMS],
        "joinWindowMinutes": row.join_window_minutes,
        "aiEnabled": row.ai_enabled,
        "recordingEnabled": row.recording_enabled,
        "aiAutoSummarize": row.ai_auto_summarize,
        "aiAutoApplyMinutes": row.ai_auto_apply_minutes,
        "syncCrmTasks": getattr(row, "sync_crm_tasks", True),
        "disabledNotifications": [t for t in (row.disabled_notifications or []) if t in NOTIFICATION_TYPES],
        "recordingRetentionDays": row.recording_retention_days,
        "meetingTypes": _valid_options(row.meeting_types),
        "outcomeOptions": _valid_options(row.outcome_options),
        "branding": branding,
    }


def get_row(session, tenant_id: Optional[int] = None) -> FacSettings:
    """The tenant's settings row, created with the defaults on first read (TS upsert)."""
    tid = int(tenant_id or require_tenant())
    row = session.exec(select(FacSettings).where(FacSettings.tenant_id == tid)).first()
    if row is None:
        session.execute(pg_insert(FacSettings.__table__).values(
            tenant_id=tid, meeting_types=DEFAULT_MEETING_TYPES, outcome_options=DEFAULT_OUTCOMES,
            branding=DEFAULT_BRANDING).on_conflict_do_nothing(index_elements=["tenant_id"]))
        session.commit()
        row = session.exec(select(FacSettings).where(FacSettings.tenant_id == tid)).one()
    return row


def get_settings(session, tenant_id: Optional[int] = None) -> dict:
    return to_dto(get_row(session, tenant_id))


def update_settings(session, data: UpdateOrgSettingsInput, *, actor=None, meta=None) -> dict:
    row = get_row(session)
    before = to_dto(row)
    patch = data.model_dump(exclude_unset=True)
    for key, column in _FIELDS.items():
        if key not in patch or patch[key] is None:
            continue
        value = getattr(data, key)
        if key in ("meetingTypes", "outcomeOptions"):
            value = [o.dump() for o in value]
        elif isinstance(value, list):
            value = list(dict.fromkeys(value))
        setattr(row, column, value)
    if data.branding is not None:
        branding = dict(before["branding"])
        branding.update(data.branding.model_dump(exclude_unset=True))
        row.branding = branding
    row.updated_at = utcnow()
    session.add(row)
    after = to_dto(row)
    audit.record(session, entity_type="OrganizationSettings", entity_id=str(row.tenant_id),
                 action="settings.updated", actor=actor, before=before, after=after, meta=meta)
    session.commit()
    session.refresh(row)
    return to_dto(row)
