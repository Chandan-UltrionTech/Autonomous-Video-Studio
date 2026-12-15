"""LangGraph Editing Graph wrapping editor_service, dependency closure, and immutable revisions."""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from ...db import EditSession, ProductionRun, TimelineRevision, db, uid
from ...editor_service import create_edit_plan, execute_edit_session, validate_edit_plan
from ...workflow import scoped
from ..checkpoint_manager import open_checkpointer
from ..contracts import EditingGraphState
from ..events import emit_graph_event
from ..services.artifact_store import compute_invalidation_closure, latest_artifacts_for_run


def _resolve_execution_route(strategy: str, planner_mode: str) -> str:
    if planner_mode == "model":
        return "model_planned"
    mapping = {
        "deterministic": "deterministic",
        "audio": "narration_regen",
        "source_code": "source_code_revision",
        "generative": "generative_replacement",
        "composite": "explicit_fallback",
    }
    return mapping.get(strategy, "explicit_fallback")


def build_editing_graph(conf, actor, checkpointer=None):
    """Build the LangGraph Editing workflow around editor_service and timeline revisions."""

    def parse_and_plan(state: EditingGraphState) -> dict[str, Any]:
        edit_row = create_edit_plan(
            conf,
            actor,
            state["base_revision_id"],
            instruction=state["instruction"],
            target_clip_id=state.get("target_clip_id"),
            replacement_asset_id=state.get("replacement_asset_id"),
            video_provider=state.get("video_provider"),
            video_model=state.get("video_model"),
            use_llm=bool(state.get("use_llm", False)),
        )
        planner_entry = next((e for e in edit_row.execution_log if e.startswith("Planner: ")), "Planner: basic")
        planner_mode = "model" if planner_entry.startswith("Planner: model ") else "basic"
        route = _resolve_execution_route(edit_row.strategy, planner_mode)

        affected_scenes = list(edit_row.edit_plan.get("affected_scene_ids") or [])
        invalidated: list[str] = list(edit_row.edit_plan.get("regeneration_scope") or [])

        if edit_row.job_id:
            with db(conf) as session:
                run = session.scalar(
                    select(ProductionRun)
                    .where(ProductionRun.workspace_id == actor.workspace_id, ProductionRun.job_id == edit_row.job_id)
                    .order_by(ProductionRun.created_at.desc())
                    .limit(1)
                )
            if run is not None and affected_scenes:
                arts = latest_artifacts_for_run(conf, actor.workspace_id, run.id)
                changed_ids = [a.id for a in arts if a.scene_id in affected_scenes]
                if changed_ids:
                    closure = compute_invalidation_closure(
                        conf,
                        workspace_id=actor.workspace_id,
                        production_run_id=run.id,
                        changed_artifact_ids=changed_ids,
                    )
                    invalidated.extend(closure["invalidated_artifact_ids"])

        return {
            "edit_session_id": edit_row.id,
            "strategy": edit_row.strategy,
            "execution_route": route,
            "affected_scene_ids": affected_scenes,
            "invalidated_nodes": sorted(set(invalidated)),
            "estimated_cost_usd": float(edit_row.estimated_cost_usd or 0.0),
            "status": edit_row.status,
        }

    def validate_and_authorize(state: EditingGraphState) -> dict[str, Any]:
        with db(conf) as session:
            rev = scoped(session, TimelineRevision, state["base_revision_id"], actor.workspace_id)
            edit_row = scoped(session, EditSession, state["edit_session_id"], actor.workspace_id)
            validate_edit_plan(rev.timeline_json, edit_row.edit_plan)
        return {"status": "validated"}

    def execute_edit(state: EditingGraphState) -> dict[str, Any]:
        edit_row, target_rev = execute_edit_session(
            conf,
            actor,
            state["edit_session_id"],
            expected_base_revision_id=state.get("expected_base_revision_id") or state["base_revision_id"],
            confirm_budget=bool(state.get("confirm_budget", False)),
        )
        if edit_row.job_id and target_rev:
            emit_graph_event(
                conf,
                job_id=edit_row.job_id,
                stage="editing",
                display_title="Editing revision rendered",
                summary=f"Created Timeline Revision v{target_rev.version_number} via {state.get('execution_route')} route.",
            )
        return {
            "target_revision_id": target_rev.id if target_rev else None,
            "status": edit_row.status,
        }

    graph = StateGraph(EditingGraphState)
    graph.add_node("parse_and_plan", parse_and_plan)
    graph.add_node("validate_and_authorize", validate_and_authorize)
    graph.add_node("execute_edit", execute_edit)
    graph.add_edge(START, "parse_and_plan")
    graph.add_edge("parse_and_plan", "validate_and_authorize")
    graph.add_conditional_edges("validate_and_authorize", lambda state: END if state.get("preview_only") else "execute_edit",
                                {END: END, "execute_edit": "execute_edit"})
    graph.add_edge("execute_edit", END)
    return graph.compile(checkpointer=checkpointer)


def run_editing_graph(
    conf,
    actor,
    *,
    revision_id: str,
    instruction: str,
    target_clip_id: str | None = None,
    replacement_asset_id: str | None = None,
    video_provider: str | None = None,
    video_model: str | None = None,
    use_llm: bool = False,
    confirm_budget: bool = False,
    preview_only: bool = False,
    expected_base_revision_id: str | None = None,
) -> dict[str, Any]:
    """Execute the LangGraph Editing workflow end-to-end for a timeline revision."""
    with db(conf) as session:
        rev = scoped(session, TimelineRevision, revision_id, actor.workspace_id)
        project_id = rev.project_id
        job_id = rev.job_id

    initial_state: EditingGraphState = {
        "workspace_id": actor.workspace_id,
        "project_id": project_id,
        "job_id": job_id,
        "base_revision_id": revision_id,
        "instruction": instruction,
        "target_clip_id": target_clip_id,
        "replacement_asset_id": replacement_asset_id,
        "video_provider": video_provider,
        "video_model": video_model,
        "use_llm": use_llm,
        "confirm_budget": confirm_budget,
        "preview_only": preview_only,
        "expected_base_revision_id": expected_base_revision_id or revision_id,
    }
    thread_id = f"edit:{actor.workspace_id}:{revision_id}:{uid()}"
    with open_checkpointer(conf) as saver:
        compiled = build_editing_graph(conf, actor, checkpointer=saver)
        final_state = compiled.invoke(initial_state, {"configurable": {"thread_id": thread_id}}, durability="sync")

    with db(conf) as session:
        edit_row = scoped(session, EditSession, final_state["edit_session_id"], actor.workspace_id)
        target_id = final_state.get("target_revision_id")
        target_rev = scoped(session, TimelineRevision, target_id, actor.workspace_id) if target_id else None
        return {
            "edit_session": edit_row,
            "target_revision": target_rev,
            "execution_route": final_state.get("execution_route"),
            "invalidated_nodes": final_state.get("invalidated_nodes", []),
        }
