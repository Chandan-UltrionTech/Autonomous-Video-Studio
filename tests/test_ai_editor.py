"""End-to-end tests for the AI Agent Video Editor across deterministic, source-code, and generative routes."""

from __future__ import annotations

import base64
import json
import subprocess
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from studio import providers
from studio.api import create_app
from studio.config import Config
from studio.db import Artifact, Job, MediaAsset, ProviderOperation, Usage, User, Version, bootstrap, create_schema, db
from studio.editor_service import execute_edit_session, process_pending_edit
from studio.media.sandbox_runner import dynamic_renderer_status
from studio.providers import video_gen
from studio.storage import store_file

from tests.test_e2e_workflow import _firefly_project, _zip_bytes
from tests.test_video_generation import _make_sample_mp4


def test_ai_editor_deterministic_source_code_generative_and_safety(tmp_path, monkeypatch):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Playwright + FFmpeg required for AI editor E2E tests")
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    monkeypatch.setenv("STUDIO_ENCRYPTION_KEY", "a" * 32)
    monkeypatch.setenv("STUDIO_PROVIDER_WORKSPACE", "studio")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-editor")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyTestEditorKey1234567890")

    replacement_mp4 = _make_sample_mp4(tmp_path, duration=4.0, color="#1f7a4c")
    b64_rep = base64.b64encode(replacement_mp4).decode("ascii")

    # Mock OpenAI Responses for source-coded scene edit + Gemini Omni for generative edit
    revised_files = _firefly_project(wing_speed=20.0)
    turn_map: dict[str, int] = {}
    remote_ready = False
    submissions = 0
    source_submissions = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal source_submissions, submissions
        url = str(request.url)
        if request.method == "POST" and url.endswith("/v1/responses"):
            payload = json.loads(request.content)
            prev = payload.get("previous_response_id") or "start"
            step = turn_map.get(prev, 0) + 1
            rid = f"resp_ed_{step}"
            turn_map[rid] = step
            if prev == "start":
                source_submissions += 1
                calls = [
                    {
                        "type": "function_call",
                        "call_id": f"w_{i}",
                        "name": "write_file",
                        "arguments": json.dumps({"path": p, "content": revised_files[p].decode("utf-8"), "purpose": "revised scene"}),
                    }
                    for i, p in enumerate(["index.html", "src/main.js", "src/scenes/firefly.js", "src/audio_gen.py"])
                ]
            else:
                calls = [
                    {
                        "type": "function_call",
                        "call_id": "pkg",
                        "name": "package_project",
                        "arguments": json.dumps({"engine": "web_canvas", "summary": "Revised firefly wing speed"}),
                    }
                ]
            return httpx.Response(200, json={"id": rid, "status": "completed", "model": payload["model"], "output": calls, "usage": {"input_tokens": 500, "output_tokens": 300}})
        if request.method == "POST" and url.endswith("/v1beta/interactions"):
            submissions += 1
            return httpx.Response(200, json={"id": f"inter_edit_{submissions}", "status": "in_progress"})
        if request.method == "GET" and "/v1beta/interactions/inter_edit_" in url:
            remote_id = url.rsplit("/", 1)[-1]
            if not remote_ready:
                return httpx.Response(200, json={"id": remote_id, "status": "in_progress"})
            return httpx.Response(200, json={"id": remote_id, "status": "completed", "output_video": {"data": b64_rep}, "usage": {"total_cost_usd": 0.16}})
        raise AssertionError(f"Unexpected HTTP call: {request.method} {url}")

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(providers.http, "client", lambda p, c: httpx.Client(base_url="https://api.openai.com/v1", transport=transport))
    monkeypatch.setattr(providers.self_managed, "client", lambda p, c: httpx.Client(base_url="https://api.openai.com/v1", transport=transport))
    monkeypatch.setattr(video_gen, "_video_http_client", lambda p, c: httpx.Client(base_url=video_gen.GEMINI, transport=transport))

    conf = Config()
    create_schema(conf)
    bootstrap(conf, "Studio", "admin@studio.local", "correct-horse-battery-staple")
    app = create_app(conf)
    client = TestClient(app, base_url="http://127.0.0.1:5173")
    login = client.post(
        "/api/v1/auth/login",
        headers={"x-studio-request": "1"},
        json={"email": "admin@studio.local", "password": "correct-horse-battery-staple", "workspace": "studio"},
    ).json()["data"]
    proj = client.post(
        "/api/v1/projects",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={"schema_version": "1.0.0", "name": "AI Editor Demo"},
    ).json()["data"]

    clip_path = tmp_path / "base_clip.mp4"
    clip_path.write_bytes(_make_sample_mp4(tmp_path, duration=4.0, color="#234567"))
    files = _firefly_project()
    files["video_spec.json"] = json.dumps({"schema_version": "1.0.0", "job_id": uuid4().hex, "duration_target_seconds": 6, "scenes": [{"id": "scene-1", "start_seconds": 0, "end_seconds": 6}]}).encode("utf-8")
    zip_file = tmp_path / "base.zip"
    zip_file.write_bytes(_zip_bytes(files))

    with db(conf, write=True) as session:
        job = Job(
            workspace_id=login["workspace_id"],
            project_id=proj["id"],
            user_id=login["id"],
            idempotency_key=uuid4().hex,
            request_hash="a" * 64,
            topic="Editor showcase",
            status="awaiting_review",
            config={"entry_mode": "manual", "generation": {"preset": "fast", "max_cost": 5.0}},
            applied={"render": {"width": 720, "height": 1280, "fps": 24, "crf": 24}},
            spec={"title": "Editor Showcase", "scenes": [], "publishing": {"suggested_title": "Editor Showcase", "suggested_caption": "Demo"}},
            research={"sources": []},
        )
        session.add(job)
        session.flush()
        ver = Version(job_id=job.id, number=1, sha256="b" * 64, spec=job.spec, research=job.research, qa={"passed": True}, metadata_={"title": "Editor Showcase"}, provenance={})
        session.add(ver)
        session.flush()
        art_id = str(uuid4())
        art_key = f"{login['workspace_id']}/{art_id}"
        sha, sz = store_file(conf, art_key, zip_file)
        session.add(Artifact(id=art_id, version_id=ver.id, kind="agent_project", storage_key=art_key, sha256=sha, size=sz, mime="application/zip", filename="agent_project.zip"))
        clip_id = str(uuid4())
        c_sha, c_sz = store_file(conf, f"{login['workspace_id']}/{clip_id}", clip_path)
        session.add(MediaAsset(id=clip_id, project_id=proj["id"], user_id=login["id"], label="Original clip", source_type="upload", role="source", rights="authorized_reuse", source_sha256=c_sha, sha256=c_sha, size=c_sz, mime="video/mp4", details={"original_format": "MP4", "duration_seconds": 4.0, "has_audio": True}))
        job.active_version_id = ver.id

    base_tl = {
        "schema_version": "1.0.0",
        "fps": 24,
        "width": 720,
        "height": 1280,
        "total_frames": 144,
        "tracks": [
            {
                "id": "v",
                "kind": "video",
                "label": "Video",
                "layer_order": 0,
                "muted": False,
                "clips": [
                    {"id": "c1", "clip_type": "source_coded", "scene_id": "scene-1", "start_frame": 0, "duration_frames": 72, "source_in_frame": 0, "source_out_frame": 72, "volume": 1.0, "source_ref": {"kind": "agent_project", "artifact_id": art_id, "scene_id": "scene-1"}},
                    {"id": "c2", "clip_type": "video_clip", "start_frame": 72, "duration_frames": 72, "source_in_frame": 0, "source_out_frame": 72, "volume": 0.8, "source_ref": {"kind": "media_asset", "asset_id": clip_id}},
                ],
            }
        ],
        "transitions": [{"id": "t1", "from_clip_id": "c1", "to_clip_id": "c2", "kind": "cut", "duration_frames": 0}],
        "captions": {"enabled": True, "font_size": 30, "position": "bottom", "cues": [{"id": "q1", "scene_id": "scene-1", "start_frame": 0, "end_frame": 72, "text": "Firefly opening scene"}]},
        "audio_mix": {"sample_rate": 48000, "duck_music_during_speech": True, "loudnorm_lufs": -16.0, "narration_gain": 1.0, "music_gain": 0.5, "sfx_gain": 0.8, "clip_audio_gain": 0.9},
        "dependencies": [],
        "render_plan": {"codec": "h264", "crf": 24, "preset": "fast", "burn_captions": False, "operations": ["normalize"]},
    }
    v1 = client.post("/api/v1/timelines", headers={"x-studio-request": "1"}, json={"project_id": proj["id"], "job_id": job.id, "timeline": base_tl}).json()["data"]
    client.post(f"/api/v1/timelines/{v1['id']}/render", headers={"x-studio-request": "1"})

    # 1. Deterministic edit (0 cost)
    plan1 = client.post(
        f"/api/v1/timelines/{v1['id']}/edit/plan",
        headers={"x-studio-request": "1"},
        json={"instruction": "Shorten the introduction to 2s, make captions larger, and change transition to fade_black", "target_clip_id": "c1"},
    ).json()["data"]
    assert plan1["strategy"] == "deterministic"
    assert plan1["planner_mode"] == "basic"
    assert plan1["estimated_cost_usd"] == 0.0
    with monkeypatch.context() as provider_fixture:
        def refuse_model(*args, **kwargs):
            from studio.providers import ProviderError

            raise ProviderError("private fixture diagnostic", "MODEL_UNAVAILABLE")

        provider_fixture.setattr("studio.editor_service.generate_spec", refuse_model)
        refused = client.post(
            f"/api/v1/timelines/{v1['id']}/edit/plan",
            headers={"x-studio-request": "1"},
            json={"instruction": "Make captions larger", "use_llm": True},
        )
        assert refused.status_code == 502, refused.text
        assert refused.json()["error"]["code"] == "MODEL_UNAVAILABLE"
        assert "private fixture diagnostic" not in refused.text
    with monkeypatch.context() as provider_fixture:
        requests = []

        def plan_model(provider, creds, model, prompt, schema, settings):
            requests.append(prompt)
            with db(conf) as session:
                saved = session.query(ProviderOperation).filter_by(domain="edit_planning", state="dispatching").one()
                assert saved.dispatch_attempted
            if "uncertain" in prompt:
                raise providers.ProviderError("private transport diagnostic", "TIMEOUT", True)
            return {"model": model, "request_id": "fixture-plan-request", "spec": {
                "summary": "Increase the caption font size.",
                "operations": [next(op for op in plan1["edit_plan"]["operations"] if op["op"] == "update_caption")],
            }}

        provider_fixture.setattr("studio.editor_service.generate_spec", plan_model)
        endpoint = f"/api/v1/timelines/{v1['id']}/edit/plan"
        headers = {"x-studio-request": "1"}
        payload = {"instruction": "Increase the caption font size to 36", "use_llm": True}
        for _ in range(2):
            planned = client.post(endpoint, headers=headers, json=payload)
            assert planned.status_code == 201, planned.text
            assert planned.json()["data"]["planner_mode"] == "model"
        for _ in range(2):
            uncertain = client.post(endpoint, headers=headers, json=payload | {"instruction": "An uncertain edit"})
            assert uncertain.json()["error"]["code"] == "REMOTE_SUBMISSION_UNKNOWN"
        assert len(requests) == 2
        with db(conf) as session:
            assert session.query(Usage).filter_by(job_id=job.id, stage="edit_planning").count() == 1
    exec1 = client.post(
        f"/api/v1/edit-sessions/{plan1['id']}/execute",
        headers={"x-studio-request": "1"},
        json={"expected_base_revision_id": v1["id"], "confirm_budget": True},
    )
    assert exec1.status_code == 200, exec1.text
    v2 = exec1.json()["data"]["revision"]
    assert v2["version_number"] == 2
    assert v2["status"] == "rendered"
    assert v2["sha256"] != v1["sha256"]

    # Optimistic concurrency: attempting another edit against stale v1 must return 409 TIMELINE_STALE
    stale_plan = client.post(
        f"/api/v1/timelines/{v1['id']}/edit/plan",
        headers={"x-studio-request": "1"},
        json={"instruction": "Make captions larger"},
    ).json()["data"]
    stale_exec = client.post(
        f"/api/v1/edit-sessions/{stale_plan['id']}/execute",
        headers={"x-studio-request": "1"},
        json={"expected_base_revision_id": v1["id"], "confirm_budget": True},
    )
    assert stale_exec.status_code == 409
    assert stale_exec.json()["error"]["code"] == "TIMELINE_STALE"

    # 2. Source-coded scene edit on v2
    plan2 = client.post(
        f"/api/v1/timelines/{v2['id']}/edit/plan",
        headers={"x-studio-request": "1"},
        json={"instruction": "Regenerate scene-1 animation in source code with faster wing beats", "target_clip_id": "c1"},
    ).json()["data"]
    assert plan2["strategy"] == "source_code"
    with db(conf) as session:
        actor = session.get(User, login["id"])
    with monkeypatch.context() as interruption:
        def interrupted_render(*args, **kwargs):
            raise KeyboardInterrupt("Fixture interruption after source generation")

        interruption.setattr("studio.editor_service.compile_and_render_timeline", interrupted_render)
        with pytest.raises(KeyboardInterrupt, match="Fixture interruption"):
            execute_edit_session(conf, actor, plan2["id"], expected_base_revision_id=v2["id"], confirm_budget=True)
    assert source_submissions == 1
    exec2 = client.post(
        f"/api/v1/edit-sessions/{plan2['id']}/execute",
        headers={"x-studio-request": "1"},
        json={"expected_base_revision_id": v2["id"], "confirm_budget": True},
    )
    assert exec2.status_code == 200, exec2.text
    assert source_submissions == 1
    v3 = exec2.json()["data"]["revision"]
    assert v3["version_number"] == 3
    assert v3["status"] == "rendered"

    # 3. Generative replacement footage edit on v3
    plan3 = client.post(
        f"/api/v1/timelines/{v3['id']}/edit/plan",
        headers={"x-studio-request": "1"},
        json={
            "instruction": "Generate replacement footage showing emerald twilight trees",
            "target_clip_id": "c2",
            "video_provider": "gemini_omni",
            "video_model": "gemini-omni-1.2-flash",
        },
    ).json()["data"]
    assert plan3["strategy"] == "generative"
    execute_path = f"/api/v1/edit-sessions/{plan3['id']}/execute"
    execution_body = {"expected_base_revision_id": v3["id"], "confirm_budget": True}
    for _ in range(2):
        exec3 = client.post(execute_path, headers={"x-studio-request": "1"}, json=execution_body)
        assert exec3.status_code == 202, exec3.text
        assert exec3.json()["data"]["edit"]["status"] == "executing"
        assert exec3.json()["data"]["revision"] is None
    assert submissions == 1
    with db(conf, write=True) as session:
        checkpoint = session.query(ProviderOperation).filter_by(domain="edit_execution", attempt_ref=plan3["id"]).one()
        checkpoint.next_at = "2000-01-01T00:00:00+00:00"
    remote_ready = True
    assert process_pending_edit(Config())
    assert submissions == 1
    results = [client.post(execute_path, headers={"x-studio-request": "1"}, json=execution_body) for _ in range(2)]
    assert all(result.status_code == 200 for result in results)
    v4 = results[0].json()["data"]["revision"]
    assert results[1].json()["data"]["revision"]["id"] == v4["id"]
    assert v4["version_number"] == 4
    assert v4["status"] == "rendered"

    # Verify v4 MP4 plays and decodes cleanly, while v1 remains intact
    mp4_resp = client.get(v4["video_url"])
    assert mp4_resp.status_code == 200
    v4_file = tmp_path / "v4_edited.mp4"
    v4_file.write_bytes(mp4_resp.content)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(v4_file), "-f", "null", "-"], check=True)
    assert client.get(f"/api/v1/timelines/{v1['id']}/video").status_code == 200

    # The paid clip survives a later edit superseding its base, without creating a competing timeline.
    remote_ready = False
    headers = {"x-studio-request": "1"}
    planned = client.post(
        f"/api/v1/timelines/{v4['id']}/edit/plan", headers=headers,
        json={"instruction": "Generate replacement footage of a dawn forest", "target_clip_id": "c2"},
    )
    assert planned.status_code == 201, planned.text
    stale_id = planned.json()["data"]["id"]
    pending = client.post(f"/api/v1/edit-sessions/{stale_id}/execute", headers=headers,
                          json={"expected_base_revision_id": v4["id"], "confirm_budget": True})
    assert pending.status_code == 202, pending.text
    next_edit = client.post("/api/v1/timelines", headers=headers,
                            json={"project_id": proj["id"], "job_id": job.id, "timeline": base_tl})
    assert next_edit.status_code == 201, next_edit.text
    assert next_edit.json()["data"]["version_number"] == 5
    with db(conf, write=True) as session:
        checkpoint = session.query(ProviderOperation).filter_by(domain="edit_execution", attempt_ref=stale_id).one()
        checkpoint.next_at = "2000-01-01T00:00:00+00:00"
    remote_ready = True
    assert process_pending_edit(Config())
    edits = client.get(f"/api/v1/projects/{proj['id']}/edits").json()["data"]
    stale = next(edit for edit in edits if edit["id"] == stale_id)
    assert stale["status"] == "failed" and stale["error"]["code"] == "TIMELINE_STALE"
    assert stale["target_revision_id"] is None and submissions == 2
    assert len(client.get(f"/api/v1/projects/{proj['id']}/timelines").json()["data"]) == 5
