"""Tests for the controlled self-managed OpenAI coding driver, isolation, budget caps, and real MP4 render."""

from __future__ import annotations

import base64
import hashlib
import json
from io import BytesIO
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from studio import providers, reference_media, reference_routes
from studio.api import create_app
from studio.config import Config
from studio.db import Job, Usage, bootstrap, create_schema, db
from studio.media.inspect_reference_image import normalize
from studio.media.sandbox_runner import dynamic_renderer_status
from studio.providers.self_managed import _safe_rel, recover_self_managed, start_self_managed
from studio.skills_registry import parse_curated_skill
from studio.worker import Worker

from tests.test_e2e_workflow import _firefly_project


def _stage1_spec_packet(job_id: str) -> dict:
    spec = {
        "schema_version": "1.0.0",
        "job_id": job_id,
        "topic": "Why do fireflies glow?",
        "genre": "educational",
        "style_id": "mascot",
        "language": "en",
        "duration_target_seconds": 6,
        "format": {"width": 720, "height": 1280, "fps": 24},
        "title": "Firefly Bioluminescence",
        "hook": "How do fireflies create cold light?",
        "story_beats": ["Luciferin chemistry", "Oxygen flash"],
        "scenes": [
            {
                "id": "scene-1",
                "start_seconds": 0.0,
                "end_seconds": 3.0,
                "purpose": "Firefly twilight intro",
                "narration": "A firefly glows using luciferin inside its lantern.",
                "visual_direction": "Glowing firefly in twilight sky.",
                "caption_text": "A firefly glows using luciferin inside its lantern.",
                "camera": "slow push-in",
                "animation": "wing flap and glow pulse",
                "transition": "crossfade",
                "music_cue": "gentle synth",
                "sfx": ["shimmer@0.5"],
                "source_claim_ids": ["c1"],
            },
            {
                "id": "scene-2",
                "start_seconds": 3.0,
                "end_seconds": 6.0,
                "purpose": "Efficient cold light",
                "narration": "Almost all energy turns straight into cool light.",
                "visual_direction": "Close-up of lantern glow.",
                "caption_text": "Almost all energy turns straight into cool light.",
                "camera": "steady close-up",
                "animation": "radial bloom",
                "transition": "cut",
                "music_cue": "warm resolve",
                "sfx": ["chime@3.5"],
                "source_claim_ids": ["c1"],
            },
        ],
        "source_claims": [
            {
                "id": "c1",
                "claim": "Fireflies emit cold light via luciferin and luciferase.",
                "source_urls": ["https://example.org/firefly"],
                "confidence": 0.95,
            }
        ],
        "audio_plan": {"voice_id": "system", "music_rights_profile": "original_synth"},
        "publishing": {
            "suggested_title": "Why Fireflies Glow",
            "suggested_caption": "Cold bioluminescent light explained.",
            "requires_human_approval": True,
        },
    }
    return {
        "video_spec": spec,
        "director_brief_md": "Bespoke 6-second mascot animation with rich twilight gradients, glowing firefly lantern, and synced captions. " * 6,
    }


def _install_responses_mock(monkeypatch, *, exceed_budget: bool = False):
    project_files = _firefly_project()
    source_files = [
        ("index.html", project_files["index.html"].decode("utf-8"), "Web canvas HTML entrypoint"),
        ("src/main.js", project_files["src/main.js"].decode("utf-8"), "Deterministic frame hook"),
        ("src/scenes/firefly.js", project_files["src/scenes/firefly.js"].decode("utf-8"), "Firefly scene renderer"),
        ("src/audio_gen.py", project_files["src/audio_gen.py"].decode("utf-8"), "Audio stem generator"),
    ]
    turn_state: dict[str, int] = {}
    captured: dict[str, list] = {"vision": [], "coding": []}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path.startswith("/v1/models/"):
            return httpx.Response(200, json={"id": request.url.path.rsplit("/", 1)[-1]})
        if request.method == "POST" and request.url.path == "/v1/responses":
            payload = json.loads(request.content)
            # Stage 1 structured spec request
            if payload.get("text", {}).get("format", {}).get("type") == "json_schema":
                prompt = payload["input"]
                if isinstance(prompt, list):
                    parts = prompt[0]["content"]
                    captured["vision"].extend(part for part in parts if part["type"] == "input_image")
                    prompt = parts[0]["text"]
                marker = "\nSTUDIO DATA\n"
                data = json.loads(prompt.split(marker, 1)[1].splitlines()[0])
                packet = _stage1_spec_packet(data["fixed"]["job_id"])
                return httpx.Response(
                    200,
                    json={
                        "id": "resp_stage1",
                        "status": "completed",
                        "model": payload["model"],
                        "output": [
                            {
                                "type": "message",
                                "content": [{"type": "output_text", "text": json.dumps(packet)}],
                            }
                        ],
                        "usage": {"input_tokens": 1200, "output_tokens": 800},
                    },
                )
            # Stage 2 self-managed coding tool loop
            prev = payload.get("previous_response_id") or "start"
            if prev == "start":
                captured["coding"].append(payload["instructions"])
            step = turn_state.get(prev, 0) + 1
            resp_id = f"resp_sm_{step}"
            turn_state[resp_id] = step

            if exceed_budget:
                return httpx.Response(
                    200,
                    json={
                        "id": resp_id,
                        "status": "completed",
                        "model": payload["model"],
                        "output": [
                            {
                                "type": "function_call",
                                "call_id": f"call_{step}",
                                "name": "list_files",
                                "arguments": json.dumps({"scope": "inputs"}),
                            }
                        ],
                        "usage": {"input_tokens": 5_000_000, "output_tokens": 1_000_000},
                    },
                )

            if prev == "start":
                calls = [
                    {
                        "type": "function_call",
                        "call_id": "c_list",
                        "name": "list_files",
                        "arguments": json.dumps({"scope": "inputs"}),
                    },
                    *[
                        {
                            "type": "function_call",
                            "call_id": f"c_write_{idx}",
                            "name": "write_file",
                            "arguments": json.dumps({"path": path, "content": text, "purpose": purpose}),
                        }
                        for idx, (path, text, purpose) in enumerate(source_files)
                    ],
                ]
            elif prev == "resp_sm_1":
                calls = [
                    {
                        "type": "function_call",
                        "call_id": "c_music",
                        "name": "generate_audio_stem",
                        "arguments": json.dumps({"kind": "music", "duration_seconds": 6.0, "base_freq_hz": 261.6}),
                    },
                    {
                        "type": "function_call",
                        "call_id": "c_sfx",
                        "name": "generate_audio_stem",
                        "arguments": json.dumps({"kind": "sfx", "duration_seconds": 6.0, "base_freq_hz": 880.0}),
                    },
                    {
                        "type": "function_call",
                        "call_id": "c_js",
                        "name": "run_validation_check",
                        "arguments": json.dumps({"check_type": "js_syntax", "path": "src/main.js"}),
                    },
                    {
                        "type": "function_call",
                        "call_id": "c_py",
                        "name": "run_validation_check",
                        "arguments": json.dumps({"check_type": "py_syntax", "path": "src/audio_gen.py"}),
                    },
                    {
                        "type": "function_call",
                        "call_id": "c_pkg",
                        "name": "package_project",
                        "arguments": json.dumps({"engine": "web_canvas", "summary": "Firefly project packaged"}),
                    },
                ]
            else:
                calls = [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": "Completed project packaging."}],
                    }
                ]
            return httpx.Response(
                200,
                json={
                    "id": resp_id,
                    "status": "completed",
                    "model": payload["model"],
                    "output": calls,
                    "usage": {"input_tokens": 2000, "output_tokens": 900},
                },
            )
        raise AssertionError(f"Unexpected HTTP call: {request.method} {request.url}")

    transport = httpx.MockTransport(handler)
    real_client = providers.http.client

    def fake_client(provider, credentials):
        if provider in {"openai", "openai_agents"}:
            return httpx.Client(base_url="https://api.openai.com/v1", transport=transport)
        return real_client(provider, credentials)

    monkeypatch.setattr(providers.http, "client", fake_client)
    monkeypatch.setattr(providers.research, "client", fake_client)
    monkeypatch.setattr(providers.self_managed, "client", fake_client)
    return captured


def test_self_managed_path_and_executable_guards():
    with pytest.raises(ValueError):
        _safe_rel("../secret.txt")
    with pytest.raises(ValueError):
        _safe_rel("/etc/passwd")
    with pytest.raises(ValueError):
        _safe_rel("C:\\windows\\system32\\cmd.exe")
    with pytest.raises(ValueError):
        _safe_rel("bin/payload.exe")
    assert _safe_rel("./src/scenes/scene_01.js") == "src/scenes/scene_01.js"


def test_interrupted_self_managed_dispatch_is_never_submitted_again(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    calls = []

    def interrupted_client(*args):
        calls.append("started")
        raise KeyboardInterrupt("fixture lost the coding worker")

    monkeypatch.setattr("studio.providers.self_managed.client", interrupted_client)
    ref = str(uuid4())
    inputs = {"spec": {"scenes": []}, "brief": "Write a scene", "settings": {}, "budget_cents": 20}
    with pytest.raises(KeyboardInterrupt):
        start_self_managed({"api_key": "fixture-key"}, ref, inputs)
    assert recover_self_managed(ref) is None
    with pytest.raises(providers.ProviderError) as error:
        start_self_managed({"api_key": "fixture-key"}, ref, inputs)
    assert error.value.code == "REMOTE_SUBMISSION_UNKNOWN"
    assert calls == ["started"]

def test_curated_skill_rejects_script_metadata_and_paths():
    for contents in (
        b"---\nname: motion-hierarchy\ndescription: Motion\nscripts: write.py\n---\nProse",
        b"---\nname: motion-hierarchy\ndescription: Motion\n---\nRead ../private",
        b"---\nname: other-skill\ndescription: Motion\n---\nProse",
    ):
        with pytest.raises(ValueError):
            parse_curated_skill(contents, "motion-hierarchy")


def test_self_managed_coding_e2e_renders_mp4_and_recovers(tmp_path, monkeypatch):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Playwright + FFmpeg required for web_canvas render")
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    monkeypatch.setenv("STUDIO_ENCRYPTION_KEY", "a" * 32)
    monkeypatch.setenv("STUDIO_PROVIDER_WORKSPACE", "studio")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-self-managed")
    monkeypatch.setattr(
        "studio.worker.dossier",
        lambda topic, budget, seed=None: {
            "topic": topic,
            "sources": [{"url": "https://example.org/firefly", "publisher": "Science", "title": "Firefly glow"}],
        },
    )
    monkeypatch.setattr("studio.worker.Worker._openai_tts_key", lambda *a, **kw: None)
    captured = _install_responses_mock(monkeypatch)

    conf = Config()
    create_schema(conf)
    bootstrap(conf, "Studio", "admin@studio.local", "correct-horse-battery-staple")
    app = create_app(conf)
    client_api = TestClient(app, base_url="http://127.0.0.1:5173")
    login = client_api.post(
        "/api/v1/auth/login",
        headers={"x-studio-request": "1"},
        json={"email": "admin@studio.local", "password": "correct-horse-battery-staple", "workspace": "studio"},
    )
    assert login.status_code == 200
    headers = {"x-studio-request": "1", "Idempotency-Key": uuid4().hex}
    catalog = client_api.get("/api/v1/skills").json()["data"]
    assert catalog[0]["compatible_providers"] == ["self_managed_openai"]
    assert "guidance" not in catalog[0]
    incompatible = client_api.post("/api/v1/videos", headers=headers, json={
        "topic": "Skill validation", "skill_ids": ["motion-hierarchy"], "stage2": {"provider": "claude_managed"},
    })
    assert incompatible.status_code == 422
    assert incompatible.json()["error"]["code"] == "SKILL_INCOMPATIBLE"
    project_id = client_api.post("/api/v1/projects", headers=headers, json={"name": "Vision fixture"}).json()["data"]["id"]

    def normalize_fixture(project, script, args, outputs, **kwargs):
        normalize(project / args[0], outputs["reference.png"], outputs["facts.json"])

    monkeypatch.setattr(reference_routes, "python_sandbox_ready", lambda: True)
    monkeypatch.setattr(reference_media, "run_project_python", normalize_fixture)
    image_file = BytesIO()
    Image.new("RGB", (80, 60), "#bcbc42").save(image_file, format="PNG")
    uploaded = client_api.post(
        f"/api/v1/projects/{project_id}/media?kind=image&role=composition&rights=inspiration_only",
        headers={**headers, "Content-Type": "application/octet-stream", "X-Studio-Reference-Label": "Firefly palette"},
        content=image_file.getvalue(),
    )
    assert uploaded.status_code == 201, uploaded.text
    image_asset = uploaded.json()["data"]

    res = client_api.post(
        "/api/v1/videos",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={
            "schema_version": "1.0.0",
            "entry_mode": "manual",
            "execution": {"workflow_engine": "legacy"},
            "topic": "Why do fireflies glow?",
            "project_id": project_id,
            "skill_ids": ["motion-hierarchy"],
            "reference_asset_ids": [image_asset["id"]],
            "reference_vision": True,
            "genre": "educational",
            "style_id": "mascot",
            "language": "en",
            "region": "US",
            "target_duration_seconds": 6,
            "aspect_ratio": "9:16",
            "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
            "stage2": {
                "provider": "self_managed_openai",
                "model": "gpt-5.4-mini",
                "reasoning_effort": "low",
                "execution_mode": "self_hosted",
            },
            "stage3": {"approval_required": True, "destination_account_ids": []},
            "generation": {
                "preset": "fast",
                "max_cost": 5.0,
                "max_iterations": 2,
                "render": {"width": 720, "height": 1280, "fps": 24, "codec": "h264", "narration": True, "caption": True, "music": "auto"},
            },
        },
    )
    assert res.status_code == 202, res.text
    job_id = res.json()["data"]["job_id"]

    worker = Worker(conf)
    for _ in range(16):
        worker.process_one()

    detail = client_api.get(f"/api/v1/videos/{job_id}").json()["data"]
    assert detail["status"] == "awaiting_review"
    assert detail["stage2_provider"] == "self_managed_openai"
    assert detail["stage2_model"] == "gpt-5.4-mini"
    assert len(detail["versions"]) == 1
    version = detail["versions"][0]
    assert version["qa"]["passed"] is True
    assert version["qa"]["authored_source_verified"] is True
    assert any(a["kind"] == "video" and a["bytes"] > 1000 for a in version["artifacts"])
    assert "Give each new title a stable reading interval" in captured["coding"][0]
    assert len(captured["vision"]) == 1
    image_url = captured["vision"][0]["image_url"]
    assert image_url.startswith("data:image/png;base64,")
    assert hashlib.sha256(base64.b64decode(image_url.split(",", 1)[1])).hexdigest() == image_asset["sha256"]
    assert detail["applied"]["reference_delivery"]["creative"]["assets"][0]["representation"] == "image"
    assert detail["applied"]["reference_delivery"]["coding"]["assets"][0]["representation"] == "text_observations"
    assert "data:image/png" not in json.dumps(detail)
    manifest = version["provenance"]["skills_manifest"]
    assert manifest["state"] == "supplied"
    assert manifest["skills"][0]["sha256"] == catalog[0]["sha256"]

    with db(conf) as session:
        job_row = session.get(Job, job_id)
        recovered = recover_self_managed(job_row.attempt_ref)
        assert recovered is not None
        assert recovered["remote_id"] == job_row.remote_id
        prod_usage = [u for u in session.query(Usage).filter_by(job_id=job_id, stage="production").all()]
        assert len(prod_usage) == 1
        assert prod_usage[0].provider == "self_managed_openai"
        assert prod_usage[0].basis == "estimated"
        assert prod_usage[0].amount and prod_usage[0].amount > 0
        assert prod_usage[0].metrics["tool_calls"] >= 5


def test_self_managed_coding_enforces_budget_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    monkeypatch.setenv("STUDIO_ENCRYPTION_KEY", "a" * 32)
    monkeypatch.setenv("STUDIO_PROVIDER_WORKSPACE", "studio")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-self-managed")
    monkeypatch.setattr(
        "studio.worker.dossier",
        lambda topic, budget, seed=None: {
            "topic": topic,
            "sources": [{"url": "https://example.org/firefly", "publisher": "Science", "title": "Firefly glow"}],
        },
    )
    monkeypatch.setattr("studio.worker.Worker._openai_tts_key", lambda *a, **kw: None)
    captured = _install_responses_mock(monkeypatch, exceed_budget=True)

    conf = Config()
    create_schema(conf)
    bootstrap(conf, "Studio", "admin@studio.local", "correct-horse-battery-staple")
    app = create_app(conf)
    client_api = TestClient(app, base_url="http://127.0.0.1:5173")
    client_api.post(
        "/api/v1/auth/login",
        headers={"x-studio-request": "1"},
        json={"email": "admin@studio.local", "password": "correct-horse-battery-staple", "workspace": "studio"},
    )
    res = client_api.post(
        "/api/v1/videos",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={
            "schema_version": "1.0.0",
            "entry_mode": "manual",
            "execution": {"workflow_engine": "legacy"},
            "topic": "Why do fireflies glow?",
            "genre": "educational",
            "style_id": "mascot",
            "language": "en",
            "region": "US",
            "target_duration_seconds": 6,
            "aspect_ratio": "9:16",
            "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
            "stage2": {"provider": "self_managed_openai", "model": "gpt-5.4-mini", "execution_mode": "self_hosted"},
            "stage3": {"approval_required": True, "destination_account_ids": []},
            "generation": {"preset": "fast", "max_cost": 1.0, "max_iterations": 1},
        },
    )
    assert res.status_code == 202
    job_id = res.json()["data"]["job_id"]
    worker = Worker(conf)
    for _ in range(10):
        worker.process_one()
    detail = client_api.get(f"/api/v1/videos/{job_id}").json()["data"]
    assert detail["status"] == "failed"
    assert detail["error"]["code"] == "REMOTE_SESSION_BUDGET_EXCEEDED"
    assert "Curated AVS creative guidance" not in captured["coding"][0]
    assert captured["vision"] == []
