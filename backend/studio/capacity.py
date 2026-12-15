"""Resource capacity leases, stale lease reclamation, and Operations capacity telemetry."""

from __future__ import annotations

import os
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select

from .contracts import Settings, utcnow
from .db import (
    Job,
    OutboxMessage,
    ProviderOperation,
    Publication,
    ResourceLease,
    SceneTask,
    Workspace,
    now,
    uid,
)
from .media.sandbox_runner import dynamic_renderer_status
from .workflow import ACTIVE, PLAN_REVIEW, SENDING

GLOBAL_MAX_CONCURRENT_JOBS = max(4, int(os.getenv("STUDIO_GLOBAL_MAX_CONCURRENT_JOBS", "16")))
GLOBAL_MAX_RENDER_WORKERS = max(2, int(os.getenv("STUDIO_GLOBAL_MAX_RENDER_WORKERS", "6")))
GLOBAL_MAX_PROVIDER_SESSIONS = max(4, int(os.getenv("STUDIO_GLOBAL_MAX_PROVIDER_SESSIONS", "12")))


def _later(seconds: int) -> str:
    return (utcnow() + timedelta(seconds=seconds)).isoformat()


def acquire_resource_lease(
    session,
    *,
    workspace_id: str | None,
    resource_kind: str,
    resource_key: str,
    holder_id: str,
    ttl_seconds: int = 120,
    metadata: dict[str, Any] | None = None,
) -> ResourceLease | None:
    """Acquire or take over an expired resource lease atomically inside the caller's transaction."""
    current_ts = now()
    existing = session.scalar(
        select(ResourceLease).where(
            ResourceLease.resource_kind == resource_kind,
            ResourceLease.resource_key == resource_key,
        )
    )
    if existing is not None:
        if existing.lease_until > current_ts and existing.holder_id != holder_id:
            return None
        existing.holder_id = holder_id
        existing.lease_until = _later(ttl_seconds)
        existing.heartbeat_at = current_ts
        if metadata is not None:
            existing.metadata_json = metadata
        session.flush()
        return existing

    row = ResourceLease(
        id=uid(),
        workspace_id=workspace_id,
        resource_kind=resource_kind,
        resource_key=resource_key,
        holder_id=holder_id,
        lease_until=_later(ttl_seconds),
        heartbeat_at=current_ts,
        metadata_json=metadata or {},
        created_at=current_ts,
    )
    session.add(row)
    session.flush()
    return row


def heartbeat_resource_lease(session, *, resource_kind: str, resource_key: str, holder_id: str, ttl_seconds: int = 120) -> bool:
    row = session.scalar(
        select(ResourceLease).where(
            ResourceLease.resource_kind == resource_kind,
            ResourceLease.resource_key == resource_key,
            ResourceLease.holder_id == holder_id,
        )
    )
    if row is None:
        return False
    row.lease_until = _later(ttl_seconds)
    row.heartbeat_at = now()
    return True


def release_resource_lease(session, *, resource_kind: str, resource_key: str, holder_id: str | None = None) -> int:
    stmt = delete(ResourceLease).where(
        ResourceLease.resource_kind == resource_kind,
        ResourceLease.resource_key == resource_key,
    )
    if holder_id is not None:
        stmt = stmt.where(ResourceLease.holder_id == holder_id)
    return int(session.execute(stmt).rowcount or 0)


def reclaim_stale_leases(session) -> dict[str, int]:
    """Reclaim expired ResourceLease rows and orphaned Job / Publication / OutboxMessage leases."""
    current_ts = now()
    deleted_leases = int(
        session.execute(delete(ResourceLease).where(ResourceLease.lease_until <= current_ts)).rowcount or 0
    )
    reclaimed_jobs = 0
    for job in session.scalars(select(Job).where(Job.lease_until.is_not(None), Job.lease_until <= current_ts)):
        job.lease_owner = None
        job.lease_until = None
        reclaimed_jobs += 1

    reclaimed_pubs = 0
    for pub in session.scalars(
        select(Publication).where(Publication.lease_until.is_not(None), Publication.lease_until <= current_ts)
    ):
        pub.lease_owner = None
        pub.lease_until = None
        reclaimed_pubs += 1

    reclaimed_outbox = 0
    for msg in session.scalars(
        select(OutboxMessage).where(OutboxMessage.lease_until.is_not(None), OutboxMessage.lease_until <= current_ts)
    ):
        msg.lease_owner = None
        msg.lease_until = None
        reclaimed_outbox += 1

    return {
        "deleted_resource_leases": deleted_leases,
        "reclaimed_jobs": reclaimed_jobs,
        "reclaimed_publications": reclaimed_pubs,
        "reclaimed_outbox_messages": reclaimed_outbox,
    }


def capacity_snapshot(session, workspace_id: str) -> dict[str, Any]:
    current_ts = now()
    ws = session.get(Workspace, workspace_id)
    settings = Settings.model_validate(ws.settings if ws else {})

    active_ws_jobs = int(
        session.scalar(
            select(func.count(Job.id)).where(
                Job.workspace_id == workspace_id,
                Job.lease_until > current_ts,
                Job.status.in_(ACTIVE),
            )
        )
        or 0
    )
    queued_ws_jobs = list(
        session.scalars(
            select(Job)
            .where(
                Job.workspace_id == workspace_id,
                Job.status.in_(ACTIVE | {PLAN_REVIEW}),
            )
            .order_by(Job.priority.desc(), Job.created_at)
            .limit(50)
        )
    )
    global_active = int(
        session.scalar(
            select(func.count(Job.id)).where(Job.lease_until > current_ts, Job.status.in_(ACTIVE))
        )
        or 0
    )
    active_scenes = int(
        session.scalar(
            select(func.count(SceneTask.id)).where(
                SceneTask.workspace_id == workspace_id,
                SceneTask.status == "running",
            )
        )
        or 0
    )
    active_renders = int(
        session.scalar(
            select(func.count(ResourceLease.id)).where(
                ResourceLease.resource_kind == "render",
                ResourceLease.lease_until > current_ts,
            )
        )
        or 0
    )
    provider_ops = list(
        session.execute(
            select(ProviderOperation.provider_id, func.count(ProviderOperation.id))
            .where(
                ProviderOperation.workspace_id == workspace_id,
                ProviderOperation.state.in_({"dispatching", "submitted", "running", "queued_externally"}),
            )
            .group_by(ProviderOperation.provider_id)
        )
    )
    pending_pub = int(
        session.scalar(
            select(func.count(Publication.id)).where(
                Publication.workspace_id == workspace_id,
                Publication.status.in_(SENDING | {"queued", "scheduled"}),
            )
        )
        or 0
    )
    pending_outbox = int(
        session.scalar(
            select(func.count(OutboxMessage.id)).where(
                OutboxMessage.workspace_id == workspace_id,
                OutboxMessage.status.in_({"pending", "dispatching"}),
            )
        )
        or 0
    )
    exposure_usd = round(
        sum(float(j.reserved or 0.0) for j in queued_ws_jobs),
        4,
    )

    queue_items = []
    q_pos = 0
    for j in queued_ws_jobs:
        is_leased = bool(j.lease_until and j.lease_until > current_ts)
        if not is_leased and j.status == "queued":
            q_pos += 1
        queue_items.append(
            {
                "job_id": j.id,
                "topic": j.topic or "Untitled video",
                "status": j.status,
                "leased": is_leased,
                "queue_position": None if is_leased else (q_pos if j.status == "queued" else None),
                "priority": j.priority,
                "reserved_usd": round(float(j.reserved or 0.0), 4),
                "created_at": j.created_at,
            }
        )

    renderer = dynamic_renderer_status()
    return {
        "workspace_max_concurrent_jobs": settings.max_concurrent_jobs,
        "workspace_paused": settings.paused,
        "workspace_active_jobs": active_ws_jobs,
        "workspace_queued_jobs": sum(1 for j in queued_ws_jobs if j.status == "queued" and not (j.lease_until and j.lease_until > current_ts)),
        "workspace_in_flight_jobs": len(queued_ws_jobs),
        "global_active_jobs": global_active,
        "global_max_jobs": GLOBAL_MAX_CONCURRENT_JOBS,
        "active_scene_tasks": active_scenes,
        "max_scene_parallel_per_job": 3,
        "active_render_leases": active_renders,
        "max_render_concurrency": GLOBAL_MAX_RENDER_WORKERS,
        "provider_active_sessions": {pid: int(cnt) for pid, cnt in provider_ops},
        "global_max_provider_sessions": GLOBAL_MAX_PROVIDER_SESSIONS,
        "pending_publications": pending_pub,
        "pending_outbox_messages": pending_outbox,
        "in_flight_budget_exposure_usd": exposure_usd,
        "host_cpu_count": os.cpu_count() or 1,
        "renderer": renderer,
        "queue": queue_items,
    }
