"""AVReview contract: digest-bound, coverage-honest, timestamped audiovisual findings.

``full_av_review`` is true only when the evaluator received the actual video with frames AND audio layers for the
whole canonical timeline (or, when the model's video audio layer is reduced, a separate native audio review covered
the full duration). Frame or waveform fallbacks never set it. Model confidence is not ground truth.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..contracts import Error

CRITERIA = ("hook", "storytelling", "visual_originality", "motion", "audio", "editing", "continuity",
            "technical_presentation", "sync", "intelligibility")
RUBRIC_WEIGHTS = {"visual_originality": .20, "storytelling": .20, "hook": .15, "motion": .15, "audio": .10,
                  "editing": .10, "continuity": .05, "technical_presentation": .05}
RUBRIC_VERSION = "avs.av-rubric/1"
MODALITIES = ("technical", "frame", "native_video", "native_audio")
REPAIR_CLASSES = ("scene_code", "timing", "audio_mix", "audio_regenerate", "asset", "transition", "caption",
                  "full_restructure", "none")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Finding(_Strict):
    criterion: Literal[CRITERIA]  # type: ignore[valid-type]
    severity: Literal["info", "minor", "major", "critical"]
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(ge=0)
    scene_ids: list[str] = Field(default_factory=list, max_length=12)
    observation: str = Field(min_length=3, max_length=600)
    modality: Literal[MODALITIES]  # type: ignore[valid-type]
    suggested_repair: str = Field(default="", max_length=400)
    repair_class: Literal[REPAIR_CLASSES] = "none"  # type: ignore[valid-type]
    confidence: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _order(self):
        if self.end_seconds < self.start_seconds:
            raise ValueError("Finding ends before it starts.")
        return self


class Interval(_Strict):
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(ge=0)
    modality: Literal[MODALITIES]  # type: ignore[valid-type]
    fps: float | None = None
    layers: list[Literal["frames", "audio", "transcript"]] = Field(default_factory=list)


class AVReview(_Strict):
    schema_version: Literal["1.0.0"] = "1.0.0"
    rubric_version: str = RUBRIC_VERSION
    candidate_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    duration_seconds: float = Field(gt=0)
    evaluator: dict  # provider, model, api family/revision, schema version
    submitted_media: list[dict] = Field(default_factory=list)  # digest + transform/offset mapping per upload
    requested_coverage: list[Interval]
    effective_coverage: list[Interval]
    scores: dict[str, float] = Field(default_factory=dict)  # 0..5 anchored, only criteria actually assessable
    findings: list[Finding] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    usage: dict = Field(default_factory=dict)
    full_av_review: bool = False

    @model_validator(mode="after")
    def _honest(self):
        for interval in self.effective_coverage:
            if interval.end_seconds < interval.start_seconds or interval.end_seconds > self.duration_seconds + 0.05:
                raise ValueError("Effective coverage falls outside the candidate.")
        for value in self.scores.values():
            if not 0 <= value <= 5:
                raise ValueError("Scores are 0-5.")
        covered = {i.modality for i in self.effective_coverage}
        for finding in self.findings:
            if finding.end_seconds > self.duration_seconds + 0.05:
                raise ValueError("A finding cites time beyond the candidate duration.")
            if finding.modality not in covered:
                raise ValueError(f"A finding claims {finding.modality} evidence that was not reviewed.")
            if finding.modality in {"native_video", "native_audio", "frame"} and not any(
                    i.modality == finding.modality and i.start_seconds - 0.5 <= finding.start_seconds
                    and finding.end_seconds <= i.end_seconds + 0.5 for i in self.effective_coverage):
                raise ValueError("A finding cites a time window the evaluator did not inspect.")
        if "audio" in self.scores or "sync" in self.scores or "intelligibility" in self.scores:
            if not any(i.modality == "native_audio" or (i.modality == "native_video" and "audio" in i.layers)
                       for i in self.effective_coverage):
                raise ValueError("Audio criteria require actual audio input.")
        if self.full_av_review != full_coverage(self.effective_coverage, self.duration_seconds):
            raise ValueError("full_av_review must match the effective native audiovisual coverage.")
        return self

    def weighted_score(self) -> float | None:
        present = {k: v for k, v in self.scores.items() if k in RUBRIC_WEIGHTS}
        if set(present) != set(RUBRIC_WEIGHTS):
            return None  # missing criteria are unknown, never zero or pass
        return round(sum(RUBRIC_WEIGHTS[k] * v for k, v in present.items()), 3)


def _span(intervals, duration):
    covered, cursor = 0.0, 0.0
    for i in sorted(intervals, key=lambda x: x.start_seconds):
        start, end = max(i.start_seconds, cursor), min(i.end_seconds, duration)
        if end > start:
            covered += end - start
            cursor = end
    return covered


def full_coverage(intervals: list[Interval], duration: float) -> bool:
    video = [i for i in intervals if i.modality == "native_video" and "frames" in i.layers]
    audio = [i for i in intervals if (i.modality == "native_video" and "audio" in i.layers) or i.modality == "native_audio"]
    threshold = duration - min(0.5, duration * 0.05)
    return _span(video, duration) >= threshold and _span(audio, duration) >= threshold


def validate_review(data: dict) -> AVReview:
    try:
        return AVReview.model_validate(data)
    except ValueError as exc:
        raise Error("AV_REVIEW_INVALID", f"The audiovisual review failed validation: {exc}"[:600], 422) from None


def model_response_schema(scene_ids: list[str]) -> dict:
    """Structured output schema requested from the evaluator model (provider-agnostic JSON Schema)."""
    finding = {"type": "object", "properties": {
        "criterion": {"type": "string", "enum": list(CRITERIA)},
        "severity": {"type": "string", "enum": ["info", "minor", "major", "critical"]},
        "start_seconds": {"type": "number"}, "end_seconds": {"type": "number"},
        "scene_ids": {"type": "array", "items": {"type": "string", "enum": scene_ids or ["unknown"]}},
        "observation": {"type": "string"}, "suggested_repair": {"type": "string"},
        "repair_class": {"type": "string", "enum": list(REPAIR_CLASSES)},
        "confidence": {"type": "number"}},
        "required": ["criterion", "severity", "start_seconds", "end_seconds", "observation", "confidence"]}
    return {"type": "object", "properties": {
        "scores": {"type": "object", "properties": {c: {"type": "number"} for c in CRITERIA}},
        "findings": {"type": "array", "items": finding},
        "limitations": {"type": "array", "items": {"type": "string"}}},
        "required": ["scores", "findings"]}
