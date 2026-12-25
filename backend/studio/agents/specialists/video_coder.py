"""Video Coding Specialist preserving CodingAgentDriver and adding scene-aware production."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from math import ceil, floor
from pathlib import Path
from time import monotonic, sleep
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from ... import shutdown
from ...coding_continuation import BUDGET_EXCEEDED
from ...coding_usage import checkpoint_session_usage
from ...connections import resolve
from ...contracts import Error, canonical, digest, utcnow
from ...db import Artifact, CreativeArtifact, Job, ProviderOperation, Usage, Version, Workspace, db, now, uid
from ...finance import production_headroom_usd
from ...manifest import prior_text_sources, read_prior_text_sources, validate_project_bundle
from ...media.sandbox_runner import dynamic_renderer_status, render_authored_project
from ...providers import continue_openai_budget, get_coding_driver
from ...providers.http import ProviderError
from ...providers.production import ANTHROPIC_DEFAULT_MODEL, OPENAI_DEFAULT_MODEL
from ...providers.self_managed import DEFAULT_SELF_MANAGED_MODEL
from ...reference_delivery import reference_delivery_plan
from ...skills_registry import coding_resource_summary, coding_skill_manifest
from ...skills_service import coding_skill_resources, require_pinned_skill_access
from ...storage import artifact_path, file_hash, store_file
from ...workflow import job_event
from ..contracts import ContinuityBible, CreativeBible, ShotPlan, ShotSpec
from ..events import emit_graph_event
from ..runtime import AgentRuntime
from ..services.artifact_store import checkpoint_program_plan, save_creative_artifact
from ..services.licensed_assets import licensed_coding_assets
from ..services.preview_render import can_route_preview_repair, render_studio_preview
from ..services.scene_scheduler import (
    build_combined_scene_project_archive,
    execute_scenes_bounded_parallel,
    group_scene_shots,
    mark_scene_task,
    plan_scene_tasks,
)
from .storyboard import shot_direction


class ProductionCodingTask:
    """Task-scoped wrapper around CodingAgentDriver supporting full_project, scene, and source_edit scopes."""

    def __init__(self, *, scope: str = "full_project", target_scene_ids: list[str] | None = None):
        if scope not in {"full_project", "scene", "source_edit"}:
            raise ValueError(f"Unsupported coding task scope: {scope}")
        self.scope = scope
        self.target_scene_ids = target_scene_ids or []


def _default_coding_model(provider: str) -> str:
    if provider == "openai_agents":
        return OPENAI_DEFAULT_MODEL
    if provider == "self_managed_openai":
        return DEFAULT_SELF_MANAGED_MODEL
    return ANTHROPIC_DEFAULT_MODEL


def _revision_sources(conf, job: Job, repair_error: str | None) -> dict[str, str]:
    if (repair_error or int((job.applied or {}).get("langgraph_repair_cycle") or 0) > 0) and (
        previous := job.applied.get("langgraph_work_dir")
    ):
        root = (conf.data_dir / "work" / job.id).resolve()
        directory = Path(previous).resolve()
        if directory.is_relative_to(root):
            archive, manifest = directory / "agent_project.zip", directory / "production-manifest.json"
            if archive.is_file() and manifest.is_file():
                _, entries = validate_project_bundle(manifest.read_bytes(), archive.read_bytes(), expected_job_id=job.id)
                return prior_text_sources(entries)
    version_id = (job.revision or {}).get("version_id")
    if not version_id:
        return {}
    with db(conf) as session:
        artifact = session.scalar(select(Artifact).join(Version).where(
            Artifact.version_id == version_id, Artifact.kind == "agent_project", Version.job_id == job.id,
        ))
    if artifact:
        path = artifact_path(conf, artifact.storage_key)
        if not path.is_file() or file_hash(path) != artifact.sha256:
            raise Error("ARTIFACT_INVALID", "The revision base source failed its hash check.")
        return read_prior_text_sources(path)
    return {}


def _wait_for_coding_driver(
    driver, creds: dict, remote_id: str, timeout_seconds: float, *, budget_grace_until: str = "",
    project_deadline: bool = False, on_activity: Callable[..., None] | None = None,
) -> dict[str, Any]:
    deadline = monotonic() + max(0 if project_deadline else 30, timeout_seconds)
    previous_activity = None
    previous_telemetry = None
    last_emit = 0.0
    while True:
        if shutdown.draining:
            raise shutdown.WorkerDraining()
        status = driver.poll_execution(creds, remote_id)
        activity = status.get("events")
        telemetry = status.get("telemetry")
        now_m = monotonic()
        if on_activity and (
            (activity and activity != previous_activity)
            or (telemetry and telemetry != previous_telemetry and (now_m - last_emit >= 12.0 or (previous_telemetry or {}).get("current_action") != telemetry.get("current_action") or (previous_telemetry or {}).get("phase_hint") != telemetry.get("phase_hint")))
        ):
            try:
                on_activity(activity or [], telemetry)
            except TypeError:
                on_activity(activity or [])
            previous_activity = activity
            previous_telemetry = telemetry
            last_emit = now_m
        waiting_for_budget = status.get("error_code") == "REMOTE_SESSION_BUDGET_EXCEEDED" and budget_grace_until > now()
        if status["status"] != "running" and not waiting_for_budget:
            return status
        if monotonic() >= deadline and not (project_deadline and waiting_for_budget):
            if project_deadline:
                raise Error("TIMEOUT", "The coding session did not report completion before its time limit. Retry to check the saved session.", 504)
            raise Error("TIMEOUT", "The coding session exceeded its step timeout.", 504, True)
        sleep(0.5 if driver.provider_id == "self_managed_openai" else 2.0)


def _scene_prompt_brief(
    *,
    job: Job,
    scene: dict[str, Any],
    shot: dict[str, Any],
    creative_bible: CreativeBible,
    continuity: ContinuityBible,
) -> str:
    return (
        f"# Scene Coding Contract: {scene['id']}\n"
        f"- Title: {creative_bible.title}\n"
        f"- Visual Language: {creative_bible.visual_language}\n"
        f"- Palette: {', '.join(creative_bible.color_palette)}\n"
        f"- Continuity Invariants: {'; '.join(continuity.global_invariants)}\n"
        f"- Purpose: {scene['purpose']}\n"
        f"- Duration: {max(0.5, float(scene['end_seconds']) - float(scene['start_seconds']))}s "
        f"({shot.get('duration_frames')} frames)\n"
        f"- Visual Direction: {shot.get('visual_direction')}\n"
        f"- Camera: {shot.get('camera')} | Composition: {shot.get('composition')}\n"
        f"- Animation: {shot.get('animation')}\n"
        f"- Caption: {shot.get('caption_text')}\n"
        f"- Assigned reference IDs: {', '.join(shot.get('reference_asset_ids') or [])}\n"
        "\nWrite `src/scenes/scene.js` exporting `export function renderScene(ctx, t, dur, w, h)` "
        "and `index.html` + `src/main.js` calling it cleanly.\n"
    )


def _scene_operation(conf, runtime, job, *, driver, creds, provider, model, attempt_ref, inputs):
    """Reconcile a paid scene request before any second invocation of its driver."""
    with db(conf, write=True) as session:
        active_job = runtime.require_active_job(session)
        operation = session.scalar(select(ProviderOperation).where(
            ProviderOperation.workspace_id == job.workspace_id, ProviderOperation.idempotency_key == attempt_ref,
        ))
        if operation is None:
            require_pinned_skill_access(session, active_job)
            if driver.provider_id in {"openai_agents", "claude_managed", "self_managed_openai"}:
                inputs["licensed_assets"] = licensed_coding_assets(
                    conf, session, active_job,
                    scene_asset_ids={item["asset_id"] for item in inputs.get("reference_observations", [])},
                )
            inputs["skill_resources"] = coding_skill_resources(
                session, conf, inputs.get("skills_manifest", {}).get("skills", []),
            )
            if session.get(Workspace, job.workspace_id).settings.get("paused"):
                raise Error("STUDIO_PAUSED", "The workspace paused new paid work.", 409, True)
            operation = ProviderOperation(
                workspace_id=job.workspace_id, project_id=job.project_id, job_id=job.id,
                domain="scene_coding", provider_id=provider, model_id=model, operation_type="author_source",
                idempotency_key=attempt_ref, attempt_ref=attempt_ref, state="dispatching", dispatch_attempted=True,
                request_snapshot={"production_run_id": runtime.production_run_id, "coding_attempt": job.attempt_ref,
                                  "scene_id": inputs["spec"]["scenes"][0]["id"],
                                  "budget_cents": inputs["budget_cents"], "spec_sha256": digest(inputs["spec"]),
                                  "coding_resources": coding_resource_summary(inputs["skill_resources"])},
                estimated_cost_usd=inputs["budget_cents"] / 100,
            )
            session.add(operation)
            session.flush()
            dispatch = True
        else:
            dispatch = False

    if operation.remote_operation_id:
        remote_id = operation.remote_operation_id
    elif dispatch:
        from ...upload_cleanup import tracking

        with tracking(conf, job.id, provider, creds):
            remote_id = driver.start_execution(creds, attempt_ref, inputs, model=model)["remote_id"]
    else:
        recovered = driver.recover_submission(creds, attempt_ref)
        if not recovered:
            raise Error("REMOTE_SUBMISSION_UNKNOWN", "The provider has not confirmed this scene submission.", 409, True)
        remote_id = recovered["remote_id"]

    with db(conf, write=True) as session:
        row = session.get(ProviderOperation, operation.id)
        row.remote_operation_id, row.state, row.updated_at = remote_id, "running", now()
    snapshot = operation.request_snapshot
    pending_limit = snapshot.get("pending_limit_cents")
    grace_until = snapshot.get("budget_grace_until") or ""
    status = None
    if pending_limit:
        if not snapshot.get("budget_pause_verified"):
            status = driver.poll_execution(creds, remote_id)
            paused = status.get("error_code") == BUDGET_EXCEEDED
            with db(conf, write=True) as session:
                active_job = runtime.require_active_job(session)
                row = session.get(ProviderOperation, operation.id)
                if paused:
                    row.request_snapshot = row.request_snapshot | {"budget_pause_verified": True}
                else:
                    release = pending_limit - snapshot["budget_cents"]
                    active_job.applied = active_job.applied | {
                        "managed_reserved_cents": active_job.applied["managed_reserved_cents"] - release,
                        "managed_attempt_committed_cents": active_job.applied["managed_attempt_committed_cents"] - release,
                    }
                    row.request_snapshot = row.request_snapshot | {"pending_limit_cents": None}
                    pending_limit = None
        if pending_limit:
            with db(conf) as session:
                active_job = runtime.require_active_job(session)
                if session.get(Workspace, active_job.workspace_id).settings.get("paused"):
                    raise Error("STUDIO_PAUSED", "The workspace paused session continuation.", 409, True)
            try:
                continue_openai_budget(creds, remote_id, pending_limit)
            except ProviderError as error:
                if error.code == BUDGET_EXCEEDED:
                    with db(conf, write=True) as session:
                        active_job = runtime.require_active_job(session)
                        row = session.get(ProviderOperation, operation.id)
                        release = pending_limit - snapshot["budget_cents"]
                        active_job.applied = active_job.applied | {
                            "managed_reserved_cents": active_job.applied["managed_reserved_cents"] - release,
                            "managed_attempt_committed_cents": active_job.applied["managed_attempt_committed_cents"] - release,
                        }
                        row.request_snapshot = row.request_snapshot | {
                            "pending_limit_cents": None, "budget_pause_verified": False,
                        }
                        row.state, row.error, row.updated_at = "failed", {"code": error.code}, now()
                raise
            grace_until = (utcnow() + timedelta(seconds=20)).isoformat()
            with db(conf, write=True) as session:
                row = session.get(ProviderOperation, operation.id)
                row.request_snapshot = row.request_snapshot | {
                    "budget_cents": pending_limit, "pending_limit_cents": None,
                    "budget_pause_verified": False, "budget_grace_until": grace_until,
                }
            status = None
    if not status or status["status"] == "running":
        status = _wait_for_coding_driver(driver, creds, remote_id, 300, budget_grace_until=grace_until)
    usage = status.get("usage") or {}
    with db(conf, write=True) as session:
        row = session.get(ProviderOperation, operation.id)
        row.state, row.updated_at = status["status"], now()
        row.error = None if status["status"] == "completed" else {
            "code": status.get("error_code") or "REMOTE_EXECUTION_FAILED",
        }
        record = session.scalar(select(Usage).where(Usage.operation_id == row.id))
        if record is None:
            record = Usage(workspace_id=job.workspace_id, project_id=job.project_id, job_id=job.id,
                           operation_id=row.id, provider=provider, model=model, stage="production")
            session.add(record)
        observed = usage.get("provider_cost_usd")
        record.metrics = (record.metrics or {}) | usage | {"remote_session_id": remote_id, "outcome": status["status"]}
        if observed is not None:
            record.amount = observed
            record.basis = "provider_reported" if usage.get("cost_status") == "observed" else "estimated"
            row.observed_cost_usd, row.cost_basis = record.amount, record.basis
        elif record.amount is None:
            record.basis = "unavailable"
        from ...finance import record_or_reconcile_billable_event, usd_to_micro

        record_or_reconcile_billable_event(
            session,
            workspace_id=job.workspace_id,
            project_id=job.project_id,
            job_id=job.id,
            operation_id=row.id,
            target_id=None,
            provider=provider,
            model=model,
            stage="stage2_coding",
            event_key=f"op:{row.id}",
            provider_request_id=remote_id,
            usage_metrics=usage,
            cost_micro_usd=usd_to_micro(observed) if observed is not None else None,
            cost_basis=record.basis if record.basis != "estimated" else "observed_estimate",
            allocation_scope="shared",
            state=status["status"],
        )
    if status["status"] != "completed":
        raise Error(status.get("error_code") or "REMOTE_EXECUTION_FAILED", "Scene coding failed.")
    return remote_id, usage


def run_video_coder(
    conf,
    *,
    runtime: AgentRuntime,
    job: Job,
    creative_bible: CreativeBible,
    continuity: ContinuityBible,
    shot_plan: ShotPlan,
    inventory: dict[str, Any],
    work_dir: Path,
    attempt_ref: str,
    coding_task: ProductionCodingTask | None = None,
    prior_sources: dict[str, str] | None = None,
    repair_error: str | None = None,
    scene_parallel: bool = False,
) -> dict[str, Any]:
    """Execute VIDEO CODING AGENT via CodingAgentDriver (full project or bounded parallel scenes)."""
    task = coding_task or ProductionCodingTask(scope="full_project")
    policy = (job.applied.get("agent_model_policy") or {}).get("video_coder") or {}
    selection = (job.applied.get("model_selection") or job.config or {})["stage2"] | policy
    pinned_attempt = job.applied.get("langgraph_managed_attempt") == attempt_ref or bool(job.remote_id or job.dispatch_attempted)
    execution = (job.config or {}).get("execution") or {}
    managed_cp2 = execution.get("graph_version") == "3.0.0" and selection.get("provider") in {
        "openai_agents", "claude_managed", "auto", None
    }
    all_skills = job.applied.get("skills_manifest") or {}
    skill_manifest = coding_skill_manifest(all_skills)
    skill_resources = {}
    licensed_assets = {}
    with db(conf) as session:
        if managed_cp2 or (not job.remote_id and not job.dispatch_attempted):
            require_pinned_skill_access(session, job)
            skill_resources = coding_skill_resources(session, conf, skill_manifest.get("skills", []))
        provider, connection, creds = resolve(
            session,
            conf,
            job.workspace_id,
            selection,
            "production",
            prior_provider=job.stage2_provider if pinned_attempt else None,
            prior_connection=job.stage2_connection,
            prior_hash=job.stage2_connection_hash,
        )
        managed_cp2 = execution.get("graph_version") == "3.0.0" and provider in {"openai_agents", "claude_managed"}
        long_program = (job.config.get("production_profile") or {}).get("kind") == "long"
        motion_program = False
        if long_program:
            if not managed_cp2:
                raise Error("RUNTIME_NOT_READY", "Long programs require a managed Graph 3 provider.", 503)
            engine = require_chapter_runtime((job.applied.get("cp2") or {}).get("committed_runtime") or {},
                                             dynamic_renderer_status()["web_canvas_ready"])
            motion_program = engine in ("manim", "remotion")
        if managed_cp2:
            scene_parallel = long_program and not motion_program
            licensed_assets = licensed_coding_assets(conf, session, job, workspace_files=True)
        elif not job.remote_id and not job.dispatch_attempted and provider in {"openai_agents", "claude_managed", "self_managed_openai"} and not scene_parallel:
            licensed_assets = licensed_coding_assets(conf, session, job)

    if any(provider not in skill["compatible_providers"] for skill in skill_manifest.get("skills", [])):
        raise Error("SKILL_INCOMPATIBLE", "The selected coding agent cannot use the snapshotted skills.", 422)
    if (job.config or {}).get("skill_ids") and not all_skills.get("skills"):
        raise Error("SKILL_BLOCKED", "The production job lacks an approved skill snapshot.", 422)

    driver = get_coding_driver(provider)
    requested_model = job.stage2_model if pinned_attempt else selection.get("model")
    effort = selection.get("reasoning_effort")
    if pinned_attempt and job.stage2_model:
        submission_model = job.stage2_model
        effort = job.applied.get("langgraph_managed_effort", effort)
    else:
        submission_model, effort = driver.resolve_config(creds, requested_model, effort)

    job_timeout = int((job.config or {}).get("generation", {}).get("timeout_seconds", 1800))
    timeout = min(job_timeout, selection.get("timeout_seconds", job_timeout))

    # Record coding intent before external submission
    with db(conf, write=True) as session:
        row = runtime.require_active_job(session)
        if row.applied.get("langgraph_managed_attempt") != attempt_ref:
            committed = int(row.applied.get("managed_reserved_cents", 0))
            creative_spend = float(row.applied.get("research_reserved", 0)) + float(row.applied.get("narration_reserved_usd", 0))
            available = (
                floor(production_headroom_usd(session, row, creative_spend + committed / 100) * 100)
                if not row.dispatch_attempted else 0
            )
            role_cap = floor(float(selection.get("max_cost_usd", row.reserved)) * 100)
            execution = row.applied.get("execution") or {}
            repair_slots = int(execution.get("max_repair_cycles", 1)) if managed_cp2 or execution.get("creative_critic") else 0
            repair_cycle = int(row.applied.get("langgraph_repair_cycle", 0))
            if managed_cp2:
                execution_policy = row.config.get("execution") or {}
                available -= ceil(100 * execution_policy.get("reserve_for_final_render_usd", 0))
                evaluator = execution_policy.get("av_evaluator") or {}
                if evaluator.get("authorized") is True and not row.dispatch_attempted:
                    from ...evaluation.dispatch import estimate

                    micro, _ = estimate(session, evaluator["model"], row.spec["duration_target_seconds"])
                    if not evaluator.get("max_cost_usd") or evaluator["max_cost_usd"] >= micro / 1_000_000:
                        available -= ceil(micro / 10_000)
            headroom = min(available, role_cap)
            budget_cents = headroom // max(1, repair_slots - repair_cycle + 1)
            if row.dispatch_attempted:
                budget_cents = int(row.applied.get("managed_budget_cents") or 0)
            elif budget_cents < 1:
                raise Error("QUOTA_EXCEEDED", "The remaining budget cannot fund video coding.", 402)
            if budget_cents < 1:
                raise Error("REMOTE_SUBMISSION_UNKNOWN", "The dispatched coding attempt has no saved budget.")
            row.attempt_ref = attempt_ref
            row.stage2_provider = provider
            row.stage2_connection = connection
            row.stage2_connection_hash = digest(creds)
            row.stage2_model = submission_model
            row.applied = row.applied | {
                "langgraph_managed_attempt": attempt_ref,
                "langgraph_managed_effort": effort,
                "managed_budget_cents": budget_cents,
                "managed_reserved_cents": committed + budget_cents,
                "managed_attempt_committed_cents": budget_cents,
                "managed_submission_model": submission_model,
                "managed_started_at": now(),
                "langgraph_coding_deadline_at": (
                    (utcnow() + timedelta(seconds=timeout)).isoformat() if provider == "claude_managed" and not managed_cp2 else None
                ),
                "managed_usage_id": None,
                "provider_activity": [],
            }
        job = row

    # Scene-parallel mode when explicitly enabled and web_canvas is ready
    scene_ready = scene_parallel and dynamic_renderer_status()["web_canvas_ready"]
    if scene_parallel and not scene_ready and (
        task.target_scene_ids or (job.config.get("production_profile") or {}).get("kind") == "long"
    ):
        raise Error("RUNTIME_NOT_READY", "Scene regeneration requires the isolated web renderer.", 503)
    if scene_ready:
        return _run_scene_parallel_coding_and_render(
            conf,
            runtime=runtime,
            job=job,
            workspace_inputs={"licensed_assets": licensed_assets, "skill_resources": skill_resources} if managed_cp2 else None,
            driver=driver,
            creds=creds,
            provider=provider,
            submission_model=submission_model,
            effort=effort,
            creative_bible=creative_bible,
            continuity=continuity,
            shot_plan=shot_plan,
            inventory=inventory,
            work_dir=work_dir,
            attempt_ref=attempt_ref,
            target_scene_ids=task.target_scene_ids or None,
            repair_error=repair_error,
        )

    if motion_program:
        refs = {obs["asset_id"]: obs.get("sha256", "") for obs in job.applied.get("reference_observations", [])}
        program = chapter_plan(job, job.spec, job.applied["render"], refs)
        checkpoint_program_plan(conf, runtime, program.to_dict())
        work_dir.mkdir(parents=True, exist_ok=True)
        (work_dir / "program-plan.json").write_bytes(canonical(program.to_dict()))

    # Standard full-project CodingAgentDriver path (preserves existing managed + self-managed contract)
    started = time.monotonic()
    agent_run_id = runtime.start_agent_run(
        "video_coder",
        node_name="video_coding",
        provider=provider,
        model=submission_model,
        reasoning_effort=effort,
        input_hashes={
            "spec_sha256": digest(job.spec or {}),
            "brief_sha256": hashlib.sha256((job.brief or "").encode("utf-8")).hexdigest(),
        },
    )

    stage2_settings = {
        "schema_version": "2.0.0",
        "job_id": job.id,
        "attempt_id": attempt_ref,
        "video_spec_sha256": hashlib.sha256(canonical(job.spec or {})).hexdigest(),
        "director_brief_sha256": hashlib.sha256((job.brief or "").encode("utf-8")).hexdigest(),
        "provider_id": provider,
        "provider_model_id": submission_model or _default_coding_model(provider),
        "requested_settings": job.config,
        # Critic transcripts and billing receipts stay local. Repair guidance travels separately.
        "applied_settings": {k: v for k, v in job.applied.items() if k != "campaign_logo" and not k.startswith("native_review_")},
        "target_format": job.applied.get("render"),
        "music_enabled": (job.applied.get("render") or {}).get("music", "auto") != "off",
        "caption_enabled": (job.applied.get("render") or {}).get("caption", True),
        "narration_enabled": (job.applied.get("render") or {}).get("narration", True),
        "python_frame_ready": dynamic_renderer_status()["python_frame_ready"],
    }
    inputs = {
        "spec": job.spec,
        "research": job.research,
        "brief": job.brief,
        "settings": stage2_settings,
        "asset_inventory": inventory,
        "licensed_assets": licensed_assets,
        "revision": ((job.revision or {}) | {"repair_error": repair_error, "scene_ids": task.target_scene_ids}
                     if repair_error or task.target_scene_ids else job.revision),
        "prior_sources": prior_sources if prior_sources is not None else _revision_sources(conf, job, repair_error),
        "budget_cents": job.applied["managed_budget_cents"],
        "container_size": "medium" if (job.config or {}).get("generation", {}).get("preset") == "studio" else "small",
        "reasoning_effort": effort,
    }
    if skill_manifest:
        inputs["skills_manifest"] = skill_manifest
        inputs["skill_resources"] = skill_resources
    if job.applied.get("reference_observations"):
        inputs["reference_observations"] = job.applied["reference_observations"]

    try:
        # Reconcile if already dispatched before a crash
        if managed_cp2:
            from ...workspace.production import produce

            remote_id, status, payloads = produce(
                conf, runtime, job, attempt_ref, provider, creds, inputs, stage2_settings["provider_model_id"])
        elif job.remote_id:
            remote_id = job.remote_id
        elif job.dispatch_attempted:
            rec = driver.recover_submission(creds, attempt_ref)
            if not rec:
                raise Error("REMOTE_SUBMISSION_UNKNOWN", "The provider has not confirmed the coding submission. Reconcile its attempt before retrying.", 409, True)
            remote_id = rec["remote_id"]
        else:
            with db(conf, write=True) as session:
                row = runtime.require_active_job(session)
                if session.get(Workspace, row.workspace_id).settings.get("paused"):
                    raise Error("STUDIO_PAUSED", "The workspace paused new paid work.", 409, True)
                row.dispatch_attempted = True
            from ...upload_cleanup import tracking

            with tracking(conf, job.id, provider, creds):
                res = driver.start_execution(creds, attempt_ref, inputs, model=submission_model)
            remote_id = res["remote_id"]

        with db(conf, write=True) as session:
            row = runtime.require_active_job(session, fence=True)
            if row.attempt_ref != attempt_ref:
                raise Error("LEASE_LOST", "Coding attempt changed before receipt persistence.")
            else:
                row.remote_id = remote_id
                if skill_manifest and not job.dispatch_attempted and not job.remote_id:
                    row.applied = row.applied | {"skills_manifest": row.applied["skills_manifest"] | {
                        "state": "supplied", "attempt_ref": attempt_ref,
                        "coding_resources": coding_resource_summary(skill_resources),
                    }}
                if row.applied.get("reference_observations"):
                    refs = row.applied.get("reference_delivery") or {"schema_version": "1.0.0"}
                    delivered_sources = {
                        item["asset_id"]: f"authorized_source_{item['kind']}"
                        for item in licensed_assets.get("assets", [])
                    }
                    previous_coding = refs.get("coding") or {}
                    if previous_coding.get("attempt_ref") == attempt_ref:
                        delivered_sources.update(
                            (item["asset_id"], item["representation"]) for item in previous_coding.get("assets", [])
                            if item.get("representation") in {"authorized_source_image", "authorized_source_video",
                                                            "authorized_source_audio"}
                        )
                    scenes_by_asset = {}
                    for shot in shot_plan.shots:
                        for asset_id in shot.reference_asset_ids:
                            scenes_by_asset.setdefault(asset_id, []).append(shot.scene_id)
                    row.applied = row.applied | {
                        "reference_delivery": refs
                        | {
                            "coding": {
                                "provider": provider,
                                "attempt_ref": attempt_ref,
                                "assets": [
                                    e | {
                                        "reason": None if e["asset_id"] in delivered_sources else "coding_text_only",
                                        "representation": delivered_sources.get(e["asset_id"], "text_observations"),
                                        "scene_ids": scenes_by_asset.get(e["asset_id"], []),
                                    }
                                    for e in reference_delivery_plan(
                                        row.applied["reference_observations"], provider, submission_model, False
                                    )
                                ],
                            }
                        }
                    }

        pending_limit = job.applied.get("managed_pending_limit_cents")
        grace_until = job.applied.get("managed_resume_grace_until") or ""
        if pending_limit:
            with db(conf) as session:
                row = runtime.require_active_job(session)
                if session.get(Workspace, row.workspace_id).settings.get("paused"):
                    raise Error("STUDIO_PAUSED", "The workspace paused session continuation.", 409, True)
            continue_openai_budget(creds, remote_id, pending_limit)
            grace_until = (utcnow() + timedelta(seconds=20)).isoformat()
            with db(conf, write=True) as session:
                row = runtime.require_active_job(session)
                row.applied = row.applied | {"managed_pending_limit_cents": None, "managed_resume_grace_until": grace_until}
        if not managed_cp2:
            def record_activity(activity: list[str], telemetry: dict[str, Any] | None = None) -> None:
                with db(conf, write=True) as session:
                    row = runtime.require_active_job(session)
                    if row.attempt_ref != attempt_ref:
                        raise Error("LEASE_LOST", "Coding attempt changed before progress persistence.")
                    updates: dict[str, Any] = {}
                    prev_tel = row.applied.get("provider_telemetry") or {}
                    prev_act = row.applied.get("provider_activity") or []
                    if activity and activity != prev_act:
                        updates["provider_activity"] = activity
                    if isinstance(telemetry, dict):
                        merged_tel = telemetry | {
                            "remote_session_id_suffix": remote_id[-8:] if remote_id else None,
                            "updated_at": now(),
                        }
                        if merged_tel != prev_tel:
                            updates["provider_telemetry"] = merged_tel
                        action = telemetry.get("current_action")
                        phase = telemetry.get("phase_hint")
                        if action and (action != prev_tel.get("current_action") or phase != prev_tel.get("phase_hint")):
                            phase_label = (phase or "authoring").replace("_", " ").capitalize()
                            job_event(
                                session,
                                row,
                                action[:240],
                                display_title=f"Coding agent: {phase_label}",
                                summary=action[:240],
                                stage="video_coding",
                                production_run_id=runtime.production_run_id,
                                agent_run_id=agent_run_id,
                            )
                    elif activity and activity != prev_act:
                        job_event(
                            session,
                            row,
                            activity[0][:240],
                            display_title="Coding agent update",
                            summary=activity[0][:240],
                            stage="video_coding",
                            production_run_id=runtime.production_run_id,
                            agent_run_id=agent_run_id,
                        )
                    if updates:
                        row.applied = row.applied | updates

            deadline = job.applied.get("langgraph_coding_deadline_at")
            remaining = (datetime.fromisoformat(deadline) - utcnow()).total_seconds() if deadline else timeout
            if deadline and remaining < 60:
                refreshed = (utcnow() + timedelta(seconds=timeout)).isoformat()
                with db(conf, write=True) as session:
                    row = runtime.require_active_job(session)
                    row.applied = row.applied | {"langgraph_coding_deadline_at": refreshed}
                remaining = timeout
            status = _wait_for_coding_driver(
                driver, creds, remote_id, remaining, budget_grace_until=grace_until,
                project_deadline=bool(deadline), on_activity=record_activity,
            )
        usage_info = status.get("usage") or {}
        completed = status["status"] == "completed"
        with db(conf, write=True) as session:
            row = runtime.require_active_job(session)
            checkpoint_session_usage(session, row, usage_info | {"production_run_id": runtime.production_run_id}, completed)
            from ...finance import record_or_reconcile_billable_event, usd_to_micro

            p_cost = usage_info.get("provider_cost_usd")
            record_or_reconcile_billable_event(
                session,
                workspace_id=row.workspace_id,
                project_id=row.project_id,
                job_id=row.id,
                operation_id=None,
                target_id=None,
                provider=provider,
                model=submission_model,
                stage="stage2_coding",
                event_key=f"coding:{row.id}:{attempt_ref}",
                provider_request_id=remote_id,
                usage_metrics=usage_info,
                cost_micro_usd=usd_to_micro(p_cost) if p_cost is not None else None,
                cost_basis=(
                    "provider_reported"
                    if p_cost is not None and usage_info.get("cost_status") == "observed"
                    else "observed_estimate"
                    if p_cost is not None
                    else "unavailable"
                ),
                allocation_scope="shared",
                state="completed" if completed else "failed",
            )
        if not completed:
            msg = next(iter(status.get("events") or []), "Coding agent did not complete.")
            raise Error(status.get("error_code") or "REMOTE_EXECUTION_FAILED", msg)

        if not managed_cp2:
            payloads = driver.collect_outputs(creds, remote_id)
        raw_manifest = json.loads(payloads["production-manifest.json"])
        if raw_manifest.get("remote_session_id") in {None, "", "SESSION_ID_PENDING", "unknown"}:
            raw_manifest["remote_session_id"] = remote_id
        raw_manifest.setdefault("provider_id", provider)
        if not raw_manifest.get("provider_model_id"):
            raw_manifest["provider_model_id"] = submission_model or _default_coding_model(provider)

        validated_manifest, project_entries = validate_project_bundle(
            raw_manifest,
            payloads["project.zip"],
            expected_job_id=job.id,
            expected_attempt_id=attempt_ref,
            expected_spec_sha256=stage2_settings["video_spec_sha256"],
            expected_brief_sha256=stage2_settings["director_brief_sha256"],
            expected_provider_id=provider,
        )
        required_reads = set()
        if execution.get("graph_version") == "3.0.0":
            from ...runtime_adapters import validate_runtime_package

            locked = (job.applied.get("cp2") or {}).get("committed_runtime") or {}
            required_reads = validate_runtime_package(locked, validated_manifest, project_entries)
            if motion_program:
                validate_motion_chapters(job.spec, project_entries)
        licensed_list = licensed_assets.get("assets") or []
        if licensed_list:
            by_sha = {item["sha256"]: item for item in licensed_list}
            by_path = {item["path"]: item for item in licensed_list}
            enriched_assets = []
            seen_shas = set()
            for entry in validated_manifest.get("assets", []):
                matched = by_sha.get(entry.get("sha256")) or by_path.get(entry.get("path"))
                if matched:
                    seen_shas.add(matched["sha256"])
                    entry = entry | {
                        k: matched[k]
                        for k in ("source_sha256", "license", "origin", "source_url", "attribution", "allowed_uses", "license_basis")
                        if matched.get(k) not in (None, "")
                    }
                enriched_assets.append(entry)
            for item in licensed_list:
                if item["sha256"] not in seen_shas:
                    enriched_assets.append({
                        k: item[k]
                        for k in ("path", "sha256", "source_sha256", "kind", "license", "origin", "source_url", "attribution", "allowed_uses", "license_basis")
                        if item.get(k) not in (None, "")
                    })
            validated_manifest["assets"] = enriched_assets
            inventory = dict(inventory) | {"licensed_assets": licensed_list}
            work_dir.mkdir(parents=True, exist_ok=True)
            (work_dir / "asset_inventory.json").write_bytes(canonical(inventory))
    except (Error, ProviderError) as exc:
        runtime.finish_agent_run(
            agent_run_id,
            status="failed",
            tool_calls=["coding_agent_driver"],
            latency_ms=int((time.monotonic() - started) * 1000),
            error={"code": exc.code, "message": str(exc)},
        )
        raise

    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "agent_project.zip").write_bytes(payloads["project.zip"])
    (work_dir / "production-manifest.json").write_bytes(canonical(validated_manifest))
    if payloads.get("build-log.txt"):
        (work_dir / "build-log.txt").write_bytes(payloads["build-log.txt"])
    if payloads.get("video.mp4"):
        (work_dir / "cloud_video.mp4").write_bytes(payloads["video.mp4"])

    cost = usage_info.get("provider_cost_usd")

    art = save_creative_artifact(
        conf,
        workspace_id=job.workspace_id,
        project_id=job.project_id,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        agent_run_id=agent_run_id,
        artifact_type="scene_source_task",
        payload={"scope": task.scope, "remote_id": remote_id, "source_sha256": validated_manifest["source_artifact_sha256"]},
        producer_agent="video_coder",
    )
    runtime.finish_agent_run(
        agent_run_id,
        status="completed",
        output_artifact_ids=[art.id],
        tool_calls=["coding_agent_driver", "validate_source_archive"],
        usage=usage_info,
        actual_cost_usd=cost,
        latency_ms=int((time.monotonic() - started) * 1000),
    )

    # Render via existing isolated sandbox_runner
    render_out = work_dir / f"render-{uid()}"
    options = (job.applied.get("render") or {}) | {"preset": (job.config or {}).get("generation", {}).get("preset", "balanced")}
    motion_lock = None
    if validated_manifest["runtime"]["engine"] in {"manim", "remotion"}:
        motion_lock = (job.applied.get("cp2") or {}).get("committed_runtime")
        emit_graph_event(conf, job_id=job.id, production_run_id=runtime.production_run_id,
                         agent_run_id=agent_run_id, stage="video_coding", display_title="Rendering preview",
                         summary=f"Checking {motion_lock['runtime']} animation and audio before the final render.")

    render_started_monotonic = time.monotonic()
    render_started_iso = now()
    last_render_state = {"done": -1, "pct_bucket": -1, "sent": 0.0}
    total_expected_frames = max(1, round(float((job.spec or {}).get("duration_target_seconds", 45)) * int(options.get("fps") or 30)))

    def report_render_progress(done: int, total: int) -> None:
        nonlocal last_render_state
        now_m = time.monotonic()
        total_safe = max(1, int(total or total_expected_frames))
        done_safe = max(0, min(int(done), total_safe))
        pct = int(done_safe * 100 / total_safe)
        bucket = 25 * (pct // 25)
        should_write = (
            done_safe == 0
            or done_safe >= total_safe
            or (now_m - last_render_state["sent"] >= 2.0 and done_safe != last_render_state["done"])
        )
        if not should_write:
            return
        elapsed = max(0.001, now_m - render_started_monotonic)
        fps_measured = round(done_safe / elapsed, 2) if done_safe > 0 and elapsed >= 1.0 else None
        eta_seconds = (
            int(round((total_safe - done_safe) / fps_measured))
            if fps_measured and fps_measured > 0 and done_safe < total_safe
            else 0 if done_safe >= total_safe else None
        )
        with db(conf, write=True) as session:
            row = runtime.require_active_job(session)
            row.applied = row.applied | {
                "render_progress": {
                    "done": done_safe,
                    "total": total_safe,
                    "percent": pct,
                    "phase": "encoding" if done_safe >= total_safe else "rendering_frames",
                    "fps": fps_measured,
                    "eta_seconds": eta_seconds,
                    "started_at": render_started_iso,
                    "updated_at": now(),
                }
            }
            if bucket in (25, 50, 75) and bucket > last_render_state["pct_bucket"]:
                job_event(
                    session,
                    row,
                    f"Rendered {done_safe} of {total_safe} frames ({pct}%).",
                    display_title=f"Rendering frames ({pct}%)",
                    summary=f"Rendered {done_safe} of {total_safe} frames" + (f" at {fps_measured:.1f} fps." if fps_measured else "."),
                    stage="rendering",
                    production_run_id=runtime.production_run_id,
                    agent_run_id=agent_run_id,
                )
        last_render_state = {"done": done_safe, "pct_bucket": max(last_render_state["pct_bucket"], bucket), "sent": now_m}

    def motion_progress(done, total):
        report_render_progress(done, total)

    stems_dir = work_dir / "broker_stems" / "assets" / "audio"
    with db(conf) as session:
        latest_job = session.get(Job, job.id) or job
    exec_mode = (latest_job.config or {}).get("stage2", {}).get("execution_mode") or "hybrid"
    if motion_lock or latest_job.applied.get("storyboard_wire_version") == "2.0" or options.get("preview_profile"):
        preview_res = render_studio_preview(
            conf,
            runtime,
            latest_job,
            manifest=validated_manifest,
            archive=payloads["project.zip"],
            options=options,
            inventory=inventory,
            stems_dir=stems_dir if stems_dir.is_dir() else None,
            source_artifacts=[art.id],
            execution_mode=exec_mode,
            cloud_mp4_bytes=payloads.get("video.mp4"),
            scene_parallel=False,
            permit_repair_on_failure=True,
        )
        if not preview_res["passed"]:
            render_out.mkdir(parents=True, exist_ok=True)
            (render_out / "qa.json").write_bytes(canonical(preview_res["qa"]))
            return {
                "mode": "full_project",
                "work_dir": str(work_dir),
                "render_dir": str(render_out),
                "manifest": validated_manifest,
                "qa": preview_res["qa"],
                "preview_failed": True,
            }
    if motion_lock:
        emit_graph_event(conf, job_id=job.id, production_run_id=runtime.production_run_id,
                         agent_run_id=agent_run_id, stage="video_coding", display_title="Rendering full resolution",
                         summary=f"Preview passed. Rendering {options['width']} × {options['height']} at {options['fps']} fps.")
    recording_options = {}
    if job.applied.get("recording_plan"):
        from ...demo_evidence import cleared_recordings

        with db(conf) as session:
            records = cleared_recordings(session, conf, job.workspace_id, job.id)
        if not records:
            raise Error("EVIDENCE_REQUIRED", "Recording lineage is unavailable.", 409)
        recording_options["cleared_recordings"] = records
    with db(conf, write=True) as session:
        row = runtime.require_active_job(session)
        if row.status == "generating":
            from ...workflow import transition

            transition(session, row, "rendering", f"Source project verified ({len(validated_manifest['generated_source_files'])} files); starting isolated {validated_manifest['runtime']['engine']} render.")
        row.applied = row.applied | {
            "render_progress": {
                "done": 0,
                "total": total_expected_frames,
                "percent": 0,
                "phase": "starting_renderer",
                "fps": None,
                "eta_seconds": None,
                "started_at": render_started_iso,
                "updated_at": now(),
            }
        }
    render_res = render_authored_project(
        job.spec,
        canonical(validated_manifest),
        payloads["project.zip"],
        render_out,
        **recording_options,
        campaign_logo=job.applied.get("campaign_logo"),
        options=options,
        motion_lock=motion_lock,
        motion_cache=conf.data_dir / "motion-cache" / job.workspace_id / job.id,
        on_progress=motion_progress,
        asset_inventory=inventory,
        stems_dir=stems_dir if stems_dir.is_dir() else None,
        cloud_mp4_bytes=payloads.get("video.mp4"),
    )
    if motion_program:
        if not render_res["qa"].get("passed"):
            raise Error("QA_FAILED", "Long motion master failed QA.", 422)
        with db(conf, write=True) as session:
            if runtime.require_active_job(session, fence=True).attempt_ref != attempt_ref:
                raise Error("LEASE_LOST", "Program attempt changed before promotion.", 409)
        for name in ("program-plan.json", "agent_project.zip", "production-manifest.json"):
            (render_out / name).write_bytes((work_dir / name).read_bytes())
    if not required_reads.issubset(render_res["qa"].get("browser_read_sha256", [])):
        raise Error("RUNTIME_LOCKED", "Browser did not read every committed WebGL library.", 409)
    if managed_cp2:
        from ...workspace.service import record_render_reads

        record_render_reads(conf, status["workspace_session_id"], render_res, runtime.require_active_job)
    emit_graph_event(
        conf,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        agent_run_id=agent_run_id,
        stage="video_coding",
        display_title="Video source authored and rendered",
        summary=f"Authored {len(validated_manifest['generated_source_files'])} source files via {provider} and rendered MP4.",
    )
    return {
        "mode": "full_project",
        "work_dir": str(work_dir),
        "render_dir": str(render_out),
        "manifest": validated_manifest,
        "qa": render_res["qa"],
        "video_path": str(render_out / "video.mp4"),
    }


def require_chapter_runtime(lock, ready):
    from ...production_profiles import CHAPTER_RUNTIMES, long_execution_enabled

    engine = lock.get("runtime")
    if not long_execution_enabled() or engine not in CHAPTER_RUNTIMES:
        raise Error("RUNTIME_NOT_READY", "Enable an isolated chapter runtime.", 503)
    if engine in ("manim", "remotion"):
        from ...runtime_adapters import preflight_required_runtime

        if not (lock.get("probe") or {}).get("image"):
            raise Error("RUNTIME_NOT_READY", "Missing pinned chapter image.", 503)
        probe = preflight_required_runtime({"required_runtime": engine})
        if probe.evidence.get("image") != lock["probe"]["image"]:
            raise Error("RUNTIME_LOCKED", "The chapter image changed after planning.", 409)
    elif not ready:
        raise Error("RUNTIME_NOT_READY", "Web Canvas is unavailable.", 503)
    return engine


def chapter_plan(job, spec, render_opts, ref_hashes):
    from ...program_plan import build_program_plan

    try:
        program = build_program_plan(
            program_id=job.id, fps=render_opts["fps"], width=render_opts["width"], height=render_opts["height"],
            expected_total_ms=job.config["target_duration_seconds"] * 1000,
            raw_chapters=[{
                "chapter_id": scene["id"],
                "start_ms": round(scene["start_seconds"] * 1000),
                "end_ms": round(scene["end_seconds"] * 1000),
                "source_beats": [scene["id"]],
                "narration_text": str(scene.get("narration", "")),
                "asset_hashes": sorted(ref_hashes.values()),
                "settings": render_opts,
            } for scene in spec["scenes"]],
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise Error("PROGRAM_INVALID", "Resolve the long program timeline before authoring.", 422) from exc
    for scene in spec["scenes"]:
        chapter_spec(spec, scene)
    return program


def validate_motion_chapters(spec, entries):
    from ...media.scene_motion import scene_ids

    if "avs-scenes.json" not in entries or scene_ids(entries["avs-scenes.json"]) != [
        scene["id"] for scene in spec["scenes"]
    ]:
        raise Error("SOURCE_UNVERIFIED", "Long motion projects require one ordered source per chapter.", 422)
    for scene in spec["scenes"]:
        chapter_spec(spec, scene)


def chapter_spec(spec: dict, scene: dict) -> dict:
    """Rebase one authored chapter without extending or truncating the master."""
    duration = float(scene["end_seconds"]) - float(scene["start_seconds"])
    if not 0.5 <= duration <= 180:
        raise Error("PROGRAM_INVALID", "Chapter duration must be between 0.5 and 180 seconds.", 422)
    return {
        **spec,
        "duration_target_seconds": duration,
        "scenes": [{**scene, "start_seconds": 0.0, "end_seconds": duration}],
    }


def _run_scene_parallel_coding_and_render(
    conf,
    *,
    runtime: AgentRuntime,
    job: Job,
    workspace_inputs: dict | None = None,
    driver,
    creds: dict,
    provider: str,
    submission_model: str,
    effort: str | None,
    creative_bible: CreativeBible,
    continuity: ContinuityBible,
    shot_plan: ShotPlan,
    inventory: dict[str, Any],
    work_dir: Path,
    attempt_ref: str,
    target_scene_ids: list[str] | None,
    repair_error: str | None,
) -> dict[str, Any]:
    """Execute independent per-scene coding + per-scene rendering + hybrid timeline compilation."""
    spec = job.spec or {}
    render_opts = job.applied.get("render") or {"width": 720, "height": 1280, "fps": 24, "crf": 22}
    ref_hashes = {obs["asset_id"]: obs.get("sha256", "") for obs in job.applied.get("reference_observations", [])}
    shot_dict = shot_plan.model_dump(mode="json")
    shots_by_scene = group_scene_shots(shot_dict["shots"])
    screenplay_payload = {"scenes": spec.get("scenes", [])}
    program = None
    plan_id = None
    if (job.config.get("production_profile") or {}).get("kind") == "long":
        program = chapter_plan(job, spec, render_opts, ref_hashes)
        plan_id = checkpoint_program_plan(conf, runtime, program.to_dict())
        work_dir.mkdir(parents=True, exist_ok=True)
        (work_dir / "program-plan.json").write_bytes(canonical(program.to_dict()))
    budget_per_scene = job.applied["managed_budget_cents"] // len(screenplay_payload["scenes"])
    if budget_per_scene < 1:
        raise Error("QUOTA_EXCEEDED", "The remaining budget cannot fund all requested scene sessions.", 402)

    with db(conf, write=True) as session:
        row = runtime.require_active_job(session)
        generation_keys = dict(row.applied.get("langgraph_scene_generation_keys") or {})
        generation_keys.update({sid: attempt_ref for sid in target_scene_ids or []})
        row.applied = row.applied | {"langgraph_scene_generation_keys": generation_keys}

    contracts = plan_scene_tasks(
        conf,
        workspace_id=job.workspace_id,
        project_id=job.project_id,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        shot_plan=shot_dict,
        screenplay=screenplay_payload,
        continuity_bible=continuity.model_dump(mode="json"),
        render_options=render_opts,
        coding_policy={"provider": provider, "model": submission_model, "reasoning_effort": effort},
        reference_hashes_by_id=ref_hashes,
        regeneration_keys=generation_keys,
    )
    contracts_by_scene = {c["scene_id"]: c for c in contracts}

    def author_scene(scene: dict[str, Any]) -> tuple[str, dict[str, bytes], dict[str, Any]]:
        sid = scene["id"]
        scene_shots = shots_by_scene[sid]
        contract = contracts_by_scene[sid]
        shot = scene_shots[0] | {"duration_frames": contract["duration_frames"]}
        fingerprint = contract["dependency_fingerprint"]
        with db(conf) as session:
            candidates = list(session.scalars(
                select(CreativeArtifact).where(
                    CreativeArtifact.workspace_id == job.workspace_id, CreativeArtifact.job_id == job.id,
                    CreativeArtifact.scene_id == sid, CreativeArtifact.artifact_type == "scene_source_task",
                    CreativeArtifact.storage_key.is_not(None),
                ).order_by(CreativeArtifact.created_at.desc())
            ))
        cached = next((item for item in candidates if item.payload.get("fingerprint") == fingerprint), None)
        if cached is not None:
            path = artifact_path(conf, cached.storage_key)
            if not path.is_file() or file_hash(path) != cached.payload["source_sha256"]:
                raise Error("ARTIFACT_INVALID", "The saved scene source no longer matches its recorded hash.")
            scene_zip = path.read_bytes()
            scene_manifest = cached.payload["manifest"]
            _, entries = validate_project_bundle(scene_manifest, scene_zip)
            art = cached
        else:
            mark_scene_task(
                conf, production_run_id=runtime.production_run_id, scene_id=sid, stage="coding",
                status="running", increment_attempt=True,
            )
            namespace = f"avs:scene:{attempt_ref}:{sid}"
            if workspace_inputs is not None:
                namespace += ":" + fingerprint
            scene_attempt_ref = str(uuid5(NAMESPACE_URL, namespace))
            scene_brief = _scene_prompt_brief(
                job=job, scene=scene, shot=shot, creative_bible=creative_bible, continuity=continuity,
            )
            if len(scene_shots) > 1:
                scene_brief += "\n## Scene-local shot timing\n" + "\n".join(
                    f"- {shot_direction(ShotSpec.model_validate(item), origin_frame=contract['start_frame'])}"
                    for item in scene_shots
                )
            if repair_error or (job.revision or {}).get("comments"):
                scene_brief += f"\nCreative revision guidance: {repair_error or job.revision['comments']}\n"
            previous_sources = {}
            if candidates and sid in (target_scene_ids or []):
                source = candidates[0]
                archive = artifact_path(conf, source.storage_key)
                if not archive.is_file() or file_hash(archive) != source.payload["source_sha256"]:
                    raise Error("ARTIFACT_INVALID", "The previous scene source failed its hash check.")
                _, entries = validate_project_bundle(source.payload["manifest"], archive.read_bytes())
                previous_sources = prior_text_sources(entries)
            single_scene_spec = chapter_spec(spec, scene)
            scene_settings = {
                "schema_version": "2.0.0",
                "job_id": job.id,
                "attempt_id": scene_attempt_ref,
                "video_spec_sha256": digest(single_scene_spec),
                "director_brief_sha256": hashlib.sha256(scene_brief.encode("utf-8")).hexdigest(),
                "provider_id": provider,
                "provider_model_id": submission_model,
                "target_format": render_opts,
            }
            agent_run_id = runtime.start_agent_run(
                "video_coder", node_name="scene_coding", scene_id=sid, provider=provider,
                model=submission_model, reasoning_effort=effort,
            )
            try:
                inputs = {
                    "spec": single_scene_spec, "research": job.research, "brief": scene_brief,
                    "settings": scene_settings, "asset_inventory": {"assets": []},
                    "skills_manifest": coding_skill_manifest(job.applied.get("skills_manifest") or {}),
                    "prior_sources": previous_sources,
                    "reference_observations": [
                        obs for obs in job.applied.get("reference_observations", [])
                        if obs["asset_id"] in contract["reference_bindings"]
                    ],
                    "budget_cents": budget_per_scene, "reasoning_effort": effort,
                }
                if workspace_inputs is not None:
                    from ...workspace.production import produce

                    inputs.update(workspace_inputs, container_size="small")
                    remote_id, status, payloads = produce(
                        conf, runtime, job, attempt_ref, provider, creds, inputs, submission_model,
                        chapter_attempt=scene_attempt_ref,
                    )
                    usage = status["usage"]
                else:
                    remote_id, usage = _scene_operation(
                        conf, runtime, job, driver=driver, creds=creds, provider=provider, model=submission_model,
                        attempt_ref=scene_attempt_ref, inputs=inputs,
                    )
                    payloads = driver.collect_outputs(creds, remote_id)
                raw_manifest = json.loads(payloads["production-manifest.json"])
                if raw_manifest.get("remote_session_id") in {None, "", "SESSION_ID_PENDING", "unknown"}:
                    raw_manifest["remote_session_id"] = remote_id
                scene_zip = payloads["project.zip"]
                scene_manifest, entries = validate_project_bundle(
                    raw_manifest, scene_zip, expected_job_id=job.id, expected_attempt_id=scene_attempt_ref,
                    expected_spec_sha256=scene_settings["video_spec_sha256"],
                    expected_brief_sha256=scene_settings["director_brief_sha256"],
                    expected_provider_id=provider,
                )
                if workspace_inputs is not None:
                    from ...runtime_adapters import validate_runtime_package

                    validate_runtime_package(job.applied["cp2"]["committed_runtime"], scene_manifest, entries)
                if scene_manifest["runtime"]["engine"] != "web_canvas" or "src/scenes/scene.js" not in entries:
                    raise Error("SOURCE_UNVERIFIED", "The scene must export its renderer from src/scenes/scene.js.", 422)
                storage_key = f"{job.workspace_id}/{uid()}"
                checkpoint = work_dir / f"scene-{scene_attempt_ref}.zip"
                checkpoint.write_bytes(scene_zip)
                sha, _ = store_file(conf, storage_key, checkpoint)
                art = save_creative_artifact(
                    conf, workspace_id=job.workspace_id, project_id=job.project_id, job_id=job.id,
                    production_run_id=runtime.production_run_id, agent_run_id=agent_run_id, scene_id=sid,
                    artifact_type="scene_source_task", storage_key=storage_key,
                    upstream_dependencies=[(plan_id, "program_plan")] if plan_id else None,
                    payload={"scene_id": sid, "remote_id": remote_id, "fingerprint": fingerprint,
                             "source_sha256": sha, "manifest": scene_manifest},
                    producer_agent="video_coder",
                )
            except (Error, ProviderError, ValueError, OSError) as exc:
                error = {"code": getattr(exc, "code", "ARTIFACT_INVALID"), "message": "Scene coding did not complete."}
                mark_scene_task(conf, production_run_id=runtime.production_run_id, scene_id=sid,
                                stage="coding", status="failed", error=error)
                runtime.finish_agent_run(agent_run_id, status="failed", error=error)
                raise
            runtime.finish_agent_run(
                agent_run_id, status="completed", output_artifact_ids=[art.id], tool_calls=["coding_agent_driver"],
                usage=usage, actual_cost_usd=usage.get("provider_cost_usd"),
            )

        mark_scene_task(conf, production_run_id=runtime.production_run_id, scene_id=sid, stage="coding",
                        status="completed", output_artifact_id=art.id)
        render_job = {
            "scene_id": sid,
            "source_artifact_id": art.id,
            "dependency_fingerprint": contract["dependency_fingerprint"],
            "archive_bytes": scene_zip,
            "manifest": scene_manifest,
            "duration_seconds": max(0.5, float(scene["end_seconds"]) - float(scene["start_seconds"])),
            "render_options": render_opts | {"preset": (job.config or {}).get("generation", {}).get("preset", "balanced")},
        }
        return sid, entries, render_job

    with ThreadPoolExecutor(max_workers=2) as pool:
        authored = list(pool.map(author_scene, spec["scenes"]))
    scene_sources = {scene_id: files for scene_id, files, _ in authored}
    scene_render_jobs = [render_job for _, _, render_job in authored]

    scene_qa_failures: list[dict[str, Any]] = []
    rendered_scenes = execute_scenes_bounded_parallel(
        conf,
        workspace_id=job.workspace_id,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        scene_jobs=scene_render_jobs,
        max_workers=1 if program else 2,
        failed_scenes_out=scene_qa_failures,
    )
    with db(conf, write=True) as session:
        row = runtime.require_active_job(session)
        operations = session.scalars(select(ProviderOperation).where(
            ProviderOperation.job_id == job.id, ProviderOperation.domain == "scene_coding",
        ))
        settled_cents = sum(
            ceil(op.observed_cost_usd * 100) if op.observed_cost_usd is not None and op.cost_basis == "provider_reported"
            else op.request_snapshot["budget_cents"]
            for op in operations if op.request_snapshot.get("coding_attempt") == attempt_ref
        )
        committed = row.applied["managed_attempt_committed_cents"]
        if workspace_inputs is not None:
            # Workspace turns are accounted separately. Never free their reservation as an empty legacy ledger.
            settled_cents = committed
        row.applied = row.applied | {
            "managed_reserved_cents": row.applied["managed_reserved_cents"] - committed + settled_cents,
            "managed_attempt_committed_cents": settled_cents,
        }

    if scene_qa_failures:
        with db(conf) as session:
            latest_job = session.get(Job, job.id) or job
        can_repair, blocked_reason = can_route_preview_repair(conf, latest_job)
        if not can_repair:
            if blocked_reason == "PREVIEW_REPAIR_BUDGET_EXHAUSTED":
                raise Error("QUOTA_EXCEEDED", "Scene preview failed QA and the remaining budget cannot fund repair.", 402)
            raise Error("QA_FAILED", scene_qa_failures[0]["message"], 422)
        render_out = work_dir / f"render-{uid()}"
        render_out.mkdir(parents=True, exist_ok=True)
        affected_ids = [item["scene_id"] for item in scene_qa_failures]
        qa_payload = {
            "passed": False,
            "preview_failed": True,
            "preview_profile": (job.config or {}).get("generation", {}).get("preset", "balanced"),
            "execution_mode": (latest_job.config or {}).get("stage2", {}).get("execution_mode") or "hybrid",
            "execution_path": "scene_parallel",
            "scene_parallel": True,
            "authored_source_verified": True,
            "affected_scene_ids": affected_ids,
            "errors": [item["message"] for item in scene_qa_failures],
            "warnings": [],
            "analysis": {"failed_scenes": affected_ids},
        }
        (render_out / "qa.json").write_bytes(canonical(qa_payload))
        emit_graph_event(
            conf,
            job_id=job.id,
            production_run_id=runtime.production_run_id,
            stage="scene_parallel",
            display_title="Scene QA failed; routing to bounded repair",
            summary=f"Affected scenes ({', '.join(affected_ids)}) queued for targeted repair while preserving unaffected assets.",
            extra={"affected_scene_ids": affected_ids},
        )
        return {
            "mode": "scene_parallel",
            "work_dir": str(work_dir),
            "render_dir": str(render_out),
            "manifest": {},
            "qa": qa_payload,
            "preview_failed": True,
            "rendered_scenes": rendered_scenes,
        }

    # Package combined project.zip for full reproducibility & source export
    with db(conf) as session:
        job_row = session.get(Job, job.id)
        parallel_licensed = licensed_coding_assets(conf, session, job_row) if job_row else {}
    licensed_by_sha = {item["sha256"]: item for item in parallel_licensed.get("assets", [])}
    scene_assets_map = {}
    for render_job in scene_render_jobs:
        enriched_scene_assets = []
        for entry in render_job["manifest"].get("assets", []):
            matched = licensed_by_sha.get(entry.get("sha256"))
            if matched:
                entry = entry | {
                    k: matched[k]
                    for k in ("source_sha256", "license", "origin", "source_url", "attribution", "allowed_uses", "license_basis")
                    if matched.get(k) not in (None, "")
                }
            enriched_scene_assets.append(entry)
        scene_assets_map[render_job["scene_id"]] = enriched_scene_assets
    if parallel_licensed.get("assets"):
        inventory = dict(inventory) | {"licensed_assets": parallel_licensed["assets"]}
        work_dir.mkdir(parents=True, exist_ok=True)
        (work_dir / "asset_inventory.json").write_bytes(canonical(inventory))
    combined_zip, combined_manifest = build_combined_scene_project_archive(
        job_id=job.id,
        attempt_id=attempt_ref,
        provider_id=provider,
        provider_model_id=submission_model,
        remote_session_id=f"scene_parallel:{attempt_ref}",
        spec=spec,
        brief=job.brief or "",
        scene_sources=scene_sources,
        scene_assets=scene_assets_map,
        render_options=render_opts,
    )
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "agent_project.zip").write_bytes(combined_zip)
    (work_dir / "production-manifest.json").write_bytes(canonical(combined_manifest))

    # Render final composite from the combined authored project + narration stems (or individual scene MP4s via hybrid timeline)
    render_out = work_dir / f"render-{uid()}"
    options = render_opts | {"preset": (job.config or {}).get("generation", {}).get("preset", "balanced")}
    stems_dir = work_dir / "broker_stems" / "assets" / "audio"
    with db(conf) as session:
        latest_job = session.get(Job, job.id) or job
    exec_mode = (latest_job.config or {}).get("stage2", {}).get("execution_mode") or "hybrid"
    preserved = None
    if program:
        from ...media.program_assembly import join_scene_visuals

        with db(conf) as session:
            runtime.require_active_job(session)
        if len(rendered_scenes) != len(program.chapters):
            raise Error("PROGRAM_INCOMPLETE", "One or more required scenes are missing.", 422)
        media = {}
        for result in rendered_scenes:
            if not result["storage_key"].startswith(f"{job.workspace_id}/"):
                raise Error("SOURCE_UNVERIFIED", "Scene belongs to another workspace.", 403)
            media[result["scene_id"]] = {
                "path": artifact_path(conf, result["storage_key"]), "sha256": result["sha256"],
            }
        preserved = join_scene_visuals(program, media, work_dir / f"visuals-{uid()}")
        with db(conf) as session:
            runtime.require_active_job(session)
    if program or latest_job.applied.get("storyboard_wire_version") == "2.0" or options.get("preview_profile"):
        preview_res = render_studio_preview(
            conf,
            runtime,
            latest_job,
            manifest=combined_manifest,
            archive=combined_zip,
            options=options,
            inventory=inventory,
            stems_dir=stems_dir if stems_dir.is_dir() else None,
            source_artifacts=[render_job["source_artifact_id"] for render_job in scene_render_jobs],
            execution_mode=exec_mode,
            scene_parallel=True,
            **({"scene_visuals": preserved} if preserved else {}),
            permit_repair_on_failure=True,
        )
        if not preview_res["passed"]:
            render_out.mkdir(parents=True, exist_ok=True)
            (render_out / "qa.json").write_bytes(canonical(preview_res["qa"]))
            return {
                "mode": "scene_parallel",
                "work_dir": str(work_dir),
                "render_dir": str(render_out),
                "manifest": combined_manifest,
                "qa": preview_res["qa"],
                "preview_failed": True,
                "rendered_scenes": rendered_scenes,
            }
    staging = work_dir / f".pending-{uid()}" if program else render_out
    render_res = render_authored_project(
        spec,
        canonical(combined_manifest),
        combined_zip,
        staging,
        **({"preserved_visuals": preserved} if preserved else {}),
        campaign_logo=job.applied.get("campaign_logo"),
        options=options,
        asset_inventory=inventory,
        stems_dir=stems_dir if stems_dir.is_dir() else None,
    )
    if program:
        if not render_res["qa"].get("passed"):
            raise Error("QA_FAILED", "Long program failed final media validation.", 422)
        (staging / "agent_project.zip").write_bytes(combined_zip)
        (staging / "production-manifest.json").write_bytes(canonical(combined_manifest))
        (staging / "program-plan.json").write_bytes(canonical(program.to_dict()))
        with db(conf, write=True) as session:
            active = runtime.require_active_job(session, fence=True)
            if active.attempt_ref != attempt_ref:
                raise Error("LEASE_LOST", "Program attempt changed before master promotion.", 409)
            staging.rename(render_out)
    emit_graph_event(
        conf,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        stage="scene_parallel",
        display_title="Scene-parallel coding & rendering finished",
        summary=f"Processed {len(rendered_scenes)} independent scenes ({sum(1 for r in rendered_scenes if r.get('reused'))} reused from cache).",
    )
    return {
        "mode": "scene_parallel",
        "work_dir": str(work_dir),
        "render_dir": str(render_out),
        "manifest": combined_manifest,
        "qa": render_res["qa"],
        "video_path": str(render_out / "video.mp4"),
        "rendered_scenes": rendered_scenes,
    }
