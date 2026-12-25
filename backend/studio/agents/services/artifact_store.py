"""Versioned CreativeArtifact persistence and dependency-aware selective invalidation."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select

from ...contracts import digest
from ...db import ArtifactDependency, CreativeArtifact, ProductionRun, db, lock_row, uid
from ..contracts import AgentRoleId


def checkpoint_program_plan(conf, runtime, payload: dict[str, Any]) -> str:
    """Fence retries and preserve an immutable chain of program revisions."""
    content_hash = digest(payload)
    with db(conf, write=True) as session:
        job = runtime.require_active_job(session, fence=True)
        run = lock_row(session, ProductionRun, runtime.production_run_id)
        if (not run or run.workspace_id != job.workspace_id or run.job_id != job.id
                or run.project_id != job.project_id or payload.get("program_id") != job.id):
            raise ValueError("Program does not belong to the active production run.")
        previous = session.scalar(
            select(CreativeArtifact).where(
                CreativeArtifact.production_run_id == run.id,
                CreativeArtifact.artifact_type == "program_plan",
                CreativeArtifact.scene_key == "_global",
            ).order_by(CreativeArtifact.version_number.desc()).limit(1)
        )
        if previous and previous.content_hash == content_hash:
            return previous.id
        row = CreativeArtifact(
            id=uid(), workspace_id=job.workspace_id, project_id=job.project_id, job_id=job.id,
            production_run_id=run.id, artifact_type="program_plan", scene_key="_global",
            schema_version="1.0.0", version_number=previous.version_number + 1 if previous else 1,
            parent_artifact_id=previous.id if previous else None, content_hash=content_hash,
            payload=payload, producer_agent="video_coder",
        )
        session.add(row)
        session.flush()
        return row.id


def save_creative_artifact(
    conf,
    *,
    workspace_id: str,
    project_id: str | None,
    job_id: str | None,
    production_run_id: str,
    agent_run_id: str | None,
    artifact_type: str,
    payload: dict[str, Any],
    producer_agent: AgentRoleId | str,
    scene_id: str | None = None,
    parent_artifact_id: str | None = None,
    upstream_dependencies: list[tuple[str, str]] | None = None,
    storage_key: str | None = None,
    schema_version: str = "1.0.0",
) -> CreativeArtifact:
    """Persist an immutable versioned CreativeArtifact and link upstream ArtifactDependency edges."""
    scene_key = scene_id or "_global"
    content_hash = digest(payload)
    with db(conf, write=True) as session:
        lock_row(session, ProductionRun, production_run_id)
        latest_ver = session.scalar(
            select(func.coalesce(func.max(CreativeArtifact.version_number), 0)).where(
                CreativeArtifact.production_run_id == production_run_id,
                CreativeArtifact.artifact_type == artifact_type,
                CreativeArtifact.scene_key == scene_key,
            )
        )
        row = CreativeArtifact(
            id=uid(),
            workspace_id=workspace_id,
            project_id=project_id,
            job_id=job_id,
            production_run_id=production_run_id,
            agent_run_id=agent_run_id,
            scene_id=scene_id,
            scene_key=scene_key,
            artifact_type=artifact_type,
            schema_version=schema_version,
            version_number=int(latest_ver or 0) + 1,
            content_hash=content_hash,
            storage_key=storage_key,
            payload=payload,
            producer_agent=str(producer_agent),
            parent_artifact_id=parent_artifact_id,
        )
        session.add(row)
        session.flush()
        for upstream_id, dep_kind in upstream_dependencies or []:
            if not upstream_id:
                continue
            session.add(
                ArtifactDependency(
                    id=uid(),
                    workspace_id=workspace_id,
                    production_run_id=production_run_id,
                    upstream_artifact_id=upstream_id,
                    consumer_artifact_id=row.id,
                    consumer_scene_id=scene_id,
                    dependency_kind=dep_kind,
                )
            )
        return row


def load_creative_artifact(conf, workspace_id: str, artifact_id: str) -> CreativeArtifact | None:
    with db(conf) as session:
        row = session.get(CreativeArtifact, artifact_id)
        if row is None or row.workspace_id != workspace_id:
            return None
        return row


def latest_artifacts_for_run(conf, workspace_id: str, production_run_id: str) -> list[CreativeArtifact]:
    with db(conf) as session:
        rows = list(
            session.scalars(
                select(CreativeArtifact)
                .where(
                    CreativeArtifact.workspace_id == workspace_id,
                    CreativeArtifact.production_run_id == production_run_id,
                )
                .order_by(CreativeArtifact.created_at, CreativeArtifact.version_number)
            )
        )
        return rows


def compute_invalidation_closure(
    conf,
    *,
    workspace_id: str,
    production_run_id: str,
    changed_artifact_ids: list[str],
) -> dict[str, Any]:
    """Traverse ArtifactDependency graph to determine affected artifacts and scenes."""
    with db(conf) as session:
        edges = list(
            session.scalars(
                select(ArtifactDependency).where(
                    ArtifactDependency.workspace_id == workspace_id,
                    ArtifactDependency.production_run_id == production_run_id,
                )
            )
        )
        artifacts = {
            row.id: row
            for row in session.scalars(
                select(CreativeArtifact).where(
                    CreativeArtifact.workspace_id == workspace_id,
                    CreativeArtifact.production_run_id == production_run_id,
                )
            )
        }

    adj: dict[str, list[ArtifactDependency]] = {}
    for edge in edges:
        adj.setdefault(edge.upstream_artifact_id, []).append(edge)

    visited: set[str] = set(changed_artifact_ids)
    queue = list(changed_artifact_ids)
    affected_scenes: set[str] = set()
    dependency_kinds: set[str] = set()
    while queue:
        curr = queue.pop(0)
        art = artifacts.get(curr)
        if art and art.scene_id:
            affected_scenes.add(art.scene_id)
        for edge in adj.get(curr, []):
            dependency_kinds.add(edge.dependency_kind)
            if edge.consumer_scene_id:
                affected_scenes.add(edge.consumer_scene_id)
            if edge.consumer_artifact_id not in visited:
                visited.add(edge.consumer_artifact_id)
                queue.append(edge.consumer_artifact_id)

    return {
        "invalidated_artifact_ids": sorted(visited),
        "affected_scene_ids": sorted(affected_scenes),
        "dependency_kinds": sorted(dependency_kinds),
    }
