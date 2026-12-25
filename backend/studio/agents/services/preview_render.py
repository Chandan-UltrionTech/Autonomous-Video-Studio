"""Immutable technical preview of the executable project across profiles and execution modes."""

from math import floor, gcd
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from sqlalchemy import select

from ...contracts import Error, canonical, digest
from ...db import CreativeArtifact, db, uid
from ...finance import production_headroom_usd
from ...media import ENCODER_PRESETS
from ...media.audio import run_local
from ...media.qa import validate_video
from ...media.sandbox_runner import render_authored_project
from ...storage import artifact_path, file_hash, store_file
from ..events import emit_graph_event
from .artifact_store import save_creative_artifact

PREVIEW_PROFILES: dict[str, dict[str, Any]] = {
    "fast": {"min_short_side": 320, "divisor_share": 4, "preset": "fast", "crf": 30},
    "balanced": {"min_short_side": 432, "divisor_share": 3, "preset": "balanced", "crf": 29},
    "studio": {"min_short_side": 320, "divisor_share": 2, "preset": "fast", "crf": 28},
}

SUPPORTED_PREVIEW_EXECUTION_MODES = {"hybrid", "auto", "self_hosted", "cloud"}


def preview_settings(options: dict[str, Any], *, profile: str | None = None) -> dict[str, Any]:
    chosen = str(profile or options.get("preset") or "balanced")
    spec = PREVIEW_PROFILES.get(chosen)
    if spec is None:
        raise Error("PREVIEW_PROFILE_UNSUPPORTED", f"Unsupported preview profile '{chosen}'.", 422)
    width, height = options["width"], options["height"]
    divisor = gcd(width, height)
    unit_width, unit_height = width // divisor, height // divisor
    min_side = min(unit_width, unit_height)
    floor_mult = max(1, divisor // spec["divisor_share"])
    min_mult = (spec["min_short_side"] + min_side - 1) // min_side
    multiplier = min(divisor, max(floor_mult, min_mult))
    while multiplier < divisor and ((unit_width * multiplier) % 2 or (unit_height * multiplier) % 2):
        multiplier += 1
    if (unit_width * multiplier) % 2 or (unit_height * multiplier) % 2:
        multiplier = divisor
    return options | {
        "width": max(320, unit_width * multiplier),
        "height": max(320, unit_height * multiplier),
        "preset": spec["preset"],
        "crf": spec["crf"],
    }


def can_route_preview_repair(conf, job) -> tuple[bool, str | None]:
    execution = (job.config or {}).get("execution") or {}
    if execution.get("workflow_engine", "langgraph_v1") != "langgraph_v1":
        return False, "PREVIEW_REPAIR_UNSUPPORTED_WORKFLOW"
    cycle = int((job.applied or {}).get("langgraph_repair_cycle") or 0)
    max_cycles = int(execution.get("max_repair_cycles", 1))
    if max_cycles < 1 or cycle >= max_cycles:
        return False, "PREVIEW_REPAIR_CYCLES_EXHAUSTED"
    applied = job.applied or {}
    spent = (
        float(applied.get("research_reserved", 0.0))
        + float(applied.get("narration_reserved_usd", 0.0))
        + float(applied.get("managed_reserved_cents", 0)) / 100.0
    )
    with db(conf) as session:
        headroom = production_headroom_usd(session, job, spent)
    if floor(headroom * 100) < 1:
        return False, "PREVIEW_REPAIR_BUDGET_EXHAUSTED"
    return True, None


def _affected_scenes_from_qa(spec: dict[str, Any], qa: dict[str, Any]) -> list[str]:
    scenes = spec.get("scenes") or []
    analysis = qa.get("analysis") or {}
    segments = analysis.get("black_segments") or []
    affected: set[str] = set()
    for seg in segments:
        start = float(seg.get("start") or 0.0)
        end = float(seg.get("end") or 0.0)
        for scene in scenes:
            if float(scene["start_seconds"]) < end and float(scene["end_seconds"]) > start:
                affected.add(scene["id"])
    return [scene["id"] for scene in scenes if scene["id"] in affected]


def _transcode_cloud_preview(cloud_video: Path, target_video: Path, settings: dict[str, Any]) -> None:
    ff_preset = ENCODER_PRESETS.get(str(settings["preset"]), "fast")
    proc = run_local(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(cloud_video),
            "-vf", f"scale={settings['width']}:{settings['height']}:flags=lanczos",
            "-c:v", "libx264", "-preset", ff_preset, "-crf", str(settings["crf"]),
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(target_video),
        ],
        timeout=60,
    )
    if proc.returncode or not target_video.is_file():
        raise Error("PREVIEW_QA_FAILED", "Could not build scaled preview from cloud MP4.", 422)


def render_studio_preview(
    conf,
    runtime,
    job,
    *,
    manifest,
    archive,
    options,
    inventory,
    stems_dir,
    source_artifacts,
    execution_mode: str | None = None,
    cloud_mp4_bytes: bytes | None = None,
    scene_parallel: bool = False,
    scene_visuals: tuple[Path, Path] | None = None,
    permit_repair_on_failure: bool = False,
) -> dict[str, Any]:
    mode = str(execution_mode or (job.config or {}).get("stage2", {}).get("execution_mode") or "hybrid")
    if mode not in SUPPORTED_PREVIEW_EXECUTION_MODES:
        raise Error("PREVIEW_ROUTE_UNSUPPORTED", f"Preview execution mode '{mode}' is unsupported.", 422)

    profile = str(options.get("preset") or (job.config or {}).get("generation", {}).get("preset") or "balanced")
    recording_options = {}
    if job.applied.get("recording_plan"):
        from ...demo_evidence import cleared_recordings

        with db(conf) as session:
            records = cleared_recordings(session, conf, job.workspace_id, job.id)
        if not records or mode == "cloud":
            raise Error("EVIDENCE_REQUIRED", "Recording previews require a verified hybrid render.", 409)
        recording_options["cleared_recordings"] = records
    settings = preview_settings(options, profile=profile)
    effective_path = (
        "scene_parallel"
        if scene_parallel
        else ("cloud_mp4" if mode == "cloud" and cloud_mp4_bytes else ("cloud_fallback_sandbox" if mode == "cloud" else mode))
    )
    identity = digest({
        "source": manifest["source_artifact_sha256"],
        "campaign_logo_sha256": (job.applied.get("campaign_logo") or {}).get("sha256"),
        "runtime": manifest["runtime"],
        "runtime_lock": (job.applied.get("cp2") or {}).get("committed_runtime"),
        "spec": manifest["video_spec_sha256"],
        "attempt": manifest["attempt_id"],
        "inventory": inventory,
        "settings": settings,
        **({"recording_plan": job.applied["recording_plan"]} if recording_options else {}),
        **({"verified_visuals": file_hash(scene_visuals[0])} if scene_visuals else {}),
        "execution_path": effective_path,
    })
    with db(conf) as session:
        existing = list(session.scalars(select(CreativeArtifact).where(
            CreativeArtifact.production_run_id == runtime.production_run_id,
            CreativeArtifact.workspace_id == job.workspace_id,
            CreativeArtifact.job_id == job.id,
            CreativeArtifact.artifact_type == "production_preview",
        )))
        for artifact in existing:
            if artifact.payload.get("input_hash") == identity and artifact.storage_key:
                path = artifact_path(conf, artifact.storage_key)
                if path.is_file() and file_hash(path) == artifact.payload.get("video_sha256"):
                    return {"passed": True, "artifact_id": artifact.id, "preview_profile": profile, "execution_path": effective_path}
                raise Error("ARTIFACT_INVALID", "The saved preview failed its integrity check.", 409)

    qa_report: dict[str, Any] | None = None
    failure_error: Error | None = None
    storage_key: str | None = None
    sha = ""
    size = 0

    with TemporaryDirectory(prefix="avs-studio-preview-") as temporary:
        tmp = Path(temporary)
        try:
            if mode == "cloud" and cloud_mp4_bytes:
                cloud_path = tmp / "cloud.mp4"
                cloud_path.write_bytes(cloud_mp4_bytes)
                if job.applied.get("campaign_logo"):
                    from ...portrait import overlay_brand

                    overlay_brand(cloud_path, job.applied["campaign_logo"])
                qa_report = validate_video(
                    cloud_path,
                    options | {"codec": options.get("codec", "h264")},
                    float(job.spec["duration_target_seconds"]),
                    speech_expected=bool(options.get("narration", True)),
                )
                if qa_report.get("passed"):
                    preview_mp4 = tmp / "cloud-preview.mp4"
                    _transcode_cloud_preview(cloud_path, preview_mp4, settings)
                    with db(conf) as session:
                        runtime.require_active_job(session)
                    storage_key = f"{job.workspace_id}/{uid()}"
                    sha, size = store_file(conf, storage_key, preview_mp4)
            else:
                def check_preview_lease(done, total):
                    with db(conf) as session:
                        runtime.require_active_job(session)

                reuse = {}
                if scene_visuals:
                    scaled = tmp / "program-preview.mp4"
                    _transcode_cloud_preview(scene_visuals[0], scaled, settings)
                    reuse["preserved_visuals"] = (scaled, scene_visuals[1])
                result = render_authored_project(
                    job.spec,
                    canonical(manifest),
                    archive,
                    tmp,
                    options=settings,
                    **reuse,
                    **recording_options,
                    campaign_logo=job.applied.get("campaign_logo"),
                    motion_lock=(job.applied.get("cp2") or {}).get("committed_runtime"),
                    motion_cache=conf.data_dir / "motion-cache" / job.workspace_id / job.id,
                    on_progress=check_preview_lease if manifest["runtime"]["engine"] in {"manim", "remotion"} else None,
                    asset_inventory=inventory,
                    stems_dir=stems_dir,
                )
                qa_report = result["qa"]
                if qa_report.get("passed"):
                    with db(conf) as session:
                        runtime.require_active_job(session)
                    storage_key = f"{job.workspace_id}/{uid()}"
                    sha, size = store_file(conf, storage_key, result["files"]["video"])
        except Error as exc:
            if exc.code in {"UNSUPPORTED_CAPABILITY", "PREVIEW_ROUTE_UNSUPPORTED", "PREVIEW_PROFILE_UNSUPPORTED", "ARTIFACT_INVALID", "LEASE_LOST"}:
                raise
            failure_error = exc
            qa_report = {
                "passed": False,
                "errors": [str(exc)],
                "warnings": [],
                "analysis": {"render_error_code": exc.code},
            }

    if storage_key is None:
        qa_payload = (qa_report or {"passed": False, "errors": ["Preview rendering failed."], "analysis": {}}) | {
            "passed": False,
            "preview_failed": True,
            "preview_profile": profile,
            "execution_mode": mode,
            "execution_path": effective_path,
            "scene_parallel": scene_parallel,
            "authored_source_verified": True,
            "affected_scene_ids": _affected_scenes_from_qa(job.spec or {}, qa_report or {}),
        }
        if permit_repair_on_failure:
            can_repair, blocked_reason = can_route_preview_repair(conf, job)
            if can_repair:
                emit_graph_event(
                    conf,
                    job_id=job.id,
                    production_run_id=runtime.production_run_id,
                    stage="video_coding",
                    display_title="Preview QA failed; routing to bounded repair",
                    summary=f"{profile} preview ({effective_path}) reported repairable defects.",
                    extra={"preview_profile": profile, "execution_path": effective_path, "affected_scene_ids": qa_payload["affected_scene_ids"]},
                )
                return {
                    "passed": False,
                    "actionable": True,
                    "qa": qa_payload,
                    "preview_profile": profile,
                    "execution_path": effective_path,
                }
            if blocked_reason == "PREVIEW_REPAIR_BUDGET_EXHAUSTED":
                raise Error("QUOTA_EXCEEDED", "The authored preview failed QA and the remaining budget cannot fund repair.", 402)
            if blocked_reason == "PREVIEW_REPAIR_UNSUPPORTED_WORKFLOW":
                raise Error("PREVIEW_REPAIR_UNSUPPORTED", "Preview failure repair is only supported for LangGraph workflows.", 422)
        if failure_error is not None:
            raise Error("PREVIEW_QA_FAILED", f"The authored preview failed technical QA: {failure_error}", 422) from failure_error
        raise Error("PREVIEW_QA_FAILED", "The authored preview failed technical QA. Review the source project before rendering the final version.", 422)

    artifact = save_creative_artifact(
        conf,
        workspace_id=job.workspace_id,
        project_id=job.project_id,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        agent_run_id=None,
        artifact_type="production_preview",
        producer_agent="video_coder",
        storage_key=storage_key,
        upstream_dependencies=[(artifact_id, "authored_source") for artifact_id in source_artifacts],
        payload={
            "input_hash": identity,
            "source_sha256": manifest["source_artifact_sha256"],
            "video_sha256": sha,
            "bytes": size,
            "width": settings["width"],
            "height": settings["height"],
            "fps": settings["fps"],
            "duration_seconds": job.spec["duration_target_seconds"],
            "technical_qa_passed": True,
            "engine": manifest["runtime"]["engine"],
            "motion_render": qa_report.get("motion_render"),
            "preview_profile": profile,
            "execution_mode": mode,
            "execution_path": effective_path,
        },
    )
    emit_graph_event(
        conf,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        stage="video_coding",
        display_title=f"{profile.capitalize()} preview validated",
        summary=f"The {profile} preview ({effective_path}) passed technical checks. Final rendering can proceed.",
        extra={"preview_artifact_id": artifact.id, "preview_profile": profile, "execution_path": effective_path},
    )
    return {"passed": True, "artifact_id": artifact.id, "preview_profile": profile, "execution_path": effective_path}
