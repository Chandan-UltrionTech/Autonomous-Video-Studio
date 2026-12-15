"""Authenticated routes for canonical hybrid video timelines."""

from fastapi import Request
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import func, select

from .contracts import Error, Strict, digest
from .db import Job, Project, TimelineRevision, lock_row
from .storage import artifact_path
from .timeline import build_timeline_from_job, compile_and_render_timeline, validate_timeline_document
from .workflow import audit, scoped


class CreateTimelineInput(Strict):
    project_id: str = Field(min_length=36, max_length=36)
    job_id: str | None = Field(default=None, min_length=36, max_length=36)
    parent_revision_id: str | None = Field(default=None, min_length=36, max_length=36)
    timeline: dict | None = None
    edit_instruction: str | None = Field(default=None, max_length=2000)


def register_timelines(app, conf, Actor):
    from .api import BASE, claims, data, fields
    from .db import db

    def tl_data(row: TimelineRevision) -> dict:
        return fields(
            row,
            "id project_id job_id parent_revision_id version_number timebase_fps width height "
            "total_frames sha256 edit_instruction edit_plan rendered_version_id status created_at",
        ) | {
            "timeline": row.timeline_json,
            "result_metadata": row.result_metadata,
            "video_url": f"{BASE}/timelines/{row.id}/video" if row.status == "rendered" else None,
            "captions_url": f"{BASE}/timelines/{row.id}/captions" if row.status == "rendered" else None,
            "thumbnail_url": f"{BASE}/timelines/{row.id}/thumbnail"
            if row.status == "rendered" and (row.result_metadata or {}).get("thumbnail_storage_key") else None,
        }

    @app.get(f"{BASE}/projects/{{project_id}}/timelines")
    def list_project_timelines(request: Request, actor: Actor, project_id: str):
        with db(conf) as session:
            scoped(session, Project, project_id, actor.workspace_id)
            rows = session.scalars(
                select(TimelineRevision)
                .where(TimelineRevision.project_id == project_id, TimelineRevision.workspace_id == actor.workspace_id)
                .order_by(TimelineRevision.version_number.desc())
            )
            return data(request, [tl_data(row) for row in rows])

    @app.get(f"{BASE}/timelines/{{revision_id}}")
    def get_timeline(request: Request, actor: Actor, revision_id: str):
        with db(conf) as session:
            row = scoped(session, TimelineRevision, revision_id, actor.workspace_id)
            return data(request, tl_data(row))

    @app.post(f"{BASE}/timelines", status_code=201)
    def create_timeline(request: Request, actor: Actor, body: CreateTimelineInput):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            lock_row(session, Project, body.project_id)
            scoped(session, Project, body.project_id, actor.workspace_id)
            if body.timeline is not None:
                doc = validate_timeline_document(session, actor.workspace_id, body.timeline)
            elif body.job_id:
                job = scoped(session, Job, body.job_id, actor.workspace_id)
                doc = validate_timeline_document(session, actor.workspace_id, build_timeline_from_job(session, job))
            else:
                raise Error("INVALID_REQUEST", "Provide a timeline document or a source job_id.", 422)
            next_num = (
                session.scalar(
                    select(func.coalesce(func.max(TimelineRevision.version_number), 0)).where(
                        TimelineRevision.project_id == body.project_id
                    )
                )
                + 1
            )
            rev = TimelineRevision(
                workspace_id=actor.workspace_id,
                project_id=body.project_id,
                job_id=body.job_id,
                parent_revision_id=body.parent_revision_id,
                version_number=next_num,
                timebase_fps=doc["fps"],
                width=doc["width"],
                height=doc["height"],
                total_frames=doc["total_frames"],
                timeline_json=doc,
                sha256=digest(doc),
                edit_instruction=body.edit_instruction,
                status="draft",
                created_by=actor.id,
            )
            session.add(rev)
            session.flush()
            audit(session, actor.workspace_id, actor.id, "timeline.created", rev.id, version_number=next_num)
            return data(request, tl_data(rev))

    @app.post(f"{BASE}/timelines/{{revision_id}}/render")
    def render_timeline_route(request: Request, actor: Actor, revision_id: str):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            rev = scoped(session, TimelineRevision, revision_id, actor.workspace_id)
            compile_and_render_timeline(conf, session, rev, workspace_id=actor.workspace_id, actor_id=actor.id)
            return data(request, tl_data(rev))

    @app.post(f"{BASE}/timelines/{{revision_id}}/restore", status_code=201)
    def restore_timeline_route(request: Request, actor: Actor, revision_id: str):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            source = scoped(session, TimelineRevision, revision_id, actor.workspace_id)
            lock_row(session, Project, source.project_id)
            next_num = (
                session.scalar(
                    select(func.coalesce(func.max(TimelineRevision.version_number), 0)).where(
                        TimelineRevision.project_id == source.project_id
                    )
                )
                + 1
            )
            restored = TimelineRevision(
                workspace_id=actor.workspace_id,
                project_id=source.project_id,
                job_id=source.job_id,
                parent_revision_id=source.id,
                version_number=next_num,
                timebase_fps=source.timebase_fps,
                width=source.width,
                height=source.height,
                total_frames=source.total_frames,
                timeline_json=source.timeline_json,
                sha256=source.sha256,
                edit_instruction=f"Restored from timeline version {source.version_number}",
                status="draft",
                created_by=actor.id,
            )
            session.add(restored)
            session.flush()
            compile_and_render_timeline(conf, session, restored, workspace_id=actor.workspace_id, actor_id=actor.id)
            audit(session, actor.workspace_id, actor.id, "timeline.restored", restored.id, from_id=source.id)
            return data(request, tl_data(restored))

    @app.get(f"{BASE}/timelines/{{revision_id}}/video")
    def timeline_video(actor: Actor, revision_id: str, download: bool = False):
        with db(conf) as session:
            rev = scoped(session, TimelineRevision, revision_id, actor.workspace_id)
            key = (rev.result_metadata or {}).get("video_storage_key")
            if rev.status != "rendered" or not key:
                raise Error("ARTIFACT_MISSING", "Rendered timeline video is unavailable.", 404)
            path = artifact_path(conf, key)
            if not path.is_file():
                raise Error("ARTIFACT_MISSING", "Rendered timeline video file is missing.", 404)
            return FileResponse(
                path,
                media_type="video/mp4",
                filename=f"timeline-v{rev.version_number}.mp4",
                content_disposition_type="attachment" if download else "inline",
                headers={"Cache-Control": "private, no-store"},
            )

    @app.get(f"{BASE}/timelines/{{revision_id}}/captions")
    def timeline_captions(actor: Actor, revision_id: str):
        with db(conf) as session:
            rev = scoped(session, TimelineRevision, revision_id, actor.workspace_id)
            key = (rev.result_metadata or {}).get("captions_storage_key")
            if rev.status != "rendered" or not key:
                raise Error("ARTIFACT_MISSING", "Timeline captions are unavailable.", 404)
            path = artifact_path(conf, key)
            if not path.is_file():
                raise Error("ARTIFACT_MISSING", "Timeline captions file is missing.", 404)
            return FileResponse(
                path,
                media_type="text/vtt",
                filename=f"timeline-v{rev.version_number}.vtt",
                content_disposition_type="inline",
                headers={"Cache-Control": "private, no-store"},
            )

    @app.get(f"{BASE}/timelines/{{revision_id}}/thumbnail")
    def timeline_thumbnail(actor: Actor, revision_id: str):
        with db(conf) as session:
            rev = scoped(session, TimelineRevision, revision_id, actor.workspace_id)
            key = (rev.result_metadata or {}).get("thumbnail_storage_key")
            if rev.status != "rendered" or not key:
                raise Error("ARTIFACT_MISSING", "Timeline preview image is unavailable.", 404)
            path = artifact_path(conf, key)
            if not path.is_file():
                raise Error("ARTIFACT_MISSING", "Timeline preview image is unavailable.", 404)
            return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})
