"""Validated long-form chapter program plan with single-pass frame quantization and lease fencing."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .contracts import Error, digest
from .production_profiles import MAX_SCENE_EXECUTION_SECONDS, PRODUCTION_PROFILE_VERSION

PROGRAM_PLAN_SCHEMA_VERSION = "1.0.0"
SUPPORTED_FPS = (24, 30)


def quantize_ms_to_frame(ms: int, fps: int) -> int:
    """Quantize an absolute millisecond timestamp once to an integer frame boundary."""
    if fps not in SUPPORTED_FPS:
        raise ValueError(f"Unsupported fps {fps}. Expected one of {SUPPORTED_FPS}.")
    if ms < 0:
        raise ValueError(f"Timestamp must be non-negative (got {ms}ms).")
    return (ms * fps) // 1000


def compute_chapter_fingerprint(
    *,
    chapter_id: str,
    source_beats: list[str],
    start_frame: int,
    end_frame: int,
    voice_id: str,
    narration_hash: str,
    asset_hashes: list[str],
    renderer_version: str,
    profile_version: str,
    settings: dict[str, Any],
) -> str:
    """Deterministic fingerprint covering every input that affects a chapter's media."""
    return digest(
        {
            "chapter_id": chapter_id,
            "source_beats": source_beats,
            "start_frame": start_frame,
            "end_frame": end_frame,
            "voice_id": voice_id,
            "narration_hash": narration_hash,
            "asset_hashes": sorted(asset_hashes),
            "renderer_version": renderer_version,
            "profile_version": profile_version,
            "settings": settings,
        }
    )


@dataclass(frozen=True)
class ChapterPlan:
    chapter_id: str
    ordinal: int
    label: str
    source_beats: list[str]
    start_ms: int
    end_ms: int
    start_frame: int
    end_frame: int
    transition_overlap_ms: int
    transition_overlap_frames: int
    voice_id: str
    narration_hash: str
    asset_hashes: list[str]
    renderer_version: str
    profile_version: str
    settings: dict[str, Any]
    fingerprint: str

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms

    @property
    def duration_frames(self) -> int:
        return self.end_frame - self.start_frame

    def to_dict(self) -> dict[str, Any]:
        return {
            "chapter_id": self.chapter_id,
            "ordinal": self.ordinal,
            "label": self.label,
            "source_beats": self.source_beats,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "start_frame": self.start_frame,
            "end_frame": self.end_frame,
            "duration_frames": self.duration_frames,
            "transition_overlap_ms": self.transition_overlap_ms,
            "transition_overlap_frames": self.transition_overlap_frames,
            "voice_id": self.voice_id,
            "narration_hash": self.narration_hash,
            "asset_hashes": self.asset_hashes,
            "renderer_version": self.renderer_version,
            "profile_version": self.profile_version,
            "settings": self.settings,
            "fingerprint": self.fingerprint,
        }


@dataclass(frozen=True)
class ProgramPlan:
    schema_version: str
    program_id: str
    fps: int
    width: int
    height: int
    total_duration_ms: int
    total_frames: int
    chapters: list[ChapterPlan]
    estimated_cost_usd: float
    max_budget_usd: float
    plan_hash: str = field(init=False)

    def __post_init__(self):
        payload = {
            "schema_version": self.schema_version,
            "program_id": self.program_id,
            "fps": self.fps,
            "width": self.width,
            "height": self.height,
            "total_duration_ms": self.total_duration_ms,
            "total_frames": self.total_frames,
            "chapters": [c.to_dict() for c in self.chapters],
        }
        object.__setattr__(self, "plan_hash", digest(payload))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "program_id": self.program_id,
            "fps": self.fps,
            "width": self.width,
            "height": self.height,
            "total_duration_ms": self.total_duration_ms,
            "total_frames": self.total_frames,
            "estimated_cost_usd": self.estimated_cost_usd,
            "max_budget_usd": self.max_budget_usd,
            "plan_hash": self.plan_hash,
            "chapters": [c.to_dict() for c in self.chapters],
        }


def build_program_plan(
    *,
    program_id: str,
    raw_chapters: list[dict[str, Any]],
    fps: int = 30,
    width: int = 1920,
    height: int = 1080,
    voice_id: str = "default",
    renderer_version: str = "ffmpeg-trusted-1.0",
    profile_version: str = PRODUCTION_PROFILE_VERSION,
    estimated_cost_usd: float = 0.0,
    max_budget_usd: float = 10.0,
    expected_total_ms: int | None = None,
    min_total_ms: int = 300_000,
    max_total_ms: int = 420_000,
    max_chapter_ms: int = MAX_SCENE_EXECUTION_SECONDS * 1000,
) -> ProgramPlan:
    """Validate and compile ordered chapter specs into a frame-quantized immutable ProgramPlan."""
    if fps not in SUPPORTED_FPS:
        raise ValueError(f"Unsupported fps {fps}. Expected one of {SUPPORTED_FPS}.")
    if not raw_chapters:
        raise ValueError("Program plan requires at least one chapter.")
    if estimated_cost_usd > max_budget_usd:
        raise ValueError(
            f"Estimated program cost (${estimated_cost_usd:.4f}) exceeds max budget (${max_budget_usd:.4f})."
        )

    chapters: list[ChapterPlan] = []
    seen_ids: set[str] = set()
    prev_end_ms = 0

    for idx, raw in enumerate(raw_chapters, start=1):
        cid = str(raw["chapter_id"])
        if not cid or cid in seen_ids:
            raise ValueError(f"Duplicate or empty chapter_id '{cid}'.")
        seen_ids.add(cid)

        ordinal = int(raw.get("ordinal", idx))
        if ordinal != idx:
            raise ValueError(f"Chapters must be strictly ordered starting at 1 (got {ordinal} at position {idx}).")

        start_ms = int(raw["start_ms"])
        end_ms = int(raw["end_ms"])
        overlap_ms = int(raw.get("transition_overlap_ms", 0))
        if overlap_ms < 0:
            raise ValueError(f"Chapter '{cid}' has negative transition_overlap_ms ({overlap_ms}).")
        if idx == 1 and (start_ms != 0 or overlap_ms != 0):
            raise ValueError("First chapter must start at 0ms with zero overlap.")
        if end_ms <= start_ms:
            raise ValueError(f"Chapter '{cid}' must have end_ms > start_ms.")
        dur_ms = end_ms - start_ms
        if dur_ms > max_chapter_ms:
            raise ValueError(
                f"Chapter '{cid}' duration ({dur_ms / 1000:.1f}s) exceeds bounded per-chapter renderer limit ({max_chapter_ms / 1000:.1f}s)."
            )
        if idx > 1:
            expected_start = prev_end_ms - overlap_ms
            if start_ms > expected_start:
                raise ValueError(
                    f"Unplanned gap before chapter '{cid}': expected start {expected_start}ms, got {start_ms}ms."
                )
            if start_ms < expected_start:
                raise ValueError(
                    f"Double-counted overlap before chapter '{cid}': expected start {expected_start}ms, got {start_ms}ms."
                )
            if overlap_ms >= dur_ms:
                raise ValueError(f"Transition overlap ({overlap_ms}ms) must be shorter than chapter '{cid}' ({dur_ms}ms).")

        start_frame = quantize_ms_to_frame(start_ms, fps)
        end_frame = quantize_ms_to_frame(end_ms, fps)
        overlap_frames = quantize_ms_to_frame(overlap_ms, fps)
        if end_frame <= start_frame:
            raise ValueError(f"Chapter '{cid}' quantizes to zero frames.")

        narration_text = str(raw.get("narration_text", ""))
        narration_hash = str(raw.get("narration_hash") or digest({"narration": narration_text}))
        asset_hashes = list(raw.get("asset_hashes") or [])
        settings = dict(raw.get("settings") or {"width": width, "height": height, "fps": fps})
        ch_voice = str(raw.get("voice_id") or voice_id)
        beats = list(raw.get("source_beats") or [])
        fp = compute_chapter_fingerprint(
            chapter_id=cid,
            source_beats=beats,
            start_frame=start_frame,
            end_frame=end_frame,
            voice_id=ch_voice,
            narration_hash=narration_hash,
            asset_hashes=asset_hashes,
            renderer_version=renderer_version,
            profile_version=profile_version,
            settings=settings,
        )
        chapters.append(
            ChapterPlan(
                chapter_id=cid,
                ordinal=ordinal,
                label=str(raw.get("label") or cid),
                source_beats=beats,
                start_ms=start_ms,
                end_ms=end_ms,
                start_frame=start_frame,
                end_frame=end_frame,
                transition_overlap_ms=overlap_ms,
                transition_overlap_frames=overlap_frames,
                voice_id=ch_voice,
                narration_hash=narration_hash,
                asset_hashes=asset_hashes,
                renderer_version=renderer_version,
                profile_version=profile_version,
                settings=settings,
                fingerprint=fp,
            )
        )
        prev_end_ms = end_ms

    total_ms = prev_end_ms
    if expected_total_ms is not None and total_ms != expected_total_ms:
        raise ValueError(f"Program total ({total_ms}ms) does not match expected total ({expected_total_ms}ms).")
    if total_ms < min_total_ms or total_ms > max_total_ms:
        raise ValueError(
            f"Program total ({total_ms / 1000:.1f}s) is outside allowed range "
            f"[{min_total_ms / 1000:.1f}s, {max_total_ms / 1000:.1f}s]."
        )
    # Single authoritative total frame count from final absolute boundary
    total_frames = quantize_ms_to_frame(total_ms, fps)
    return ProgramPlan(
        schema_version=PROGRAM_PLAN_SCHEMA_VERSION,
        program_id=program_id,
        fps=fps,
        width=width,
        height=height,
        total_duration_ms=total_ms,
        total_frames=total_frames,
        chapters=chapters,
        estimated_cost_usd=estimated_cost_usd,
        max_budget_usd=max_budget_usd,
    )


def reusable_chapters(old_plan: ProgramPlan, new_plan: ProgramPlan, completed_by_id: dict[str, str]) -> tuple[list[str], list[str]]:
    """Return (reused_chapter_ids, dirty_chapter_ids) comparing exact fingerprints."""
    old_by_id = {c.chapter_id: c for c in old_plan.chapters}
    reused: list[str] = []
    dirty: list[str] = []
    for ch in new_plan.chapters:
        old = old_by_id.get(ch.chapter_id)
        if old and old.fingerprint == ch.fingerprint and ch.chapter_id in completed_by_id:
            reused.append(ch.chapter_id)
        else:
            dirty.append(ch.chapter_id)
    return reused, dirty


class LeaseCoordinator:
    """In-memory/persisted-compatible monotonic fence coordinator for atomic chapter/master commits."""

    def __init__(self, operation_id: str):
        self.operation_id = operation_id
        self.current_epoch = 0
        self.active_owner: str | None = None
        self.master_committed: dict[str, Any] | None = None

    def acquire(self, owner: str) -> int:
        self.current_epoch += 1
        self.active_owner = owner
        return self.current_epoch

    def check_fence(self, owner: str, epoch: int) -> None:
        if owner != self.active_owner or epoch != self.current_epoch:
            raise Error(
                "STALE_WORKER_FENCED",
                f"Worker '{owner}' (epoch {epoch}) was superseded by '{self.active_owner}' (epoch {self.current_epoch}).",
                409,
            )

    def commit_master(self, owner: str, epoch: int, master_manifest: dict[str, Any]) -> dict[str, Any]:
        self.check_fence(owner, epoch)
        if self.master_committed is not None:
            raise Error("MASTER_ALREADY_COMMITTED", "An immutable master has already been promoted for this operation.", 409)
        self.master_committed = dict(master_manifest) | {"operation_id": self.operation_id, "committed_by": owner, "epoch": epoch}
        return self.master_committed
