"""ProductionRun lifecycle management, status projection, and summary queries."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select

from ...db import AgentRun, CreativeArtifact, Job, ProductionRun, SceneTask, db, lock_row, now, uid
from ...skills_registry import skill_provenance
from ..checkpoint_manager import deterministic_thread_id
from ..contracts import CP2_GRAPH_VERSION, GRAPH_VERSION, REGISTERED_GRAPH_VERSION


def ensure_production_run(
    conf,
    *,
    job: Job,
    graph_name: str = "creative_production",
    workflow_engine: str = "langgraph_v1",
    feature_flags: dict[str, Any] | None = None,
    model_policy: dict[str, Any] | None = None,
    reuse_failed: bool = True,
) -> ProductionRun:
    """Create or resume the active ProductionRun for a Job using a deterministic thread_id."""
    resumable_statuses = ("queued", "running", "interrupted", "failed") if reuse_failed else ("queued", "running", "interrupted")
    with db(conf, write=True) as session:
        lock_row(session, Job, job.id)
        existing = session.scalar(
            select(ProductionRun)
            .where(
                ProductionRun.workspace_id == job.workspace_id,
                ProductionRun.job_id == job.id,
            )
            .order_by(ProductionRun.created_at.desc())
            .limit(1)
        )
        if existing is not None and existing.status in resumable_statuses:
            if existing.status == "failed":
                existing.status = "running"
                existing.error = None
                existing.updated_at = now()
            return existing

        count = session.scalar(
            select(func.count(ProductionRun.id)).where(
                ProductionRun.workspace_id == job.workspace_id,
                ProductionRun.job_id == job.id,
            )
        )
        run_number = int(count or 0) + 1
        thread_id = deterministic_thread_id(job.workspace_id, job.id, run_number)
        applied = job.applied or {}
        row = ProductionRun(
            id=uid(),
            workspace_id=job.workspace_id,
            project_id=job.project_id,
            job_id=job.id,
            graph_name=graph_name,
            graph_version=(CP2_GRAPH_VERSION if (feature_flags or {}).get("graph_version") == CP2_GRAPH_VERSION
                           else REGISTERED_GRAPH_VERSION if applied.get("storyboard_wire_version") == "2.0" else GRAPH_VERSION),
            workflow_engine=workflow_engine,
            thread_id=thread_id,
            status="running",
            current_node="intake",
            feature_flags=feature_flags or {},
            model_policy=model_policy or {},
            budget_snapshot={
                "reserved_usd": float(job.reserved or 0.0),
                "research_reserved_usd": float(applied.get("research_reserved") or 0.0),
                "managed_reserved_cents": int(applied.get("managed_reserved_cents") or 0),
            },
            checkpoint_meta={
                "run_number": run_number,
                "quote": applied.get("quote"),
                "output_plan_id": applied.get("output_plan_id"),
                "skills_manifest": skill_provenance(applied["skills_manifest"]) if applied.get("skills_manifest") else None,
            },
        )
        session.add(row)
        session.flush()
        return row


def update_production_run(
    conf,
    production_run_id: str,
    *,
    status: str | None = None,
    current_node: str | None = None,
    error: dict[str, Any] | None = None,
    checkpoint_meta: dict[str, Any] | None = None,
) -> None:
    with db(conf, write=True) as session:
        row = session.get(ProductionRun, production_run_id)
        if row is None:
            return
        if status is not None:
            row.status = status
        if current_node is not None:
            row.current_node = current_node
        if error is not None:
            row.error = error
        if checkpoint_meta is not None:
            row.checkpoint_meta = row.checkpoint_meta | checkpoint_meta
        row.updated_at = now()


def get_production_run_summary(conf, workspace_id: str, job_id: str) -> dict[str, Any] | None:
    """Return full serialized ProductionRun, AgentRuns, CreativeArtifacts, and SceneTasks for a job."""
    with db(conf) as session:
        run = session.scalar(
            select(ProductionRun)
            .where(ProductionRun.workspace_id == workspace_id, ProductionRun.job_id == job_id)
            .order_by(ProductionRun.created_at.desc())
            .limit(1)
        )
        if run is None:
            return None
        agent_runs = list(
            session.scalars(
                select(AgentRun)
                .where(AgentRun.production_run_id == run.id, AgentRun.workspace_id == workspace_id)
                .order_by(AgentRun.created_at, AgentRun.attempt)
            )
        )
        artifacts = list(
            session.scalars(
                select(CreativeArtifact)
                .where(CreativeArtifact.production_run_id == run.id, CreativeArtifact.workspace_id == workspace_id)
                .order_by(CreativeArtifact.created_at, CreativeArtifact.version_number)
            )
        )
        scenes = list(
            session.scalars(
                select(SceneTask)
                .where(SceneTask.production_run_id == run.id, SceneTask.workspace_id == workspace_id)
                .order_by(SceneTask.created_at, SceneTask.scene_id)
            )
        )
        return {
            "run": {
                "id": run.id,
                "job_id": run.job_id,
                "project_id": run.project_id,
                "graph_name": run.graph_name,
                "graph_version": run.graph_version,
                "workflow_engine": run.workflow_engine,
                "thread_id": run.thread_id,
                "status": run.status,
                "current_node": run.current_node,
                "feature_flags": run.feature_flags,
                "model_policy": run.model_policy,
                "budget_snapshot": run.budget_snapshot,
                "checkpoint_meta": run.checkpoint_meta,
                "error": run.error,
                "created_at": run.created_at,
                "updated_at": run.updated_at,
            },
            "agent_runs": [
                {
                    "id": ar.id,
                    "agent_id": ar.agent_id,
                    "agent_version": ar.agent_version,
                    "scene_id": ar.scene_id,
                    "node_name": ar.node_name,
                    "status": ar.status,
                    "attempt": ar.attempt,
                    "provider": ar.provider,
                    "model": ar.model,
                    "reasoning_effort": ar.reasoning_effort,
                    "skill_versions": ar.skill_versions,
                    **({"context_manifest": ar.input_hashes["context_manifest"]}
                       if (ar.input_hashes or {}).get("context_manifest") else {}),
                    "output_artifact_ids": ar.output_artifact_ids,
                    "tool_calls": ar.tool_calls,
                    "usage": ar.usage,
                    "estimated_cost_usd": ar.estimated_cost_usd,
                    "actual_cost_usd": ar.actual_cost_usd,
                    "latency_ms": ar.latency_ms,
                    "error": ar.error,
                    "created_at": ar.created_at,
                    "updated_at": ar.updated_at,
                }
                for ar in agent_runs
            ],
            "creative_artifacts": [
                {
                    "id": ca.id,
                    "artifact_type": ca.artifact_type,
                    "schema_version": ca.schema_version,
                    "version_number": ca.version_number,
                    "scene_id": ca.scene_id,
                    "content_hash": ca.content_hash,
                    "producer_agent": ca.producer_agent,
                    "parent_artifact_id": ca.parent_artifact_id,
                    "payload": ca.payload,
                    "created_at": ca.created_at,
                }
                for ca in artifacts
            ],
            "scene_tasks": [
                {
                    "id": st.id,
                    "scene_id": st.scene_id,
                    "stage": st.stage,
                    "task_key": st.task_key,
                    "dependency_fingerprint": st.dependency_fingerprint,
                    "status": st.status,
                    "attempts": st.attempts,
                    "output_artifact_id": st.output_artifact_id,
                    "render_sha256": st.render_sha256,
                    "error": st.error,
                    "created_at": st.created_at,
                    "updated_at": st.updated_at,
                }
                for st in scenes
            ],
        }
