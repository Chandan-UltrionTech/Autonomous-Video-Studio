"""Typed schemas, specialist contracts, and small reference-based LangGraph state definitions."""

from __future__ import annotations

from typing import Any, Literal, TypedDict

from pydantic import Field

from ..contracts import CRITIQUE_MAX_SAMPLES, Strict

GRAPH_VERSION = "1.2.0"
REGISTERED_GRAPH_VERSION = "2.0.0"
# Creative Production 2.0 graph (concepts, technical consultation, runtime lock, native AV evaluation, candidate
# selection). Distinct, opt-in via execution.graph_version; historical versions keep their frozen topology.
CP2_GRAPH_VERSION = "3.0.0"

AgentRoleId = Literal[
    "director",
    "researcher",
    "fact_checker",
    "screenwriter",
    "storyboard",
    "reference_continuity",
    "video_coder",
    "audio_director",
    "critic",
    "revision_coordinator",
]


class AgentContract(Strict):
    agent_id: AgentRoleId
    version: str = "1.0.0"
    display_name: str
    responsibility: str
    required_capabilities: list[str] = Field(default_factory=list)
    allowed_tools: list[str] = Field(default_factory=list)
    allowed_skills: list[str] = Field(default_factory=list)
    max_budget_usd: float = Field(default=1.0, gt=0)
    timeout_seconds: int = Field(default=180, ge=10, le=3600)
    max_retries: int = Field(default=2, ge=0, le=5)
    requires_human_review: bool = False


class CreativeBible(Strict):
    schema_version: Literal["1.0.0"] = "1.0.0"
    job_id: str
    title: str
    audience: str
    purpose: str
    main_message: str
    tone: str
    visual_language: str
    narrative_approach: str
    animation_style: str
    color_palette: list[str] = Field(default_factory=list)
    typography_direction: str = ""
    creative_constraints: list[str] = Field(default_factory=list)
    platform_format: str = "9:16"
    language: str = "en"
    audio_identity: str = ""
    approved_references: list[str] = Field(default_factory=list)
    restrictions: list[str] = Field(default_factory=list)
    production_strategy: Literal[
        "lightweight", "research_documentary", "reference_driven", "standard", "fiction", "tutorial", "brand_mascot"
    ] = "standard"
    genre_routing: dict[str, Any] = Field(default_factory=dict)


class EvidenceClaim(Strict):
    id: str
    claim: str
    source_urls: list[str] = Field(min_length=1)
    publishers: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    sensitive: bool = False
    verification_status: Literal[
        "unreviewed", "verified", "insufficient_corroboration", "insufficient_support", "uncited", "contradicted",
    ] = "unreviewed"
    uncertainty_note: str = ""
    associated_scene_ids: list[str] = Field(default_factory=list)
    supporting_excerpts: list[dict[str, str]] = Field(default_factory=list)
    answers_topic: bool | None = None


class EvidenceLedger(Strict):
    schema_version: Literal["1.0.0", "1.1.0", "1.2.0"] = "1.1.0"
    topic: str
    research_intent: dict[str, Any] | None = None
    sources: list[dict[str, Any]] = Field(default_factory=list)
    claims: list[EvidenceClaim] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    sensitive_topic_detected: bool = False
    verified_count: int = 0
    unverified_count: int = 0
    evidence_limit: str = "Metadata and supplied excerpts only. Citations require editorial verification."


class ReferenceSpec(Strict):
    asset_id: str
    sha256: str
    mime: str
    rights: Literal["inspiration_only", "authorized_reuse"]
    usage_category: Literal[
        "inspiration_only",
        "authorized_reuse",
        "character_reference",
        "visual_style_reference",
        "motion_reference",
        "composition_reference",
        "timing_reference",
        "source_footage",
    ]
    visual_summary: str
    palette: list[str] = Field(default_factory=list)
    dimensions: dict[str, int] = Field(default_factory=dict)
    duration_seconds: float | None = None
    scene_bindings: list[str] = Field(default_factory=list)
    analysis_basis: Literal[
        "vision_model", "sampled_video_frames", "measured_metadata_only", "operator_interpretation",
    ] = "measured_metadata_only"


class ReferenceBundle(Strict):
    schema_version: Literal["1.0.0", "1.1.0"] = "1.1.0"
    references: list[ReferenceSpec] = Field(default_factory=list)
    vision_delivered_asset_ids: list[str] = Field(default_factory=list)


class ContinuityEntity(Strict):
    entity_id: str
    kind: Literal["character", "object", "prop", "location", "environment", "brand"]
    name: str
    visual_invariants: list[str] = Field(default_factory=list)
    palette: list[str] = Field(default_factory=list)
    scene_states: dict[str, str] = Field(default_factory=dict)
    approved_exceptions: list[str] = Field(default_factory=list)
    source_asset_ids: list[str] = Field(default_factory=list)


class ContinuityBible(Strict):
    schema_version: Literal["1.0.0"] = "1.0.0"
    entities: list[ContinuityEntity] = Field(default_factory=list)
    global_invariants: list[str] = Field(default_factory=list)
    continuity_warnings: list[str] = Field(default_factory=list)


class DialogueLine(Strict):
    speaker_id: str
    text: str
    direction: str = ""


class ScreenplayScene(Strict):
    id: str
    beat_index: int = Field(ge=0)
    start_seconds: float = Field(ge=0.0)
    end_seconds: float = Field(gt=0.0)
    purpose: str
    narration: str
    dialogue: list[DialogueLine] = Field(default_factory=list)
    emotional_tone: str = "engaging"
    speaker_id: str | None = None
    source_claim_ids: list[str] = Field(default_factory=list)


class Screenplay(Strict):
    schema_version: Literal["1.0.0"] = "1.0.0"
    job_id: str
    title: str
    hook: str
    story_beats: list[str] = Field(min_length=2)
    scenes: list[ScreenplayScene] = Field(min_length=1)
    language: str = "en"
    duration_target_seconds: float = Field(gt=0.0)


class ShotSpec(Strict):
    shot_id: str
    scene_id: str
    start_frame: int = Field(ge=0)
    duration_frames: int = Field(ge=1)
    visual_direction: str
    camera: str
    composition: str
    animation: str
    transition: str
    caption_text: str
    audio_cue: str = ""
    sfx: list[str] = Field(default_factory=list)
    music_cue: str = ""
    reference_asset_ids: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)


class ShotPlan(Strict):
    schema_version: Literal["1.0.0"] = "1.0.0"
    fps: int = Field(ge=12, le=120)
    width: int = Field(ge=320)
    height: int = Field(ge=320)
    total_frames: int = Field(ge=1)
    shots: list[ShotSpec] = Field(min_length=1)


class AudioPlan(Strict):
    schema_version: Literal["1.0.0"] = "1.0.0"
    voice_id: str
    music_rights_profile: str
    pronunciations: dict[str, str] = Field(default_factory=dict)
    narration_segments: list[dict[str, Any]] = Field(default_factory=list)
    sfx_cues: list[dict[str, Any]] = Field(default_factory=list)
    music_transitions: list[dict[str, Any]] = Field(default_factory=list)
    ambient_beds: list[str] = Field(default_factory=list)
    mix_targets: dict[str, Any] = Field(default_factory=lambda: {"sample_rate": 48000, "loudnorm_lufs": -16.0})
    timing_summary: dict[str, Any] = Field(default_factory=dict)


FrameCritiqueCriterion = Literal["visual_originality", "hook", "editing", "continuity", "technical_presentation"]


class CritiqueFinding(Strict):
    issue_id: str
    category: Literal["objective_technical", "evidence_requirement", "subjective_creative"]
    severity: Literal["critical", "warning", "info"]
    criterion: FrameCritiqueCriterion | None = Field(default=None, exclude_if=lambda value: value is None)
    confidence: float | None = Field(default=None, ge=0, le=1, exclude_if=lambda value: value is None)
    affected_scene_ids: list[str] = Field(default_factory=list)
    affected_shot_ids: list[str] = Field(default_factory=list)
    evidence_timestamps_seconds: list[float] = Field(default_factory=list)
    summary: str
    evidence: str
    proposed_repair: str | None = None
    repair_route: Literal["none", "deterministic", "audio", "source_code", "scene_regenerate"] = "none"


class CritiqueSample(Strict):
    id: str
    scene_id: str
    shot_id: str
    seconds: float = Field(ge=0)


class CritiqueCoverage(Strict):
    video_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    samples: list[CritiqueSample] = Field(default_factory=list, max_length=CRITIQUE_MAX_SAMPLES)
    audio: Literal["measured_levels", "absent", "unassessed"]
    budget_limited: bool = False
    full_av_review: Literal[False] = False


class CritiqueReport(Strict):
    schema_version: Literal["1.0.0", "1.1.0", "1.2.0"] = "1.0.0"
    reviewed_version: int = 1
    overall_verdict: Literal["pass", "revise", "human_review_required"]
    objective_failures: list[CritiqueFinding] = Field(default_factory=list)
    evidence_failures: list[CritiqueFinding] = Field(default_factory=list)
    subjective_judgments: list[CritiqueFinding] = Field(default_factory=list)
    affected_scene_ids: list[str] = Field(default_factory=list)
    review_model: str | None = None
    analysis_basis: Literal["multimodal_frames", "ordered_frame_samples", "deterministic_metrics_only"] = "deterministic_metrics_only"
    coverage: CritiqueCoverage | None = Field(default=None, exclude_if=lambda coverage: coverage is None)
    repair_cycle: int = 0


class SceneProductionContract(Strict):
    schema_version: Literal["1.0.0"] = "1.0.0"
    project_id: str
    job_id: str
    production_run_id: str
    scene_id: str
    start_frame: int = Field(ge=0)
    duration_frames: int = Field(ge=1)
    width: int
    height: int
    fps: int
    screenplay_hash: str
    shot_plan_hash: str
    reference_bindings: list[str] = Field(default_factory=list)
    continuity_state: dict[str, Any] = Field(default_factory=dict)
    coding_model_policy: dict[str, Any] = Field(default_factory=dict)
    dependency_fingerprint: str


class ProductionGraphState(TypedDict, total=False):
    fiction: bool
    workspace_id: str
    project_id: str
    job_id: str
    production_run_id: str
    thread_id: str
    graph_version: str
    feature_flags: dict[str, Any]
    model_policy: dict[str, Any]
    budget_snapshot: dict[str, Any]
    current_stage: str
    status: str
    production_strategy: str
    needs_discovery: bool
    needs_research: bool
    has_references: bool
    creative_bible_id: str | None
    evidence_ledger_id: str | None
    research_round: int
    eligible_claim_ids: list[str]
    reference_spec_id: str | None
    continuity_bible_id: str | None
    screenplay_id: str | None
    shot_plan_id: str | None
    audio_plan_id: str | None
    critique_report_id: str | None
    video_spec_ready: bool
    director_brief_ready: bool
    scene_task_ids: list[str]
    repair_target_scene_ids: list[str]
    repair_cycle: int
    repair_audio: bool
    repair_audio_scene_ids: list[str]
    max_repair_cycles: int
    plan_approved: bool | None
    error_code: str | None
    error_message: str | None


class EditingGraphState(TypedDict, total=False):
    workspace_id: str
    project_id: str
    job_id: str | None
    base_revision_id: str
    edit_session_id: str | None
    instruction: str
    target_clip_id: str | None
    replacement_asset_id: str | None
    video_provider: str | None
    video_model: str | None
    use_llm: bool
    confirm_budget: bool
    preview_only: bool
    expected_base_revision_id: str | None
    execution_route: str
    strategy: str
    affected_scene_ids: list[str]
    invalidated_nodes: list[str]
    estimated_cost_usd: float
    target_revision_id: str | None
    status: str
    error_code: str | None
    error_message: str | None
