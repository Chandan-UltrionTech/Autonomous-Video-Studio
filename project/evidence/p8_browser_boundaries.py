"""Run after npm --prefix web run build. Only loopback, scratch SQLite and no workers."""
import asyncio
import os
import socket
import subprocess
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from studio.api import create_app
from studio.config import Config
from studio.db import Job, bootstrap, create_schema, db, engine


def _thumbnail_fixture(session, conf, editor, job_id, version_id, key, sha, size):
    from PIL import Image
    from studio.campaigns import apply_import, create_campaign, load_seed, pin_job_to_idea_revision, preview_import
    from studio.contracts import digest
    from studio.db import CampaignIdea, DeliverySet, DeliveryVariant, MediaAsset, ProductionTarget, Project, uid
    from studio.platform_profiles import resolve_profile
    from studio.storage import artifact_path, file_hash

    ws = editor.workspace_id
    camp = create_campaign(session, ws, campaign_key="ultrion-tech-v1", name="Offline L1 fixture",
                           audience="Fixture", brand_name="Ultrion Tech")
    seed = load_seed()
    apply_import(session, ws, camp, editor.id, seed, preview_import(session, ws, camp, seed)["preview_digest"])
    idea = session.query(CampaignIdea).filter_by(campaign_id=camp.id, bank_id="L1").one()
    pin_job_to_idea_revision(session, ws, job_id, idea.current_revision_id)
    profile = resolve_profile(session, platform="youtube", surface="standard")
    target = ProductionTarget(workspace_id=ws, job_id=job_id, platform_profile_id=profile.id,
                              profile_snapshot_hash=profile.profile_hash, export_only=True)
    group = DeliverySet(workspace_id=ws, job_id=job_id, source_version_id=version_id, set_number=1,
                        manifest_sha256=sha, status="ready_for_approval")
    project = Project(workspace_id=ws, user_id=editor.id, name="Fictional assets")
    session.add_all([project, target, group])
    session.flush()
    session.add(DeliveryVariant(
        workspace_id=ws, job_id=job_id, delivery_set_id=group.id, target_id=target.id,
        source_version_id=version_id, platform="youtube", surface="standard", width=640,
        height=360, fps=30, codec="h264", duration_ms=390000, media_sha256=sha, storage_key=key,
        metadata_json={"title":"Fixture L1"}, metadata_sha256=digest({"title":"Fixture L1"}),
        profile_snapshot_hash=profile.profile_hash, adaptation_strategy="copy", render_fingerprint=sha,
        file_size=size, status="export_only", qa_json={"passed": True, "publication_blockers":[]},
    ))
    asset_id = uid()
    path = artifact_path(conf, f"{ws}/{asset_id}")
    Image.new("RGB", (1280, 720), "#1D4ED8").save(path, "PNG")
    cover_hash = file_hash(path)
    session.add(MediaAsset(id=asset_id, project_id=project.id, user_id=editor.id, label="Blue fixture",
                           source_type="fixture", role="reference", rights="authorized_reuse",
                           source_sha256=cover_hash, sha256=cover_hash, size=path.stat().st_size,
                           mime="image/png", details={}))
    from studio.db import CampaignIncident
    for index in range(201):
        session.add(CampaignIncident(
            id=f"incident-{index:03}", workspace_id=ws, campaign_id=camp.id,
            created_at="2026-12-22T10:00:00+00:00", issue_date="2026-12-22",
            platform="offline", symptom=f"History sample {index:03}",
        ))
    return cover_hash, camp.id


def test_profile_boundaries(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    monkeypatch.delenv("STUDIO_ENABLE_LONG_PROGRAMS", raising=False)
    monkeypatch.syspath_prepend(str(Path("tests").resolve()))
    from campaign_fixture import build_fixture
    from studio.db import Artifact, CutSource, DeliveryVariant, Publication, User, Version, uid
    from studio.media.program_assembly import probe_media
    from studio.storage import store_file

    dist = Path("web/dist")
    assert (dist / "index.html").is_file(), "Build the web client before running the browser integration"
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        conf = Config(data_dir=tmp_path, permit_http=True, public_base_url=origin,
                      database_url="", encryption_key=None, environment_workspace="")
        create_schema(conf)
        slug = bootstrap(conf, "Fixture Workspace", "editor@example.test", "local-only-fake-password!")
        media, _, _, report = build_fixture(tmp_path / "media")
        sha = report["output_sha256"]
        job_id, version_id = uid(), uid()
        with db(conf, write=True) as session:
            editor = session.query(User).one()
            key = f"{editor.workspace_id}/{uid()}"
            store_file(conf, key, media, expected_sha256=sha)
            session.add(Job(id=job_id, user_id=editor.id, workspace_id=editor.workspace_id,
                            topic="Offline L1 timing fixture", status="awaiting_review", config={"entry_mode":"manual"},
                            active_version_id=version_id, applied={}, request_hash=sha, idempotency_key="preview",
                            reserved=0, priority=1))
            session.flush()
            session.add(Version(id=version_id, job_id=job_id, number=1, sha256=sha, spec={}, research={},
                                metadata_={"title":"L1 timing fixture"}, provenance={},
                                qa={"passed":True,"ffprobe":probe_media(media)}))
            session.flush()
            session.add(Artifact(version_id=version_id, kind="video", storage_key=key, sha256=sha,
                                 size=media.stat().st_size, mime="video/mp4", filename="L1.mp4"))
            cover_hash, campaign_id = _thumbnail_fixture(session, conf, editor, job_id, version_id, key, sha, media.stat().st_size)
        app = create_app(conf)
        app.mount("/assets", StaticFiles(directory=dist / "assets"))

        @app.get("/favicon.ico")
        @app.get("/logo.svg")
        @app.get("/favicon.svg")
        def logo(request: Request):
            return FileResponse(dist / ("favicon.svg" if request.url.path == "/favicon.ico" else request.url.path.lstrip("/")))

        @app.get("/")
        @app.get("/videos/"+job_id)
        @app.get("/campaigns/outcomes")
        @app.get("/usage")
        @app.get("/autopilot")
        def index():
            return FileResponse(dist / "index.html")

        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        # Closing a streaming video can reset a Windows Proactor socket before
        # Uvicorn receives connection_lost. Scope a selector loop to this thread.
        def serve_fixture():
            with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                runner.run(server.serve(sockets=[listener]))

        thread = threading.Thread(target=serve_fixture, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            subprocess.run(["node", "project/evidence/p8_browser_boundaries.mjs", origin, slug, job_id, campaign_id],
                           check=True, timeout=100, env={**os.environ, "NO_PROXY": "127.0.0.1"})
            with db(conf) as session:
                assert [(j.id,j.status) for j in session.query(Job)] == [(job_id,"awaiting_review")]
                assert session.query(Publication).count() == 0
                assert session.query(DeliveryVariant).one().cover_sha256 == cover_hash
                cut = session.query(CutSource).one()
                assert cut.parent_version_id == version_id and cut.parent_sha256 == sha
                assert cut.source_ranges == [{"start_ms":210000,"end_ms":255000}]
                assert cut.caption_decisions["cues"] == [{"start_ms":0,"end_ms":3000,"text":"How to choose"}]
                assert cut.crop_spec["mode"] == "center_crop" and cut.status == "draft"
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()
            engine(conf.dsn).dispose()
