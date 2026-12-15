"""Semantic JobEvent projector for LangGraph runs (feeds existing SSE & notifications)."""

from __future__ import annotations

from typing import Any

from ..db import Job, ProductionRun, db, now
from ..workflow import job_event


def emit_graph_event(
    conf,
    *,
    job_id: str,
    production_run_id: str | None = None,
    agent_run_id: str | None = None,
    scene_id: str | None = None,
    stage: str | None = None,
    display_title: str,
    summary: str,
    action_required: bool = False,
    notification_kind: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Record a human-readable semantic JobEvent without leaking raw graph state or credentials."""
    with db(conf, write=True) as session:
        job = session.get(Job, job_id)
        if job is None:
            return
        details: dict[str, Any] = {
            "display_title": display_title,
            "summary": summary,
            "action_required": action_required,
        }
        if production_run_id:
            details["production_run_id"] = production_run_id
        if agent_run_id:
            details["agent_run_id"] = agent_run_id
        if scene_id:
            details["scene_id"] = scene_id
        if stage:
            details["stage"] = stage
        if notification_kind:
            details["notification_kind"] = notification_kind
        if extra:
            details.update(extra)
        job_event(session, job, summary[:240], **details)
        if production_run_id:
            run = session.get(ProductionRun, production_run_id)
            if run is not None:
                run.updated_at = now()
