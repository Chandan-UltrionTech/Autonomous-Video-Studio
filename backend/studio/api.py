import hashlib
import json
import secrets
from datetime import datetime, timedelta
from time import monotonic, sleep

from argon2.exceptions import VerificationError
from fastapi import FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from sqlalchemy import func, or_, select

from .coding_continuation import authorize_coding_continuation, coding_continuation
from .config import Config
from .contracts import (
    VERSION,
    ContinueSession,
    CreateVideo,
    CreativePlanReview,
    Error,
    Login,
    NoSpendChange,
    ReviewInput,
    VideoTitleInput,
    utcnow,
)
from .db import (
    Artifact,
    AuthSession,
    Job,
    JobEvent,
    LoginWindow,
    Project,
    ProviderOperation,
    Review,
    StageArtifact,
    Usage,
    User,
    Version,
    Workspace,
    db,
    lock_workspace,
    now,
    passwords,
)
from .manifest import inspect_archive
from .naming import sanitize_name
from .projections import (
    CREATING_STATUSES,
    NEEDS_ATTENTION_STATUSES,
    NEEDS_REVIEW_STATUSES,
    PUBLISHED_STATUSES,
    READY_STATUSES,
    build_home_summary,
    build_job_progress,
    describe_error,
    job_summaries,
    resolved_display_title,
    workflow_readiness_summary,
)
from .skills_registry import skill_provenance
from .storage import artifact_path, file_hash
from .workflow import ACTIVE, FAILED, PLAN_REVIEW, audit, decide, enqueue, review_creative_plan, scoped, transition

BASE = "/api/v1"
COOKIE = "studio_session"
ROLES = {
    "admin": {"admin", "produce", "review", "publish"},
    "producer": {"produce"},
    "reviewer": {"review"},
    "publisher": {"publish"},
    "viewer": set(),
}


def fields(row, keys):
    return {key: getattr(row, key) for key in keys.split()}


def job_data(row):
    applied = dict(row.applied or {})
    if manifest := applied.get("skills_manifest"):
        applied["skills_manifest"] = skill_provenance(manifest)
    disp = resolved_display_title(row)
    spec_title = row.spec.get("title") if isinstance(row.spec, dict) else None
    compat_title = disp if row.display_title_manual else (spec_title or disp)
    return fields(
        row,
        "id project_id topic status config applied stage1_provider stage2_provider stage1_model stage2_model "
        "created_at updated_at active_version_id error attempt remote_id resume_status",
    ) | {
        "applied": applied,
        "entry_mode": row.config["entry_mode"],
        "display_title": disp,
        "display_title_manual": bool(row.display_title_manual),
        "suggested_title": spec_title,
        "title": compat_title,
        "error_presentation": describe_error(row.error),
        "creative_plan": row.applied.get("creative_plan"),
    }


def artifact_data(row):
    return fields(row, "id kind sha256 mime filename") | {"bytes": row.size, "url": f"{BASE}/artifacts/{row.id}"}


def version_data(session, row):
    items = session.scalars(select(Artifact).where(Artifact.version_id == row.id).order_by(Artifact.kind))
    return fields(row, "id number sha256 qa created_at provenance spec") | {
        "metadata": row.metadata_,
        "artifacts": [artifact_data(item) for item in items],
    }


def review_data(row):
    return fields(
        row,
        "id version_id reviewer_id decision asset_hash metadata_hash release creative_scorecard comments revoked_at created_at",
    )


def usage_data(row):
    return fields(row, "id job_id provider model stage metrics basis amount created_at")


def identity(session, user, conf=None):
    from .spending import local_control, no_spend, policy

    control = policy(session) if conf and "admin" in user.roles and local_control(conf) else None

    workspace = session.get(Workspace, user.workspace_id)
    return fields(user, "id email workspace_id roles") | {"no_spend": no_spend(), "spending_control": control, "workspace_name": workspace.name, "workspace": workspace.slug}


def claims(actor, capability):
    if not any(capability in ROLES.get(role, ()) for role in actor.roles):
        raise Error("FORBIDDEN", "Your workspace role cannot perform this action.", 403)
    return actor


def key_required(value):
    if not value or len(value) > 128 or not value.isascii() or any(ch.isspace() for ch in value):
        raise Error("IDEMPOTENCY_KEY_REQUIRED", "Supply a unique Idempotency-Key for this action.", 400)
    return value


def text_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def data(request, result, *, meta=None):
    payload = {"data": result, "request_id": request.state.trace}
    if meta is not None:
        payload["meta"] = meta
    return payload


def create_app(config=None):
    from .agent_routes import register_agents
    from .editor_routes import register_editor
    from .platform_routes import register_production_readiness
    from .reference_routes import register_references
    from .routes import register
    from .skills_routes import register_skills
    from .speech_routes import register_speech
    from .timeline_routes import register_timelines
    from .video_gen_routes import register_video_gen

    conf = config or Config()
    app = FastAPI(title="Autonomous Video Studio", version=VERSION)

    def err(request, exc):
        return JSONResponse(
            {
                "error": {"code": exc.code, "message": str(exc), "retriable": exc.retriable},
                "request_id": request.state.trace,
            },
            status_code=exc.status,
        )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.trace = secrets.token_hex(12)
        if request.method not in {"GET", "HEAD", "OPTIONS"} and request.url.path.startswith(BASE):
            origin = request.headers.get("origin")
            if request.headers.get("x-studio-request") != "1" or (origin and origin != conf.public_base_url):
                return err(request, Error("CSRF_REJECTED", "Open the application from its configured origin.", 403))
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.trace
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers.setdefault("Cache-Control", "private, no-store")
        return response

    @app.exception_handler(Error)
    async def domain_error(request, exc):
        return err(request, exc)

    @app.exception_handler(RequestValidationError)
    async def input_error(request, exc):
        first = exc.errors()[0]
        location = ".".join(str(item) for item in first["loc"])
        reason = first["msg"] if first["type"] == "value_error" else "The field is missing or has an unsupported value."
        return err(request, Error("INVALID_REQUEST", f"{location}. {reason}", 422))

    def current(request: Request):
        token = request.cookies.get(COOKIE, "")
        if len(token) > 128:
            raise Error("AUTH_REQUIRED", "Sign in to your workspace.", 401)
        with db(conf) as session:
            login = session.get(AuthSession, text_hash(token)) if token else None
            user = session.get(User, login.user_id) if login and login.expires_at > now() else None
            if not user:
                raise Error("AUTH_REQUIRED", "Sign in to your workspace.", 401)
            return user

    from typing import Annotated

    from fastapi import Depends

    Actor = Annotated[User, Depends(current)]
    register_references(app, conf, Actor)

    @app.get("/health/live")
    @app.get(f"{BASE}/health/live")
    def live(request: Request):
        from .spending import no_spend

        return data(request, {"status": "alive", "version": VERSION, "no_spend": no_spend()})

    @app.get("/health/ready")
    @app.get(f"{BASE}/health/ready")
    def ready(request: Request):
        from shutil import which

        try:
            with db(conf) as session:
                session.scalar(select(func.count(Workspace.id)))
        except Exception as exc:
            raise Error("DATABASE_NOT_READY", "Run migrations and check the database connection.", 503) from exc
        if not conf.data_dir.is_dir() or not (which("ffmpeg") and which("ffprobe")):
            raise Error("RUNTIME_NOT_READY", "Verify the artifact directory and FFmpeg tools.", 503)
        return data(
            request,
            {
                "status": "ready",
                "database": "reachable",
                "storage": "directory_present",
                "ffmpeg": True,
                "secret_store_set": bool(conf.encryption_key),
            },
        )

    @app.get("/health/render")
    @app.get(f"{BASE}/health/render")
    def render_ready(request: Request):
        from .media.sandbox_runner import dynamic_renderer_status

        status = dynamic_renderer_status()
        profiles = {key: status[key] for key in ("web_canvas_ready", "python_frame_ready", "execution_boundary")}
        if status["execution_boundary"] != "render_socket_v1" or not status["ready"]:
            return JSONResponse(data(request, {"status": "unavailable", **profiles}), status_code=503)
        return data(request, {"status": "ready", **profiles})

    @app.post(f"{BASE}/auth/login")
    def login(request: Request, body: Login, response: Response):
        secure = conf.secure_cookie
        bucket = text_hash(request.client.host if request.client else "unknown")
        with db(conf, write=True) as session:
            window = session.get(LoginWindow, bucket)
            current_time = utcnow()
            if window and datetime.fromisoformat(window.started_at) < current_time - timedelta(minutes=10):
                window.started_at, window.attempts = now(), 0
            if window and window.attempts >= 20:
                raise Error("RATE_LIMITED", "Too many sign-in attempts. Wait ten minutes.", 429, True)
            person = session.scalar(
                select(User).join(Workspace).where(Workspace.slug == body.workspace, User.email == body.email.lower())
            )
            success = False
            if person:
                try:
                    success = passwords.verify(person.password_hash, body.password)
                except VerificationError:
                    pass
            if not success:
                if window:
                    window.attempts += 1
                else:
                    session.add(LoginWindow(key=bucket, started_at=now(), attempts=1))
            else:
                token = secrets.token_urlsafe(36)
                session.add(
                    AuthSession(
                        id=text_hash(token),
                        user_id=person.id,
                        expires_at=(current_time + timedelta(hours=8)).isoformat(),
                    )
                )
                audit(session, person.workspace_id, person.id, "auth.login", person.id)
                result = identity(session, person, conf)
        if not success:
            raise Error("AUTH_REQUIRED", "Check your workspace, email and password.", 401)
        response.set_cookie(COOKIE, token, httponly=True, secure=secure, samesite="strict", max_age=28800)
        return data(request, result)

    @app.post(f"{BASE}/auth/logout")
    def logout(request: Request, response: Response):
        token = request.cookies.get(COOKIE)
        with db(conf, write=True) as session:
            item = session.get(AuthSession, text_hash(token)) if token else None
            if item:
                session.delete(item)
        response.delete_cookie(COOKIE)
        return data(request, {"signed_out": True})

    @app.get(f"{BASE}/me")
    def me(request: Request, actor: Actor):
        with db(conf) as session:
            return data(request, identity(session, actor, conf))

    @app.post(f"{BASE}/settings/no-spend")
    def change_no_spend(request: Request, actor: Actor, body: NoSpendChange):
        from .spending import ACTION, local_control, policy

        claims(actor, "admin")
        if not local_control(conf):
            raise Error("SPENDING_LOCKED", "This installation is controlled by the operator.", 403)
        with db(conf, write=True) as session:
            lock_workspace(session, actor.workspace_id)
            current = policy(session)
            if current is None:
                raise Error("SPENDING_LOCKED", "This control requires a single local workspace.", 403)
            if not body.no_spend:
                if not body.accept_charges:
                    raise Error("CONFIRM_COST", "Confirm that provider charges may apply.", 409)
                if body.revision != current["revision"] or current["expires_at"]:
                    raise Error("POLICY_CHANGED", "The spending setting changed. Refresh and try again.", 409)
            audit(session, actor.workspace_id, actor.id, ACTION, actor.workspace_id, no_spend=body.no_spend)
        with db(conf) as session:
            return data(request, identity(session, actor, conf))

    @app.get(f"{BASE}/home/summary")
    def home_summary(request: Request, actor: Actor):
        with db(conf) as session:
            return data(request, build_home_summary(session, conf, actor))

    @app.get(f"{BASE}/providers/readiness")
    def providers_readiness(request: Request, actor: Actor):
        with db(conf) as session:
            return data(request, workflow_readiness_summary(session, conf, actor.workspace_id))

    @app.get(f"{BASE}/videos")
    @app.get(f"{BASE}/library")
    @app.get(f"{BASE}/reviews/queue")
    def list_jobs(
        request: Request,
        actor: Actor,
        status: str = "",
        status_group: str = "",
        q: str = "",
        sort: str = "created_desc",
        limit: int = 60,
        offset: int = 0,
        project_id: str | None = None,
        include_plan_reviews: bool = False,
        review_type: str = "",
    ):
        with db(conf) as session:
            query = select(Job).outerjoin(Project, Project.id == Job.project_id).where(Job.workspace_id == actor.workspace_id)
            if project_id is not None:
                scoped(session, Project, project_id, actor.workspace_id)
                query = query.where(Job.project_id == project_id)
            if request.url.path.endswith("/reviews/queue"):
                claims(actor, "review")
                if review_type == "plan":
                    query = query.where(Job.status == PLAN_REVIEW)
                elif review_type == "all" or include_plan_reviews:
                    query = query.where(Job.status.in_({"awaiting_review", PLAN_REVIEW}))
                else:
                    query = query.where(Job.status == "awaiting_review")
            if request.url.path.endswith("/library"):
                query = query.where(Job.active_version_id.is_not(None))
            if status:
                query = query.where(Job.status == status)
            elif status_group:
                group_map = {
                    "creating": CREATING_STATUSES,
                    "needs_review": NEEDS_REVIEW_STATUSES,
                    "needs_attention": NEEDS_ATTENTION_STATUSES,
                    "ready": READY_STATUSES,
                    "published": PUBLISHED_STATUSES,
                }
                if matched := group_map.get(status_group):
                    query = query.where(Job.status.in_(matched))
            if q:
                term = q[:200]
                query = query.where(
                    or_(
                        Job.display_title.icontains(term, autoescape=True),
                        Job.topic.icontains(term, autoescape=True),
                        Project.name.icontains(term, autoescape=True),
                    )
                )
            total = int(session.scalar(select(func.count()).select_from(query.with_only_columns(Job.id).subquery())) or 0)
            order_map = {
                "updated_desc": (Job.updated_at.desc(), Job.id.desc()),
                "title_asc": (func.coalesce(Job.display_title, Job.topic, "").asc(), Job.created_at.desc()),
                "title_desc": (func.coalesce(Job.display_title, Job.topic, "").desc(), Job.created_at.desc()),
                "created_desc": (Job.created_at.desc(), Job.id),
            }
            ordering = order_map.get(sort, order_map["created_desc"])
            eff_offset = max(0, offset)
            eff_limit = max(1, min(limit, 100))
            rows = list(session.scalars(query.order_by(*ordering).offset(eff_offset).limit(eff_limit)))
            return data(
                request,
                job_summaries(session, rows),
                meta={
                    "total": total,
                    "limit": eff_limit,
                    "offset": eff_offset,
                    "has_more": eff_offset + len(rows) < total,
                },
            )

    @app.post(f"{BASE}/videos", status_code=202)
    def create_video(
        request: Request, actor: Actor, body: CreateVideo, idempotency_key: str | None = Header(default=None)
    ):
        claims(actor, "produce")
        if body.entry_mode != "manual":
            raise Error("USE_AUTOPILOT_RULE", "Configure a rule to start an autonomous video.", 422)
        with db(conf, write=True) as session:
            row = enqueue(session, actor.workspace_id, actor.id, body, key_required(idempotency_key), conf=conf)
            return data(
                request,
                {
                    "job_id": row.id,
                    "project_id": row.project_id,
                    "display_title": resolved_display_title(row),
                    "status": row.status,
                },
            )

    @app.patch(f"{BASE}/videos/{{identifier}}/title")
    def rename_video(request: Request, identifier: str, actor: Actor, body: VideoTitleInput):
        claims(actor, "produce")
        clean_title = sanitize_name(body.title, max_len=200, field_label="video title")
        with db(conf, write=True) as session:
            row = scoped(session, Job, identifier, actor.workspace_id)
            row.display_title = clean_title
            row.display_title_manual = True
            row.updated_at = now()
            audit(session, actor.workspace_id, actor.id, "video.renamed", row.id, title=clean_title)
            return data(request, job_summaries(session, [row])[0])

    @app.get(f"{BASE}/videos/{{identifier}}/progress")
    def video_progress(request: Request, identifier: str, actor: Actor):
        with db(conf) as session:
            row = scoped(session, Job, identifier, actor.workspace_id)
            return data(request, build_job_progress(session, row))

    @app.get(f"{BASE}/videos/{{identifier}}")
    def job(request: Request, identifier: str, actor: Actor):
        with db(conf) as session:
            row = scoped(session, Job, identifier, actor.workspace_id)
            summary = job_summaries(session, [row])[0]
            versions = session.scalars(select(Version).where(Version.job_id == row.id).order_by(Version.number.desc()))
            reviews = session.scalars(select(Review).where(Review.job_id == row.id).order_by(Review.created_at.desc()))
            usage = session.scalars(select(Usage).where(Usage.job_id == row.id).order_by(Usage.id))
            stage_artifacts = session.scalars(select(StageArtifact).where(StageArtifact.job_id == row.id)
                .order_by(StageArtifact.created_at.desc(), StageArtifact.scene_id))
            return data(
                request,
                summary
                | fields(row, "research spec brief")
                | {
                    "progress": build_job_progress(session, row),
                    "coding_continuation": coding_continuation(session, row),
                    "versions": [version_data(session, version) for version in versions],
                    "reviews": [review_data(item) for item in reviews],
                    "usage": [usage_data(item) for item in usage],
                    "stage_artifacts": [
                        fields(item, "id scene_id attempt_ref sha256 provider_id model_id voice_id speaker_id duration_seconds sample_rate channels codec details created_at") | {
                            "kind": "narration", "bytes": item.size, "mime": "audio/wav",
                            "current": item.attempt_ref == row.attempt_ref or str(item.attempt_ref).startswith(f"{row.attempt_ref}:narration:"),
                            "url": f"{BASE}/stage-artifacts/{item.id}",
                        }
                        for item in stage_artifacts
                    ],
                },
            )

    @app.get(f"{BASE}/videos/{{identifier}}/events")
    def events(
        request: Request,
        identifier: str,
        actor: Actor,
        after: int = 0,
        last_event_id: int | None = Header(default=None),
    ):
        def batch(cursor):
            with db(conf) as session:
                scoped(session, Job, identifier, actor.workspace_id)
                query = select(JobEvent).where(JobEvent.job_id == identifier, JobEvent.id > cursor)
                return [
                    fields(row, "id status message details created_at")
                    for row in session.scalars(query.order_by(JobEvent.id).limit(200))
                ]

        cursor = max(after, last_event_id or 0)
        first = batch(cursor)
        if "text/event-stream" not in request.headers.get("accept", ""):
            return data(request, first)

        def stream():
            candidates, marker = first, cursor
            end = monotonic() + 25
            while monotonic() < end:
                for item in candidates:
                    marker = item["id"]
                    yield f"id: {marker}\ndata: {json.dumps(item, ensure_ascii=False)}\n\n"
                if not candidates:
                    yield ": heartbeat\n\n"
                    sleep(2)
                candidates = batch(marker)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    @app.get(f"{BASE}/videos/{{identifier}}/artifacts")
    @app.get(f"{BASE}/videos/{{identifier}}/specs")
    @app.get(f"{BASE}/videos/{{identifier}}/qa")
    def versions(request: Request, identifier: str, actor: Actor):
        with db(conf) as session:
            scoped(session, Job, identifier, actor.workspace_id)
            items = session.scalars(select(Version).where(Version.job_id == identifier).order_by(Version.number.desc()))
            return data(request, [version_data(session, item) for item in items])

    @app.get(f"{BASE}/videos/{{identifier}}/versions/{{version_id}}/evidence")
    def download_evidence(identifier: str, version_id: str, actor: Actor):
        from starlette.background import BackgroundTask

        from .evidence import chunks, create_archive

        with db(conf) as session:
            job = scoped(session, Job, identifier, actor.workspace_id)
            archive = create_archive(session, conf, job, version_id)
        return StreamingResponse(chunks(archive), media_type="application/zip",
                                 headers={"Cache-Control": "private, no-store",
                                          "Content-Disposition": 'attachment; filename="avs-evidence.zip"'},
                                 background=BackgroundTask(archive.close))

    @app.get(f"{BASE}/artifacts/{{identifier}}")
    def file(identifier: str, actor: Actor, download: bool = False):
        with db(conf) as session:
            record = workspace_artifact(session, identifier, actor.workspace_id)
            path = artifact_path(conf, record.storage_key)
            if not path.is_file():
                raise Error("ARTIFACT_MISSING", "Artifact missing from durable storage.", 404)
            inline = record.kind in {"video", "thumbnail", "captions"} and not download
            return FileResponse(
                path,
                media_type=record.mime,
                filename=record.filename,
                content_disposition_type="inline" if inline else "attachment",
            )

    def workspace_artifact(session, identifier, workspace):
        record = session.scalar(
            select(Artifact).join(Version).join(Job).where(Artifact.id == identifier, Job.workspace_id == workspace)
        )
        if record is None:
            raise Error("NOT_FOUND", "Artifact unavailable.", 404)
        return record

    @app.get(f"{BASE}/artifacts/{{identifier}}/text")
    def text_artifact(request: Request, identifier: str, actor: Actor, member: str | None = None):
        from pathlib import PurePosixPath

        with db(conf) as session:
            record = workspace_artifact(session, identifier, actor.workspace_id)
            path = artifact_path(conf, record.storage_key)
            if not path.is_file():
                raise Error("ARTIFACT_MISSING", "Artifact missing from durable storage.", 404)
            if path.stat().st_size != record.size or file_hash(path) != record.sha256:
                raise Error("ARTIFACT_INVALID", "The stored artifact failed its integrity check.", 409)
            if member is not None and record.kind in {"agent_project", "project"}:
                suffix = PurePosixPath(member).suffix.lower()
                if suffix not in {".html", ".css", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".py", ".json", ".md", ".txt"}:
                    raise Error("NOT_FOUND", "This project file has no text preview.", 404)
                content = inspect_archive(path.read_bytes()).get(member)
            elif member is None and record.kind in {"research", "spec", "brief", "build_log", "render_log"}:
                with path.open("rb") as stream:
                    content = stream.read(256_001)
            else:
                content = None
            if content is None:
                raise Error("NOT_FOUND", "Text preview unavailable.", 404)
            if len(content) > 256_000:
                raise Error("ARTIFACT_TOO_LARGE", "Download this artifact to read the complete file.", 413)
            return data(request, {"text": content.decode("utf-8", errors="replace")})

    @app.get(f"{BASE}/stage-artifacts/{{identifier}}")
    def stage_file(identifier: str, actor: Actor):
        with db(conf) as session:
            artifact = session.scalar(select(StageArtifact).join(Job).where(
                StageArtifact.id == identifier, Job.workspace_id == actor.workspace_id,
            ))
            if artifact is None:
                raise Error("NOT_FOUND", "Narration preview unavailable.", 404)
            path = artifact_path(conf, f"{actor.workspace_id}/{artifact.id}")
            if not path.is_file():
                raise Error("ARTIFACT_MISSING", "Narration is missing from durable storage.", 404)
            return FileResponse(
                path, media_type="audio/wav", filename="narration.wav",
                content_disposition_type="inline", headers={"Cache-Control": "private, no-store"},
            )

    @app.post(f"{BASE}/videos/{{identifier}}/cancel")
    def cancel(request: Request, identifier: str, actor: Actor):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            row = scoped(session, Job, identifier, actor.workspace_id)
            if row.status in ACTIVE | {PLAN_REVIEW} and row.status != "cancellation_requested":
                scene_in_flight = session.scalar(select(ProviderOperation.id).where(
                    ProviderOperation.job_id == row.id, ProviderOperation.domain == "scene_coding",
                    ProviderOperation.state.in_({"dispatching", "running"}),
                ).limit(1))
                status = (
                    "cancellation_requested"
                    if row.lease_owner or row.remote_id or row.dispatch_attempted or scene_in_flight
                    else "canceled"
                )
                transition(session, row, status, "Cancellation requested by an operator.", actor_id=actor.id)
            return data(request, job_data(row))

    @app.post(f"{BASE}/videos/{{identifier}}/creative-plan/review")
    def decide_creative_plan(request: Request, identifier: str, actor: Actor, body: CreativePlanReview):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            row = scoped(session, Job, identifier, actor.workspace_id)
            return data(request, job_data(review_creative_plan(session, row, actor, body)))

    @app.post(f"{BASE}/videos/{{identifier}}/retry")
    def retry(request: Request, identifier: str, actor: Actor):
        from .finance import authorize_job_budget_change

        claims(actor, "produce")
        with db(conf, write=True) as session:
            lock_workspace(session, actor.workspace_id)
            row = scoped(session, Job, identifier, actor.workspace_id)
            if row.status not in FAILED or not row.resume_status or row.attempt >= 6:
                raise Error("RETRY_UNAVAILABLE", "Only recoverable work within its attempt budget can be retried.")
            authorize_job_budget_change(session, row, actor_id=actor.id, reason="retry")
            row.error = None
            row.attempt += 1
            transition(session, row, row.resume_status, "An operator requested checkpoint recovery.", actor_id=actor.id)
            return data(request, job_data(row))

    @app.post(f"{BASE}/videos/{{identifier}}/continue", status_code=202)
    def continue_session(request: Request, identifier: str, body: ContinueSession, actor: Actor):
        from .finance import authorize_job_budget_change

        claims(actor, "produce")
        with db(conf, write=True) as session:
            lock_workspace(session, actor.workspace_id)
            row = scoped(session, Job, identifier, actor.workspace_id)
            authorize_job_budget_change(session, row, actor_id=actor.id, reason="coding_continuation")
            limit = authorize_coding_continuation(
                session, row, operation_id=body.operation_id, additional_cents=body.additional_cents,
            )
            row.error = None
            transition(session, row, "generating", "An operator authorized continuation of the saved coding session.",
                       actor_id=actor.id, session_limit_cents=limit)
            audit(session, row.workspace_id, actor.id, "video.session_budget_authorized", row.id,
                  limit_cents=limit, operation_id=body.operation_id)
            return data(request, job_data(row))

    @app.post(f"{BASE}/videos/{{identifier}}/reviews")
    def review(
        request: Request,
        identifier: str,
        actor: Actor,
        body: ReviewInput,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "review")
        if body.decision == "revision":
            claims(actor, "produce")
        with db(conf, write=True) as session:
            item = decide(
                session,
                conf,
                scoped(session, Job, identifier, actor.workspace_id),
                actor,
                body,
                key_required(idempotency_key),
            )
            return data(request, review_data(item))

    @app.patch(f"{BASE}/videos/{{identifier}}/draft")
    def request_draft_revision(
        request: Request,
        identifier: str,
        actor: Actor,
        body: ReviewInput,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "produce")
        if body.decision != "revision":
            raise Error("FORBIDDEN", "Draft edits can request a revision only.", 403)
        with db(conf, write=True) as session:
            item = decide(
                session,
                conf,
                scoped(session, Job, identifier, actor.workspace_id),
                actor,
                body,
                key_required(idempotency_key),
            )
            return data(request, review_data(item))

    from .campaign_routes import register_campaigns
    register(app, conf, Actor)
    register_campaigns(app, conf, Actor)
    register_agents(app, conf, Actor)
    register_speech(app, conf, Actor)
    register_video_gen(app, conf, Actor)
    register_timelines(app, conf, Actor)
    register_editor(app, conf, Actor)
    register_production_readiness(app, conf, Actor)
    register_skills(app, conf, Actor)
    return app


app = create_app()
