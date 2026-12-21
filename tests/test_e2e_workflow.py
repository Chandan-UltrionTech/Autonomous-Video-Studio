"""Isolated E2E tests (mocked HTTP providers) for v2 Stage 1 -> Stage 2 -> web_canvas/python_frame -> Review -> Revision."""

from __future__ import annotations

import hashlib
import io
import json
import math
import struct
import wave
import zipfile
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from studio import autopilot
from studio import worker as worker_module
from studio.api import create_app
from studio.config import Config
from studio.contracts import Error, utcnow
from studio.db import Account, Job, bootstrap, create_schema, db
from studio.media.sandbox_runner import dynamic_renderer_status
from studio.providers.http import ProviderError, client, request
from studio.providers.speech import OpenAIRealtimeSpeech
from studio.worker import Worker


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, content in files.items():
            zf.writestr(path, content)
    return buf.getvalue()


def _firefly_project(wing_speed: float = 12.0) -> dict[str, bytes]:
    html = b"""<!doctype html><html><body style="margin:0;background:#16293d">
<canvas id="c" width="720" height="1280"></canvas>
<script type="module" src="./src/main.js"></script>
</body></html>"""
    main_js = f"""
import {{ drawFirefly }} from './scenes/firefly.js';
const canvas = document.getElementById('c');
const ctx = canvas.getContext('2d');
window.__AVS_RENDER_FRAME__ = (frame, t, dur, w, h) => {{
  if (canvas.width !== w) canvas.width = w;
  if (canvas.height !== h) canvas.height = h;
  drawFirefly(ctx, t, dur, w, h, {wing_speed});
}};
window.__AVS_READY__ = true;
""".encode("utf-8")
    scene_js = b"""
export function drawFirefly(ctx, t, dur, w, h, wingSpeed) {
  const sky = ctx.createLinearGradient(0, 0, 0, h);
  sky.addColorStop(0, '#1a2f47');
  sky.addColorStop(1, '#264663');
  ctx.fillStyle = sky;
  ctx.fillRect(0, 0, w, h);
  const pulse = 0.5 + 0.5 * Math.sin(t * 4.5);
  const grad = ctx.createRadialGradient(w/2, h*0.58, 12, w/2, h*0.58, 180 + pulse * 60);
  grad.addColorStop(0, 'rgba(255, 232, 110, 0.95)');
  grad.addColorStop(1, 'rgba(255, 232, 110, 0)');
  ctx.fillStyle = grad;
  ctx.beginPath();
  ctx.arc(w/2, h*0.58, 260, 0, Math.PI * 2);
  ctx.fill();
  const flap = Math.sin(t * wingSpeed) * 0.4;
  ctx.fillStyle = 'rgba(210, 240, 255, 0.78)';
  ctx.save();
  ctx.translate(w/2, h*0.48);
  ctx.rotate(-0.4 + flap);
  ctx.fillRect(-110, -20, 110, 38);
  ctx.restore();
  ctx.fillStyle = '#fef6d8';
  ctx.font = 'bold 44px sans-serif';
  ctx.fillText('Firefly Glow', 70, 160);
}
"""
    audio_py = b"""import argparse, math, struct, wave
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument('--out-dir', default='audio')
p.add_argument('--duration', type=float, default=3.0)
p.add_argument('--spec', default='video_spec.json')
a = p.parse_args()
d = Path(a.out_dir); d.mkdir(parents=True, exist_ok=True)
sr = 48000; n = int(a.duration * sr)
for name, freq, amp in (('music.wav', 261.6, 3500.0), ('sfx.wav', 987.7, 2200.0)):
    with wave.open(str(d / name), 'wb') as w:
        w.setparams((1, 2, sr, 0, 'NONE', 'not compressed'))
        buf = bytearray()
        for i in range(n):
            buf.extend(struct.pack('<h', int(amp * math.sin(2 * math.pi * freq * (i / sr)))))
        w.writeframes(bytes(buf))
"""
    files = {
        "index.html": html,
        "src/main.js": main_js,
        "src/scenes/firefly.js": scene_js,
        "src/audio_gen.py": audio_py,
    }
    for name, frequency in (("music.wav", 262), ("sfx.wav", 988)):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            wav.writeframes(b"".join(struct.pack("<h", int(3500 * math.sin(2 * math.pi * frequency * i / 48000)))
                                     for i in range(288000)))
        files[f"audio/{name}"] = buf.getvalue()
    return files


def _manifest_for(files: dict[str, bytes], zbytes: bytes, job_id: str, attempt_id: str, sid: str) -> bytes:
    return json.dumps(
        {
            "schema_version": "2.0.0",
            "job_id": job_id,
            "attempt_id": attempt_id,
            "video_spec_sha256": hashlib.sha256(b"spec").hexdigest(),
            "director_brief_sha256": hashlib.sha256(b"brief").hexdigest(),
            "provider_id": "openai_agents",
            "provider_model_id": "gpt-6-astra",
            "remote_session_id": sid,
            "runtime": {
                "engine": "web_canvas",
                "version": "1.0.0",
                "render_command": "avs-web-render --entry index.html",
                "working_directory": ".",
                "output": "video.mp4",
            },
            "generated_source_files": [
                {"path": k, "sha256": hashlib.sha256(v).hexdigest(), "purpose": "scene animation"}
                for k, v in files.items()
            ],
            "assets": [],
            "requested_settings": {},
            "applied_settings": {},
            "render_mode": "hybrid",
            "status": "project_ready",
            "rendered_mp4_sha256": None,
            "source_artifact_sha256": hashlib.sha256(zbytes).hexdigest(),
        }
    ).encode("utf-8")


def test_http_classifies_credit_balance_exhausted_as_payment_required(monkeypatch) -> None:
    real_client = httpx.Client

    def handler(_req):
        return httpx.Response(
            429,
            json={
                "error": {
                    "code": "credit_balance_exhausted",
                    "type": "insufficient_quota",
                    "message": "You have no credits remaining.",
                }
            },
        )

    monkeypatch.setattr(
        httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw)
    )
    with client("openai", {"api_key": "test-key"}) as http:
        with pytest.raises(ProviderError) as exc:
            request(http, "POST", "responses", json={"model": "gpt-5.4-mini"})
        assert exc.value.code == "PAYMENT_REQUIRED"
        assert exc.value.retriable is False


def test_full_v2_pipeline_with_repair_and_revision(tmp_path: Path, monkeypatch) -> None:
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required")

    monkeypatch.setenv("OPENAI_API_KEY", "fixture-openai-key")
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    config = Config(
        data_dir=tmp_path,
        permit_http=True,
        environment_workspace="e2e-v2",
    )
    create_schema(config)
    slug = bootstrap(config, "E2E V2", "admin@e2e.test", "Long E2E Password 123")

    sessions: dict[str, dict] = {}
    turn_counter = 0
    real_client = httpx.Client
    real_render = worker_module.render_authored_project
    failed_once = False

    def render_with_one_interruption(*args, **kwargs):
        nonlocal failed_once
        if not failed_once:
            failed_once = True
            raise Error("RENDER_FAILED", "Fixture encoder interruption.")
        return real_render(*args, **kwargs)

    monkeypatch.setattr(worker_module, "render_authored_project", render_with_one_interruption)

    def fixture_narration(self, text, direction, destination):
        samples = bytearray()
        for i in range(36_000):
            samples.extend(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 220 * (i / 24_000)))))
        with wave.open(str(destination), "wb") as wav:
            wav.setparams((1, 2, 24_000, 0, "NONE", "not compressed"))
            wav.writeframes(samples)

    monkeypatch.setattr(OpenAIRealtimeSpeech, "synthesize", fixture_narration)

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal turn_counter
        host, path = req.url.host, req.url.path
        if host == "api.crossref.org":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "items": [
                            {
                                "title": ["Why Fireflies Glow: Bioluminescence Chemistry"],
                                "DOI": "10.1000/firefly1",
                                "publisher": "Science Press",
                                "abstract": "Luciferin reacts with oxygen.",
                                "published": {"date-parts": [[2024, 1]]},
                            }
                        ]
                    }
                },
            )
        if host == "en.wikipedia.org":
            return httpx.Response(
                200,
                json={
                    "query": {
                        "search": [
                            {"pageid": 12345, "title": "Firefly", "snippet": "Bioluminescent beetles."}
                        ]
                    }
                },
            )
        if host == "api.openai.com" and path == "/v1/responses":
            payload = json.loads(req.content)
            # Extract job_id from STUDIO DATA
            marker = "\nSTUDIO DATA\n"
            studio_data = json.loads(payload["input"].split(marker, 1)[1].split("\nFix this", 1)[0])
            job_id = studio_data["fixed"]["job_id"]
            packet = {
                "video_spec": {
                    "schema_version": "1.0.0",
                    "job_id": job_id,
                    "title": "Why fireflies glow",
                    "language": "en",
                    "topic": studio_data["fixed"]["topic"],
                    "genre": studio_data["fixed"]["genre"],
                    "style_id": "mascot",
                    "format": {"width": 720, "height": 1280, "fps": 24},
                    "duration_target_seconds": 6,
                    "hook": "Watch the lantern pulse.",
                    "story_beats": ["Hook: firefly glow", "Payoff: oxyluciferin light"],
                    "scenes": [
                        {
                            "id": "scene-1",
                            "start_seconds": 0,
                            "end_seconds": 3,
                            "purpose": "Hook",
                            "visual_direction": "Mascot wings flutter",
                            "narration": "Fireflies glow at night.",
                            "camera": "Push in",
                            "animation": "Wings beat",
                            "transition": "Fade",
                            "sfx": ["wing_flutter@0.4"],
                            "music_cue": "Warm pad",
                            "caption_text": "Fireflies glow at night.",
                            "source_claim_ids": ["c1"],
                        },
                        {
                            "id": "scene-2",
                            "start_seconds": 3,
                            "end_seconds": 6,
                            "purpose": "Chemistry",
                            "visual_direction": "Abdomen glows bright",
                            "narration": "Luciferin meets oxygen.",
                            "camera": "Close up",
                            "animation": "Glow pulse",
                            "transition": "Hold",
                            "sfx": ["shimmer@3.5"],
                            "music_cue": "Bright chime swell",
                            "caption_text": "Luciferin meets oxygen.",
                            "source_claim_ids": ["c1"],
                        },
                    ],
                    "source_claims": [
                        {
                            "id": "c1",
                            "claim": "Luciferin reacts with oxygen.",
                            "source_urls": [
                                "https://doi.org/10.1000/firefly1",
                                "https://en.wikipedia.org/?curid=12345",
                            ],
                            "confidence": 0.92,
                        }
                    ],
                    "audio_plan": {"voice_id": "nova", "music_rights_profile": "original"},
                    "publishing": {
                        "requires_human_approval": True,
                        "suggested_title": "Why fireflies glow",
                        "suggested_caption": "Science explainer",
                    },
                },
                "director_brief_md": "A" * 350 + "\nDetailed mascot firefly brief for coding agent.",
            }
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "model": "gpt-5.4-mini",
                    "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(packet)}]}],
                    "usage": {"input_tokens": 100, "output_tokens": 200},
                },
            )

        if host == "api.openai.com" and path == "/v1/agents/sessions":
            turn_counter += 1
            sid = f"sess_mock_{turn_counter}"
            body = json.loads(req.content)
            assert body["agent"]["model"] == "gpt-6-astra"
            assert body["agent"]["reasoning"] == {"effort": "low"}
            mounted = {
                f["path"].removeprefix("/workspace/job-input/"): __import__("base64").b64decode(f["data"])
                for f in body["environment"]["files"]
            }
            settings = json.loads(mounted["settings.json"])
            # Turn 1: simulate a bad composition.json-only output so bounded repair is exercised!
            if turn_counter == 1:
                bad_files = {"composition.json": b'{"scenes":[]}'}
                bad_zip = _zip_bytes(bad_files)
                bad_man = _manifest_for(bad_files, bad_zip, settings["job_id"], settings["attempt_id"], sid)
                sessions[sid] = {
                    "zip": bad_zip,
                    "manifest": bad_man,
                    "turn": f"turn_{turn_counter}",
                    "limit": body["spend_control"]["limit"],
                    "paused": True,
                }
            else:
                wing_speed = 36.0 if turn_counter >= 3 else 12.0
                good_files = _firefly_project(wing_speed=wing_speed)
                good_zip = _zip_bytes(good_files)
                good_man = _manifest_for(good_files, good_zip, settings["job_id"], settings["attempt_id"], sid)
                sessions[sid] = {
                    "zip": good_zip,
                    "manifest": good_man,
                    "turn": f"turn_{turn_counter}",
                }
            return httpx.Response(200, json={"id": sid, "environment": {"id": "env_mock"}})

        if host == "api.openai.com" and path.startswith("/v1/agents/sessions/"):
            parts = path.split("/")
            sid = parts[4]
            info = sessions[sid]
            if len(parts) == 5:
                if sid == "sess_mock_1":
                    if req.method == "POST":
                        limit = json.loads(req.content)["spend_control"]["limit"]
                        assert limit == info["limit"] + 25 and info["paused"]
                        info["paused"] = False
                        info["limit"] = limit
                    return httpx.Response(200, json={
                        "id": sid, "status": "budget_reached" if info["paused"] else "idle",
                        "spend_control": {"limit": info["limit"], "consumed": 15},
                    })
                return httpx.Response(200, json={"id": sid, "status": "idle", "spend_control": {"consumed": 15}})
            if path.endswith("/turns"):
                return httpx.Response(200, json={"data": [{"id": info["turn"], "status": "completed"}], "has_more": False})
            if path.endswith("/artifacts"):
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {
                                "id": "art_zip",
                                "path": "/workspace/outputs/project.zip",
                                "turn_id": info["turn"],
                                "size_bytes": len(info["zip"]),
                            },
                            {
                                "id": "art_man",
                                "path": "/workspace/outputs/production-manifest.json",
                                "turn_id": info["turn"],
                                "size_bytes": len(info["manifest"]),
                            },
                        ],
                        "has_more": False,
                    },
                )
            if path.endswith("/art_zip/content"):
                return httpx.Response(200, content=info["zip"])
            if path.endswith("/art_man/content"):
                return httpx.Response(200, content=info["manifest"])

        raise AssertionError(f"Unexpected HTTP call: {req.method} {req.url}")

    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))

    with TestClient(create_app(config)) as api:
        def hdrs():
            return {"X-Studio-Request": "1", "Idempotency-Key": str(uuid4())}
        assert api.post(
            "/api/v1/auth/login",
            headers=hdrs(),
            json={"email": "admin@e2e.test", "password": "Long E2E Password 123", "workspace": slug},
        ).is_success

        with db(config, write=True) as session:
            job_ws = session.scalar(__import__("sqlalchemy").select(__import__("studio.db", fromlist=["Workspace"]).Workspace))
            acc = Account(
                workspace_id=job_ws.id,
                platform="youtube",
                remote_account_id="UC_TEST",
                name="Test Channel",
                status="ready",
                encrypted="",
            )
            session.add(acc)
            session.flush()
            acc_id = acc.id

        create = api.post(
            "/api/v1/videos",
            headers=hdrs(),
            json={
                "entry_mode": "manual",
                "topic": "Why fireflies glow",
                "genre": "science",
                "style_id": "mascot",
                "target_duration_seconds": 6,
                "stage1": {"provider": "openai"},
                "stage2": {
                    "provider": "openai_agents", "model": "gpt-6-astra",
                    "reasoning_effort": "low", "execution_mode": "hybrid",
                },
                "generation": {"preset": "fast", "max_iterations": 2, "max_cost": 4.0, "review_creative_plan": True},
                "execution": {"workflow_engine": "legacy"},
            },
        )
        assert create.status_code == 202, create.text
        job_id = create.json()["data"]["job_id"]

        def approve_plan(result):
            plan = result["creative_plan"]
            decision = api.post(
                f"/api/v1/videos/{job_id}/creative-plan/review",
                headers=hdrs(),
                json={"plan_id": plan["id"], "plan_sha256": plan["sha256"], "decision": "approve"},
            )
            assert decision.status_code == 200 and decision.json()["data"]["status"] == "generating"

        worker = Worker(config)
        retry_audio = None
        resumed = False
        for _ in range(40):
            with db(config, write=True) as session:
                j = session.get(Job, job_id)
                j.next_at = "2000-01-01T00:00:00+00:00"
            worker.process_one()
            row = api.get(f"/api/v1/videos/{job_id}").json()["data"]
            if row["status"] == "awaiting_plan_review":
                assert not sessions
                approve_plan(row)
            if row["status"] == "failed" and row["error"]["code"] == "REMOTE_SESSION_BUDGET_EXCEEDED":
                assert not resumed and row["remote_id"] == "sess_mock_1"
                over_budget = api.post(f"/api/v1/videos/{job_id}/continue", headers=hdrs(), json={"additional_cents": 3000})
                assert over_budget.status_code == 409
                continued = api.post(f"/api/v1/videos/{job_id}/continue", headers=hdrs(), json={"additional_cents": 25})
                assert continued.status_code == 202, continued.text
                assert api.post(f"/api/v1/videos/{job_id}/continue", headers=hdrs(), json={"additional_cents": 25}).status_code == 409
                resumed = True
            if row["status"] == "failed" and row["error"]["code"] == "RENDER_FAILED":
                assert row["resume_status"] == "rendering"
                assert retry_audio is None and turn_counter == 2
                retry_audio = next(item["id"] for item in row["stage_artifacts"] if item["current"])
                assert api.post(f"/api/v1/videos/{job_id}/retry", headers=hdrs()).is_success
            if row["status"] == "awaiting_review":
                break
        assert row["status"] == "awaiting_review", row
        assert row["stage2_model"] == "gpt-6-astra"
        assert row["applied"]["managed_reasoning_effort"] == "low"
        narration = row["stage_artifacts"][0]
        assert narration["mime"] == "audio/wav"
        preview = api.get(narration["url"], headers={"Range": "bytes=0-3"})
        assert preview.status_code == 206 and preview.content == b"RIFF"
        notices = api.get("/api/v1/notifications").json()["data"]
        ready = next(item for item in notices if item["kind"] == "ready_for_review")
        assert ready["job_id"] == job_id and not ready["read"]
        assert api.put(f"/api/v1/notifications/{ready['id']}/read", headers=hdrs()).status_code == 200
        assert api.put(f"/api/v1/notifications/{ready['id']}/read", headers=hdrs()).status_code == 200
        assert next(item for item in api.get("/api/v1/notifications").json()["data"] if item["id"] == ready["id"])["read"]
        assert api.put("/api/v1/notifications/read-all", headers=hdrs()).is_success
        assert all(item["read"] for item in api.get("/api/v1/notifications").json()["data"])
        assert api.put(f"/api/v1/notifications/{ready['id']}/dismiss", headers=hdrs()).is_success
        assert all(item["id"] != ready["id"] for item in api.get("/api/v1/notifications").json()["data"])
        assert api.put("/api/v1/notification-preferences", headers=hdrs(), json={"deliverables": False}).is_success
        assert not any(item["kind"] == "narration_ready" for item in api.get("/api/v1/notifications").json()["data"])
        assert turn_counter == 2  # Turn 1 failed validation -> bounded repair -> Turn 2 succeeded!
        assert resumed and not sessions["sess_mock_1"]["paused"]
        assert retry_audio and any(item["id"] == retry_audio and item["current"] for item in row["stage_artifacts"])
        assert len([item for item in row["usage"] if item["stage"] == "production"]) == 2
        v1 = row["versions"][0]
        assert v1["qa"]["passed"] is True
        assert v1["qa"]["authored_source_verified"] is True
        assert v1["provenance"]["runtime_engine"] == "web_canvas"
        project = next(item for item in v1["artifacts"] if item["kind"] == "agent_project")
        source = api.get(f"{project['url']}/text", params={"member": "src/main.js"})
        assert source.status_code == 200 and "__AVS_RENDER_FRAME__" in source.json()["data"]["text"]
        assert api.get(f"{project['url']}/text", params={"member": "../src/main.js"}).status_code == 404

        link = f"/api/v1/videos/{job_id}/versions/{v1['id']}/evidence"
        exported = api.get(link)
        assert exported.status_code == 200, exported.text[:200] if exported.status_code != 200 else ""
        with zipfile.ZipFile(io.BytesIO(exported.content)) as package:
            manifest = json.loads(package.read("evidence.json"))
            assert manifest["cost_snapshot"]["scope"] == "whole_job"
            assert manifest["version_id"] == v1["id"]
            assert hashlib.sha256(package.read("artifacts/video.mp4")).hexdigest() == v1["sha256"]
            assert "artifacts/agent_project.zip" in package.namelist()
            assert "artifacts/qa.json" in package.namelist()
            for entry in manifest["files"]:
                assert hashlib.sha256(package.read(entry["path"])).hexdigest() == entry["sha256"]
        assert api.get(link.replace(v1["id"], str(uuid4()))).status_code == 404

        # Approve v1
        assert api.post(
            f"/api/v1/videos/{job_id}/reviews",
            headers=hdrs(),
            json={
                "decision": "approve",
                "asset_version_id": v1["id"],
                "artifact_sha256": v1["sha256"],
                "confirm_publish_policy": True,
                "metadata": {"title": "Firefly v1", "privacy": "private", "account_ids": [acc_id]},
            },
        ).is_success

        # Request targeted revision -> revokes approval, revises source code, produces new MP4 hash
        assert api.post(
            f"/api/v1/videos/{job_id}/reviews",
            headers=hdrs(),
            json={
                "decision": "revision",
                "asset_version_id": v1["id"],
                "artifact_sha256": v1["sha256"],
                "comments": "Double wing beat speed.",
                "scene_ids": ["scene-2"],
            },
        ).is_success
        with db(config, write=True) as session:
            j = session.get(Job, job_id)
            assert j.status == "revision_requested"

        for _ in range(30):
            with db(config, write=True) as session:
                j = session.get(Job, job_id)
                j.next_at = "2000-01-01T00:00:00+00:00"
            worker.process_one()
            row2 = api.get(f"/api/v1/videos/{job_id}").json()["data"]
            if row2["status"] == "awaiting_plan_review":
                assert row2["creative_plan"]["id"] != row["creative_plan"]["id"]
                approve_plan(row2)
            if row2["status"] == "awaiting_review":
                break
        assert row2["status"] == "awaiting_review", row2
        v2 = row2["versions"][0]
        assert v2["number"] == 2
        assert v2["sha256"] != v1["sha256"]
        # The immutable export keeps the original selection after revision.
        with zipfile.ZipFile(io.BytesIO(api.get(link).content)) as archived:
            assert hashlib.sha256(archived.read("artifacts/video.mp4")).hexdigest() == v1["sha256"]
        # Old approval cannot publish v2
        assert (
            api.post(
                "/api/v1/publications",
                headers=hdrs(),
                json={"job_id": job_id, "account_id": acc_id},
            ).status_code
            == 403
        )

        # The same durable flow accepts a blank Autopilot rule. Only external I/O is replaced.
        monkeypatch.setattr(autopilot, "trend_candidates", lambda region, *_: [{
            "topic": "How beetles use light signals",
            "region": region,
            "sources": row["research"]["sources"],
            "published_at": utcnow().isoformat(),
            "search_count_floor": None,
            "signal": "fixture",
        }])
        auto_rule = api.post("/api/v1/autopilot/rules", headers=hdrs(), json={
            "name": "Science discoveries",
            "video": {
                "target_duration_seconds": 6, "style_id": "mascot",
                "stage1": {"provider": "openai"},
                "stage2": {"provider": "openai_agents", "model": "gpt-6-astra", "reasoning_effort": "low"},
                "generation": {"preset": "fast", "max_cost": 2},
                "execution": {"workflow_engine": "legacy"},
            },
        })
        assert auto_rule.status_code == 201, auto_rule.text
        auto_id = auto_rule.json()["data"]["id"]
        submitted = api.post(f"/api/v1/autopilot/rules/{auto_id}/trigger", headers=hdrs())
        assert submitted.status_code == 202, submitted.text
        auto_job_id = submitted.json()["data"]["job_id"]
        for _ in range(24):
            with db(config, write=True) as session:
                session.get(Job, auto_job_id).next_at = "2000-01-01T00:00:00+00:00"
            worker.process_one()
            auto_job = api.get(f"/api/v1/videos/{auto_job_id}").json()["data"]
            if auto_job["status"] in {"awaiting_review", "failed", "blocked_external"}:
                break
        assert auto_job["status"] == "awaiting_review", auto_job.get("error")
        assert auto_job["topic"] == "How beetles use light signals"
        assert auto_job["entry_mode"] == "autonomous" and auto_job["versions"][0]["qa"]["passed"]
        assert api.get(link.replace(job_id, auto_job["id"])).status_code == 404
        from studio.db import Artifact
        from studio.storage import artifact_path

        with db(config) as session:
            archived_project = artifact_path(config, session.get(Artifact, project["id"]).storage_key)
        original = archived_project.read_bytes()
        try:
            archived_project.write_bytes(bytes([original[0] ^ 1]) + original[1:])
            assert api.get(link).status_code == 409
        finally:
            archived_project.write_bytes(original)
        assert not auto_job["reviews"]
