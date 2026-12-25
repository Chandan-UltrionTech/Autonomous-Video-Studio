import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from .providers.speech_base import SpeakerCastEntry, VoiceConfiguration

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


def read_contract_schema(filename: str) -> dict:
    checkout = Path(__file__).resolve().parents[2] / "contracts" / filename
    installed = Path(sys.prefix) / "share" / "avs" / "contracts" / filename
    path = checkout if checkout.is_file() else installed
    return json.loads(path.read_text(encoding="utf-8"))


PRODUCTION_PLAN_VERSION = "avs.production-plan/1"
CREATIVE_DIRECTION_VERSION = "2.0.0"
CRITIQUE_EVIDENCE_VERSION = "1.2.0"
CRITIQUE_MAX_SAMPLES = 12
CRITIQUE_MAX_OUTPUT_TOKENS = 1600


class Error(Exception):
    def __init__(self, code: str, message: str, status: int = 409, retriable: bool = False):
        super().__init__(message)
        self.code, self.status, self.retriable = code, status, retriable


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NoSpendChange(Strict):
    schema_version: Literal["1.0.0"]
    no_spend: bool = Field(strict=True)
    revision: int = Field(ge=0, strict=True)
    accept_charges: bool = Field(default=False, strict=True)


class LocalRehearsalInput(Strict):
    schema_version: Literal["1.0.0"]
    text: str = Field(min_length=1, max_length=320)

    @field_validator("text")
    @classmethod
    def plain_lines(cls, text):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not 1 <= len(lines) <= 5 or any(c in text for c in ("<", ">", "[[", "]]", "\x00")):
            raise ValueError("Enter one to five plain narration lines without markup.")
        return "\n".join(lines)


class LibraryVersionInput(Strict):
    schema_version: Literal["1.0"] = "1.0"
    name: str = Field(min_length=1, max_length=120)
    parent_id: str | None = Field(default=None, min_length=36, max_length=36)
    expected_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirm_reuse_rights: Literal[True]


class LibraryReuseInput(Strict):
    schema_version: Literal["1.0"] = "1.0"
    project_id: str = Field(min_length=36, max_length=36)
    expected_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirm_reuse_rights: Literal[True]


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
    provider: Literal[
        "auto",
        "openai_agents",
        "claude_managed",
        "self_managed_openai",
        "codex_sdk",
        "claude_agent_sdk",
    ] = "auto"
    model: str | None = Field(default=None, max_length=160)
    connection_id: str | None = None
    reasoning_effort: Literal["none", "low", "medium", "high", "xhigh", "max"] | None = None
    execution_mode: Literal["auto", "hybrid", "cloud", "self_hosted"] = "hybrid"


class Stage1ModelPreference(Strict):
    provider: Literal["openai", "anthropic", "gemini"]
    model: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"] | None = None


class Stage2ModelPreference(Strict):
    provider: Literal["openai_agents", "claude_managed", "self_managed_openai"]
    model: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    reasoning_effort: Literal["none", "low", "medium", "high", "xhigh", "max"] | None = None

class ModelPreferences(Strict):
    stage1: Stage1ModelPreference | None = None
    stage2: Stage2ModelPreference | None = None


class NativeCritic(Strict):
    provider: Literal["gemini"]
    model: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    connection_id: str | None = Field(default=None, max_length=128)
    authorized: bool = Field(default=False, strict=True)
    max_cost_usd: float | None = Field(default=None, gt=0, le=1000, allow_inf_nan=False)


class ExecutionFeatures(Strict):
    workflow_engine: Literal["legacy", "langgraph_v1"] = "langgraph_v1"
    multi_agent_stage1: bool = False
    reference_vision: bool = False
    reference_video_frames: bool = False
    scene_parallel: bool = False
    script_review: bool = False
    creative_critic: bool = False
    agent_editor: bool = False
    max_repair_cycles: int = Field(default=1, ge=0, le=3)
    # Creative Production 2.0 policy (opt-in graph 3.0.0). Defaults leave historical behavior unchanged.
    graph_version: Literal["legacy", "3.0.0"] = "legacy"
    quality_preset: Literal["fast", "balanced", "studio", "custom"] = "balanced"
    mode: Literal["autonomous", "director"] = "autonomous"
    concepts: int | None = Field(default=None, ge=1, le=5)
    max_turns: int = Field(default=6, ge=1, le=64)
    max_tool_calls: int = Field(default=60, ge=0, le=2000)
    max_compute_seconds: int = Field(default=1800, ge=10, le=86_400)
    max_parallel_experiments: int = Field(default=1, ge=1, le=8)
    reserve_for_final_render_usd: float = Field(default=0, ge=0, le=1000)
    mcp_tools: dict[Annotated[str, StringConstraints(pattern=r"^mcp\.[a-z][a-z0-9_]{0,47}$")],
                    Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]] = Field(default_factory=dict, max_length=12)
    library_version_ids: list[Annotated[str, StringConstraints(pattern=r"^[a-f0-9-]{36}$")]] = Field(
        default_factory=list, max_length=24)
    music_catalog_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    sfx_catalog_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    av_evaluator: NativeCritic | None = None
    required_runtime: Literal["web_canvas", "webgl_three_gsap", "python_frame", "manim", "remotion"] | None = None

    @model_validator(mode="after")
    def check_runtime_requirement(self):
        if self.required_runtime:
            if self.graph_version != "3.0.0" or self.workflow_engine != "langgraph_v1":
                raise ValueError("A required runtime needs production graph 3.")
            if self.required_runtime in {"manim", "remotion"} and self.scene_parallel:
                raise ValueError("Manim and Remotion require a full project. Disable parallel scene generation.")
        return self


class AgentModelOverride(Strict):
    provider: Literal[
        "auto",
        "openai",
        "anthropic",
        "gemini",
        "openai_agents",
        "claude_managed",
        "self_managed_openai",
    ] = "auto"
    model: str | None = Field(default=None, max_length=160)
    reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"] | None = None
    max_cost_usd: float | None = Field(default=None, gt=0, le=100)
    max_retries: int = Field(default=2, ge=0, le=5)
    timeout_seconds: int = Field(default=180, ge=10, le=3600)
    fallback_models: list[str] = Field(default_factory=list, max_length=4)


class AgentModelPolicy(Strict):
    director: AgentModelOverride | None = None
    researcher: AgentModelOverride | None = None
    fact_checker: AgentModelOverride | None = None
    screenwriter: AgentModelOverride | None = None
    storyboard: AgentModelOverride | None = None
    reference_continuity: AgentModelOverride | None = None
    video_coder: AgentModelOverride | None = None
    audio_director: AgentModelOverride | None = None
    critic: AgentModelOverride | None = None
    revision_coordinator: AgentModelOverride | None = None


class Stage3(Strict):
    approval_required: Literal[True] = True
    qa_provider: Literal["local", "auto"] | None = "local"
    destination_account_ids: list[str] = Field(default_factory=list, max_length=12)


class RenderOptions(Strict):
    width: Literal[720, 1080, 1280, 1920] | None = None
    height: Literal[720, 1080, 1280, 1920] | None = None
    fps: Literal[24, 30] | None = None
    concurrency: int | None = Field(default=None, ge=1, le=4)
    crf: int | None = Field(default=None, ge=18, le=30)
    codec: Literal["h264"] = "h264"
    caption: bool = True
    narration: bool = True
    music: Literal["auto", "original", "off"] = "auto"


class ProductionTargetInput(Strict):
    platform: Literal["instagram", "youtube", "tiktok", "linkedin"]
    surface: Literal["reels", "shorts", "standard", "video"]
    profile_id: str | None = Field(default=None, max_length=64)
    account_id: str | None = Field(default=None, max_length=36)
    export_only: bool = False
    title: str | None = Field(default=None, max_length=100)
    caption: str | None = Field(default=None, max_length=2200)
    hashtags: list[str] = Field(default_factory=list, max_length=30)
    privacy: Literal["private", "unlisted", "public"] | None = None


class Generation(Strict):
    preset: Literal["fast", "balanced", "studio"] = "balanced"
    priority: int = Field(default=0, ge=0, le=10)
    timeout_seconds: int = Field(default=1800, ge=60, le=3600)
    max_iterations: int = Field(default=2, ge=1, le=3)
    max_cost: float = Field(default=2, gt=0, le=100)
    render: RenderOptions = Field(default_factory=RenderOptions)
    review_creative_plan: bool = False


VideoStyle = Literal["motion_graphics", "mascot", "doodle", "comics", "animated_documentary", "custom"]
ReferenceRole = Literal["visual", "character", "environment", "brand", "composition", "source", "motion", "rhythm", "atmosphere"]
ReferenceRights = Literal["inspiration_only", "authorized_reuse"]
ReferenceKind = Literal["image", "video", "audio"]


class ReferenceInterpretationInput(Strict):
    expected_revision: int = Field(ge=0, le=50)
    note: str = Field(max_length=1600)
    decision: Literal["accepted", "rejected"]

    @model_validator(mode="after")
    def require_acceptance_note(self):
        if self.decision == "accepted" and not self.note:
            raise ValueError("Enter a creative interpretation to accept.")
        return self


class CreateProject(Strict):
    schema_version: Literal["1.0.0"] = VERSION
    name: str = Field(min_length=1, max_length=160)
    brief: str = Field(default="", max_length=5000)
    audience: str = Field(default="General audience", max_length=240)
    language: str = Field(default="en", min_length=1, max_length=30)
    style_id: VideoStyle = "motion_graphics"
    output_formats: list[Literal["9:16", "16:9", "1:1"]] = Field(
        default_factory=lambda: ["9:16"], min_length=1, max_length=3
    )
    budget_cents: int | None = Field(default=None, strict=True, ge=1, le=1_000_000)
    voice_config: VoiceConfiguration | None = None
    speaker_cast: dict[str, SpeakerCastEntry] | None = None

    @model_validator(mode="after")
    def normalize_name(self):
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("Enter a project name.")
        return self


class DiscoverySelection(Strict):
    operation_id: str = Field(pattern=r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
    candidate_id: str = Field(pattern=r"^[a-f0-9]{64}$")


class ProductionProfileSpec(Strict):
    version: Literal["1.0.0"] = "1.0.0"
    kind: Literal["short", "long", "cut"]
    editorial_revision: str | None = Field(default=None, max_length=64)
    cleared_asset_hashes: list[Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]] = Field(
        default_factory=list, max_length=16
    )


class CreateVideo(Strict):
    schema_version: Literal["1.0.0"] = VERSION
    entry_mode: Literal["manual", "autonomous"] = "manual"
    project_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
    draft_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
    title: str | None = Field(default=None, max_length=200)
    reference_asset_ids: list[str] = Field(default_factory=list, max_length=8)
    reference_vision: bool = False
    skill_ids: list[Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=64)]] = Field(
        default_factory=list, max_length=4
    )
    topic: str | None = Field(default=None, max_length=240)
    discovery_selection: DiscoverySelection | None = None
    brief: str = Field(default="", max_length=5000)
    genre: str = Field(default="educational", max_length=80)
    style_id: VideoStyle = "motion_graphics"
    audience: str = Field(default="General audience", max_length=240)
    language: str = Field(default="en", max_length=30)
    voice_id: str | None = Field(default=None, max_length=200)
    voice_config: VoiceConfiguration | None = None
    speaker_cast: dict[str, SpeakerCastEntry] | None = None
    region: str = Field(default="US", pattern=r"^[A-Z]{2}$")
    target_duration_seconds: int = Field(default=30, ge=3, le=420)
    aspect_ratio: Literal["9:16", "16:9", "1:1"] = "9:16"
    production_profile: ProductionProfileSpec | None = None
    targets: list[ProductionTargetInput] = Field(default_factory=list, max_length=12)
    quote_id: str | None = Field(default=None, max_length=36)
    quote_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    stage1: Stage1 = Field(default_factory=Stage1)
    stage2: Stage2 = Field(default_factory=Stage2)
    stage3: Stage3 = Field(default_factory=Stage3)
    generation: Generation = Field(default_factory=Generation)
    execution: ExecutionFeatures | None = None
    agent_model_policy: AgentModelPolicy | None = None
    brand_profile_id: str | None = None
    auto_rule_id: str | None = None

    @model_validator(mode="after")
    def valid_controls(self):
        from .production_profiles import CHAPTER_RUNTIMES, validate_editorial_window, validate_profiled_surfaces

        effective_aspect = self.resolved_aspect_ratio()
        if self.production_profile is None:
            if self.target_duration_seconds > 180:
                raise ValueError(
                    "Unprofiled studio requests support target_duration_seconds between 3 and 180 seconds. "
                    "Select a campaign production_profile (e.g. kind='long') for 300–420s programs."
                )
        else:
            validate_editorial_window(
                self.production_profile.kind,
                self.target_duration_seconds,
                effective_aspect,
            )
            validate_profiled_surfaces(self.production_profile.kind, self.targets)
            if (self.production_profile.kind == "long" and self.execution
                    and self.execution.required_runtime not in (None, *CHAPTER_RUNTIMES)):
                raise ValueError(f"Supported chapter engines: {CHAPTER_RUNTIMES}.")
        if self.discovery_selection and (self.entry_mode != "manual" or not self.topic):
            raise ValueError("A discovery selection requires a manual request with its selected topic.")
        if self.reference_asset_ids and (
            (not self.project_id and not self.draft_id)
            or len(set(self.reference_asset_ids)) != len(self.reference_asset_ids)
            or any(len(identifier) != 36 for identifier in self.reference_asset_ids)
        ):
            raise ValueError("Select unique references from the chosen project or draft.")
        if self.entry_mode == "manual" and not (self.topic or self.brief or self.genre):
            raise ValueError("Enter a topic, brief, or genre for manual creation.")
        if self.stage2.execution_mode not in ("hybrid", "auto", "cloud", "self_hosted"):
            raise ValueError("Unsupported Stage 2 execution mode.")
        if self.stage2.execution_mode == "self_hosted" and self.stage2.provider not in ("auto", "self_managed_openai"):
            raise ValueError("Self-hosted execution requires the self_managed_openai provider or Auto.")
        if self.stage2.reasoning_effort is not None and (
            self.stage2.provider not in ("openai_agents", "claude_managed", "self_managed_openai") or not self.stage2.model
        ):
            raise ValueError("Select a coding provider and model explicitly to configure coding agent reasoning.")
        if self.brand_profile_id:
            raise ValueError("Brand profiles are unavailable.")
        render = self.applied()["render"]
        w, h = render["width"], render["height"]
        if effective_aspect == "9:16" and w * 16 != h * 9:
            raise ValueError("The width and height must be a supported 9:16 pair.")
        if effective_aspect == "16:9" and w * 9 != h * 16:
            raise ValueError("The width and height must be a supported 16:9 pair.")
        if effective_aspect == "1:1" and w != h:
            raise ValueError("The width and height must be a supported 1:1 pair.")
        return self

    def resolved_aspect_ratio(self) -> Literal["9:16", "16:9", "1:1"]:
        if "aspect_ratio" in self.model_fields_set:
            return self.aspect_ratio
        if self.production_profile is not None:
            return "16:9" if self.production_profile.kind == "long" else "9:16"
        if not self.targets:
            return self.aspect_ratio
        # Infer canonical aspect ratio when user selects platform targets without manual pixel dimensions
        surfaces = {(t.platform, t.surface) for t in self.targets}
        if any(s in surfaces for s in (("instagram", "reels"), ("youtube", "shorts"), ("tiktok", "video"))):
            return "9:16"
        if any(s in surfaces for s in (("youtube", "standard"), ("linkedin", "video"))):
            return "16:9"
        return self.aspect_ratio

    def applied(self):
        preset = PRESETS[self.generation.preset]
        render = {key: preset[key] for key in ("width", "height", "fps", "concurrency", "crf")}
        aspect = self.resolved_aspect_ratio()
        if aspect == "16:9":
            render["width"], render["height"] = render["height"], render["width"]
        elif aspect == "1:1":
            render["width"] = render["height"] = min(render["width"], render["height"])
        render.update(self.generation.render.model_dump(exclude_none=True))
        result = {
            "render": render,
            "aspect_ratio": aspect,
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
    operation_id: str | None = Field(default=None, min_length=36, max_length=36)


class SceneReferenceAssignment(Strict):
    scene_id: str = Field(min_length=1, max_length=80)
    asset_ids: list[str] = Field(min_length=1, max_length=8)


class CreativePlanReview(Strict):
    plan_id: str = Field(min_length=36, max_length=36)
    plan_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    decision: Literal["approve", "regenerate"]
    feedback: str = Field(default="", max_length=2000)
    reference_assignments: list[SceneReferenceAssignment] | None = Field(default=None, max_length=24)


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


class CreativeScorecard(Strict):
    """Structured 1-5 human review scorecard across the 14 Phase C creative criteria."""

    opening_hook: int = Field(ge=1, le=5)
    story_coherence: int = Field(ge=1, le=5)
    scene_purpose: int = Field(ge=1, le=5)
    originality: int = Field(ge=1, le=5)
    animation_quality: int = Field(ge=1, le=5)
    character_continuity: int = Field(ge=1, le=5)
    motion_continuity: int = Field(ge=1, le=5)
    visual_hierarchy: int = Field(ge=1, le=5)
    typography: int = Field(ge=1, le=5)
    audio_clarity: int = Field(ge=1, le=5)
    music_sfx_appropriateness: int = Field(ge=1, le=5)
    pacing: int = Field(ge=1, le=5)
    ending_quality: int = Field(ge=1, le=5)
    overall_publishability: int = Field(ge=1, le=5)
    reviewer_notes: str = Field(default="", max_length=2000)

    def average_score(self) -> float:
        fields = (
            self.opening_hook,
            self.story_coherence,
            self.scene_purpose,
            self.originality,
            self.animation_quality,
            self.character_continuity,
            self.motion_continuity,
            self.visual_hierarchy,
            self.typography,
            self.audio_clarity,
            self.music_sfx_appropriateness,
            self.pacing,
            self.ending_quality,
            self.overall_publishability,
        )
        return round(sum(fields) / len(fields), 2)


class ReviewInput(Strict):
    decision: Literal["approve", "reject", "revision"]
    asset_version_id: str = Field(max_length=64)
    artifact_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    metadata: ReleaseMetadata | None = None
    metadata_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    confirm_publish_policy: bool = False
    comments: str = Field(default="", max_length=4000)
    scene_ids: list[str] = Field(default_factory=list, max_length=30)
    additional_budget_usd: float | None = Field(default=None, gt=0, le=100)
    creative_scorecard: CreativeScorecard | None = None

    @model_validator(mode="after")
    def revision_budget_only(self):
        if self.additional_budget_usd is not None and self.decision != "revision":
            raise ValueError("Additional spending applies only to a revision.")
        return self


class PublicationInput(Strict):
    job_id: str
    account_id: str
    scheduled_at: datetime | None = None

    @field_validator("scheduled_at")
    @classmethod
    def timezone_required(cls, value):
        return ReleaseMetadata.timezone_required(value)


class ConnectionInput(Strict):
    provider_id: Literal[
        "openai",
        "anthropic",
        "gemini",
        "openai_agents",
        "claude_managed",
        "self_managed_openai",
        "gemini_omni",
        "veo",
        "runway",
        "openai_realtime",
        "elevenlabs",
        "gemini_tts",
        "azure_speech",
        "cartesia",
        "deepgram",
        "self_hosted_kokoro",
    ]
    credentials: dict[str, str]

    @field_validator("credentials")
    @classmethod
    def approved_fields(cls, value):
        allowed = {
            "api_key",
            "agent_id",
            "environment_id",
            "workspace_id",
            "project_id",
            "model",
            "organization",
            "region",
            "endpoint_url",
            "auth_token",
            "api_version",
        }
        if set(value) - allowed or any(len(v) > 1024 for v in value.values()):
            raise ValueError("Provide only supported connection fields.")
        return value

    @model_validator(mode="after")
    def require_provider_fields(self):
        if self.provider_id == "self_hosted_kokoro":
            if not self.credentials.get("endpoint_url"):
                raise ValueError("Provide an allowlisted self-hosted endpoint_url.")
        elif self.provider_id == "azure_speech":
            if not self.credentials.get("api_key") or not self.credentials.get("region"):
                raise ValueError("Provide both api_key and region for Azure Speech.")
        elif not self.credentials.get("api_key"):
            raise ValueError("Provide the API key and only supported connection fields.")
        return self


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
    dedup_window_hours: int = Field(default=168, ge=12, le=720)
    min_sources: int = Field(default=2, ge=2, le=4)
    min_evidence_quality: float = Field(default=0.35, ge=0.0, le=1.0)
    target_account_ids: list[str] = Field(default_factory=list, max_length=20)
    per_account_daily_cap: dict[str, int] = Field(default_factory=dict)
    format_class: Literal["auto", "shorts", "long_form"] = "auto"
    video: CreateVideo = Field(default_factory=lambda: CreateVideo(entry_mode="autonomous"))

    @field_validator("target_account_ids")
    @classmethod
    def unique_target_accounts(cls, value):
        return list(dict.fromkeys(v for v in value if v))

    @field_validator("per_account_daily_cap")
    @classmethod
    def valid_account_caps(cls, value):
        for account_id, cap in value.items():
            if not account_id or type(cap) is not int or not 1 <= cap <= 50:
                raise ValueError("Per-account daily caps must be integers between 1 and 50.")
        return value

    @field_validator("timezone")
    @classmethod
    def supported_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Choose an IANA timezone.") from exc
        return value


class GlobalScheduleInput(Strict):
    enabled: bool = True
    timezone: str = Field(default="UTC", max_length=100)
    release_windows: list[Annotated[str, StringConstraints(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]] = Field(
        default_factory=list, max_length=12
    )
    active_days: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6], min_length=1, max_length=7)
    daily_cap: int = Field(default=1, ge=1, le=24)
    min_spacing_minutes: int = Field(default=180, ge=15, le=2880)

    @field_validator("timezone")
    @classmethod
    def valid_schedule_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Choose an IANA timezone.") from exc
        return value

    @field_validator("release_windows")
    @classmethod
    def sorted_unique_windows(cls, value):
        return sorted(set(value))

    @field_validator("active_days")
    @classmethod
    def valid_days(cls, value):
        days = sorted(set(value))
        if any(d < 0 or d > 6 for d in days):
            raise ValueError("Active days must be 0 (Monday) through 6 (Sunday).")
        return days


class AccountSettingsInput(Strict):
    daily_publish_cap: int | None = Field(default=None, ge=1, le=50)
    default_format: Literal["auto", "shorts", "long_form"] | None = None


class OAuthChannelSelectionInput(Strict):
    selection_id: str = Field(min_length=16, max_length=128)
    channel_ids: list[str] = Field(min_length=1, max_length=50)

    @field_validator("channel_ids")
    @classmethod
    def unique_channel_ids(cls, value):
        return list(dict.fromkeys(v for v in value if v))


class PaidIntelligenceInput(Strict):
    schema_version: Literal["1.0"] = "1.0"
    operation_type: Literal["prompt_evaluation", "skill_evaluation", "reference_analysis", "idea_development"] = "prompt_evaluation"
    project_id: str | None = Field(default=None, max_length=36)
    model: Literal["gpt-5.4-mini-2026-03-17"] = "gpt-5.4-mini-2026-03-17"
    prompt: str | None = Field(default=None, min_length=1, max_length=8000)
    skill_package_id: str | None = Field(default=None, max_length=36)
    skill_version_id: str | None = Field(default=None, max_length=36)
    expected_behavior: str | None = Field(default=None, min_length=1, max_length=2000)
    reference_asset_id: str | None = Field(default=None, max_length=36)
    authorize_reference_pixels: Literal[True] | None = None
    idea_selection: DiscoverySelection | None = None
    idea_genre: str = Field(default="educational", max_length=80)
    idea_language: str = Field(default="en", max_length=30)
    idea_audience: str = Field(default="General audience", max_length=240)
    ceiling_micro_usd: int = Field(strict=True, gt=0, le=5_000_000)
    authorize_spend: Literal[True]

    @model_validator(mode="after")
    def evaluation_subject(self):
        if self.operation_type == "idea_development":
            if self.idea_selection and not (
                self.prompt or self.skill_package_id or self.skill_version_id or self.reference_asset_id or self.authorize_reference_pixels
            ):
                return self
            raise ValueError("Idea development requires a selected source-backed candidate.")
        if self.idea_selection:
            raise ValueError("Only idea development accepts a discovery selection.")
        if self.operation_type == "reference_analysis":
            if (self.project_id and self.reference_asset_id and self.authorize_reference_pixels
                    and not (self.prompt or self.skill_package_id or self.skill_version_id)):
                return self
            raise ValueError("Reference analysis requires a saved project, a reference asset and pixel delivery consent.")
        if self.reference_asset_id or self.authorize_reference_pixels or not self.expected_behavior:
            raise ValueError("Evaluation requires expected behavior and cannot include reference media.")
        if self.operation_type == "prompt_evaluation" and self.prompt and not (self.skill_package_id or self.skill_version_id):
            return self
        if self.operation_type == "skill_evaluation" and self.skill_package_id and self.skill_version_id and not self.prompt:
            return self
        raise ValueError("Provide a prompt or an exact skill package version matching the selected operation type.")


class IdeaDiscoveryInput(Strict):
    schema_version: Literal["1.0"] = "1.0"
    rule_id: str | None = Field(default=None, max_length=36)
    region: str = Field(default="IN", pattern=r"^[A-Z]{2}$")
    audience: str = Field(default="General audience", max_length=240)
    categories: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(default_factory=list, max_length=15)
    exclusions: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(default_factory=list, max_length=30)
    max_age_hours: int = Field(default=168, ge=12, le=720)
    min_sources: int = Field(default=2, ge=2, le=4)


class RolloutControls(Strict):
    workflow_canary_percent: int = Field(default=100, ge=0, le=100)
    default_storyboard_wire_version: Literal["1.0", "2.0"] = "2.0"
    enable_creative_critic_rollout: bool = False
    enable_scene_parallel_rollout: bool = False
    enable_agent_editor_rollout: bool = False
    max_repair_cycles_cap: int = Field(default=3, ge=0, le=3)
    blocked_feature_flags: list[str] = Field(default_factory=list, max_length=20)


class Settings(Strict):
    paused: bool = False
    max_concurrent_jobs: int = Field(default=2, ge=1, le=8)
    max_daily_spend: float = Field(default=10, gt=0, le=1000)
    session_budget_warning_percent: int = Field(default=80, ge=1, le=100)
    dual_approval: bool = False
    model_preferences: ModelPreferences = Field(default_factory=ModelPreferences)
    default_workflow_engine: Literal["legacy", "langgraph_v1"] = "langgraph_v1"
    rollout_controls: RolloutControls = Field(default_factory=RolloutControls)
    agent_model_policy: AgentModelPolicy | None = None
    production_presets: dict[str, ProductionPresetInput] = Field(default_factory=dict)
    speech_defaults: VoiceConfiguration | None = None
    speaker_cast_defaults: dict[str, SpeakerCastEntry] = Field(default_factory=dict, max_length=12)
    favorite_voices: list[dict[str, str]] = Field(default_factory=list, max_length=100)
    allow_voice_cloning: bool = False


class NotificationPreferences(Strict):
    failures: bool = True
    approvals: bool = True
    deliverables: bool = True
    publishing: bool = True
    budgeting: bool = True
    toasts: bool = True
    sound_alerts: bool = False
    quiet_mode: bool = False


class MemberInput(Strict):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=14, max_length=256)
    roles: list[Literal["admin", "producer", "reviewer", "publisher", "viewer"]] = Field(min_length=1, max_length=5)


class ProjectRenameInput(Strict):
    name: str = Field(min_length=1, max_length=160)


class VideoTitleInput(Strict):
    title: str = Field(min_length=1, max_length=200)


class DraftCreateInput(Strict):
    title: str | None = Field(default=None, max_length=160)
