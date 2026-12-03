"""AI contracts (packages/shared/src/schemas/ai.ts) as Pydantic models.

``MeetingSummary`` is what the model must return (OpenAI Structured Outputs via responses.parse): every field
is required and "unknown" is null. ``SummaryDraft`` is the editable draft stored on fac_ai_summaries."""
import re
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

PRIORITY = Literal["LOW", "MEDIUM", "HIGH", "URGENT"]
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

MIN_SUMMARY_INPUT_CHARS = 30
MAX_TRANSCRIPT_CHARS = 1_000_000
MAX_RECORDING_BYTES = 500 * 1024 * 1024
RECORDING_MIME_TYPES = (
    "audio/mpeg", "audio/mp3", "audio/mp4", "audio/x-m4a", "audio/m4a", "audio/wav", "audio/x-wav", "audio/webm",
    "audio/ogg", "audio/flac", "video/mp4", "video/webm", "video/quicktime",
)


# ───────────────────────── model output (structured outputs) ─────────────────────────

class SummaryDecision(BaseModel):
    text: str


class SummaryActionOut(BaseModel):
    title: str = Field(description='Imperative, specific: "Send revised pricing to Northwind".')
    description: Optional[str]
    ownerName: Optional[str] = Field(description="The person responsible, exactly as named in the input, or null.")
    dueDate: Optional[str] = Field(description="YYYY-MM-DD when the input implies a date, else null.")
    dueDateText: Optional[str] = Field(description='The original phrase, e.g. "end of next week".')
    priority: Optional[PRIORITY]
    evidence: str = Field(description="A short quote from the input that supports this item.")


class MeetingSummary(BaseModel):
    summary: str = Field(description="A comprehensive, multi-paragraph overview (at least 5-10 detailed sentences) covering the background, main discussions, specific proposals, workflows, and conclusions of the meeting for someone who missed it.")
    keyDiscussionPoints: List[str] = Field(description="Exhaustive, in-depth bullet points covering every major topic, requirement, workflow steps (e.g. numbered steps discussed by speakers), arguments, and technical/business details discussed.")
    decisions: List[SummaryDecision] = Field(description="All concrete decisions, agreements, policies, or standards settled during the meeting, including specifications, scopes, and agreed approaches.")
    actionItems: List[SummaryActionOut] = Field(description="Concrete follow-ups, delegated workflows, or tasks committed to or assigned to any participant. Capture all distinct tasks discussed.")
    openQuestions: List[str] = Field(description="Unresolved questions, pending reviews, items needing follow-up, or blockers mentioned in the dialogue.")
    suggestedOutcome: Optional[str] = Field(description="One of the organization's outcome keys, or null.")


# ───────────────────────── editable draft ─────────────────────────

def _trimmed_list(values, max_len: int):
    out = []
    for v in values or []:
        if not isinstance(v, str):
            raise ValueError("Expected text")
        v = v.strip()
        if not v:
            raise ValueError("Must not be empty")
        if len(v) > max_len:
            raise ValueError(f"At most {max_len} characters")
        out.append(v)
    return out


class SummaryActionItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = Field(min_length=1, max_length=300)
    description: Optional[str] = Field(default=None, max_length=5000)
    ownerName: Optional[str] = None
    assigneeUserId: Optional[str] = None        # CRM user id (string in the API)
    assigneeConfidence: Optional[float] = Field(default=None, ge=0, le=1)
    dueDate: Optional[str] = None
    dueDateText: Optional[str] = None
    priority: Optional[PRIORITY] = None
    evidence: str = ""
    include: bool = True

    @field_validator("title", "description", mode="before")
    @classmethod
    def _trim(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("assigneeUserId", mode="before")
    @classmethod
    def _id(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, bool):
            raise ValueError("Invalid user id")
        if isinstance(v, int) or (isinstance(v, str) and v.isdigit()):
            return str(int(v))
        raise ValueError("Invalid user id")

    @field_validator("dueDate")
    @classmethod
    def _date(cls, v):
        if v is not None and not _DATE.match(v):
            raise ValueError("Use YYYY-MM-DD")
        return v


class SummaryDraft(BaseModel):
    model_config = ConfigDict(extra="ignore")
    summary: str = Field(max_length=10_000)
    keyDiscussionPoints: List[str] = Field(max_length=50)
    decisions: List[str] = Field(max_length=50)
    actionItems: List[SummaryActionItem] = Field(max_length=50)
    openQuestions: List[str] = Field(max_length=50)
    suggestedOutcome: Optional[str] = None

    @field_validator("keyDiscussionPoints", "decisions", mode="before")
    @classmethod
    def _items(cls, v):
        return _trimmed_list(v, 2000)

    @field_validator("openQuestions")
    @classmethod
    def _questions(cls, v):
        for q in v:
            if len(q) > 2000:
                raise ValueError("At most 2000 characters")
        return v


# ───────────────────────── request bodies ─────────────────────────

class CreateSummaryInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sources: List[Literal["NOTES", "TRANSCRIPT"]] = Field(min_length=1, max_length=2)
    transcriptId: Optional[str] = None


class UpdateSummaryDraftInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    draft: SummaryDraft


class CreateTranscriptInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    source: Literal["PASTE", "UPLOAD_TEXT"]
    text: str = Field(min_length=1, max_length=MAX_TRANSCRIPT_CHARS)
    filename: Optional[str] = Field(default=None, max_length=255)


class UpdateTranscriptInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    editedText: str = Field(min_length=1, max_length=MAX_TRANSCRIPT_CHARS)


class RecordingUploadInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    filename: str = Field(min_length=1, max_length=255)
    mimeType: str
    sizeBytes: int = Field(gt=0, le=MAX_RECORDING_BYTES, strict=True)
    consent: bool
    source: Literal["UPLOAD", "RECORDER"] = "UPLOAD"     # BOT is set by the server only
    durationSec: Optional[int] = Field(default=None, ge=0, le=24 * 3600, strict=True)

    @field_validator("filename", mode="before")
    @classmethod
    def _trim(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("mimeType")
    @classmethod
    def _mime(cls, v):
        if v not in RECORDING_MIME_TYPES:
            raise ValueError("Unsupported file type")
        return v

    @field_validator("consent")
    @classmethod
    def _consent(cls, v):
        if v is not True:
            raise ValueError("Confirm that participants consented to recording")
        return v
