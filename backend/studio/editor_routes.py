"""Authenticated routes for the AI Agent Video Editor."""

from fastapi import Request, Response
from pydantic import Field
from sqlalchemy import select

from .agents.graphs.editing import run_editing_graph
from .contracts import Error, Strict
from .db import EditSession, Project, TimelineRevision, db
from .editor_service import create_edit_plan, execute_edit_session
from .workflow import scoped


class PlanEditInput(Strict):
    instruction: str = Field(min_length=2, max_length=2000)
    target_clip_id: str | None = Field(default=None, max_length=64)
    replacement_asset_id: str | None = Field(default=None, min_length=36, max_length=36)
    video_provider: str | None = Field(default=None, max_length=40)
    video_model: str | None = Field(default=None, max_length=160)
    use_llm: bool = False


class ExecuteEditInput(Strict):
    expected_base_revision_id: str | None = Field(default=None, min_length=36, max_length=36)
    confirm_budget: bool = False


class GraphEditInput(Strict):
    instruction: str = Field(min_length=2, max_length=2000)
    target_clip_id: str | None = Field(default=None, max_length=64)
    replacement_asset_id: str | None = Field(default=None, min_length=36, max_length=36)
    video_provider: str | None = Field(default=None, max_length=40)
    video_model: str | None = Field(default=None, max_length=160)
    use_llm: bool = False
    confirm_budget: bool = False
    preview_only: bool = False
    expected_base_revision_id: str | None = Field(default=None, min_length=36, max_length=36)


def register_editor(app, conf, Actor):
    from .api import BASE, claims, data, fields

    def edit_data(row: EditSession) -> dict:
        planner = next((entry.removeprefix("Planner: ") for entry in row.execution_log if entry.startswith("Planner: ")), "")
        return fields(
            row,
            "id project_id job_id base_revision_id target_revision_id instruction "
            "strategy status estimated_cost_usd actual_cost_usd error created_at updated_at",
        ) | {
            "edit_plan": row.edit_plan,
            "execution_log": row.execution_log,
            "planner_mode": "basic" if planner == "basic" else "model" if planner.startswith("model ") else "unknown",
            "planner_model": planner.removeprefix("model ") if planner.startswith("model ") else None,
        }

    def execution_status(response: Response, edit: EditSession, target: TimelineRevision | None) -> None:
        if target is not None:
            return
        if edit.status == "failed":
            error = edit.error or {}
            code = error.get("code", "EDIT_FAILED")
            raise Error(code, error.get("message", "The edit could not be completed."), 409 if code == "TIMELINE_STALE" else 422)
        if edit.status == "executing":
            response.status_code = 202

    @app.get(f"{BASE}/projects/{{project_id}}/edits")
    def list_project_edits(request: Request, actor: Actor, project_id: str):
        with db(conf) as session:
            scoped(session, Project, project_id, actor.workspace_id)
            rows = session.scalars(
                select(EditSession)
                .where(EditSession.project_id == project_id, EditSession.workspace_id == actor.workspace_id)
                .order_by(EditSession.created_at.desc())
                .limit(50)
            )
            return data(request, [edit_data(row) for row in rows])

    @app.post(f"{BASE}/timelines/{{revision_id}}/edit/plan", status_code=201)
    def plan_edit_route(request: Request, actor: Actor, revision_id: str, body: PlanEditInput):
        claims(actor, "produce")
        row = create_edit_plan(
            conf,
            actor,
            revision_id,
            instruction=body.instruction,
            target_clip_id=body.target_clip_id,
            replacement_asset_id=body.replacement_asset_id,
            video_provider=body.video_provider,
            video_model=body.video_model,
            use_llm=body.use_llm,
        )
        return data(request, edit_data(row))

    @app.post(f"{BASE}/edit-sessions/{{edit_id}}/execute")
    def execute_edit_route(request: Request, response: Response, actor: Actor, edit_id: str, body: ExecuteEditInput):
        claims(actor, "produce")
        edit_row, target_rev = execute_edit_session(
            conf,
            actor,
            edit_id,
            expected_base_revision_id=body.expected_base_revision_id,
            confirm_budget=body.confirm_budget,
        )
        execution_status(response, edit_row, target_rev)
        return data(
            request,
            {
                "edit": edit_data(edit_row),
                "revision": {
                    "id": target_rev.id,
                    "version_number": target_rev.version_number,
                    "status": target_rev.status,
                    "sha256": target_rev.sha256,
                    "video_url": f"{BASE}/timelines/{target_rev.id}/video" if target_rev.status == "rendered" else None,
                    "captions_url": f"{BASE}/timelines/{target_rev.id}/captions" if target_rev.status == "rendered" else None,
                    "result_metadata": target_rev.result_metadata,
                } if target_rev else None,
            },
        )

    @app.post(f"{BASE}/timelines/{{revision_id}}/edit/graph", status_code=201)
    def graph_edit_route(request: Request, response: Response, actor: Actor, revision_id: str, body: GraphEditInput):
        claims(actor, "produce")
        result = run_editing_graph(
            conf,
            actor,
            revision_id=revision_id,
            instruction=body.instruction,
            target_clip_id=body.target_clip_id,
            replacement_asset_id=body.replacement_asset_id,
            video_provider=body.video_provider,
            video_model=body.video_model,
            use_llm=body.use_llm,
            confirm_budget=body.confirm_budget,
            expected_base_revision_id=body.expected_base_revision_id,
            preview_only=body.preview_only,
        )
        edit_row = result["edit_session"]
        target_rev = result["target_revision"]
        if not body.preview_only:
            execution_status(response, edit_row, target_rev)
        return data(
            request,
            {
                "execution_route": result["execution_route"],
                "invalidated_nodes": result["invalidated_nodes"],
                "edit": edit_data(edit_row),
                "revision": {
                    "id": target_rev.id,
                    "version_number": target_rev.version_number,
                    "status": target_rev.status,
                    "sha256": target_rev.sha256,
                    "video_url": f"{BASE}/timelines/{target_rev.id}/video" if target_rev.status == "rendered" else None,
                    "captions_url": f"{BASE}/timelines/{target_rev.id}/captions" if target_rev.status == "rendered" else None,
                    "result_metadata": target_rev.result_metadata,
                } if target_rev else None,
            },
        )
