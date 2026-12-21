"""Bounded reference ingestion through the isolated Python media runtime."""

import shutil
from pathlib import Path
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field, StringConstraints, ValidationError
from sqlalchemy import func, select

from .contracts import Error, Strict
from .db import MediaAsset, Project, db, lock_workspace
from .media.project_python import run_project_python
from .storage import artifact_path, file_hash, store_file
from .workflow import audit, scoped

MAX_UPLOAD = 8 * 1024**2
MAX_NORMALIZED = 32 * 1024**2
PROJECT_LIMIT = 256 * 1024**2
WORKSPACE_LIMIT = 1024 * 1024**2
PROJECT_REFERENCES = 100
INSPECTOR = Path(__file__).parent / "media" / "inspect_reference_image.py"
AV_INSPECTOR = INSPECTOR.with_name("inspect_reference_av.py")
REFERENCE_OUTPUTS = {
    "image": ("reference.png", "image/png"),
    "video": ("reference.mp4", "video/mp4"),
    "audio": ("reference.wav", "audio/wav"),
}


class ImageFacts(Strict):
    width: int = Field(ge=1, le=8192)
    height: int = Field(ge=1, le=8192)
    original_format: Annotated[str, StringConstraints(pattern=r"^(PNG|JPEG|WEBP)$")]
    palette_on_white: list[Annotated[str, StringConstraints(pattern=r"^#[a-f0-9]{6}$")]] = Field(
        min_length=1, max_length=5
    )


class AudioObservations(Strict):
    peak_dbfs: float = Field(ge=-96, le=0)
    rms_dbfs: float = Field(ge=-96, le=0)
    quiet_fraction: float = Field(ge=0, le=1)
    level_rise_seconds: list[Annotated[float, Field(ge=0, le=30)]] = Field(max_length=30)
    dynamic_range_db: float | None = Field(default=None, ge=0, le=96)
    active_fraction: float | None = Field(default=None, ge=0, le=1)
    zero_crossing_rate: float | None = Field(default=None, ge=0, le=1)
    pause_count: int | None = Field(default=None, ge=0, le=1000)
    cadence_profile: Literal["silent", "sparse_pauses", "conversational_bursts", "continuous_bed"] | None = None


class AudioFacts(Strict):
    original_format: Literal["WAV", "MP3"]
    duration_seconds: float = Field(gt=0, le=30)
    sample_rate: Literal[24000]
    channels: Literal[1]
    audio_observations: AudioObservations | None = None


class ReferenceEditObservations(Strict):
    sampling_fps: Literal[4]
    estimated_cut_seconds: list[Annotated[float, Field(gt=0, le=30)]] = Field(max_length=30)
    interval_lengths_seconds: list[Annotated[float, Field(ge=0, le=30)]] = Field(min_length=1, max_length=31)
    mean_between_cut_pixel_change: float | None = Field(ge=0, le=1)
    cuts_per_minute: float | None = Field(default=None, ge=0, le=600)
    median_shot_seconds: float | None = Field(default=None, ge=0, le=30)
    rhythm_profile: Literal["static", "deliberate", "balanced", "rapid"] | None = None


class MotionObservations(Strict):
    mean_motion: float = Field(ge=0, le=1)
    peak_motion: float = Field(ge=0, le=1)
    motion_cadence: Literal["minimal", "gentle", "moderate", "dynamic"]
    primary_motion_zone: Literal["center", "edges", "uniform", "minimal"]
    high_motion_seconds: list[Annotated[float, Field(ge=0, le=30)]] = Field(max_length=20)


class VideoFacts(Strict):
    original_format: Literal["MP4"]
    duration_seconds: float = Field(gt=0, le=30)
    width: int = Field(ge=2, le=1920)
    height: int = Field(ge=2, le=1920)
    fps: float = Field(gt=0, le=60)
    has_audio: bool
    audio_observations: AudioObservations | None = None
    visual_change_seconds: list[Annotated[float, Field(ge=0, le=30)]] = Field(max_length=30)
    mean_pixel_change: float | None = Field(ge=0, le=1)
    representative_seconds: list[Annotated[float, Field(ge=0, le=30)]] = Field(min_length=3, max_length=6)
    edit_observations: ReferenceEditObservations | None = None
    motion_observations: MotionObservations | None = None


def inspect_image(directory: Path, source: Path) -> tuple[Path, ImageFacts]:
    project = source.parent
    script = project / "inspect_reference_image.py"
    shutil.copyfile(INSPECTOR, script)
    normalized, facts = directory / "reference.png", directory / "facts.json"
    try:
        run_project_python(
            project,
            script,
            [
                source.name,
                "/job/output/reference.png",
                "/job/output/facts.json",
            ],
            {"reference.png": normalized, "facts.json": facts},
            timeout=12,
        )
    except Error as error:
        if error.code == "RUNTIME_NOT_READY":
            raise
        raise Error(
            "INVALID_REFERENCE_IMAGE", "Use a valid still PNG, JPEG, or WebP within the image limits.", 422
        ) from None
    try:
        if not 0 < normalized.stat().st_size <= MAX_NORMALIZED or facts.stat().st_size > 2048:
            raise ValueError("Invalid inspector output.")
        info = ImageFacts.model_validate_json(facts.read_bytes())
        with normalized.open("rb") as stream:
            header = stream.read(24)
        if (
            len(header) != 24
            or header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
            or (int.from_bytes(header[16:20]), int.from_bytes(header[20:24])) != (info.width, info.height)
            or info.width * info.height > 12_000_000
        ):
            raise ValueError("Invalid inspector output.")
    except (OSError, ValidationError, ValueError):
        raise Error("INVALID_REFERENCE_IMAGE", "The reference image could not be normalized safely.", 422) from None
    return normalized, info


def inspect_timed(directory, source, kind):
    normalized = directory / REFERENCE_OUTPUTS[kind][0]
    facts = directory / "facts.json"
    script = source.parent / AV_INSPECTOR.name
    shutil.copyfile(AV_INSPECTOR, script)
    try:
        run_project_python(
            source.parent,
            script,
            [kind, source.name, f"/job/output/{normalized.name}", "/job/output/facts.json"],
            {normalized.name: normalized, facts.name: facts},
            timeout=55,
        )
        if not 44 < normalized.stat().st_size <= MAX_NORMALIZED or facts.stat().st_size > 4096:
            raise ValueError("Invalid media inspector output.")
        with normalized.open("rb") as stream:
            header = stream.read(12)
        if kind == "video":
            if header[4:8] != b"ftyp":
                raise ValueError("Expected a normalized MP4.")
            observed = VideoFacts.model_validate_json(facts.read_bytes())
        else:
            if header[:4] != b"RIFF" or header[8:] != b"WAVE":
                raise ValueError("Expected a normalized WAV.")
            observed = AudioFacts.model_validate_json(facts.read_bytes())
        return normalized, observed
    except Error as error:
        if error.code == "RUNTIME_NOT_READY":
            raise
    except (ValueError, OSError):
        pass
    raise Error("INVALID_REFERENCE_MEDIA", "Use a supported reference clip of up to 30 seconds.", 422)


def save_reference(conf, actor, project_id, source, *, label, role, rights, kind="image"):
    source_sha = file_hash(source)
    identifier = str(uuid5(NAMESPACE_URL, f"avs:project:{project_id}:reference:{role}:{source_sha}"))
    with db(conf) as session:
        scoped(session, Project, project_id, actor.workspace_id)
        existing = session.get(MediaAsset, identifier)
        if existing is not None:
            return verify_replay(existing, label, rights, kind)
    directory = source.parent.parent
    normalized, facts = inspect_image(directory, source) if kind == "image" else inspect_timed(directory, source, kind)
    digest, size = file_hash(normalized), normalized.stat().st_size
    with db(conf, write=True) as session:
        lock_workspace(session, actor.workspace_id)
        scoped(session, Project, project_id, actor.workspace_id)
        existing = session.get(MediaAsset, identifier)
        if existing is not None:
            return verify_replay(existing, label, rights, kind)
        check_capacity(session, actor.workspace_id, project_id, size)
        key = f"{actor.workspace_id}/{identifier}"
        path = artifact_path(conf, key)
        if path.exists():
            if not path.is_file() or file_hash(path) != digest:
                raise Error("ARTIFACT_INVALID", "Existing reference bytes failed verification.", 500)
        else:
            store_file(conf, key, normalized)
        row = MediaAsset(
            id=identifier,
            project_id=project_id,
            user_id=actor.id,
            label=label,
            source_type="upload",
            role=role,
            rights=rights,
            source_sha256=source_sha,
            sha256=digest,
            size=size,
            mime=REFERENCE_OUTPUTS[kind][1],
            details=facts.model_dump(),
        )
        session.add(row)
        session.flush()
        audit(session, actor.workspace_id, actor.id, "reference.uploaded", row.id, project_id=project_id)
        return row


def verify_replay(asset, label, rights, kind):
    if asset.rights != rights or asset.label != label or asset.mime != REFERENCE_OUTPUTS[kind][1]:
        raise Error("REFERENCE_CONFLICT", "This image and role already have a saved label and usage declaration.")
    return asset


def check_capacity(session, workspace, project, size):
    query = select(func.coalesce(func.sum(MediaAsset.size), 0))
    project_bytes = session.scalar(query.where(MediaAsset.project_id == project))
    workspace_bytes = session.scalar(query.join(Project).where(Project.workspace_id == workspace))
    count = session.scalar(select(func.count()).select_from(MediaAsset).where(MediaAsset.project_id == project))
    if count >= PROJECT_REFERENCES or project_bytes + size > PROJECT_LIMIT or workspace_bytes + size > WORKSPACE_LIMIT:
        raise Error("REFERENCE_STORAGE_LIMIT", "This upload would exceed the reference storage limit.", 413)
