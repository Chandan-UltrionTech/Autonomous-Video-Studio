"""Run after npm --prefix web run build. Only loopback, scratch SQLite and no workers."""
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
from studio.db import Job, bootstrap, create_schema, db


def test_campaign_browser(tmp_path, monkeypatch, campaign_master):
    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    monkeypatch.delenv("STUDIO_ENABLE_LONG_PROGRAMS", raising=False)
    dist = Path("web/dist")
    assert (dist / "index.html").is_file(), "Build the web client before running the browser integration"
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        conf = Config(data_dir=tmp_path, permit_http=True, public_base_url=origin,
                      database_url="", encryption_key=None, environment_workspace="")
        create_schema(conf)
        slug = bootstrap(conf, "Fixture Workspace", "editor@example.test", "local-only-fake-password!")
        app = create_app(conf)
        app.mount("/assets", StaticFiles(directory=dist / "assets"))

        @app.get("/favicon.ico")
        @app.get("/logo.svg")
        @app.get("/favicon.svg")
        def logo(request: Request):
            return FileResponse(dist / ("favicon.svg" if request.url.path == "/favicon.ico" else request.url.path.lstrip("/")))

        @app.get("/")
        @app.get("/videos/{identifier}")
        @app.get("/publishing")
        @app.get("/campaigns")
        @app.get("/campaigns/outcomes")
        def index():
            return FileResponse(dist / "index.html")

        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False, timeout_graceful_shutdown=5))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            subprocess.run(["node", "web/tests/campaign-browser.mjs", origin, slug],
                           check=True, timeout=100, env={**os.environ, "NO_PROXY": "127.0.0.1"})
            with db(conf) as session:
                assert session.query(Job).count() == 0
            ids = seed_review(conf, campaign_master[0], tmp_path)
            subprocess.run(["node", "web/tests/review-loopback.mjs", origin, slug, *ids, str(tmp_path / "exports.txt")],
                           check=True, timeout=100, env={**os.environ, "NO_PROXY": "127.0.0.1"})
            from studio.db import Version

            with db(conf) as session:
                child_hashes = {v.sha256 for v in session.query(Version) if v.provenance.get("cut_id")}
                assert len(child_hashes) == 2
                assert child_hashes == set((tmp_path / "exports.txt").read_text().splitlines())
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


def seed_review(conf, master, tmp):
    from studio.db import (
        Account,
        Artifact,
        CampaignIdea,
        JobIdeaLink,
        MediaAsset,
        Project,
        Publication,
        Review,
        User,
        Version,
        uid,
    )
    from studio.demo_evidence import REQUIRED_S25_EVENTS, record_evidence_span, recording_plan
    from studio.media.program_assembly import generate_fixture_chapter_mp4, insert_recording, probe_media
    from studio.storage import store_file

    with db(conf, write=True) as session:
        user = session.query(User).one()
        ws = user.workspace_id
        project = Project(id=uid(), workspace_id=ws, user_id=user.id, name="Offline fixture")
        session.add(project)
        session.flush()

        def video(path, title, pairs):
            key = f"{ws}/{uid()}"
            sha, size = store_file(conf, key, path)
            job = Job(id=uid(), workspace_id=ws, user_id=user.id, active_version_id=uid(), project_id=project.id,
                      topic=title, display_title=title, status="awaiting_review", config={"entry_mode": "manual"},
                      applied={}, idempotency_key=uid(), request_hash=sha)
            session.add(job)
            session.flush()
            version = Version(id=job.active_version_id, job_id=job.id, number=1, sha256=sha, spec={"scenes": []},
                              research={}, qa={"ffprobe": probe_media(path)}, metadata_={},
                              provenance={"evidence_pairs": pairs})
            session.add(version)
            session.flush()
            session.add(Artifact(version_id=version.id, kind="video", storage_key=key, sha256=sha, size=size,
                                 mime="video/mp4", filename="video.mp4"))
            return job, version

        parent, parent_version = video(master, "L1", [])
        idea = session.query(CampaignIdea).filter_by(bank_id="L1").one()
        session.add(JobIdeaLink(workspace_id=ws, job_id=parent.id, campaign_id=idea.campaign_id,
                                idea_id=idea.id, idea_revision_id=idea.current_revision_id))
        captions = tmp / "master.vtt"
        captions.write_text("WEBVTT\n\n00:01:30.000 --> 00:01:36.000\nScore the work\n\n"
                            "00:03:30.000 --> 00:03:36.000\nCheck the invoice\n", encoding="utf8")
        caption_key = f"{ws}/{uid()}"
        caption_sha, caption_size = store_file(conf, caption_key, captions)
        session.add(Artifact(version_id=parent_version.id, kind="captions", storage_key=caption_key,
                             sha256=caption_sha, size=caption_size, mime="text/vtt", filename="master.vtt"))
        source, base, output = (tmp/name for name in ("capture.mp4", "base.mp4", "demo.mp4"))
        for path, color in [(source, "red"), (base, "blue")]:
            generate_fixture_chapter_mp4(path, width=160, height=90, fps=30, duration_seconds=3, color=color)
        aid = uid()
        sha, size = store_file(conf, f"{ws}/{aid}", source)
        session.add(MediaAsset(id=aid, project_id=project.id, user_id=user.id, label="Test capture", source_type="upload",
                               role="source", rights="authorized_reuse", source_sha256=sha, sha256=sha, size=size,
                               mime="video/mp4", details={"duration_seconds": 3}))
        idea = session.query(CampaignIdea).filter_by(bank_id="S25").one()
        idea.evidence_status = "cleared"
        span = record_evidence_span(session, workspace_id=ws, idea_id=idea.id, source_sha256=sha,
                                    source_artifact_id=aid, source_duration_ms=3000, in_ms=500, out_ms=1500,
                                    event_tags=list(REQUIRED_S25_EVENTS), clearance_status="cleared",
                                    cleared_by=user.id, feature_name="Invoice", claim="Fixture only")
        pair = insert_recording(base, source, output, sha256=sha, in_ms=500, out_ms=1500, final_ms=1000)
        demo, version = video(output, "S25", [pair | {"span_id": span.id, "events": span.event_tags}])
        demo.applied = {"recording_plan": recording_plan([(span, source)])}
        session.add(JobIdeaLink(workspace_id=ws, job_id=demo.id, campaign_id=idea.campaign_id,
                                idea_id=idea.id, idea_revision_id=idea.current_revision_id))
        review = Review(id=uid(), workspace_id=ws, job_id=demo.id, version_id=version.id, reviewer_id=user.id,
                        decision="approve", asset_hash=version.sha256, comments="Fixture", idempotency_key=uid(),
                        request_hash=sha, release={"privacy": "public"})
        session.add(review)
        for platform in ("youtube", "instagram"):
            yt = platform == "youtube"
            account = Account(id=uid(), workspace_id=ws, name=platform, platform=platform, remote_account_id=uid(),
                              status="ready" if yt else "permission_required", encrypted="fixture")
            session.add(account)
            session.flush()
            session.add(Publication(job_id=demo.id, version_id=version.id, workspace_id=ws, account_id=account.id,
                                    review_id=review.id, user_id=user.id, asset_hash=version.sha256, metadata_hash=sha,
                                    idempotency_key=uid(), request_hash=sha, status="published" if yt else "failed",
                                    remote_post_id="yt-existing" if yt else None))
        return parent.id, demo.id
