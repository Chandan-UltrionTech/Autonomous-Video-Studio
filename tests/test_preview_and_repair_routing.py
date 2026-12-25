from __future__ import annotations

import io
import zipfile
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from studio.agents.runtime import AgentRuntime
from studio.agents.services.artifact_store import checkpoint_program_plan, save_creative_artifact
from studio.agents.services.preview_render import preview_settings, render_studio_preview
from studio.api import create_app
from studio.config import Config
from studio.contracts import Error, ReleaseMetadata, canonical, digest
from studio.db import CreativeArtifact, Job, ProductionRun, Review, Version, bootstrap, create_schema, db
from studio.media.sandbox_runner import dynamic_renderer_status, render_authored_project
from studio.providers.coding_driver import CodingAgentDriver
from studio.worker import Worker

from tests.test_langgraph_multi_agent import _install_fixture_providers
from tests.test_langgraph_recovery_and_scenarios import _setup_client


def _scene_js_bytes(*, black: bool = False, label: str = "OK") -> bytes:
    if black:
        return (
            b"export function renderScene(ctx, t, dur, w, h) {\n"
            b"  ctx.fillStyle = '#000000';\n"
            b"  ctx.fillRect(0, 0, w, h);\n"
            b"}\n"
        )
    return (
        b"export function renderScene(ctx, t, dur, w, h) {\n"
        b"  ctx.fillStyle = '#185c54';\n"
        b"  ctx.fillRect(0, 0, w, h);\n"
        b"  ctx.fillStyle = '#ffffff';\n"
        b"  ctx.fillRect(40 + ((t * 60) % 80), 80, 120, 120);\n"
        b"  ctx.font = 'bold 28px sans-serif';\n"
        + f"  ctx.fillText({label!r}, 40, 260);\n".encode("utf-8")
        + b"}\n"
    )


def _scene_bundle(job_id: str, attempt_id: str, spec_sha: str, brief_sha: str, *, black: bool = False, label: str = "OK"):
    scene_js = _scene_js_bytes(black=black, label=label)
    main_js = (
        b"import { renderScene } from './scenes/scene.js';\n"
        b"const canvas = document.createElement('canvas'); document.body.appendChild(canvas);\n"
        b"window.__AVS_RENDER_FRAME__ = async (i, t, dur, w, h) => {\n"
        b"  canvas.width = w; canvas.height = h;\n"
        b"  renderScene(canvas.getContext('2d'), t, dur, w, h);\n"
        b"};\nwindow.__AVS_READY__ = true;\n"
    )
    html = b"<!doctype html><html><body style='margin:0;background:#000;overflow:hidden'><script type='module' src='./src/main.js'></script></body></html>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("index.html", html)
        zf.writestr("src/main.js", main_js)
        zf.writestr("src/scenes/scene.js", scene_js)
    archive = buf.getvalue()
    manifest = {
        "schema_version": "2.0.0",
        "job_id": job_id,
        "attempt_id": attempt_id,
        "video_spec_sha256": spec_sha,
        "director_brief_sha256": brief_sha,
        "provider_id": "openai_agents",
        "provider_model_id": "gpt-6-sol",
        "remote_session_id": f"rem:{attempt_id}",
        "runtime": {"engine": "web_canvas", "version": "1.0.0", "render_command": "avs-web-render", "working_directory": ".", "output": "video.mp4"},
        "generated_source_files": [
            {"path": "index.html", "sha256": sha256(html).hexdigest(), "purpose": "entry"},
            {"path": "src/main.js", "sha256": sha256(main_js).hexdigest(), "purpose": "bootstrap"},
            {"path": "src/scenes/scene.js", "sha256": sha256(scene_js).hexdigest(), "purpose": "scene"},
        ],
        "assets": [],
        "requested_settings": {},
        "applied_settings": {},
        "render_mode": "hybrid",
        "status": "project_ready",
        "rendered_mp4_sha256": None,
        "source_artifact_sha256": sha256(archive).hexdigest(),
    }
    return archive, manifest


def _full_project_bundle(job_id: str, attempt_id: str, spec: dict, spec_sha: str, brief_sha: str, *, black: bool = False, render_mode: str = "hybrid"):
    main_js = (
        b"const canvas = document.createElement('canvas'); canvas.style.display='block'; document.body.appendChild(canvas);\n"
        b"window.__AVS_RENDER_FRAME__ = async (i, t, dur, w, h) => {\n"
        b"  canvas.width = w; canvas.height = h;\n"
        b"  const ctx = canvas.getContext('2d');\n"
        + (
            b"  ctx.fillStyle = (t < dur * 0.75) ? '#000000' : '#185c54'; ctx.fillRect(0, 0, w, h);\n"
            if black
            else b"  ctx.fillStyle = '#185c54'; ctx.fillRect(0, 0, w, h); ctx.fillStyle = '#fff'; ctx.fillRect(30 + (i * 2), 60, 90, 90);\n"
        )
        + b"};\nwindow.__AVS_READY__ = true;\n"
    )
    html = b"<!doctype html><html><body style='margin:0;background:#000;overflow:hidden'><script type='module' src='./src/main.js'></script></body></html>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("index.html", html)
        zf.writestr("src/main.js", main_js)
        zf.writestr("video_spec.json", canonical(spec))
    archive = buf.getvalue()
    manifest = {
        "schema_version": "2.0.0",
        "job_id": job_id,
        "attempt_id": attempt_id,
        "video_spec_sha256": spec_sha,
        "director_brief_sha256": brief_sha,
        "provider_id": "openai_agents",
        "provider_model_id": "gpt-6-sol",
        "remote_session_id": f"rem:{attempt_id}",
        "runtime": {"engine": "web_canvas", "version": "1.0.0", "render_command": "avs-web-render", "working_directory": ".", "output": "video.mp4"},
        "generated_source_files": [
            {"path": "index.html", "sha256": sha256(html).hexdigest(), "purpose": "entry"},
            {"path": "src/main.js", "sha256": sha256(main_js).hexdigest(), "purpose": "main"},
        ],
        "assets": [],
        "requested_settings": {},
        "applied_settings": {},
        "render_mode": render_mode,
        "status": "project_ready",
        "rendered_mp4_sha256": None,
        "source_artifact_sha256": sha256(archive).hexdigest(),
    }
    return archive, manifest


@pytest.fixture
def preview_run(tmp_path, monkeypatch):

    conf = Config(data_dir=tmp_path, database_url="", permit_http=True)
    create_schema(conf)
    bootstrap(conf, "prev-ws", "prev@example.test", "PreviewPassphrase123!")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-openai-key")
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    app = create_app(conf)
    headers = {"X-Studio-Request": "1"}
    with TestClient(app) as client:
        assert client.post("/api/v1/auth/login", headers=headers, json={
            "workspace": "prev-ws", "email": "prev@example.test", "password": "PreviewPassphrase123!",
        }).status_code == 200
        proj = client.post("/api/v1/projects", headers=headers | {"Idempotency-Key": "p-prev"}, json={"name": "Preview Matrix"}).json()["data"]
        job_resp = client.post("/api/v1/videos", headers=headers | {"Idempotency-Key": "j-prev"}, json={
            "topic": "Ocean currents", "project_id": proj["id"], "target_duration_seconds": 3,
        })
        assert job_resp.status_code == 202
        job_id = job_resp.json()["data"]["job_id"]

    with db(conf, write=True) as session:
        job = session.get(Job, job_id)
        job.spec = {
            "schema_version": "1.0.0", "job_id": job.id, "topic": "Ocean currents", "genre": "educational",
            "style_id": "motion_graphics", "language": "en", "duration_target_seconds": 3,
            "format": {"width": 1080, "height": 1920, "fps": 24},
            "title": "Ocean", "hook": "Currents", "story_beats": ["Flow"],
            "scenes": [{"id": "s1", "start_seconds": 0, "end_seconds": 3, "purpose": "Intro",
                        "visual_direction": "Waves", "narration": "", "camera": "static",
                        "animation": "drift", "transition": "cut", "sfx": [], "music_cue": "calm",
                        "caption_text": "Ocean", "source_claim_ids": []}],
            "source_claims": [],
            "audio_plan": {"voice_id": "system", "music_rights_profile": "original"},
            "publishing": {"requires_human_approval": True, "suggested_title": "Ocean", "suggested_caption": "Currents"},
        }
        job.brief = "Clean portrait animation."
        job.status = "generating"
        run = ProductionRun(
            id=str(uuid4()), workspace_id=job.workspace_id, project_id=job.project_id,
            job_id=job.id, graph_name="avs_video_production", thread_id=f"thread:{job_id}",
            status="running", current_node="video_coding", graph_version="2.0.0",
        )
        session.add(run)
        session.flush()
        run_id = run.id
        job_snap = session.get(Job, job_id)

    rt = AgentRuntime(conf, workspace_id=job_snap.workspace_id, project_id=job_snap.project_id, job_id=job_id, production_run_id=run_id)
    return conf, rt, job_snap, job_id, run_id


def test_program_checkpoint_replay_revision_and_scope(preview_run):
    conf, rt, job, job_id, run_id = preview_run
    original = {"program_id": job_id, "chapters": [{"id": "intro"}]}
    first = checkpoint_program_plan(conf, rt, original)
    assert checkpoint_program_plan(conf, rt, original) == first
    with pytest.raises(ValueError, match="active production run"):
        checkpoint_program_plan(conf, rt, dict(original, program_id=str(uuid4())))
    changed = checkpoint_program_plan(conf, rt, dict(original, chapters=[{"id": "edit"}]))
    with db(conf, write=True) as session:
        prior = session.get(CreativeArtifact, first)
        revision = session.get(CreativeArtifact, changed)
        assert prior.payload == original and prior.version_number == 1
        assert revision.parent_artifact_id == first and revision.version_number == 2
        assert revision.production_run_id == run_id
        session.get(Job, job_id).status = "canceled"
    from studio.contracts import Error
    with pytest.raises(Error) as caught:
        checkpoint_program_plan(conf, rt, original)
    assert caught.value.code == "LEASE_LOST"


def test_preview_profiles_execution_paths_and_unsupported_routes(tmp_path, monkeypatch, preview_run):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required")
    conf, rt, job_snap, job_id, run_id = preview_run
    attempt_id = str(uuid4())
    archive, manifest = _full_project_bundle(
        job_id, attempt_id, job_snap.spec, sha256(canonical(job_snap.spec)).hexdigest(),
        sha256((job_snap.brief or "").encode()).hexdigest(), black=False,
    )
    src_art = save_creative_artifact(
        conf, workspace_id=job_snap.workspace_id, project_id=job_snap.project_id, job_id=job_id,
        production_run_id=run_id, agent_run_id=None, artifact_type="scene_source_task", payload={"scope": "full_project"}, producer_agent="video_coder",
    )

    # All 3 profiles + multiple execution paths
    expected_widths = {"fast": 324, "balanced": 432, "studio": 540}
    seen_artifacts = {}
    for profile, exec_mode in [("fast", "auto"), ("balanced", "self_hosted"), ("studio", "hybrid"), ("fast", "cloud")]:
        opts = {"width": 1080, "height": 1920, "fps": 24, "crf": 22, "codec": "h264", "narration": False, "caption": False, "music": "off", "preset": profile}
        res = render_studio_preview(
            conf, rt, job_snap, manifest=manifest, archive=archive, options=opts,
            inventory={"assets": [], "tts_provider": "none"}, stems_dir=None, source_artifacts=[src_art.id],
            execution_mode=exec_mode,
        )
        assert res["passed"] is True
        seen_artifacts[(profile, exec_mode)] = res["artifact_id"]

    # Replay hits cached CreativeArtifact cleanly (restart / idempotent reuse)
    replay = render_studio_preview(
        conf, rt, job_snap,
        manifest=manifest,
        archive=archive,
        options={"width": 1080, "height": 1920, "fps": 24, "crf": 22, "codec": "h264", "narration": False, "caption": False, "music": "off", "preset": "studio"},
        inventory={"assets": [], "tts_provider": "none"},
        stems_dir=None,
        source_artifacts=[src_art.id],
        execution_mode="hybrid",
    )
    assert replay["artifact_id"] == seen_artifacts[("studio", "hybrid")]

    # Cloud execution path with valid cloud MP4
    cloud_out = tmp_path / "cloud_src"
    cloud_render = render_authored_project(
        job_snap.spec, canonical(manifest), archive, cloud_out,
        options={"width": 360, "height": 640, "fps": 24, "narration": False, "caption": False, "music": "off"},
    )
    cloud_res = render_studio_preview(
        conf, rt, job_snap,
        manifest=manifest,
        archive=archive,
        options={"width": 360, "height": 640, "fps": 24, "crf": 22, "codec": "h264", "narration": False, "caption": False, "music": "off", "preset": "balanced"},
        inventory={"assets": [], "tts_provider": "none"},
        stems_dir=None,
        source_artifacts=[src_art.id],
        execution_mode="cloud",
        cloud_mp4_bytes=cloud_render["files"]["video"].read_bytes(),
    )
    assert cloud_res["passed"] and cloud_res["execution_path"] == "cloud_mp4"

    with db(conf) as session:
        for (profile, _mode), art_id in seen_artifacts.items():
            art = session.get(CreativeArtifact, art_id)
            assert art.payload["preview_profile"] == profile
            assert art.payload["width"] == expected_widths[profile]

    # Unsupported routes, profiles, engines, and legacy repair block cleanly
    with pytest.raises(Error) as bad_route:
        render_studio_preview(
            conf, rt, job_snap, manifest=manifest, archive=archive,
            options={"width": 360, "height": 640, "fps": 24, "preset": "fast"},
            inventory={"assets": []}, stems_dir=None, source_artifacts=[src_art.id], execution_mode="quantum_edge",
        )
    assert bad_route.value.code == "PREVIEW_ROUTE_UNSUPPORTED"

    with pytest.raises(Error) as bad_prof:
        preview_settings({"width": 1080, "height": 1920}, profile="ultra_8k")
    assert bad_prof.value.code == "PREVIEW_PROFILE_UNSUPPORTED"

    unsupported_manifest = manifest | {"runtime": manifest["runtime"] | {"engine": "unreal_cloud"}}
    with pytest.raises(Error) as bad_engine:
        render_studio_preview(
            conf, rt, job_snap, manifest=unsupported_manifest, archive=archive,
            options={"width": 360, "height": 640, "fps": 24, "narration": False, "caption": False, "music": "off", "preset": "fast"},
            inventory={"assets": [], "tts_provider": "none"}, stems_dir=None, source_artifacts=[src_art.id], execution_mode="hybrid",
        )
    assert bad_engine.value.code == "UNSUPPORTED_CAPABILITY"

    # Legacy workflow cannot auto-route preview failure into repair
    legacy_job = SimpleNamespace(
        id=job_id, workspace_id=job_snap.workspace_id, project_id=job_snap.project_id,
        spec=job_snap.spec, config={"execution": {"workflow_engine": "legacy"}, "generation": {"preset": "balanced"}, "stage2": {"execution_mode": "hybrid"}},
        applied={"langgraph_repair_cycle": 0}, reserved=5.0,
    )
    black_archive, black_manifest = _full_project_bundle(
        job_id, str(uuid4()), job_snap.spec, sha256(canonical(job_snap.spec)).hexdigest(),
        sha256((job_snap.brief or "").encode()).hexdigest(), black=True,
    )
    with pytest.raises(Error) as legacy_err:
        render_studio_preview(
            conf, rt, legacy_job, manifest=black_manifest, archive=black_archive,
            options={"width": 360, "height": 640, "fps": 24, "narration": False, "caption": False, "music": "off", "preset": "fast"},
            inventory={"assets": [], "tts_provider": "none"}, stems_dir=None, source_artifacts=[src_art.id],
            execution_mode="hybrid", permit_repair_on_failure=True,
        )
    assert legacy_err.value.code == "PREVIEW_REPAIR_UNSUPPORTED"


def test_actionable_preview_failure_routes_to_bounded_repair_and_preserves_unaffected_assets(tmp_path, monkeypatch):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required")

    conf, client, proj_id = _setup_client(tmp_path, monkeypatch, "Repair WS")
    proj = {"id": proj_id}
    _install_fixture_providers(monkeypatch)

    # Track audio synthesis count to prove audio assets are preserved on visual preview repair
    from studio.media import tts_broker
    real_synth = tts_broker.synthesize_narration_stems
    tts_calls = 0

    def counting_synth(*args, **kwargs):
        nonlocal tts_calls
        tts_calls += 1
        return real_synth(*args, **kwargs)

    monkeypatch.setattr("studio.agents.specialists.audio_director.synthesize_narration_stems", counting_synth)

    coding_requests: list[dict] = []

    class PreviewRepairSceneDriver(CodingAgentDriver):
        provider_id = "openai_agents"

        def resolve_config(self, credentials, requested_model, effort):
            return requested_model or "gpt-6-sol", effort or "low"

        def validate_model(self, model, effort):
            return None

        def probe(self, credentials):
            return {"ok": True}

        def cancel_execution(self, credentials, remote_id):
            return True

        def recover_submission(self, credentials, attempt_ref):
            return None

        def start_execution(self, credentials, attempt_id, inputs, *, model=None):
            coding_requests.append({"attempt_id": attempt_id, "inputs": inputs})
            return {"remote_id": f"rem:{attempt_id}", "model": model or "gpt-6-sol"}

        def poll_execution(self, credentials, remote_id):
            return {"status": "completed", "usage": {"provider_cost_usd": 0.15, "cost_status": "observed"}}

        def collect_outputs(self, credentials, remote_id):
            req = next(item["inputs"] for item in coding_requests if f"rem:{item['inputs']['settings']['attempt_id']}" == remote_id)
            spec = req["spec"]
            scene = spec["scenes"][0]
            sid = scene["id"]
            with db(conf) as session:
                parent_job = session.get(Job, req["settings"]["job_id"])
                first_sid = (parent_job.spec or {}).get("scenes", [{}])[0].get("id")
            is_repair = bool(req.get("prior_sources"))
            black = (sid == first_sid) and not is_repair
            archive, manifest = _scene_bundle(
                req["settings"]["job_id"], req["settings"]["attempt_id"],
                req["settings"]["video_spec_sha256"], req["settings"]["director_brief_sha256"],
                black=black, label=f"R{len(coding_requests)}-{sid}",
            )
            return {"project.zip": archive, "production-manifest.json": canonical(manifest)}

    driver = PreviewRepairSceneDriver()
    monkeypatch.setattr("studio.agents.specialists.video_coder.get_coding_driver", lambda provider: driver)

    headers = {"X-Studio-Request": "1"}
    if True:
        queued = client.post(
            "/api/v1/videos",
            headers=headers | {"Idempotency-Key": "j-rep"},
            json={
                "topic": "Why fireflies glow at night",
                "project_id": proj["id"],
                "target_duration_seconds": 8,
                "generation": {"preset": "balanced", "max_cost": 4.0, "review_creative_plan": False, "render": {"width": 720, "height": 1280, "fps": 24, "narration": True, "caption": False, "music": "off"}},
                "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "execution_mode": "hybrid"},
                "execution": {"workflow_engine": "langgraph_v1", "scene_parallel": True, "max_repair_cycles": 1},
            },
        )
        assert queued.status_code == 202, queued.text
        job_id = queued.json()["data"]["job_id"]

        # Ensure exact two-scene spec so scene-1 fails preview blackdetect while scene-2 stays healthy
        worker = Worker(conf)

        for _ in range(10):
            if not worker.process_one():
                break
            with db(conf) as session:
                row = session.get(Job, job_id)
                if row.status in {"awaiting_review", "failed", "blocked_external"}:
                    break

        with db(conf) as session:
            row = session.get(Job, job_id)
            assert row.status == "awaiting_review", row.error
            assert int(row.applied.get("langgraph_repair_cycle") or 0) == 1
            ver = session.get(Version, row.active_version_id)
            assert ver.number == 1
            assert session.scalar(select(Review).where(Review.version_id == ver.id, Review.decision == "approve", Review.revoked_at.is_(None))) is None
            assert ver.provenance.get("repaired_from_preview_failure") is True
            assert ver.provenance.get("repair_cycle") == 1

        # Cycle 0 authored both scenes (s1 + s2), while Cycle 1 repaired ONLY affected scene(s) using prior_sources!
        repaired_requests = [r for r in coding_requests if r["inputs"].get("prior_sources")]
        assert len(repaired_requests) == 1
        assert "src/scenes/scene.js" in repaired_requests[0]["inputs"]["prior_sources"]
        # Audio synthesis ran only once in cycle 0 and was preserved cleanly across cycle 1 repair!
        assert tts_calls == 1

        # Verify exact-hash approval gate blocks mismatched hash, accepts v1, and targeted scene regen yields immutable v2 awaiting fresh approval
        ver_meta = ver.metadata_
        ver_meta_sha = digest(ReleaseMetadata.model_validate(ver_meta).binding())
        pub_blocked = client.post(
            f"/api/v1/videos/{job_id}/reviews",
            headers=headers | {"Idempotency-Key": "rev-bad"},
            json={
                "asset_version_id": ver.id, "artifact_sha256": "0" * 64,
                "metadata": ver_meta, "metadata_sha256": ver_meta_sha,
                "decision": "approve", "confirm_publish_policy": True,
            },
        )
        assert pub_blocked.status_code == 409

        approved_v1 = client.post(
            f"/api/v1/videos/{job_id}/reviews",
            headers=headers | {"Idempotency-Key": "rev-v1"},
            json={
                "asset_version_id": ver.id, "artifact_sha256": ver.sha256,
                "metadata": ver_meta, "metadata_sha256": ver_meta_sha,
                "decision": "approve", "confirm_publish_policy": True,
            },
        )
        assert approved_v1.status_code == 200, approved_v1.text
        assert client.get(f"/api/v1/videos/{job_id}").json()["data"]["status"] == "approved"

        first_sid = client.get(f"/api/v1/videos/{job_id}").json()["data"]["spec"]["scenes"][0]["id"]
        regen = client.post(
            f"/api/v1/videos/{job_id}/scenes/{first_sid}/regenerate",
            headers=headers,
            json={"expected_base_version_id": ver.id, "reason": "Refine opening title brightness"},
        )
        assert regen.status_code == 202, regen.text

        for _ in range(10):
            if not worker.process_one():
                break
            with db(conf) as session:
                row = session.get(Job, job_id)
                if row.status in {"awaiting_review", "failed", "blocked_external"}:
                    break

        with db(conf) as session:
            row = session.get(Job, job_id)
            assert row.status == "awaiting_review", row.error
            versions = list(session.scalars(select(Version).where(Version.job_id == job_id).order_by(Version.number.asc())))
            assert len(versions) == 2
            assert versions[0].id != versions[1].id
            assert versions[0].sha256 != versions[1].sha256
            assert versions[1].number == 2
            assert versions[1].provenance.get("parent_version_id") == versions[0].id
            assert session.scalar(select(Review).where(Review.version_id == versions[1].id, Review.decision == "approve", Review.revoked_at.is_(None))) is None
            # Old approval for v1 does NOT approve v2
            stale_try = client.post(
                f"/api/v1/videos/{job_id}/reviews",
                headers=headers | {"Idempotency-Key": "rev-stale-v1"},
                json={
                    "asset_version_id": versions[1].id, "artifact_sha256": versions[0].sha256,
                    "metadata": versions[1].metadata_,
                    "metadata_sha256": digest(ReleaseMetadata.model_validate(versions[1].metadata_).binding()),
                    "decision": "approve", "confirm_publish_policy": True,
                },
            )
            assert stale_try.status_code == 409


def test_preview_repair_budget_exhaustion_and_restart_retry(tmp_path, monkeypatch):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required")

    conf, client, proj_id = _setup_client(tmp_path, monkeypatch, "Budget WS")
    proj = {"id": proj_id}
    _install_fixture_providers(monkeypatch)

    class ExpensiveFailingDriver(CodingAgentDriver):
        provider_id = "openai_agents"

        def resolve_config(self, credentials, requested_model, effort):
            return requested_model or "gpt-6-sol", effort or "low"

        def validate_model(self, model, effort):
            return None

        def probe(self, credentials):
            return {"ok": True}

        def cancel_execution(self, credentials, remote_id):
            return True

        def recover_submission(self, credentials, attempt_ref):
            return None

        def start_execution(self, credentials, attempt_id, inputs, *, model=None):
            return {"remote_id": f"rem:{attempt_id}", "model": model or "gpt-6-sol"}

        def poll_execution(self, credentials, remote_id):
            # Exhaust nearly full $0.25 reservation on cycle 0 so zero budget remains for repair
            return {"status": "completed", "usage": {"provider_cost_usd": 0.25, "cost_status": "observed"}}

        def collect_outputs(self, credentials, remote_id):
            attempt_id = remote_id.split(":", 1)[1]
            with db(conf) as session:
                job = session.scalar(select(Job))
                spec = job.spec
                brief_sha = sha256((job.brief or "").encode()).hexdigest()
                archive, manifest = _full_project_bundle(
                    job.id, attempt_id, spec, sha256(canonical(spec)).hexdigest(), brief_sha, black=True,
                )
            return {"project.zip": archive, "production-manifest.json": canonical(manifest)}

    driver = ExpensiveFailingDriver()
    monkeypatch.setattr("studio.agents.specialists.video_coder.get_coding_driver", lambda provider: driver)

    headers = {"X-Studio-Request": "1"}
    if True:
        queued = client.post(
            "/api/v1/videos",
            headers=headers | {"Idempotency-Key": "j-bud"},
            json={
                "topic": "Why fireflies glow at night",
                "project_id": proj["id"],
                "target_duration_seconds": 4,
                "generation": {"preset": "balanced", "max_cost": 0.25, "review_creative_plan": False, "render": {"narration": False, "caption": False, "music": "off"}},
                "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "execution_mode": "hybrid"},
                "execution": {"workflow_engine": "langgraph_v1", "scene_parallel": False, "max_repair_cycles": 1},
            },
        )
        assert queued.status_code == 202, queued.text
        job_id = queued.json()["data"]["job_id"]

    # Inject one retryable Error interruption during critic so worker checkpoint restart & retry is exercised
    from studio.agents.graphs import production as lg_prod
    original_critic = lg_prod.run_film_critic
    injected = False

    def flaky_once(*args, **kwargs):
        nonlocal injected
        if not injected:
            injected = True
            raise Error("STAGE_OUTPUT_INVALID", "simulated interruption", 500, False)
        return original_critic(*args, **kwargs)

    # Exercise retry path with fresh budget ceiling after transient/quota stop
    monkeypatch.setattr("studio.agents.graphs.production.run_film_critic", flaky_once)

    worker = Worker(conf)
    for _ in range(10):
        if not worker.process_one():
            break
        with db(conf) as session:
            row = session.get(Job, job_id)
            if row.status in {"failed", "awaiting_review", "blocked_external"}:
                break

    with db(conf) as session:
        row = session.get(Job, job_id)
        assert row.status == "failed", row.status
        assert row.error and row.error.get("code") == "QUOTA_EXCEEDED"
        assert session.scalar(select(Version).where(Version.job_id == job_id)) is None

    # Now exercise restart & manual retry on a recoverable transient error (with healthy coding after retry)
    if True:
        queued_retry = client.post(
            "/api/v1/videos",
            headers=headers | {"Idempotency-Key": "j-retry"},
            json={
                "topic": "Why fireflies glow at night",
                "project_id": proj["id"],
                "target_duration_seconds": 4,
                "generation": {"preset": "fast", "max_cost": 4.0, "review_creative_plan": False, "render": {"narration": False, "caption": False, "music": "off"}},
                "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "execution_mode": "hybrid"},
                "execution": {"workflow_engine": "langgraph_v1", "scene_parallel": False, "max_repair_cycles": 1},
            },
        )
        assert queued_retry.status_code == 202
        retry_job_id = queued_retry.json()["data"]["job_id"]

        # Re-bind collect_outputs so cycle 0 passes preview after transient critic interruption + retry
        monkeypatch.setattr(
            driver,
            "collect_outputs",
            lambda creds, remote_id: {
                "project.zip": _full_project_bundle(
                    retry_job_id,
                    remote_id.split(":", 1)[1],
                    client.get(f"/api/v1/videos/{retry_job_id}").json()["data"]["spec"],
                    sha256(canonical(client.get(f"/api/v1/videos/{retry_job_id}").json()["data"]["spec"])).hexdigest(),
                    sha256((client.get(f"/api/v1/videos/{retry_job_id}").json()["data"].get("brief") or "").encode()).hexdigest(),
                    black=False,
                )[0],
                "production-manifest.json": canonical(
                    _full_project_bundle(
                        retry_job_id,
                        remote_id.split(":", 1)[1],
                        client.get(f"/api/v1/videos/{retry_job_id}").json()["data"]["spec"],
                        sha256(canonical(client.get(f"/api/v1/videos/{retry_job_id}").json()["data"]["spec"])).hexdigest(),
                        sha256((client.get(f"/api/v1/videos/{retry_job_id}").json()["data"].get("brief") or "").encode()).hexdigest(),
                        black=False,
                    )[1]
                ),
            },
        )
        injected = False
        # First pass hits injected StageOutputInvalid at creative_critic -> failed -> retry endpoint -> completes cleanly
        saw_failed = False
        for _ in range(10):
            worker.process_one()
            with db(conf) as session:
                row = session.get(Job, retry_job_id)
                if row.status == "failed":
                    saw_failed = True
                    break
                if row.status == "awaiting_review":
                    break
        assert saw_failed
        retried = client.post(f"/api/v1/videos/{retry_job_id}/retry", headers=headers)
        assert retried.status_code == 200, retried.text
        for _ in range(10):
            if not worker.process_one():
                break
            with db(conf) as session:
                row = session.get(Job, retry_job_id)
                if row.status in {"awaiting_review", "failed"}:
                    break
        with db(conf) as session:
            row = session.get(Job, retry_job_id)
            assert row.status == "awaiting_review", row.error
            ver = session.get(Version, row.active_version_id)
            assert ver.number == 1
            assert session.scalar(select(Review).where(Review.version_id == ver.id, Review.decision == "approve", Review.revoked_at.is_(None))) is None


def test_managed_program_interruption(preview_run, monkeypatch, tmp_path):
    import subprocess

    from studio.agents.services import scene_scheduler
    from studio.agents.specialists import video_coder
    from studio.workspace import production

    from tests.campaign_fixture import L1_CHAPTERS

    conf, runtime, job, job_id, run_id = preview_run
    opts = dict(width=640, height=360, fps=30, crf=26, codec="h264", music="off", narration=True, caption=True)
    scenes = [job.spec["scenes"][0] | dict(id=sid, start_seconds=a/1000, end_seconds=b/1000,
              caption_text=label, narration=label) for sid, label, a, b, _, _ in L1_CHAPTERS]
    shots = [dict(scene_id=s["id"], start_frame=round(s["start_seconds"]*30),
                  duration_frames=round((s["end_seconds"]-s["start_seconds"])*30)) for s in scenes]
    attempt = str(uuid4())
    monkeypatch.setenv("STUDIO_ENABLE_LONG_PROGRAMS", "1")
    monkeypatch.setattr(video_coder, "resolve", lambda *args, **kw: ("openai_agents", None, {}))
    with db(conf, write=True) as session:
        session.get(ProductionRun, run_id).graph_version = "3.0.0"
        job = session.get(Job, job_id)
        job.spec = job.spec | dict(scenes=scenes, duration_target_seconds=390, format=opts)
        job.attempt_ref, job.stage2_model = attempt, "gpt-6-sol"
        job.config = job.config | dict(execution={"graph_version": "3.0.0"}, production_profile={"kind": "long"}, target_duration_seconds=390,
                                       generation={"preset": "fast"}, stage2={"execution_mode": "hybrid"})
        job.applied = job.applied | dict(langgraph_managed_attempt=attempt,
                                         model_selection={"stage2": {"provider": "openai_agents"}}, render=opts, managed_budget_cents=600, managed_attempt_committed_cents=600,
                                         managed_reserved_cents=600, cp2={"committed_runtime": {"runtime": "web_canvas"}})
    calls, renders = [], []

    def workspace(conf, rt, job, ref, provider, creds, inputs, model, *, chapter_attempt):
        assert ref == attempt and inputs["spec"]["duration_target_seconds"] <= 180
        scene, = inputs["spec"]["scenes"]
        calls.append(scene["id"])
        settings = inputs["settings"]
        archive, manifest = _scene_bundle(job.id, chapter_attempt, settings["video_spec_sha256"],
                                          settings["director_brief_sha256"], label=scene["narration"])
        return manifest["remote_session_id"], {"usage": {}}, {
            "project.zip": archive, "production-manifest.json": canonical(manifest)}

    def isolated_fixture(project, manifest, options, duration, audio, out):
        if len(renders) == 3 and interrupted[0]:
            raise RuntimeError("fixture interruption")
        renders.append(duration)
        path = out/"visual.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=640x360:r=30:d={duration}",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)], check=True)
        return path

    monkeypatch.setattr(production, "produce", workspace)
    monkeypatch.setattr(scene_scheduler, "_render_web_canvas", isolated_fixture)
    stems = tmp_path/"program"/"broker_stems"/"assets"/"audio"
    stems.mkdir(parents=True)
    assets = []
    for i, scene in enumerate(scenes):
        name = f"voice{i}.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        f"sine=frequency={300+100*i}:sample_rate=48000:duration={scene['end_seconds']-scene['start_seconds']}",
                        str(stems/name)], check=True)
        assets.append(dict(kind="narration", scene_id=scene["id"], path="assets/audio/"+name,
                           start_seconds=scene["start_seconds"], duration_seconds=scene["end_seconds"]-scene["start_seconds"]))
    interrupted = [True]

    def execute():
        return video_coder.run_video_coder(
            conf, runtime=runtime, job=job, scene_parallel=True, creative_bible=SimpleNamespace(
                title="L1", visual_language="flat", color_palette=["blue"]),
            continuity=SimpleNamespace(global_invariants=[], model_dump=lambda **kw: {}),
            shot_plan=SimpleNamespace(model_dump=lambda **kw: opts | {"shots": shots}),
            inventory={"assets": assets, "tts_provider": "test_fixture"}, work_dir=tmp_path/"program", attempt_ref=attempt,
            repair_error=None)

    with pytest.raises(RuntimeError, match="fixture interruption"):
        execute()
    assert len(renders) == 3
    interrupted[0] = False
    from studio.media import sandbox_runner

    write_json = sandbox_runner._write_json
    removed = []

    def remove_empty_stage(path, payload):
        write_json(path, payload)
        if path.name == sandbox_runner.FILE_NAMES["manifest"]:
            for stage in (tmp_path/"program").glob(".pending-*"):
                stage.rmdir()
                removed.append(stage)

    monkeypatch.setattr(sandbox_runner, "_write_json", remove_empty_stage)
    job.spec["scenes"][1]["narration"] = "Edited chapter"
    with db(conf, write=True) as session:
        session.get(Job, job_id).spec = job.spec
    result = execute()
    assert {r["scene_id"] for r in result["rendered_scenes"] if r["reused"]} == {"ch1", "ch3"}
    assert len(removed) == 1
    assert calls.count("ch2") == 2 and len(calls) == 7
    assert result["qa"]["passed"], result["qa"].get("errors")
    assert (tmp_path/"program"/"agent_project.zip").is_file()
    from pathlib import Path

    master = Path(result["render_dir"])
    assert (master/"video.mp4").is_file() and (master/"project.zip").is_file()
    assert "00:03:30.000" in (master/"captions.vtt").read_text()
    assert (master/"agent_project.zip").read_bytes() == (tmp_path/"program"/"agent_project.zip").read_bytes()
