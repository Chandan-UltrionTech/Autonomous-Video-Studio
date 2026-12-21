"""Authenticated API routes for LangGraph multi-agent orchestration, artifacts, and scene operations."""

from typing import Any

from fastapi import Request
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import select

from .agents.capabilities import provider_capabilities_index
from .agents.registry import SPECIALIST_CONTRACTS, list_registered_skills
from .agents.services.artifact_store import compute_invalidation_closure, load_creative_artifact
from .agents.services.run_manager import get_production_run_summary
from .contracts import CreativePlanReview, Error, Strict
from .db import Job, ProductionRun, SceneTask, Version, db, lock_workspace
from .finance import authorize_job_budget_change
from .storage import artifact_path, file_hash
from .workflow import audit, review_creative_plan, revoke_reviews, scoped, transition


class ConceptChoice(Strict):
    concept_id: str = Field(min_length=1, max_length=64)
    choices_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class RegenerateSceneInput(Strict):
    reason: str = Field(default="Targeted scene regeneration requested", max_length=1000)
    expected_base_version_id: str | None = Field(default=None, max_length=36)


def register_agents(app, conf, Actor):
    from .api import BASE, claims, data, job_data

    @app.get(f"{BASE}/compound-assets")
    def compound_assets(request: Request, actor: Actor):
        from .production_assets.library import search

        with db(conf) as session:
            return data(request, search(session, workspace_id=actor.workspace_id, limit=100))

    @app.post(f"{BASE}/videos/{{identifier}}/concept-choice")
    def choose_concept(request: Request, actor: Actor, identifier: str, body: ConceptChoice):
        from .db import lock_row
        from .workflow import PLAN_REVIEW

        claims(actor, "produce")
        with db(conf, write=True) as session:
            scoped(session, Job, identifier, actor.workspace_id)
            job = lock_row(session, Job, identifier)
            cp = job.applied.get("cp2") or {}
            if (job.status != PLAN_REVIEW or cp.get("concept_choice") or cp.get("selected_concept")
                    or body.choices_sha256 != cp.get("choices_sha256") or body.concept_id not in cp.get("feasible_ids", [])):
                raise Error("CONCEPT_STALE", "Refresh the pending concept choices.", 409)
            job.applied = job.applied | {"cp2": cp | {"concept_choice": body.concept_id}}
            transition(session, job, "scripting", "Concept selected.", actor_id=actor.id)
            audit(session, actor.workspace_id, actor.id, "concept.selected", job.id, concept_id=body.concept_id)
            return data(request, {"concept_id": body.concept_id})

    @app.get(f"{BASE}/agents/capabilities")
    def agent_capabilities(request: Request, actor: Actor):
        claims(actor, "produce")
        return data(
            request,
            {
                "specialists": [c.model_dump(mode="json") for c in SPECIALIST_CONTRACTS.values()],
                "skills": list_registered_skills(),
                "providers": provider_capabilities_index(),
            },
        )

    @app.get(f"{BASE}/videos/{{identifier}}/production-run")
    def production_run_detail(request: Request, actor: Actor, identifier: str):
        with db(conf) as session:
            scoped(session, Job, identifier, actor.workspace_id)
        summary = get_production_run_summary(conf, actor.workspace_id, identifier)
        return data(request, summary)

    @app.get(f"{BASE}/videos/{{identifier}}/creative-artifacts/{{artifact_id}}")
    def creative_artifact_detail(request: Request, actor: Actor, identifier: str, artifact_id: str):
        with db(conf) as session:
            scoped(session, Job, identifier, actor.workspace_id)
        art = load_creative_artifact(conf, actor.workspace_id, artifact_id)
        if art is None or art.job_id != identifier:
            raise Error("NOT_FOUND", "Creative artifact not found in this job.", 404)
        return data(
            request,
            {
                "id": art.id,
                "artifact_type": art.artifact_type,
                "schema_version": art.schema_version,
                "version_number": art.version_number,
                "scene_id": art.scene_id,
                "content_hash": art.content_hash,
                "producer_agent": art.producer_agent,
                "parent_artifact_id": art.parent_artifact_id,
                "payload": art.payload,
                "created_at": art.created_at,
            },
        )

    @app.get(f"{BASE}/videos/{{identifier}}/creative-artifacts/{{artifact_id}}/preview")
    def studio_preview(request: Request, actor: Actor, identifier: str, artifact_id: str):
        with db(conf) as session:
            scoped(session, Job, identifier, actor.workspace_id)
        art = load_creative_artifact(conf, actor.workspace_id, artifact_id)
        if not art or art.job_id != identifier or art.artifact_type != "production_preview" or not art.storage_key:
            raise Error("NOT_FOUND", "Production preview not found.", 404)
        path = artifact_path(conf, art.storage_key)
        if not path.is_file() or file_hash(path) != art.payload.get("video_sha256"):
            raise Error("ARTIFACT_INVALID", "The saved preview failed its integrity check.", 409)
        return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private, no-store"})

    @app.post(f"{BASE}/videos/{{identifier}}/production-run/resume")
    def resume_production_run(request: Request, actor: Actor, identifier: str, body: CreativePlanReview):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            job = scoped(session, Job, identifier, actor.workspace_id)
            if (job.applied.get("execution") or {}).get("workflow_engine") != "langgraph_v1":
                raise Error("UNSUPPORTED_CAPABILITY", "This job uses the legacy pipeline and has no LangGraph run.", 422)
            job = review_creative_plan(session, job, actor, body)
        summary = get_production_run_summary(conf, actor.workspace_id, identifier)
        return data(request, {"job": job_data(job), "production_run": summary["run"] if summary else None})

    @app.post(f"{BASE}/videos/{{identifier}}/scenes/{{scene_id}}/regenerate", status_code=202)
    def regenerate_scene(request: Request, actor: Actor, identifier: str, scene_id: str, body: RegenerateSceneInput):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            lock_workspace(session, actor.workspace_id)
            job = scoped(session, Job, identifier, actor.workspace_id)
            if job.status not in {"awaiting_review", "approved", "rejected"}:
                raise Error("REVISION_UNAVAILABLE", "Wait for the current production to finish before revising a scene.")
            if body.expected_base_version_id and body.expected_base_version_id != job.active_version_id:
                raise Error("VERSION_STALE", "The current video changed. Review it before regenerating a scene.")
            scene_ids = {s["id"] for s in (job.spec or {}).get("scenes", [])}
            if scene_id not in scene_ids:
                raise Error("SCENE_NOT_FOUND", f"Scene '{scene_id}' not found in job VideoSpec.", 404)
            run = session.scalar(
                select(ProductionRun)
                .where(ProductionRun.workspace_id == actor.workspace_id, ProductionRun.job_id == job.id)
                .order_by(ProductionRun.created_at.desc())
                .limit(1)
            )
            if run is None:
                raise Error("NOT_FOUND", "No multi-agent production run exists for this job.", 404)
            base = session.get(Version, job.active_version_id)
            if base is None or base.provenance.get("production_run_id") != run.id:
                raise Error("UNSUPPORTED_CAPABILITY", "Use the timeline editor to revise this edited video version.", 422)
            tasks = list(
                session.scalars(
                    select(SceneTask).where(
                        SceneTask.production_run_id == run.id,
                        SceneTask.scene_id == scene_id,
                    )
                )
            )
            art_ids = [t.output_artifact_id for t in tasks if t.output_artifact_id]
            if not tasks or run.status != "completed":
                raise Error("UNSUPPORTED_CAPABILITY", "This version has no completed scene production tasks.", 422)
            closure: dict[str, Any] = {"invalidated_artifact_ids": art_ids, "affected_scene_ids": [scene_id]}
            if art_ids:
                closure = compute_invalidation_closure(
                    conf,
                    workspace_id=actor.workspace_id,
                    production_run_id=run.id,
                    changed_artifact_ids=art_ids,
                )
            revoke_reviews(session, job)
            authorize_job_budget_change(session, job, actor_id=actor.id, reason="scene_regeneration")
            job.revision = {"scene_ids": [scene_id], "comments": body.reason,
                            "version_id": job.active_version_id, "base_production_run_id": run.id}
            transition(session, job, "revision_requested", f"Selective regeneration queued for scene {scene_id}.")
            audit(session, actor.workspace_id, actor.id, "scene.regenerate_requested", f"{job.id}:{scene_id}")
        return data(request, {"job_id": identifier, "scene_id": scene_id, "invalidation": closure})
