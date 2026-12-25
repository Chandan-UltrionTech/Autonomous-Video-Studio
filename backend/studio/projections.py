"""View projections, batch list enrichments, truthful progress, readiness, and error taxonomy."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select

from .connections import capability_list
from .contracts import Settings, utcnow
from .db import (
    Account,
    AgentRun,
    Artifact,
    Job,
    JobEvent,
    MediaAsset,
    ProductionRun,
    Project,
    Publication,
    ResourceLease,
    Rule,
    SceneTask,
    StageArtifact,
    Usage,
    User,
    Version,
    Workspace,
    now,
)
from .media.sandbox_runner import dynamic_renderer_status
from .naming import derive_display_title, provisional_title
from .projects import project_settings
from .skills_registry import skill_provenance
from .workflow import ACTIVE, PLAN_REVIEW

BASE = "/api/v1"

CREATING_STATUSES = {
    "queued",
    "discovering",
    "researching",
    "scripting",
    "spec_validation",
    "generating",
    "rendering",
    "qa",
    "revision_requested",
}
NEEDS_REVIEW_STATUSES = {"awaiting_plan_review", "awaiting_review"}
NEEDS_ATTENTION_STATUSES = {"failed", "blocked", "blocked_external", "rejected"}
READY_STATUSES = {"approved"}
PUBLISHED_STATUSES = {"scheduled", "publishing", "published"}

ERROR_TAXONOMY: dict[str, dict[str, str]] = {
    "AUTH_REQUIRED": {
        "human_title": "Provider credentials need attention",
        "explanation": "The selected AI service is not connected or its credentials were rejected.",
        "next_action": "Open Connections to add or test the provider credentials.",
        "severity": "attention",
    },
    "API_PERMISSION_DENIED": {
        "human_title": "Provider account lacks permission",
        "explanation": "Your API key connected, but this model or feature is not enabled on the account.",
        "next_action": "Check the model and scopes in Connections or pick another provider.",
        "severity": "attention",
    },
    "PAYMENT_REQUIRED": {
        "human_title": "Provider billing limit reached",
        "explanation": "The connected AI account reported insufficient credits or billing balance.",
        "next_action": "Top up billing with the provider or choose another connected service.",
        "severity": "attention",
    },
    "QUOTA_EXCEEDED": {
        "human_title": "Workspace daily spending limit reached",
        "explanation": "Starting this job would exceed the workspace's configured daily spend cap.",
        "next_action": "Lower the job maximum budget or adjust the workspace limit in Settings.",
        "severity": "attention",
    },
    "PROJECT_BUDGET_EXCEEDED": {
        "human_title": "Project budget limit reached",
        "explanation": "Adding this job would exceed the reservation cap configured on this project.",
        "next_action": "Reduce the job spend cap or raise the project budget.",
        "severity": "attention",
    },
    "REMOTE_SESSION_BUDGET_EXCEEDED": {
        "human_title": "Coding session paused at spending cap",
        "explanation": "The video coding session reached its authorized session cap and saved its progress.",
        "next_action": "Authorize additional spend on this video to resume from the saved checkpoint.",
        "severity": "attention",
    },
    "PROVIDER_SPEND_LIMIT_EXCEEDED": {
        "human_title": "Provider spend limit reached",
        "explanation": "The external AI provider paused execution at its account spend ceiling.",
        "next_action": "Check your provider account limit before retrying.",
        "severity": "attention",
    },
    "PROVIDER_USAGE_LIMIT_EXCEEDED": {
        "human_title": "Provider rate or usage limit reached",
        "explanation": "The AI provider temporarily capped usage for this workspace or session.",
        "next_action": "Wait for the provider quota window to reset, then retry safely.",
        "severity": "attention",
    },
    "SPEC_INVALID": {
        "human_title": "The video plan needs a correction",
        "explanation": "The AI research or script step returned an incomplete plan that failed safety checks.",
        "next_action": "Retry this step or adjust your brief and model settings.",
        "severity": "danger",
    },
    "RUNTIME_NOT_READY": {
        "human_title": "Video renderer is unavailable",
        "explanation": "The isolated video rendering runtime is offline or missing required dependencies.",
        "next_action": "Check renderer health in Settings -> Advanced diagnostics.",
        "severity": "attention",
    },
    "QUOTE_STALE": {
        "human_title": "Cost quote expired",
        "explanation": "Production settings changed or the quote validity window elapsed.",
        "next_action": "Recalculate your cost quote before creating the video.",
        "severity": "attention",
    },
    "QUOTE_PLAN_MISMATCH": {
        "human_title": "Cost quote no longer matches settings",
        "explanation": "You modified options after generating the quote.",
        "next_action": "Generate a fresh cost quote for your current setup.",
        "severity": "attention",
    },
    "QUOTE_AMOUNT_MISMATCH": {
        "human_title": "Spending limit changed after quote",
        "explanation": "The maximum spend differs from the quoted ceiling.",
        "next_action": "Recalculate the cost quote to match your spending limit.",
        "severity": "attention",
    },
    "APPROVAL_REQUIRED": {
        "human_title": "Human review required before publishing",
        "explanation": "An authorized reviewer must approve this exact video version and release settings.",
        "next_action": "Open Needs review to inspect and approve the video.",
        "severity": "attention",
    },
    "APPROVAL_STALE": {
        "human_title": "Previous approval is no longer current",
        "explanation": "The video version, title, caption, or destination changed since approval.",
        "next_action": "Review and approve the updated version before publishing.",
        "severity": "attention",
    },
    "PUBLISH_ACCOUNT_INVALID": {
        "human_title": "Publishing account needs reconnection",
        "explanation": "The selected social account is disconnected or lacks required permissions.",
        "next_action": "Reconnect the channel in Publishing.",
        "severity": "attention",
    },
    "POLICY_BLOCKED": {
        "human_title": "Release blocked by quality or rights checks",
        "explanation": "This version has unresolved safety, media QA, or rights checks.",
        "next_action": "Inspect quality warnings in Needs review or request a revision.",
        "severity": "danger",
    },
    "REMOTE_SUBMISSION_UNKNOWN": {
        "human_title": "Provider response unconfirmed",
        "explanation": "The provider may have received the request, but the outcome is unknown.",
        "next_action": "Check the provider’s request and billing records with your operator before retrying. A duplicate run could incur another charge.",
        "severity": "attention",
    },
    "DRAFT_EXPIRED": {
        "human_title": "Draft reference session expired",
        "explanation": "This upload draft passed its retention window.",
        "next_action": "Start a fresh draft and reattach your reference files.",
        "severity": "attention",
    },
    "FORBIDDEN": {
        "human_title": "Permission required",
        "explanation": "Your current workspace role cannot perform this action.",
        "next_action": "Ask a workspace administrator to grant the required role.",
        "severity": "danger",
    },
    "TRANSIENT_DB_LOCK": {
        "human_title": "Temporary storage lock encountered",
        "explanation": "The studio database was briefly busy and could not save this checkpoint.",
        "next_action": "The worker retries automatically, or you can try again cleanly.",
        "severity": "attention",
    },
    "STAGE_OUTPUT_INVALID": {
        "human_title": "Stage output could not be validated",
        "explanation": "A production checkpoint returned invalid or incomplete output.",
        "next_action": "Try again from the last safe checkpoint or inspect Technical details.",
        "severity": "danger",
    },
    "INTERNAL_ERROR": {
        "human_title": "Creation stopped on an error",
        "explanation": "The worker hit an unexpected checkpoint error.",
        "next_action": "Try again from the last safe checkpoint or inspect Technical details if you have operator access.",
        "severity": "danger",
    },
    "PREVIEW_QA_FAILED": {
        "human_title": "Preview did not pass technical checks",
        "explanation": "The rendered preview failed technical QA or ran out of permitted repair attempts.",
        "next_action": "Inspect the project source or retry with updated guidance.",
        "severity": "danger",
    },
    "PREVIEW_ROUTE_UNSUPPORTED": {
        "human_title": "Preview execution route is unsupported",
        "explanation": "The selected preview execution path is not supported by this worker.",
        "next_action": "Choose a supported execution mode (hybrid, auto, self-hosted, or cloud).",
        "severity": "danger",
    },
    "PREVIEW_PROFILE_UNSUPPORTED": {
        "human_title": "Preview profile is unsupported",
        "explanation": "The requested preview quality preset is not recognized.",
        "next_action": "Use fast, balanced, or studio preset.",
        "severity": "danger",
    },
    "PREVIEW_REPAIR_UNSUPPORTED": {
        "human_title": "Workflow does not support automatic preview repair",
        "explanation": "Bounded source repair after preview QA failure requires the LangGraph workflow engine.",
        "next_action": "Switch execution workflow to langgraph_v1 or inspect the source project manually.",
        "severity": "attention",
    },
    "LICENSE_EXCLUDED": {
        "human_title": "Asset license is not permitted",
        "explanation": "This catalog item uses a non-commercial, no-derivatives, or unverified license.",
        "next_action": "Select a verified CC0, public domain, CC-BY, or CC-BY-SA asset instead.",
        "severity": "attention",
    },
    "CATALOG_URL_BLOCKED": {
        "human_title": "Catalog URL was blocked",
        "explanation": "The source or download URL did not pass HTTPS host safety checks.",
        "next_action": "Choose an asset hosted directly by a verified catalog.",
        "severity": "danger",
    },
}


def describe_error(error: Any) -> dict[str, str] | None:
    """Convert raw error object or string into plain-language guidance without hiding support code."""
    if not error:
        return None
    if isinstance(error, str):
        return {
            "code": "ERROR",
            "human_title": "Something interrupted this step",
            "explanation": error,
            "next_action": "Review the message and retry if safe.",
            "severity": "danger",
            "support_code": "ERROR",
        }
    if isinstance(error, dict):
        code = str(error.get("code") or "ERROR")
        message = str(error.get("message") or "")
        entry = ERROR_TAXONOMY.get(code)
        if entry:
            return {
                "code": code,
                "human_title": entry["human_title"],
                "explanation": message or entry["explanation"],
                "next_action": entry["next_action"],
                "severity": entry["severity"],
                "support_code": code,
            }
        return {
            "code": code,
            "human_title": "Creation stopped on an error",
            "explanation": message or "An unexpected issue prevented this step from finishing.",
            "next_action": "Check the summary below or inspect Technical details if you have operator access.",
            "severity": "danger",
            "support_code": code,
        }
    return None


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def resolved_display_title(row: Job) -> str:
    if row.display_title and row.display_title.strip():
        return row.display_title.strip()
    title, _ = derive_display_title(
        explicit_title=None,
        topic=row.topic,
        brief=row.brief,
        created_at=row.created_at,
    )
    return title


def _serialize_job_base(row: Job) -> dict[str, Any]:
    applied = dict(row.applied or {})
    if cp := applied.get("cp2"):
        applied["cp2"] = {key: cp[key] for key in (
            "concepts", "selected_concept", "concept_choice", "choices_sha256", "feasible_ids", "candidates",
            "evaluation_coverage", "best_candidate_id", "last_selection", "technical_challenges", "opening_layout"
        ) if key in cp}
        if runtime := cp.get("committed_runtime"):
            applied["cp2"]["committed_runtime"] = {"runtime": runtime.get("runtime")}
    if manifest := applied.get("skills_manifest"):
        applied["skills_manifest"] = skill_provenance(manifest)
    disp = resolved_display_title(row)
    spec_title = row.spec.get("title") if isinstance(row.spec, dict) else None
    compat_title = disp if row.display_title_manual else (spec_title or disp)
    return {
        "id": row.id,
        "project_id": row.project_id,
        "topic": row.topic,
        "display_title": disp,
        "display_title_manual": bool(row.display_title_manual),
        "suggested_title": spec_title,
        "title": compat_title,
        "status": row.status,
        "config": row.config,
        "applied": applied,
        "stage1_provider": row.stage1_provider,
        "stage2_provider": row.stage2_provider,
        "stage1_model": row.stage1_model,
        "stage2_model": row.stage2_model,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "active_version_id": row.active_version_id,
        "error": row.error,
        "error_presentation": describe_error(row.error),
        "attempt": row.attempt,
        "remote_id": row.remote_id,
        "resume_status": row.resume_status,
        "entry_mode": (row.config or {}).get("entry_mode", "manual"),
        "creative_plan": applied.get("creative_plan"),
    }


def job_summaries(session, jobs: list[Job]) -> list[dict[str, Any]]:
    """Batch-load projects, creators, latest versions, thumbnails, and latest meaningful events."""
    if not jobs:
        return []
    job_ids = [j.id for j in jobs]
    project_ids = sorted({j.project_id for j in jobs if j.project_id})
    user_ids = sorted({j.user_id for j in jobs if j.user_id})

    projects_by_id: dict[str, Project] = {}
    if project_ids:
        for proj in session.scalars(select(Project).where(Project.id.in_(project_ids))):
            projects_by_id[proj.id] = proj

    users_by_id: dict[str, User] = {}
    if user_ids:
        for usr in session.scalars(select(User).where(User.id.in_(user_ids))):
            users_by_id[usr.id] = usr

    versions_by_job: dict[str, Version] = {}
    active_version_ids = {j.active_version_id for j in jobs if j.active_version_id}
    for ver in session.scalars(
        select(Version).where(Version.job_id.in_(job_ids)).order_by(Version.number.desc())
    ):
        existing = versions_by_job.get(ver.job_id)
        if existing is None or ver.id in active_version_ids:
            versions_by_job[ver.job_id] = ver

    version_ids = [v.id for v in versions_by_job.values()]
    thumbs_by_version: dict[str, Artifact] = {}
    if version_ids:
        for art in session.scalars(
            select(Artifact).where(Artifact.version_id.in_(version_ids), Artifact.kind == "thumbnail")
        ):
            thumbs_by_version[art.version_id] = art

    latest_events_by_job: dict[str, JobEvent] = {}
    for ev in session.scalars(
        select(JobEvent).where(JobEvent.job_id.in_(job_ids)).order_by(JobEvent.id.desc())
    ):
        if ev.job_id not in latest_events_by_job:
            latest_events_by_job[ev.job_id] = ev

    latest_pub_by_job: dict[str, Publication] = {}
    for pub in session.scalars(
        select(Publication).where(Publication.job_id.in_(job_ids)).order_by(Publication.created_at.desc())
    ):
        if pub.job_id not in latest_pub_by_job:
            latest_pub_by_job[pub.job_id] = pub

    result: list[dict[str, Any]] = []
    for row in jobs:
        base = _serialize_job_base(row)
        proj = projects_by_id.get(row.project_id) if row.project_id else None
        creator = users_by_id.get(row.user_id)
        ver = versions_by_job.get(row.id)
        thumb = thumbs_by_version.get(ver.id) if ver else None
        ev = latest_events_by_job.get(row.id)
        pub = latest_pub_by_job.get(row.id)
        aspect = (
            (row.applied or {}).get("aspect_ratio")
            or (row.config or {}).get("aspect_ratio")
            or "9:16"
        )
        dur = (row.config or {}).get("target_duration_seconds")
        if ver and isinstance(ver.qa, dict):
            fmt_dur = ((ver.qa.get("ffprobe") or {}).get("format") or {}).get("duration")
            if fmt_dur is not None:
                try:
                    dur = round(float(fmt_dur), 1)
                except (TypeError, ValueError):
                    pass
        ev_details = ev.details if ev and isinstance(ev.details, dict) else {}
        review_type = (
            "plan"
            if row.status == PLAN_REVIEW
            else ("final" if row.status == "awaiting_review" else None)
        )
        result.append(
            base
            | {
                "project_name": proj.name if proj and not proj.is_draft else None,
                "creator_email": creator.email if creator else None,
                "thumbnail_url": f"{BASE}/artifacts/{thumb.id}" if thumb else None,
                "aspect_ratio": aspect,
                "duration_seconds": dur,
                "latest_version_number": ver.number if ver else None,
                "last_event_summary": ev_details.get("summary") or ev_details.get("display_title") or (ev.message if ev else None),
                "last_event_at": ev.created_at if ev else row.updated_at,
                "review_type": review_type,
                "publication_status": pub.status if pub else None,
                "publication_url": pub.remote_url if pub else None,
            }
        )
    return result


def project_summaries(session, projects: list[Project]) -> list[dict[str, Any]]:
    """Batch-load video counts, reference counts, thumbnails, and recent activity per project."""
    if not projects:
        return []
    pids = [p.id for p in projects]

    video_counts: dict[str, int] = {pid: 0 for pid in pids}
    latest_jobs: dict[str, Job] = {}
    for job in session.scalars(
        select(Job).where(Job.project_id.in_(pids)).order_by(Job.updated_at.desc(), Job.id.desc())
    ):
        if job.project_id:
            video_counts[job.project_id] = video_counts.get(job.project_id, 0) + 1
            if job.project_id not in latest_jobs:
                latest_jobs[job.project_id] = job

    ref_counts: dict[str, int] = {pid: 0 for pid in pids}
    first_image_asset: dict[str, MediaAsset] = {}
    for asset in session.scalars(
        select(MediaAsset).where(MediaAsset.project_id.in_(pids)).order_by(MediaAsset.created_at.desc())
    ):
        ref_counts[asset.project_id] = ref_counts.get(asset.project_id, 0) + 1
        if asset.project_id not in first_image_asset and asset.mime.startswith("image/"):
            first_image_asset[asset.project_id] = asset

    active_ver_ids = [j.active_version_id for j in latest_jobs.values() if j.active_version_id]
    thumb_by_version: dict[str, Artifact] = {}
    if active_ver_ids:
        for art in session.scalars(
            select(Artifact).where(Artifact.version_id.in_(active_ver_ids), Artifact.kind == "thumbnail")
        ):
            thumb_by_version[art.version_id] = art

    items: list[dict[str, Any]] = []
    for row in projects:
        latest_job = latest_jobs.get(row.id)
        thumb = thumb_by_version.get(latest_job.active_version_id) if (latest_job and latest_job.active_version_id) else None
        img_ref = first_image_asset.get(row.id)
        thumb_url = (
            f"{BASE}/artifacts/{thumb.id}"
            if thumb is not None
            else (f"{BASE}/projects/{row.id}/media/{img_ref.id}" if img_ref is not None else None)
        )
        proj_name = row.name if row.name and row.name.strip().lower() != "untitled video" else provisional_title("New project", row.created_at)
        items.append(
            project_settings(row).model_dump()
            | {
                "id": row.id,
                "name": proj_name,
                "name_manual": bool(row.name_manual),
                "created_at": row.created_at,
                "updated_at": row.updated_at or row.created_at,
                "video_count": video_counts.get(row.id, 0),
                "reference_count": ref_counts.get(row.id, 0),
                "thumbnail_url": thumb_url,
                "latest_video_title": resolved_display_title(latest_job) if latest_job else None,
                "latest_video_status": latest_job.status if latest_job else None,
                "last_activity_at": (
                    max(filter(None, [row.updated_at, latest_job.updated_at if latest_job else None, row.created_at]))
                ),
            }
        )
    return items


_STAGE_TASK_INFO: dict[str, tuple[str, str]] = {
    "queued": ("Waiting for a production slot", "Your video request is accepted and queued for the next available worker."),
    "discovering": ("Finding a verified topic", "Searching grounded news and science sources for an eligible subject."),
    "researching": ("Researching verified sources", "Gathering corroborating sources and checking evidence coverage."),
    "scripting": ("Writing script and visual plan", "Drafting the scene-by-scene screenplay, narration, and creative direction."),
    "spec_validation": ("Checking the video plan", "Validating scenes, duration, and claims before generating visuals."),
    "awaiting_plan_review": ("Waiting for your script review", "Review and approve the creative plan before visual code generation begins."),
    "generating": ("Creating video visuals", "Authoring scene-specific animation, audio cues, and project code."),
    "rendering": ("Rendering video frames", "Compiling authored scenes and mixing synchronized narration and sound."),
    "qa": ("Checking video quality", "Running media decode, frame rate, audio level, and caption checks."),
    "awaiting_review": ("Ready for your final review", "Watch the rendered video and approve it for publishing or request changes."),
    "approved": ("Approved — ready to publish", "This version is approved and locked by checksum for download or release."),
    "scheduled": ("Scheduled for publication", "Queued to publish at your approved release time."),
    "publishing": ("Publishing to destination", "Uploading the approved video to your connected channel."),
    "published": ("Published", "Your video has been confirmed live on the target destination."),
    "revision_requested": ("Preparing requested revision", "Applying your feedback to create a new immutable video version."),
    "cancellation_requested": ("Stopping production", "Canceling active work safely and releasing unused budget."),
    "canceled": ("Production stopped", "This video was stopped before completion."),
    "blocked_external": ("Needs your help", "Production paused at a connected service or budget boundary."),
    "failed": ("Creation stopped", "An error interrupted production. Inspect the reason below for safe recovery."),
}


def build_job_progress(session, job: Job) -> dict[str, Any]:
    """Build the truthful server-authoritative JobProgressView DTO."""
    as_of_ts = now()
    as_of_dt = _parse_iso(as_of_ts) or utcnow()
    status = job.status

    if status == "queued":
        proj_status = "queued"
    elif status in CREATING_STATUSES | {"publishing"}:
        proj_status = "active"
    elif status in NEEDS_REVIEW_STATUSES | {"blocked_external", "blocked"}:
        proj_status = "needs_action"
    elif status in READY_STATUSES | {"published", "scheduled"}:
        proj_status = "ready"
    elif status in {"failed", "rejected"}:
        proj_status = "failed"
    elif status in {"canceled", "cancellation_requested"}:
        proj_status = "stopped"
    else:
        proj_status = "unknown"

    run = session.scalar(
        select(ProductionRun)
        .where(ProductionRun.job_id == job.id)
        .order_by(ProductionRun.created_at.desc())
        .limit(1)
    )
    active_agent: AgentRun | None = None
    if run is not None:
        active_agent = session.scalar(
            select(AgentRun)
            .where(AgentRun.production_run_id == run.id, AgentRun.status == "running")
            .order_by(AgentRun.created_at.desc())
            .limit(1)
        )

    title_str, explanation_str = _STAGE_TASK_INFO.get(
        status, ("Processing video", "Your video is moving through the production pipeline.")
    )
    task_code = status
    task_started = job.updated_at or job.created_at
    if active_agent is not None:
        task_code = f"{status}:{active_agent.agent_id}"
        title_str = f"{active_agent.agent_id.replace('_', ' ').capitalize()} is working"
        task_started = active_agent.created_at
    elif run is not None and run.current_node and status in CREATING_STATUSES:
        task_code = f"{status}:{run.current_node}"

    current_task = {
        "code": task_code,
        "title": title_str,
        "explanation": explanation_str,
        "started_at": task_started,
    }

    last_event = session.scalar(
        select(JobEvent)
        .where(JobEvent.job_id == job.id)
        .order_by(JobEvent.id.desc())
        .limit(1)
    )
    last_meaningful = None
    if last_event is not None:
        details = last_event.details if isinstance(last_event.details, dict) else {}
        last_meaningful = {
            "id": str(last_event.id),
            "title": str(details.get("display_title") or _STAGE_TASK_INFO.get(last_event.status, (last_event.status,))[0]),
            "summary": str(details.get("summary") or last_event.message),
            "occurred_at": last_event.created_at,
        }

    lease = session.scalar(
        select(ResourceLease)
        .where(ResourceLease.resource_kind == "job", ResourceLease.resource_key == f"job:{job.id}")
        .limit(1)
    )
    if status in ACTIVE:
        if status == "queued" and not job.lease_owner:
            worker_info = {"healthy": None, "last_heartbeat_at": None, "source": "queued_waiting"}
        elif lease is not None:
            healthy = lease.lease_until > as_of_ts
            worker_info = {"healthy": healthy, "last_heartbeat_at": lease.heartbeat_at, "source": "resource_lease"}
        elif job.lease_until:
            worker_info = {"healthy": job.lease_until > as_of_ts, "last_heartbeat_at": job.updated_at, "source": "job_lease"}
        else:
            worker_info = {"healthy": False if job.dispatch_attempted else None, "last_heartbeat_at": None, "source": "none"}
    else:
        worker_info = {"healthy": None, "last_heartbeat_at": lease.heartbeat_at if lease else None, "source": "inactive"}

    queue_pos: int | None = None
    if status == "queued" and not job.lease_owner:
        ahead = session.scalar(
            select(func.count(Job.id)).where(
                Job.workspace_id == job.workspace_id,
                Job.status == "queued",
                Job.lease_owner.is_(None),
                (Job.priority > job.priority) | ((Job.priority == job.priority) & (Job.created_at < job.created_at)),
            )
        )
        queue_pos = int(ahead or 0) + 1

    units: dict[str, Any] | None = None
    if run is not None and status in {"generating", "rendering"}:
        stage_key = "render" if status == "rendering" else "coding"
        tasks = list(
            session.scalars(
                select(SceneTask).where(SceneTask.production_run_id == run.id, SceneTask.stage == stage_key)
            )
        )
        if tasks:
            completed = sum(1 for t in tasks if t.status == "completed")
            units = {
                "completed": completed,
                "total": len(tasks),
                "label": "scenes rendered" if stage_key == "render" else "scenes coded",
            }
    if units is None and status in {"scripting", "generating"} and isinstance(job.spec, dict):
        scenes = job.spec.get("scenes") or []
        if scenes:
            stems = session.scalar(
                select(func.count(StageArtifact.id)).where(
                    StageArtifact.job_id == job.id,
                    StageArtifact.attempt_ref == (job.attempt_ref or ""),
                )
            )
            if stems and stems > 0:
                units = {
                    "completed": min(int(stems), len(scenes)),
                    "total": len(scenes),
                    "label": "narration tracks",
                }

    created_dt = _parse_iso(job.created_at)
    end_dt = as_of_dt if status in ACTIVE | {PLAN_REVIEW} else (_parse_iso(job.updated_at) or as_of_dt)
    elapsed_seconds = max(0, int((end_dt - created_dt).total_seconds())) if created_dt else None

    # Empirical ETA ONLY if >= 5 completed comparable jobs exist in workspace; otherwise null.
    estimate = None
    if status in CREATING_STATUSES:
        comparable_durations: list[int] = []
        for prev in session.scalars(
            select(Job)
            .where(
                Job.workspace_id == job.workspace_id,
                Job.status.in_({"awaiting_review", "approved", "published"}),
                Job.id != job.id,
            )
            .order_by(Job.updated_at.desc())
            .limit(40)
        ):
            if job.stage2_provider and prev.stage2_provider and prev.stage2_provider != job.stage2_provider:
                continue
            s_dt = _parse_iso(prev.created_at)
            e_dt = _parse_iso(prev.updated_at)
            if s_dt and e_dt and e_dt > s_dt:
                comparable_durations.append(int((e_dt - s_dt).total_seconds()))
        if len(comparable_durations) >= 5:
            comparable_durations.sort()
            p25 = comparable_durations[max(0, len(comparable_durations) // 4)]
            p75 = comparable_durations[min(len(comparable_durations) - 1, (len(comparable_durations) * 3) // 4)]
            estimate = {
                "min_seconds": p25,
                "max_seconds": max(p25, p75),
                "sample_count": len(comparable_durations),
                "confidence": "high" if len(comparable_durations) >= 15 else "medium",
            }

    action_required = None
    if status == PLAN_REVIEW:
        action_required = {
            "reason": "The AI creative plan is ready for your approval before visuals are generated.",
            "label": "Review script",
            "destination": f"/videos/{job.id}#creative-plan",
        }
    elif status == "awaiting_review":
        action_required = {
            "reason": "Your finished video passed automated checks and awaits human approval.",
            "label": "Review video",
            "destination": f"/videos/{job.id}#version-review",
        }
    elif status in {"blocked_external", "failed"}:
        err_pres = describe_error(job.error)
        action_required = {
            "reason": err_pres["explanation"] if err_pres else "Production stopped on an error.",
            "label": "Resolve issue" if status == "blocked_external" else "Review error",
            "destination": f"/videos/{job.id}",
        }
    elif status == "approved":
        action_required = {
            "reason": "This version is approved and ready to publish or download.",
            "label": "Publish or download",
            "destination": f"/publishing?job_id={job.id}",
        }

    stage_runs: list[dict[str, Any]] = []
    if run is not None:
        for ar in session.scalars(
            select(AgentRun)
            .where(AgentRun.production_run_id == run.id)
            .order_by(AgentRun.created_at.asc())
        ):
            err_code = ar.error.get("code") if isinstance(ar.error, dict) else None
            stage_runs.append(
                {
                    "id": ar.id,
                    "agent_id": ar.agent_id,
                    "node_name": ar.node_name,
                    "status": ar.status,
                    "provider": ar.provider,
                    "model": ar.model,
                    "latency_ms": ar.latency_ms,
                    "actual_cost_usd": ar.actual_cost_usd,
                    "estimated_cost_usd": ar.estimated_cost_usd,
                    "error_code": str(err_code) if err_code else None,
                    "created_at": ar.created_at,
                    "updated_at": ar.updated_at,
                }
            )

    narration_progress = None
    if isinstance(job.spec, dict):
        scenes = job.spec.get("scenes") or []
        if scenes:
            stem_count = session.scalar(
                select(func.count(StageArtifact.id)).where(
                    StageArtifact.job_id == job.id,
                    StageArtifact.attempt_ref == (job.attempt_ref or ""),
                )
            )
            if stem_count is not None:
                narration_progress = {
                    "completed": min(int(stem_count), len(scenes)),
                    "total": len(scenes),
                }

    applied = job.applied if isinstance(job.applied, dict) else {}
    provider_telemetry = applied.get("provider_telemetry") if isinstance(applied.get("provider_telemetry"), dict) else None
    render_progress_raw = applied.get("render_progress") if isinstance(applied.get("render_progress"), dict) else None
    budget_cents = applied.get("managed_budget_cents")
    coding_progress = None
    if provider_telemetry is not None:
        coding_progress = dict(provider_telemetry)
        if type(budget_cents) in (int, float) and budget_cents > 0:
            coding_progress["budget_usd"] = round(float(budget_cents) / 100.0, 2)
        if applied.get("langgraph_coding_deadline_at"):
            coding_progress["deadline_at"] = applied["langgraph_coding_deadline_at"]
        if status == "generating" and coding_progress.get("current_action"):
            phase_label = str(coding_progress.get("phase_hint") or "authoring").replace("_", " ").capitalize()
            current_task = {
                "code": f"{status}:video_coder:{coding_progress.get('phase_hint') or 'active'}",
                "title": f"Coding agent — {phase_label}",
                "explanation": str(coding_progress["current_action"]),
                "started_at": applied.get("managed_started_at") or task_started,
            }

    render_progress = None
    if render_progress_raw is not None:
        render_progress = dict(render_progress_raw)
        if status == "rendering":
            done_f = render_progress.get("done")
            total_f = render_progress.get("total")
            if type(done_f) is int and type(total_f) is int and total_f > 0:
                units = {
                    "completed": done_f,
                    "total": total_f,
                    "label": "frames rendered",
                }
                fps_val = render_progress.get("fps")
                eta_val = render_progress.get("eta_seconds")
                detail = f"Rendered {done_f} of {total_f} frames ({render_progress.get('percent', int(done_f * 100 / total_f))}%)"
                if isinstance(fps_val, (int, float)) and fps_val > 0:
                    detail += f" at {fps_val:.1f} fps"
                if isinstance(eta_val, int) and eta_val > 0:
                    detail += f" · ~{eta_val}s remaining"
                current_task = {
                    "code": "rendering:web_canvas",
                    "title": "Rendering MP4 frames",
                    "explanation": detail,
                    "started_at": render_progress.get("started_at") or task_started,
                }

    return {
        "job_id": job.id,
        "presentation_phase": status,
        "status": proj_status,
        "current_task": current_task,
        "last_meaningful_event": last_meaningful,
        "worker": worker_info,
        "queue": {"position": queue_pos, "sampled_at": as_of_ts},
        "units": units,
        "stage_runs": stage_runs,
        "narration_progress": narration_progress,
        "coding_progress": coding_progress,
        "render_progress": render_progress,
        "elapsed_seconds": elapsed_seconds,
        "estimate": estimate,
        "action_required": action_required,
        "error_presentation": describe_error(job.error),
        "as_of": as_of_ts,
    }


def workflow_readiness_summary(session, conf, workspace_id: str) -> dict[str, Any]:
    """Summarize readiness for the currently configured workflow without letting optional providers block creation."""
    from .spending import no_spend

    if no_spend():
        detail = "Use the Create page to draft ideas and rehearse English narration with an installed voice."
        return {
            "no_spend": True, "can_create_videos": False, "status_label": "Local drafting",
            "summary": detail, "blocking_issue": "Provider operations are paused by no-spend mode.",
            "checks": [{"key": "spending_policy", "label": "No-spend mode", "required": True,
                        "status": "blocked", "provider_label": "Server policy", "detail": detail,
                        "action_href": "/create"}],
        }
    ws = session.get(Workspace, workspace_id)
    settings = Settings.model_validate(ws.settings if ws else {})
    caps = capability_list(session, conf, workspace_id)
    by_id = {c["provider_id"]: c for c in caps}

    usable_statuses = {"ready", "untested"}
    stage1_pref = settings.model_preferences.stage1
    stage2_pref = settings.model_preferences.stage2

    if stage1_pref and stage1_pref.provider in by_id:
        s1_entry = by_id[stage1_pref.provider]
        s1_ok = s1_entry.get("status") in usable_statuses
        s1_label = s1_entry.get("label", stage1_pref.provider)
        s1_detail = s1_entry.get("reason") or ("Configured" if s1_ok else "Not connected")
    else:
        s1_candidates = [c for c in caps if c.get("stage") == "research" and c.get("status") in usable_statuses]
        s1_ok = len(s1_candidates) > 0
        s1_label = s1_candidates[0]["label"] if s1_candidates else "Research AI"
        s1_detail = f"{s1_label} available via automatic choice" if s1_ok else "Connect OpenAI, Anthropic, or Gemini in Connections."

    if stage2_pref and stage2_pref.provider in by_id:
        s2_entry = by_id[stage2_pref.provider]
        s2_ok = s2_entry.get("status") in usable_statuses
        s2_label = s2_entry.get("label", stage2_pref.provider)
        s2_detail = s2_entry.get("reason") or ("Configured" if s2_ok else "Not connected")
    else:
        s2_candidates = [c for c in caps if c.get("stage") == "production" and c.get("status") in usable_statuses]
        s2_ok = len(s2_candidates) > 0
        s2_label = s2_candidates[0]["label"] if s2_candidates else "Video creation engine"
        s2_detail = f"{s2_label} available via automatic choice" if s2_ok else "Connect a video coding provider in Connections."

    renderer = dynamic_renderer_status()
    render_ok = bool(renderer.get("ready"))

    speech_caps = [c for c in caps if c.get("stage") == "speech" and c.get("status") in usable_statuses]
    speech_ok = len(speech_caps) > 0

    accounts = list(session.scalars(select(Account).where(Account.workspace_id == workspace_id, Account.status == "ready")))
    pub_ok = len(accounts) > 0

    blocking = None
    if not s1_ok:
        blocking = "Connect a Research & Script AI provider in Connections."
    elif not s2_ok:
        blocking = "Connect a Video Creation Engine in Connections."
    elif not render_ok:
        blocking = "The video rendering runtime is currently unavailable."

    can_create = s1_ok and s2_ok and render_ok
    return {
        "no_spend": False, "can_create_videos": can_create,
        "status_label": "Ready to create videos" if can_create else "Setup needed before creating",
        "summary": (
            "Your selected research, video creation, and rendering pipeline is ready. Optional publishing channels can be connected anytime."
            if can_create
            else blocking
        ),
        "blocking_issue": blocking,
        "checks": [
            {
                "key": "research",
                "label": "Research AI",
                "required": True,
                "status": "ready" if s1_ok else "blocked",
                "provider_label": s1_label,
                "detail": s1_detail,
                "action_href": "/connections/ai",
            },
            {
                "key": "video_creation",
                "label": "Video creation",
                "required": True,
                "status": "ready" if s2_ok else "blocked",
                "provider_label": s2_label,
                "detail": s2_detail,
                "action_href": "/connections/ai",
            },
            {
                "key": "renderer",
                "label": "Video renderer",
                "required": True,
                "status": "ready" if render_ok else "blocked",
                "provider_label": "Isolated sandbox",
                "detail": "Ready for portrait and widescreen MP4 rendering." if render_ok else "Renderer runtime unavailable.",
                "action_href": "/settings",
            },
            {
                "key": "voice",
                "label": "Optional voice",
                "required": False,
                "status": "ready" if speech_ok else "optional",
                "provider_label": speech_caps[0]["label"] if speech_caps else "System voice",
                "detail": f"{len(speech_caps)} voice provider(s) available." if speech_caps else "Local fallback voice available.",
                "action_href": "/connections/ai",
            },
            {
                "key": "publishing",
                "label": "Optional publishing",
                "required": False,
                "status": "ready" if pub_ok else "optional",
                "provider_label": f"{len(accounts)} connected" if pub_ok else "Download MP4 ready",
                "detail": (
                    f"{len(accounts)} channel(s) connected for direct posting."
                    if pub_ok
                    else "Optional: download MP4s anytime or connect YouTube / Instagram later."
                ),
                "action_href": "/publishing",
            },
        ],
    }


def build_home_summary(session, conf, actor) -> dict[str, Any]:
    """Compute accurate full-workspace Home summary counts, active work, needs action, readiness, and role-safe spend."""
    status_counts = dict(
        session.execute(
            select(Job.status, func.count(Job.id))
            .where(Job.workspace_id == actor.workspace_id)
            .group_by(Job.status)
        ).all()
    )
    total = sum(status_counts.values())
    counts = {
        "creating": sum(status_counts.get(s, 0) for s in CREATING_STATUSES),
        "needs_review": sum(status_counts.get(s, 0) for s in NEEDS_REVIEW_STATUSES),
        "needs_attention": sum(status_counts.get(s, 0) for s in NEEDS_ATTENTION_STATUSES),
        "ready": sum(status_counts.get(s, 0) for s in READY_STATUSES),
        "published": sum(status_counts.get(s, 0) for s in PUBLISHED_STATUSES),
        "total": total,
    }

    active_rows = list(
        session.scalars(
            select(Job)
            .where(Job.workspace_id == actor.workspace_id, Job.status.in_(CREATING_STATUSES | {"cancellation_requested"}))
            .order_by(Job.updated_at.desc(), Job.id.desc())
            .limit(5)
        )
    )
    needs_action_rows = list(
        session.scalars(
            select(Job)
            .where(
                Job.workspace_id == actor.workspace_id,
                Job.status.in_(NEEDS_REVIEW_STATUSES | {"blocked_external", "failed", "approved"}),
            )
            .order_by(Job.updated_at.desc(), Job.id.desc())
            .limit(6)
        )
    )
    recent_rows = list(
        session.scalars(
            select(Job)
            .where(Job.workspace_id == actor.workspace_id)
            .order_by(Job.updated_at.desc(), Job.id.desc())
            .limit(6)
        )
    )
    recent_projects_rows = list(
        session.scalars(
            select(Project)
            .where(Project.workspace_id == actor.workspace_id, Project.is_draft.is_(False))
            .order_by(Project.updated_at.desc(), Project.created_at.desc(), Project.id.desc())
            .limit(4)
        )
    )

    # Batch enrich unique jobs once
    all_jobs_map: dict[str, Job] = {j.id: j for j in [*active_rows, *needs_action_rows, *recent_rows]}
    enriched = {item["id"]: item for item in job_summaries(session, list(all_jobs_map.values()))}

    autopilot_summary = None
    if any(r in {"admin", "producer"} for r in actor.roles):
        rules = list(session.scalars(select(Rule).where(Rule.workspace_id == actor.workspace_id)))
        active_rules = [r for r in rules if r.config.get("enabled")]
        autopilot_summary = {
            "total_rules": len(rules),
            "active_rules": len(active_rules),
            "last_run_at": max((r.last_run_at for r in rules if r.last_run_at), default=None),
        }

    spending_today = None
    if "admin" in actor.roles:
        today_prefix = utcnow().strftime("%Y-%m-%d")
        rows = session.execute(
            select(Usage.basis, func.sum(Usage.amount))
            .where(
                Usage.workspace_id == actor.workspace_id,
                Usage.created_at >= today_prefix,
                Usage.basis.in_(("provider_reported", "observed")),
                Usage.amount.is_not(None),
            )
            .group_by(Usage.basis)
        ).all()
        recorded = sum(float(amt or 0.0) for _, amt in rows)
        spending_today = {
            "amount_usd": round(recorded, 4),
            "currency": "USD",
            "basis": "provider_reported_and_observed",
            "timezone": "UTC",
            "date": today_prefix,
        }

    return {
        "counts": counts,
        "status_counts": status_counts,
        "active_work": [enriched[j.id] for j in active_rows],
        "needs_action": [enriched[j.id] for j in needs_action_rows],
        "recent_videos": [enriched[j.id] for j in recent_rows],
        "recent_projects": project_summaries(session, recent_projects_rows),
        "readiness": workflow_readiness_summary(session, conf, actor.workspace_id),
        "autopilot": autopilot_summary,
        "spending_today": spending_today,
        "as_of": now(),
    }
