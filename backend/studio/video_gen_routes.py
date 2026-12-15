"""Authenticated routes for direct AI video generation operations."""

from fastapi import Header, Request
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import select

from .contracts import Error, Strict
from .db import Project, ProviderOperation, db
from .storage import artifact_path
from .video_gen_service import (
    advance_video_operation,
    authorize_video_operation,
    cancel_video_operation,
    create_video_operation,
    scoped_video_operation,
    video_gen_capability_list,
)
from .workflow import scoped


class VideoOperationInput(Strict):
    project_id: str | None = Field(default=None, min_length=36, max_length=36)
    job_id: str | None = Field(default=None, min_length=36, max_length=36)
    provider_id: str = Field(min_length=1, max_length=40)
    model_id: str = Field(min_length=1, max_length=160)
    operation_type: str = Field(default="text_to_video", min_length=1, max_length=40)
    prompt: str = Field(min_length=1, max_length=4000)
    duration_seconds: int = Field(default=6, ge=2, le=30)
    aspect_ratio: str = Field(default="9:16", min_length=3, max_length=10)
    resolution: str = Field(default="720p", min_length=2, max_length=12)
    reference_asset_ids: list[str] = Field(default_factory=list, max_length=4)
    previous_operation_id: str | None = Field(default=None, min_length=36, max_length=36)
    confirm_budget: bool = False


def register_video_gen(app, conf, Actor):
    from .api import BASE, claims, data, fields, key_required

    def op_data(row: ProviderOperation) -> dict:
        return fields(
            row,
            "id project_id job_id domain provider_id model_id operation_type attempt_ref "
            "remote_operation_id state output_asset_id estimated_cost_usd observed_cost_usd "
            "cost_basis error created_at updated_at",
        ) | {
            "request_snapshot": row.request_snapshot,
            "result_metadata": row.result_metadata,
            "media_url": f"{BASE}/video-generation/operations/{row.id}/media" if row.state == "artifact_ready" else None,
        }

    @app.get(f"{BASE}/video-generation/providers")
    def list_video_gen_providers(request: Request, actor: Actor):
        with db(conf) as session:
            return data(request, video_gen_capability_list(session, conf, actor.workspace_id))

    @app.get(f"{BASE}/video-generation/operations")
    def list_video_gen_operations(request: Request, actor: Actor, project_id: str | None = None):
        with db(conf) as session:
            query = select(ProviderOperation).where(
                ProviderOperation.workspace_id == actor.workspace_id,
                ProviderOperation.domain == "video_generation",
            )
            if project_id:
                scoped(session, Project, project_id, actor.workspace_id)
                query = query.where(ProviderOperation.project_id == project_id)
            rows = session.scalars(query.order_by(ProviderOperation.created_at.desc()).limit(60))
            return data(request, [op_data(row) for row in rows])

    @app.post(f"{BASE}/video-generation/operations", status_code=202)
    def submit_video_gen_operation(
        request: Request,
        actor: Actor,
        body: VideoOperationInput,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "produce")
        key = key_required(idempotency_key)
        op = create_video_operation(
            conf,
            actor,
            project_id=body.project_id,
            job_id=body.job_id,
            provider_id=body.provider_id,
            model_id=body.model_id,
            operation_type=body.operation_type,
            prompt=body.prompt,
            duration_seconds=body.duration_seconds,
            aspect_ratio=body.aspect_ratio,
            resolution=body.resolution,
            reference_asset_ids=body.reference_asset_ids,
            previous_operation_id=body.previous_operation_id,
            confirm_budget=body.confirm_budget,
            idempotency_key=key,
        )
        if op.state == "prepared":
            op = advance_video_operation(conf, actor.workspace_id, op.id)
        return data(request, op_data(op))

    @app.post(f"{BASE}/video-generation/operations/{{op_id}}/authorize")
    def authorize_operation_route(request: Request, actor: Actor, op_id: str):
        claims(actor, "produce")
        op = authorize_video_operation(conf, actor, op_id)
        op = advance_video_operation(conf, actor.workspace_id, op.id)
        return data(request, op_data(op))

    @app.post(f"{BASE}/video-generation/operations/{{op_id}}/poll")
    def poll_operation_route(request: Request, actor: Actor, op_id: str):
        claims(actor, "produce")
        op = advance_video_operation(conf, actor.workspace_id, op_id)
        return data(request, op_data(op))

    @app.post(f"{BASE}/video-generation/operations/{{op_id}}/cancel")
    def cancel_operation_route(request: Request, actor: Actor, op_id: str):
        claims(actor, "produce")
        op = cancel_video_operation(conf, actor, op_id)
        return data(request, op_data(op))

    @app.get(f"{BASE}/video-generation/operations/{{op_id}}/media")
    def video_gen_media(actor: Actor, op_id: str):
        with db(conf) as session:
            op = scoped_video_operation(session, op_id, actor.workspace_id)
            if op.state != "artifact_ready":
                raise Error("ARTIFACT_MISSING", "Video output is not ready yet.", 404)
            storage_key = op.result_metadata.get("storage_key")
            if not storage_key:
                raise Error("ARTIFACT_MISSING", "Video output path is unavailable.", 404)
            path = artifact_path(conf, storage_key)
            if not path.is_file():
                raise Error("ARTIFACT_MISSING", "Video output bytes are missing from storage.", 404)
            return FileResponse(
                path,
                media_type="video/mp4",
                filename=f"clip-{op.id[:8]}.mp4",
                content_disposition_type="inline",
                headers={"Cache-Control": "private, no-store"},
            )
