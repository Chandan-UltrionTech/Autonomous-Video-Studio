from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO

import httpx
import sqlalchemy as sa
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from PIL import Image
from studio import reference_media, reference_routes
from studio.api import create_app
from studio.config import Config
from studio.contracts import CreateVideo, Error
from studio.db import (
    Job,
    JobEvent,
    ProductionRun,
    Project,
    ResourceLease,
    Review,
    SceneTask,
    User,
    Version,
    Workspace,
    bootstrap,
    create_schema,
    db,
)
from studio.media.inspect_reference_image import normalize
from studio.projects import cleanup_expired_drafts
from studio.workflow import enqueue

HEADERS = {"X-Studio-Request": "1"}


def _setup_workspace(tmp_path):
    config = Config(data_dir=tmp_path, permit_http=True, database_url="", environment_workspace="creator-hub")
    create_schema(config)
    credentials = {"email": "owner@example.test", "password": "A very strong studio password 123!"}
    bootstrap(config, "Creator Hub", credentials["email"], credentials["password"])
    bootstrap(config, "Other Hub", credentials["email"], credentials["password"])
    with db(config, write=True) as session:
        for ws in session.scalars(sa.select(Workspace)):
            ws.settings = {**(ws.settings or {}), "max_daily_spend": 1000.0}
    return config, credentials


def _login(client: TestClient, credentials: dict, workspace: str = "creator-hub") -> None:
    res = client.post("/api/v1/auth/login", headers=HEADERS, json=credentials | {"workspace": workspace})
    assert res.is_success, res.text


def _png_bytes(color: str = "#185c54") -> bytes:
    buf = BytesIO()
    Image.new("RGBA", (64, 36), color).save(buf, format="PNG")
    return buf.getvalue()


def _create_project(client: TestClient, payload: dict, key: str) -> dict:
    res = client.post("/api/v1/projects", headers={**HEADERS, "Idempotency-Key": key}, json=payload)
    assert res.status_code == 201, res.text
    return res.json()["data"]


def test_project_and_video_rename_preserve_settings_hashes_and_permissions(tmp_path, monkeypatch):
    real_client = httpx.Client

    def handler(_req):
        return httpx.Response(200, json={"data": [{"id": "gpt-5.4-mini"}], "id": "ok"})

    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-openai-key")
    config, credentials = _setup_workspace(tmp_path)
    app = create_app(config)
    with TestClient(app) as owner, TestClient(app) as other, TestClient(app) as viewer:
        _login(owner, credentials, "creator-hub")
        _login(other, credentials, "other-hub")

        created_viewer = owner.post(
            "/api/v1/settings/members",
            headers=HEADERS,
            json={"email": "viewer@example.test", "password": "ViewerPassword123!", "roles": ["viewer"]},
        )
        assert created_viewer.status_code == 201, created_viewer.text
        _login(viewer, {"email": "viewer@example.test", "password": "ViewerPassword123!"}, "creator-hub")

        project = _create_project(
            owner,
            {
                "name": "Morning Briefings",
                "language": "es",
                "style_id": "mascot",
                "audience": "Founders",
                "brief": "Weekly financial stories",
                "budget_cents": 2500,
            },
            "proj-rename-1",
        )
        preserved_keys = ("language", "style_id", "audience", "brief", "budget_cents")
        original_settings = {k: project[k] for k in preserved_keys}

        with db(config, write=True) as session:
            ws = session.scalar(sa.select(Workspace).where(Workspace.slug == "creator-hub"))
            user = session.scalar(sa.select(User).where(User.workspace_id == ws.id, User.email == credentials["email"]))
            job = enqueue(
                session,
                ws.id,
                user.id,
                CreateVideo.model_validate(
                    {
                        "project_id": project["id"],
                        "topic": "How battery recycling works",
                        "title": "Battery Recycling Explained",
                        "language": "en",
                        "style_id": "motion_graphics",
                    }
                ),
                "key-rename-1",
                conf=config,
            )
            ver = Version(
                job_id=job.id,
                number=1,
                sha256="a" * 64,
                spec={"title": "Battery"},
                research={},
                qa={"passed": True},
                metadata_={"width": 1920, "height": 1080},
                provenance={},
                created_at=job.created_at,
            )
            session.add(ver)
            session.flush()
            rev = Review(
                workspace_id=ws.id,
                job_id=job.id,
                version_id=ver.id,
                reviewer_id=user.id,
                decision="approved",
                asset_hash="a" * 64,
                metadata_hash="b" * 64,
                comments="[]",
                idempotency_key="rev-rename-1",
                request_hash="r" * 64,
                created_at=job.created_at,
            )
            session.add(rev)
            session.flush()
            job_id = job.id
            ver_id = ver.id
            rev_id = rev.id

        renamed_proj = owner.patch(
            f"/api/v1/projects/{project['id']}/name",
            headers=HEADERS,
            json={"name": "Executive Briefings Q4"},
        )
        assert renamed_proj.status_code == 200, renamed_proj.text
        proj_body = renamed_proj.json()["data"]
        assert proj_body["name"] == "Executive Briefings Q4"
        assert proj_body["name_manual"] is True
        assert {k: proj_body[k] for k in preserved_keys} == original_settings

        renamed_vid = owner.patch(
            f"/api/v1/videos/{job_id}/title",
            headers=HEADERS,
            json={"title": "Solid-State Recycling — Cut 1 <final>"},
        )
        assert renamed_vid.status_code == 200, renamed_vid.text
        vid_body = renamed_vid.json()["data"]
        assert vid_body["display_title"] == "Solid-State Recycling — Cut 1 <final>"
        assert vid_body["display_title_manual"] is True
        assert vid_body["topic"] == "How battery recycling works"

        with db(config) as session:
            job_row = session.get(Job, job_id)
            ver_row = session.get(Version, ver_id)
            rev_row = session.get(Review, rev_id)
            assert job_row.topic == "How battery recycling works"
            assert ver_row.sha256 == "a" * 64
            assert rev_row.asset_hash == "a" * 64
            assert rev_row.metadata_hash == "b" * 64

        assert owner.patch(f"/api/v1/projects/{project['id']}/name", headers=HEADERS, json={"name": "   "}).status_code == 422
        assert owner.patch(f"/api/v1/videos/{job_id}/title", headers=HEADERS, json={"title": "bad\x00title"}).status_code == 422

        assert other.patch(f"/api/v1/projects/{project['id']}/name", headers=HEADERS, json={"name": "Stolen"}).status_code == 404
        assert other.patch(f"/api/v1/videos/{job_id}/title", headers=HEADERS, json={"title": "Stolen"}).status_code == 404
        assert viewer.patch(f"/api/v1/projects/{project['id']}/name", headers=HEADERS, json={"name": "Nope"}).status_code == 403
        assert viewer.patch(f"/api/v1/videos/{job_id}/title", headers=HEADERS, json={"title": "Nope"}).status_code == 403


def test_search_filter_sort_pagination_and_project_summaries(tmp_path, monkeypatch):
    real_client = httpx.Client

    def handler(_req):
        return httpx.Response(200, json={"data": [{"id": "gpt-5.4-mini"}], "id": "ok"})

    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-openai-key")
    config, credentials = _setup_workspace(tmp_path)
    app = create_app(config)
    with TestClient(app) as client:
        _login(client, credentials)
        p1 = _create_project(client, {"name": "Solar Series"}, "proj-s1")
        p2 = _create_project(client, {"name": "Quantum Basics"}, "proj-s2")

        with db(config, write=True) as session:
            ws = session.scalar(sa.select(Workspace).where(Workspace.slug == "creator-hub"))
            user = session.scalar(sa.select(User).where(User.workspace_id == ws.id))
            for idx in range(5):
                enqueue(
                    session,
                    ws.id,
                    user.id,
                    CreateVideo.model_validate(
                        {
                            "project_id": p1["id"] if idx < 3 else p2["id"],
                            "topic": f"Episode topic {idx}",
                            "title": "Alpha Battery Breakdown" if idx == 4 else f"Episode Display {idx}",
                            "language": "en",
                            "style_id": "motion_graphics",
                        }
                    ),
                    f"key-page-{idx}",
                    conf=config,
                )
            first_job = session.scalar(sa.select(Job).where(Job.workspace_id == ws.id).order_by(Job.created_at.asc()))
            first_job.status = "blocked_external"

        page1 = client.get("/api/v1/videos?limit=2&offset=0&sort=updated_desc")
        assert page1.status_code == 200
        b1 = page1.json()
        assert len(b1["data"]) == 2
        assert b1["meta"]["total"] == 5
        assert b1["meta"]["has_more"] is True

        page2 = client.get("/api/v1/videos?limit=2&offset=4&sort=updated_desc")
        assert page2.status_code == 200
        b2 = page2.json()
        assert len(b2["data"]) == 1
        assert b2["meta"]["has_more"] is False

        by_title = client.get("/api/v1/videos?q=Alpha+Battery").json()
        assert by_title["meta"]["total"] == 1
        assert by_title["data"][0]["display_title"] == "Alpha Battery Breakdown"

        by_project = client.get("/api/v1/videos?q=Quantum").json()
        assert by_project["meta"]["total"] == 2
        assert all(item["project_name"] == "Quantum Basics" for item in by_project["data"])

        attn = client.get("/api/v1/videos?status_group=needs_attention").json()
        assert attn["meta"]["total"] == 1
        assert attn["data"][0]["status"] == "blocked_external"

        draft_res = client.post("/api/v1/drafts", headers=HEADERS, json={"title": "Scratch draft"})
        assert draft_res.status_code == 201
        projects_res = client.get("/api/v1/projects?q=Solar").json()
        assert projects_res["meta"]["total"] == 1
        assert projects_res["data"][0]["name"] == "Solar Series"
        assert projects_res["data"][0]["video_count"] == 3


def test_draft_reference_lifecycle_permissions_expiry_and_promotion(tmp_path, monkeypatch):
    real_client = httpx.Client

    def handler(_req):
        return httpx.Response(200, json={"data": [{"id": "gpt-5.4-mini"}], "id": "ok"})

    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-openai-key")
    config, credentials = _setup_workspace(tmp_path)

    def run_trusted_fixture(project, script, arguments, outputs, **kwargs):
        try:
            normalize(project / "upload.bin", outputs["reference.png"], outputs["facts.json"])
        except (OSError, ValueError) as error:
            raise Error("SOURCE_UNVERIFIED", "Fixture decoder rejected image.", 422) from error

    monkeypatch.setattr(reference_media, "run_project_python", run_trusted_fixture)
    monkeypatch.setattr(reference_routes, "python_sandbox_ready", lambda: True)

    app = create_app(config)
    with TestClient(app) as owner, TestClient(app) as other:
        _login(owner, credentials, "creator-hub")
        _login(other, credentials, "other-hub")

        draft = owner.post(
            "/api/v1/drafts",
            headers={**HEADERS, "Idempotency-Key": "draft-1"},
            json={"title": "Launch teaser"},
        )
        assert draft.status_code == 201
        draft_id = draft.json()["data"]["id"]

        resumed = owner.post("/api/v1/drafts", headers={**HEADERS, "Idempotency-Key": "draft-1"}, json={"title": "Ignored"})
        assert resumed.json()["data"]["id"] == draft_id

        assert other.get(f"/api/v1/drafts/{draft_id}").status_code == 404

        upload_headers = {
            **HEADERS,
            "Content-Type": "application/octet-stream",
            "X-Studio-Reference-Label": "Hero%20frame",
        }
        up1 = owner.post(
            f"/api/v1/drafts/{draft_id}/media?role=brand&rights=inspiration_only&kind=image",
            content=_png_bytes("#185c54"),
            headers=upload_headers,
        )
        assert up1.status_code == 201, up1.text
        asset1_id = up1.json()["data"]["id"]

        up2 = owner.post(
            f"/api/v1/drafts/{draft_id}/media?role=atmosphere&rights=inspiration_only&kind=image",
            content=_png_bytes("#255b79"),
            headers={**upload_headers, "X-Studio-Reference-Label": "Palette%20swatch"},
        )
        assert up2.status_code == 201
        asset2_id = up2.json()["data"]["id"]
        deleted = owner.delete(f"/api/v1/drafts/{draft_id}/media/{asset2_id}", headers=HEADERS)
        assert deleted.status_code == 200
        assert len(owner.get(f"/api/v1/drafts/{draft_id}").json()["data"]["assets"]) == 1

        payload = {
            "draft_id": draft_id,
            "reference_asset_ids": [asset1_id],
            "topic": "Explain ocean thermal energy",
            "title": "Ocean Thermal Explainer",
            "language": "en",
            "style_id": "motion_graphics",
            "target_duration_seconds": 30,
        }
        preflight = owner.post("/api/v1/videos/preflight", headers=HEADERS, json=payload)
        assert preflight.status_code == 200, preflight.text

        quote = owner.post("/api/v1/production-quotes", headers=HEADERS, json=payload)
        assert quote.status_code == 201, quote.text
        q_data = quote.json()["data"]
        auth_q = owner.post(
            f"/api/v1/production-quotes/{q_data['id']}/authorize",
            headers={**HEADERS, "Idempotency-Key": "auth-quote-1"},
        )
        assert auth_q.status_code == 200, auth_q.text

        created = owner.post(
            "/api/v1/videos",
            headers={**HEADERS, "Idempotency-Key": "create-from-draft-1"},
            json={
                **payload,
                "quote_id": q_data["id"],
                "quote_hash": q_data["quote_hash"],
            },
        )
        assert created.status_code == 202, created.text
        job = created.json()["data"]
        assert job["display_title"] == "Ocean Thermal Explainer"
        assert job["project_id"] == draft_id

        projs = owner.get("/api/v1/projects").json()["data"]
        assert any(p["id"] == draft_id for p in projs)
        assert (
            owner.delete(f"/api/v1/projects/{draft_id}/media/{asset1_id}", headers=HEADERS).status_code
            == 409
        )

        expired_draft = owner.post("/api/v1/drafts", headers=HEADERS, json={"title": "Old draft"}).json()["data"]
        past = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        with db(config, write=True) as session:
            row = session.get(Project, expired_draft["id"])
            row.draft_expires_at = past
        assert owner.get(f"/api/v1/drafts/{expired_draft['id']}").status_code == 410
        with db(config, write=True) as session:
            removed = cleanup_expired_drafts(session)
            assert removed >= 1


def test_progress_projection_home_summary_and_readiness(tmp_path, monkeypatch):
    real_client = httpx.Client

    def handler(_req):
        return httpx.Response(200, json={"data": [{"id": "gpt-5.4-mini"}], "id": "ok"})

    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-openai-key")
    config, credentials = _setup_workspace(tmp_path)
    app = create_app(config)
    with TestClient(app) as client, TestClient(app) as viewer:
        _login(client, credentials)
        client.post(
            "/api/v1/settings/members",
            headers=HEADERS,
            json={"email": "viewer2@example.test", "password": "ViewerPassword123!", "roles": ["viewer"]},
        )
        _login(viewer, {"email": "viewer2@example.test", "password": "ViewerPassword123!"})

        with db(config, write=True) as session:
            ws = session.scalar(sa.select(Workspace).where(Workspace.slug == "creator-hub"))
            user = session.scalar(sa.select(User).where(User.workspace_id == ws.id, User.email == credentials["email"]))
            now_dt = datetime.now(timezone.utc)
            for idx in range(5):
                j = enqueue(
                    session,
                    ws.id,
                    user.id,
                    CreateVideo.model_validate({"topic": f"Done {idx}", "language": "en", "style_id": "motion_graphics"}),
                    f"done-{idx}",
                    conf=config,
                )
                j.status = "approved"
                j.created_at = (now_dt - timedelta(minutes=10)).isoformat()
                j.updated_at = (now_dt - timedelta(minutes=5)).isoformat()

            active_job = enqueue(
                session,
                ws.id,
                user.id,
                CreateVideo.model_validate({"topic": "Active laser physics", "language": "en", "style_id": "motion_graphics"}),
                "active-1",
                conf=config,
            )
            active_job.status = "rendering"
            active_job.lease_owner = "worker-1"
            active_job.lease_until = (now_dt + timedelta(minutes=5)).isoformat()
            run = ProductionRun(
                workspace_id=ws.id,
                job_id=active_job.id,
                graph_name="video_production_graph",
                graph_version="1.0",
                workflow_engine="langgraph_v1",
                thread_id=f"thread-{active_job.id}",
                status="running",
                current_node="render_scenes",
                created_at=now_dt.isoformat(),
                updated_at=now_dt.isoformat(),
            )
            session.add(run)
            session.flush()
            session.add(
                SceneTask(
                    workspace_id=ws.id,
                    job_id=active_job.id,
                    production_run_id=run.id,
                    scene_id="s1",
                    stage="render",
                    task_key="render:s1",
                    dependency_fingerprint="fp1",
                    status="completed",
                    attempts=1,
                    next_at=now_dt.isoformat(),
                    created_at=now_dt.isoformat(),
                    updated_at=now_dt.isoformat(),
                )
            )
            session.add(
                SceneTask(
                    workspace_id=ws.id,
                    job_id=active_job.id,
                    production_run_id=run.id,
                    scene_id="s2",
                    stage="render",
                    task_key="render:s2",
                    dependency_fingerprint="fp2",
                    status="running",
                    attempts=1,
                    lease_owner="worker-1",
                    lease_until=(now_dt + timedelta(minutes=5)).isoformat(),
                    next_at=now_dt.isoformat(),
                    created_at=now_dt.isoformat(),
                    updated_at=now_dt.isoformat(),
                )
            )
            session.add(
                ResourceLease(
                    workspace_id=ws.id,
                    resource_kind="job",
                    resource_key=f"job:{active_job.id}",
                    holder_id="worker-1",
                    lease_until=(now_dt + timedelta(minutes=5)).isoformat(),
                    heartbeat_at=now_dt.isoformat(),
                    metadata_json={},
                    created_at=now_dt.isoformat(),
                )
            )
            session.add(
                JobEvent(
                    job_id=active_job.id,
                    status="rendering",
                    message="Rendered scene 1",
                    details={"display_title": "Rendering visuals", "summary": "Rendered scene 1 cleanly"},
                    created_at=now_dt.isoformat(),
                )
            )
            active_id = active_job.id

        prog = client.get(f"/api/v1/videos/{active_id}/progress")
        assert prog.status_code == 200
        p = prog.json()["data"]
        assert p["status"] == "active"
        assert p["worker"]["healthy"] is True
        assert p["units"] == {"completed": 1, "total": 2, "label": "scenes rendered"}
        assert p["last_meaningful_event"]["summary"] == "Rendered scene 1 cleanly"
        assert p["estimate"] is not None
        assert p["estimate"]["sample_count"] == 5

        owner_home = client.get("/api/v1/home/summary").json()["data"]
        assert owner_home["counts"]["creating"] == 1
        assert owner_home["counts"]["ready"] == 5
        assert owner_home["spending_today"] is not None

        viewer_home = viewer.get("/api/v1/home/summary").json()["data"]
        assert viewer_home["spending_today"] is None

        readiness = client.get("/api/v1/providers/readiness").json()["data"]
        assert "can_create_videos" in readiness
        assert isinstance(readiness["checks"], list) and len(readiness["checks"]) >= 3


def test_migration_0015_backfills_untitled_projects_without_clobbering_manual(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("STUDIO_DATABASE_URL", "")
    alembic_cfg = AlembicConfig("alembic.ini")

    command.upgrade(alembic_cfg, "0014_review_scorecard")
    db_file = tmp_path / "studio.db"
    engine = sa.create_engine(f"sqlite:///{db_file}")
    ts = "2026-12-01T10:00:00+00:00"
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "INSERT INTO workspaces (id, slug, name, settings) VALUES (:id, :slug, :name, :settings)"
            ),
            {"id": "ws1", "slug": "legacy", "name": "Legacy Studio", "settings": "{}"},
        )
        conn.execute(
            sa.text(
                "INSERT INTO users (id, workspace_id, email, password_hash, roles, notification_preferences) "
                "VALUES (:id, :ws, :email, :pw, :roles, :prefs)"
            ),
            {"id": "u1", "ws": "ws1", "email": "a@b.test", "pw": "x", "roles": '["admin"]', "prefs": "{}"},
        )
        conn.execute(
            sa.text(
                "INSERT INTO projects (id, workspace_id, user_id, name, settings, created_at) "
                "VALUES (:id, :ws, :u, :name, :settings, :ts)"
            ),
            {"id": "p_untitled", "ws": "ws1", "u": "u1", "name": "Untitled video", "settings": "{}", "ts": ts},
        )
        conn.execute(
            sa.text(
                "INSERT INTO jobs (id, workspace_id, user_id, project_id, idempotency_key, request_hash, status, topic, "
                "config, applied, research, spec, brief, revision, dispatch_attempted, attempt, step_attempt, priority, "
                "reserved, next_at, created_at, updated_at) "
                "VALUES (:id, :ws, :u, :p, 'k1', 'h1', 'approved', '', '{}', '{}', '{}', '{}', '', 0, 0, 1, 1, 0, 0, :ts, :ts, :ts)"
            ),
            {"id": "j_empty", "ws": "ws1", "u": "u1", "p": "p_untitled", "ts": ts},
        )
    engine.dispose()

    command.upgrade(alembic_cfg, "head")
    engine = sa.create_engine(f"sqlite:///{db_file}")
    with engine.connect() as conn:
        proj_name = conn.execute(sa.text("SELECT name, name_manual FROM projects WHERE id='p_untitled'")).first()
        job_title = conn.execute(sa.text("SELECT display_title, display_title_manual FROM jobs WHERE id='j_empty'")).first()
        assert proj_name is not None and proj_name[0].startswith("New project — ")
        assert bool(proj_name[1]) is False
        assert job_title is not None and job_title[0].startswith("New video — ")
        assert bool(job_title[1]) is False
    engine.dispose()
