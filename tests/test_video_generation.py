"""Tests for direct AI video generation adapters, durable operation lifecycle, and reconciliation."""

from __future__ import annotations

import base64
import subprocess
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from studio.api import create_app
from studio.config import Config
from studio.contracts import Error
from studio.db import MediaAsset, ProviderOperation, Usage, Workspace, bootstrap, create_schema, db
from studio.providers import video_gen
from studio.providers.http import ProviderError
from studio.video_gen_service import advance_video_operation, cancel_video_operation


def test_dispatch_intent_survives_crash_before_remote_id_is_saved(tmp_path, monkeypatch):
    conf = Config(data_dir=tmp_path)
    create_schema(conf)
    bootstrap(conf, "Dispatch Studio", "restore@example.test", "Long Secure Password 123")
    with db(conf, write=True) as session:
        workspace = session.query(Workspace).one()
        operation = ProviderOperation(
            workspace_id=workspace.id, domain="video_generation", provider_id="veo",
            model_id="veo-3.1-fast-generate-preview", operation_type="text_to_video",
            idempotency_key=uuid4().hex, attempt_ref=uuid4().hex, state="prepared",
            request_snapshot={},
        )
        session.add(operation)
        session.flush()
        workspace_id, operation_id = workspace.id, operation.id

    calls = []

    class InterruptedAdapter:
        def submit(self, *args, **kwargs):
            calls.append("submit")
            with db(conf) as session:
                saved = session.get(ProviderOperation, operation_id)
                assert saved.state == "dispatching" and saved.dispatch_attempted
            raise RuntimeError("Fixture worker stopped before persisting the remote ID")

        def cancel(self, creds, remote_operation_id):
            return False

    monkeypatch.setattr("studio.video_gen_service.resolve_video_gen_credentials", lambda *args: (None, {}))
    monkeypatch.setattr("studio.video_gen_service.get_video_gen_adapter", lambda provider: InterruptedAdapter())
    with pytest.raises(RuntimeError, match="Fixture worker stopped"):
        advance_video_operation(conf, workspace_id, operation_id)
    assert advance_video_operation(conf, workspace_id, operation_id).state == "dispatching"
    with db(conf, write=True) as session:
        session.get(ProviderOperation, operation_id).next_at = "2000-01-01T00:00:00+00:00"
    recovered = advance_video_operation(conf, workspace_id, operation_id)
    assert recovered.state == "reconciliation_required"
    assert recovered.error["code"] == "REMOTE_SUBMISSION_UNKNOWN"
    assert calls == ["submit"]
    with db(conf, write=True) as session:
        operation = session.get(ProviderOperation, operation_id)
        operation.remote_operation_id = "operations/fixture-accepted"
        operation.state = "running"
    with pytest.raises(Error) as cancellation:
        cancel_video_operation(conf, SimpleNamespace(workspace_id=workspace_id), operation_id)
    assert cancellation.value.code == "CANCELLATION_UNCONFIRMED"
    with db(conf) as session:
        assert session.get(ProviderOperation, operation_id).state == "running"


def _make_sample_mp4(tmp_path: Path, *, duration: float = 4.0, color: str = "#24507a") -> bytes:
    out = tmp_path / f"sample_{uuid4().hex}.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=720x1280:r=24:d={duration}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate=48000:duration={duration}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(out),
        ],
        check=True,
    )
    return out.read_bytes()


def test_video_generation_capability_validation():
    veo = video_gen.get_video_gen_adapter("veo")
    with pytest.raises(ProviderError, match="Duration 15s is not supported"):
        veo.validate_request("veo-3.1-generate-preview", "text_to_video", {"duration_seconds": 15, "aspect_ratio": "9:16", "resolution": "720p"})

    runway = video_gen.get_video_gen_adapter("runway")
    with pytest.raises(ProviderError, match="is not supported"):
        runway.validate_request("gen4_turbo", "text_to_video", {"duration_seconds": 5, "aspect_ratio": "9:16", "resolution": "720p"})


def test_gemini_omni_veo_runway_end_to_end_and_reconciliation(tmp_path, monkeypatch):
    sample_mp4 = _make_sample_mp4(tmp_path, duration=4.0, color="#24507a")
    runway_mp4 = _make_sample_mp4(tmp_path, duration=4.0, color="#7a2450")
    b64_mp4 = base64.b64encode(sample_mp4).decode("ascii")

    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    monkeypatch.setenv("STUDIO_ENCRYPTION_KEY", "a" * 32)
    monkeypatch.setenv("STUDIO_PROVIDER_WORKSPACE", "studio")
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyTestGeminiVideoKey1234567890")
    monkeypatch.setenv("RUNWAYML_API_SECRET", "rw_test_secret_1234567890")

    omni_polls = {"count": 0}
    runway_polls = {"count": 0}
    timeout_first = {"active": True}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "GET" and url.endswith("/v1beta/models/gemini-omni-1.2-flash"):
            return httpx.Response(200, json={"name": "models/gemini-omni-1.2-flash"})
        if request.method == "POST" and url.endswith("/v1beta/interactions"):
            return httpx.Response(200, json={"id": "inter_omni_001", "status": "in_progress"})
        if request.method == "GET" and url.endswith("/v1beta/interactions/inter_omni_001"):
            omni_polls["count"] += 1
            if omni_polls["count"] == 1:
                return httpx.Response(200, json={"id": "inter_omni_001", "status": "in_progress"})
            return httpx.Response(
                200,
                json={
                    "id": "inter_omni_001",
                    "status": "completed",
                    "output_video": {"data": b64_mp4},
                    "usage": {"total_cost_usd": 0.19},
                },
            )
        if request.method == "POST" and url.endswith("/v1beta/models/veo-3.1-fast-generate-preview:predictLongRunning"):
            if timeout_first["active"]:
                timeout_first["active"] = False
                raise httpx.ReadTimeout("simulated timeout", request=request)
            return httpx.Response(200, json={"name": "models/veo-3.1-fast-generate-preview/operations/veo_op_9"})
        if request.method == "GET" and url.endswith("/v1beta/models/veo-3.1-fast-generate-preview/operations/veo_op_9"):
            return httpx.Response(
                200,
                json={"done": True, "response": {"generatedVideos": [{"video": {"bytesBase64Encoded": b64_mp4}}]}},
            )
        if request.method == "POST" and url.endswith("/v1/text_to_video"):
            return httpx.Response(200, json={"id": "rw_task_777"})
        if request.method == "GET" and url.endswith("/v1/tasks/rw_task_777"):
            runway_polls["count"] += 1
            return httpx.Response(
                200,
                json={"id": "rw_task_777", "status": "SUCCEEDED", "output": ["https://cdn.runway.test/temp.mp4?jwt=exp"]},
            )
        if request.method == "GET" and url == "https://cdn.runway.test/temp.mp4?jwt=exp":
            return httpx.Response(200, content=runway_mp4)
        raise AssertionError(f"Unexpected request: {request.method} {url}")

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        video_gen,
        "_video_http_client",
        lambda pid, creds: httpx.Client(
            base_url=video_gen.RUNWAY_ORIGIN if pid == "runway" else video_gen.GEMINI,
            transport=transport,
        ),
    )
    monkeypatch.setattr(
        video_gen,
        "_download_bytes",
        lambda url, **kw: httpx.Client(transport=transport).get(url).content,
    )

    conf = Config()
    create_schema(conf)
    bootstrap(conf, "Studio", "admin@studio.local", "correct-horse-battery-staple")
    app = create_app(conf)
    client = TestClient(app, base_url="http://127.0.0.1:5173")
    client.post(
        "/api/v1/auth/login",
        headers={"x-studio-request": "1"},
        json={"email": "admin@studio.local", "password": "correct-horse-battery-staple", "workspace": "studio"},
    )
    proj = client.post(
        "/api/v1/projects",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={"schema_version": "1.0.0", "name": "Direct Video Demo"},
    ).json()["data"]

    # 1. Gemini Omni: budget gate -> authorize -> poll -> artifact_ready -> media preview -> usage
    op_res = client.post(
        "/api/v1/video-generation/operations",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={
            "project_id": proj["id"],
            "provider_id": "gemini_omni",
            "model_id": "gemini-omni-1.2-flash",
            "operation_type": "text_to_video",
            "prompt": "Lantern fireflies drifting across a quiet twilight meadow",
            "duration_seconds": 6,
            "aspect_ratio": "9:16",
            "resolution": "720p",
            "confirm_budget": False,
        },
    )
    assert op_res.status_code == 202, op_res.text
    op_data = op_res.json()["data"]
    assert op_data["state"] == "awaiting_budget_authorization"

    auth_res = client.post(f"/api/v1/video-generation/operations/{op_data['id']}/authorize", headers={"x-studio-request": "1"})
    assert auth_res.status_code == 200
    assert auth_res.json()["data"]["state"] == "running"
    assert auth_res.json()["data"]["remote_operation_id"] == "inter_omni_001"

    poll1 = client.post(f"/api/v1/video-generation/operations/{op_data['id']}/poll", headers={"x-studio-request": "1"}).json()["data"]
    assert poll1["state"] == "running"
    poll2 = client.post(f"/api/v1/video-generation/operations/{op_data['id']}/poll", headers={"x-studio-request": "1"}).json()["data"]
    assert poll2["state"] == "artifact_ready"
    assert poll2["observed_cost_usd"] == 0.19
    assert poll2["cost_basis"] == "provider_reported"
    assert poll2["output_asset_id"]

    media_resp = client.get(poll2["media_url"])
    assert media_resp.status_code == 200
    assert media_resp.headers["content-type"] == "video/mp4"
    assert len(media_resp.content) == len(sample_mp4)

    # 2. Runway: ephemeral URL ingested durably
    rw = client.post(
        "/api/v1/video-generation/operations",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={
            "project_id": proj["id"],
            "provider_id": "runway",
            "model_id": "gen4_5",
            "operation_type": "text_to_video",
            "prompt": "Rainy neon train station platform",
            "duration_seconds": 5,
            "aspect_ratio": "9:16",
            "resolution": "720p",
            "confirm_budget": True,
        },
    ).json()["data"]
    rw_done = client.post(f"/api/v1/video-generation/operations/{rw['id']}/poll", headers={"x-studio-request": "1"}).json()["data"]
    assert rw_done["state"] == "artifact_ready"
    assert rw_done["result_metadata"]["ephemeral_url_ingested"] is True

    # 3. Veo: ambiguous submission timeout enters reconciliation_required and refuses blind resubmission
    veo = client.post(
        "/api/v1/video-generation/operations",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={
            "project_id": proj["id"],
            "provider_id": "veo",
            "model_id": "veo-3.1-fast-generate-preview",
            "operation_type": "text_to_video",
            "prompt": "Lighthouse beam cutting coastal fog",
            "duration_seconds": 4,
            "aspect_ratio": "9:16",
            "resolution": "720p",
            "confirm_budget": True,
        },
    ).json()["data"]
    assert veo["state"] == "reconciliation_required"
    # Calling advance again does NOT blindly resubmit
    with db(conf) as session:
        op_row = session.get(ProviderOperation, veo["id"])
        assert op_row.dispatch_attempted is True
    again = advance_video_operation(conf, proj["id"] and client.get("/api/v1/me").json()["data"]["workspace_id"], veo["id"])
    assert again.state == "reconciliation_required"

    # Usage records reconciled cleanly
    usage_resp = client.get(f"/api/v1/usage?project_id={proj['id']}").json()["data"]
    assert len(usage_resp["records"]) >= 2
    with db(conf) as session:
        assets = session.query(MediaAsset).filter_by(project_id=proj["id"], source_type="generated").all()
        assert len(assets) == 2
        omni_usage = session.scalar(Usage.__table__.select().where(Usage.operation_id == op_data["id"]))
        assert omni_usage is not None
