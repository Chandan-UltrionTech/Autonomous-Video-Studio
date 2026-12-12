import hashlib
import json
from datetime import datetime, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

VERSION = "1.0.0"
PRESETS = {
    "fast": {
        "width": 720,
        "height": 1280,
        "fps": 24,
        "concurrency": 2,
        "crf": 25,
        "source_budget": 4,
        "max_output_tokens": 8000,
    },
    "balanced": {
        "width": 720,
        "height": 1280,
        "fps": 30,
        "concurrency": 2,
        "crf": 22,
        "source_budget": 6,
        "max_output_tokens": 12000,
    },
    "studio": {
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "concurrency": 4,
        "crf": 19,
        "source_budget": 9,
        "max_output_tokens": 16000,
    },
}
STYLE_IDS = ("motion_graphics", "mascot", "doodle", "comics", "animated_documentary", "custom")
PLATFORM_POLICY = "human-release-v1"


def utcnow():
    return datetime.now(timezone.utc)


def canonical(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


class Error(Exception):
    def __init__(self, code: str, message: str, status: int = 409, retriable: bool = False):
        super().__init__(message)
        self.code, self.status, self.retriable = code, status, retriable


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Strict):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    workspace: str = Field(default="studio", max_length=72, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class Stage1(Strict):
    provider: Literal["auto", "openai", "anthropic", "gemini"] = "auto"
    model: str | None = Field(default=None, max_length=160)
    connection_id: str | None = None
    reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"] | None = None
    service_tier: Literal["auto", "default", "flex", "priority"] | None = None
    source_budget: int | None = Field(default=None, ge=2, le=12)


class Stage2(Strict):
    provider: Literal["auto", "openai_agents", "claude_managed", "codex_sdk", "claude_agent_sdk"] = "auto"
    model: str | None = Field(default=None, max_length=160)
    connection_id: str | None = None
    reasoning_effort: Literal["none", "low", "medium", "high", "xhigh", "max"] | None = None
    execution_mode: Literal["auto", "hybrid", "cloud", "self_hosted"] = "hybrid"


class Stage1ModelPreference(Strict):
    provider: Literal["openai", "anthropic", "gemini"]
    model: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"] | None = None


class Stage2ModelPreference(Strict):
    provider: Literal["openai_agents", "claude_managed"]
    model: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    reasoning_effort: Literal["none", "low", "medium", "high", "xhigh", "max"] | None = None

class ModelPreferences(Strict):
    stage1: Stage1ModelPreference | None = None
    stage2: Stage2ModelPreference | None = None


class Stage3(Strict):
    approval_required: Literal[True] = True
    qa_provider: Literal["local", "auto"] | None = "local"
    destination_account_ids: list[str] = Field(default_factory=list, max_length=12)


class RenderOptions(Strict):
    width: Literal[720, 1080] | None = None
    height: Literal[1280, 1920] | None = None
    fps: Literal[24, 30] | None = None
    concurrency: int | None = Field(default=None, ge=1, le=4)
    crf: int | None = Field(default=None, ge=18, le=30)
    codec: Literal["h264"] = "h264"
    caption: bool = True
    narration: bool = True
    music: Literal["auto", "original", "off"] = "auto"


class Generation(Strict):
    preset: Literal["fast", "balanced", "studio"] = "balanced"
    priority: int = Field(default=0, ge=0, le=10)
    timeout_seconds: int = Field(default=600, ge=60, le=3600)
    max_iterations: int = Field(default=2, ge=1, le=3)
    max_cost: float = Field(default=2, gt=0, le=100)
    render: RenderOptions = Field(default_factory=RenderOptions)


class CreateVideo(Strict):
    schema_version: Literal["1.0.0"] = VERSION
    entry_mode: Literal["manual", "autonomous"] = "manual"
    topic: str | None = Field(default=None, max_length=240)
    brief: str = Field(default="", max_length=5000)
    genre: str = Field(default="educational", max_length=80)
    style_id: Literal[
        "motion_graphics", "mascot", "doodle", "comics", "animated_documentary", "custom"
    ] = "motion_graphics"
    audience: str = Field(default="General audience", max_length=240)
    language: str = Field(default="en", max_length=30)
    voice_id: str | None = Field(default=None, max_length=80)
    region: str = Field(default="US", pattern=r"^[A-Z]{2}$")
    target_duration_seconds: int = Field(default=30, ge=6, le=90)
    aspect_ratio: Literal["9:16"] = "9:16"
    stage1: Stage1 = Field(default_factory=Stage1)
    stage2: Stage2 = Field(default_factory=Stage2)
    stage3: Stage3 = Field(default_factory=Stage3)
    generation: Generation = Field(default_factory=Generation)
    brand_profile_id: str | None = None
    auto_rule_id: str | None = None

    @model_validator(mode="after")
    def valid_controls(self):
        if self.entry_mode == "manual" and not (self.topic or self.brief or self.genre):
            raise ValueError("Enter a topic, brief, or genre for manual creation.")
        if self.stage2.execution_mode not in ("hybrid", "auto", "cloud"):
            raise ValueError("Only managed cloud or isolated hybrid execution is enabled.")
        if self.stage2.reasoning_effort is not None and (
            self.stage2.provider not in ("openai_agents", "claude_managed") or not self.stage2.model
        ):
            raise ValueError("Select a managed provider and model explicitly to configure coding agent reasoning.")
        if self.brand_profile_id:
            raise ValueError("Brand profiles are unavailable.")
        render = self.applied()["render"]
        if render["width"] * 16 != render["height"] * 9:
            raise ValueError("The width and height must be a supported 9:16 pair.")
        return self

    def applied(self):
        preset = PRESETS[self.generation.preset]
        render = {key: preset[key] for key in ("width", "height", "fps", "concurrency", "crf")}
        render.update(self.generation.render.model_dump(exclude_none=True))
        result = {
            "render": render,
            "source_budget": self.stage1.source_budget or preset["source_budget"],
            "max_output_tokens": preset["max_output_tokens"],
        }
        if self.stage1.reasoning_effort:
            result["reasoning_effort"] = self.stage1.reasoning_effort
        if self.stage1.service_tier:
            result["service_tier"] = self.stage1.service_tier
        return result


class ContinueSession(Strict):
    additional_cents: int = Field(strict=True, gt=0, le=10_000)


class ProductionPresetInput(Strict):
    name: str = Field(min_length=1, max_length=80)
    video: CreateVideo


class ReleaseMetadata(Strict):
    title: str = Field(min_length=1, max_length=100)
    caption: str = Field(default="", max_length=2200)
    privacy: Literal["private", "unlisted", "public"] = "private"
    account_ids: list[str] = Field(default_factory=list, max_length=12)
    made_for_kids: bool = False
    contains_synthetic_media: bool = True
    scheduled_at: datetime | None = None

    @field_validator("scheduled_at")
    @classmethod
    def timezone_required(cls, value):
        if value and value.utcoffset() is None:
            raise ValueError("A UTC offset is required.")
        return value.astimezone(timezone.utc) if value else None

    @field_validator("account_ids")
    @classmethod
    def deduplicate_targets(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Select each account only once.")
        return sorted(value)

    def binding(self):
        return self.model_dump(mode="json") | {"policy": PLATFORM_POLICY}


class ReviewInput(Strict):
    decision: Literal["approve", "reject", "revision"]
    asset_version_id: str = Field(max_length=64)
    artifact_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    metadata: ReleaseMetadata | None = None
    metadata_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    confirm_publish_policy: bool = False
    comments: str = Field(default="", max_length=4000)
    scene_ids: list[str] = Field(default_factory=list, max_length=30)


class PublicationInput(Strict):
    job_id: str
    account_id: str
    scheduled_at: datetime | None = None

    @field_validator("scheduled_at")
    @classmethod
    def timezone_required(cls, value):
        return ReleaseMetadata.timezone_required(value)


class ConnectionInput(Strict):
    provider_id: Literal["openai", "anthropic", "gemini", "openai_agents", "claude_managed"]
    credentials: dict[str, str]

    @field_validator("credentials")
    @classmethod
    def approved_fields(cls, value):
        allowed = {"api_key", "agent_id", "environment_id", "workspace_id", "project_id", "model", "organization"}
        if set(value) - allowed or not value.get("api_key") or any(len(v) > 1024 for v in value.values()):
            raise ValueError("Provide the API key and only supported connection fields.")
        return value


class AutopilotInput(Strict):
    name: str = Field(min_length=1, max_length=100)
    enabled: bool = False
    timezone: str = Field(default="UTC", max_length=100)
    local_time: str = Field(default="09:00", pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    region: str = Field(default="US", pattern=r"^[A-Z]{2}$")
    audience: str = Field(default="General audience", max_length=240)
    language: str = Field(default="en", max_length=30)
    categories: list[str] = Field(default_factory=list, max_length=15)
    exclusions: list[str] = Field(default_factory=list, max_length=30)
    max_daily_jobs: int = Field(default=1, ge=1, le=10)
    max_daily_spend: float = Field(default=4, gt=0, le=1000)
    max_age_hours: int = Field(default=168, ge=12, le=720)
    min_sources: int = Field(default=2, ge=2, le=4)
    video: CreateVideo = Field(default_factory=lambda: CreateVideo(entry_mode="autonomous"))

    @field_validator("timezone")
    @classmethod
    def supported_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Choose an IANA timezone.") from exc
        return value


class Settings(Strict):
    paused: bool = False
    max_concurrent_jobs: int = Field(default=2, ge=1, le=8)
    max_daily_spend: float = Field(default=10, gt=0, le=1000)
    session_budget_warning_percent: int = Field(default=80, ge=1, le=100)
    dual_approval: bool = False
    model_preferences: ModelPreferences = Field(default_factory=ModelPreferences)
    production_presets: dict[str, ProductionPresetInput] = Field(default_factory=dict)


class NotificationPreferences(Strict):
    failures: bool = True
    approvals: bool = True
    deliverables: bool = True
    publishing: bool = True
    budgeting: bool = True
    toasts: bool = True


class MemberInput(Strict):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=14, max_length=256)
    roles: list[Literal["admin", "producer", "reviewer", "publisher", "viewer"]] = Field(min_length=1, max_length=5)
