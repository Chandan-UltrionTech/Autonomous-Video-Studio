import hashlib
import json
import secrets
from datetime import datetime, timedelta
from time import monotonic, sleep

from argon2.exceptions import VerificationError
from fastapi import FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from sqlalchemy import func, select

from .config import Config
from .contracts import VERSION, CreateVideo, Error, Login, ReviewInput, utcnow
from .db import (
    Artifact,
    AuthSession,
    Job,
    JobEvent,
    LoginWindow,
    Review,
    Usage,
    User,
    Version,
    Workspace,
    db,
    now,
    passwords,
)
from .storage import artifact_path
from .workflow import ACTIVE, FAILED, audit, decide, enqueue, scoped, transition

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
    return fields(
        row,
        "id topic status config applied stage1_provider stage2_provider stage1_model stage2_model "
        "created_at updated_at active_version_id error attempt remote_id",
    ) | {
        "entry_mode": row.config["entry_mode"],
        "title": row.spec.get("title") if row.spec else None,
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
        row, "id version_id reviewer_id decision asset_hash metadata_hash release comments revoked_at created_at"
    )


def usage_data(row):
    return fields(row, "id job_id provider model stage metrics basis amount created_at")


def identity(session, user):
    workspace = session.get(Workspace, user.workspace_id)
    return fields(user, "id email workspace_id roles") | {"workspace_name": workspace.name, "workspace": workspace.slug}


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


def data(request, result):
    return {"data": result, "request_id": request.state.trace}


def create_app(config=None):
    from .routes import register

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

    @app.get("/health/live")
    @app.get(f"{BASE}/health/live")
    def live(request: Request):
        return data(request, {"status": "alive", "version": VERSION})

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
                result = identity(session, person)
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
            return data(request, identity(session, actor))

    @app.get(f"{BASE}/videos")
    @app.get(f"{BASE}/library")
    @app.get(f"{BASE}/reviews/queue")
    def list_jobs(request: Request, actor: Actor, status: str = "", q: str = "", limit: int = 60, offset: int = 0):
        with db(conf) as session:
            query = select(Job).where(Job.workspace_id == actor.workspace_id)
            if request.url.path.endswith("/reviews/queue"):
                claims(actor, "review")
                query = query.where(Job.status == "awaiting_review")
            if request.url.path.endswith("/library"):
                query = query.where(Job.active_version_id.is_not(None))
            if status:
                query = query.where(Job.status == status)
            if q:
                query = query.where(Job.topic.icontains(q[:200], autoescape=True))
            rows = session.scalars(
                query.order_by(Job.created_at.desc(), Job.id).offset(max(0, offset)).limit(max(1, min(limit, 100)))
            )
            return data(request, [job_data(row) for row in rows])

    @app.post(f"{BASE}/videos", status_code=202)
    def create_video(
        request: Request, actor: Actor, body: CreateVideo, idempotency_key: str | None = Header(default=None)
    ):
        claims(actor, "produce")
        if body.entry_mode != "manual":
            raise Error("USE_AUTOPILOT_RULE", "Configure a rule to start an autonomous video.", 422)
        with db(conf, write=True) as session:
            row = enqueue(session, actor.workspace_id, actor.id, body, key_required(idempotency_key))
            return data(request, {"job_id": row.id})

    @app.get(f"{BASE}/videos/{{identifier}}")
    def job(request: Request, identifier: str, actor: Actor):
        with db(conf) as session:
            row = scoped(session, Job, identifier, actor.workspace_id)
            versions = session.scalars(select(Version).where(Version.job_id == row.id).order_by(Version.number.desc()))
            reviews = session.scalars(select(Review).where(Review.job_id == row.id).order_by(Review.created_at.desc()))
            usage = session.scalars(select(Usage).where(Usage.job_id == row.id).order_by(Usage.id))
            return data(
                request,
                job_data(row)
                | fields(row, "research spec brief")
                | {
                    "versions": [version_data(session, version) for version in versions],
                    "reviews": [review_data(item) for item in reviews],
                    "usage": [usage_data(item) for item in usage],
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

    @app.get(f"{BASE}/artifacts/{{identifier}}")
    def file(identifier: str, actor: Actor, download: bool = False):
        with db(conf) as session:
            query = (
                select(Artifact)
                .join(Version)
                .join(Job)
                .where(Artifact.id == identifier, Job.workspace_id == actor.workspace_id)
            )
            record = session.scalar(query)
            if record is None:
                raise Error("NOT_FOUND", "Artifact unavailable.", 404)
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

    @app.post(f"{BASE}/videos/{{identifier}}/cancel")
    def cancel(request: Request, identifier: str, actor: Actor):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            row = scoped(session, Job, identifier, actor.workspace_id)
            if row.status in ACTIVE and row.status != "cancellation_requested":
                status = (
                    "cancellation_requested"
                    if row.lease_owner or row.remote_id or row.dispatch_attempted
                    else "canceled"
                )
                transition(session, row, status, "Cancellation requested by an operator.", actor_id=actor.id)
            return data(request, job_data(row))

    @app.post(f"{BASE}/videos/{{identifier}}/retry")
    def retry(request: Request, identifier: str, actor: Actor):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            row = scoped(session, Job, identifier, actor.workspace_id)
            if row.status not in FAILED or not row.resume_status or row.attempt >= 6:
                raise Error("RETRY_UNAVAILABLE", "Only recoverable work within its attempt budget can be retried.")
            row.error = None
            row.attempt += 1
            transition(session, row, row.resume_status, "An operator requested checkpoint recovery.", actor_id=actor.id)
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

    register(app, conf, Actor)
    return app


app = create_app()
