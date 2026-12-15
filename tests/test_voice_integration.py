"""Integration and security tests for multi-provider voice AI, custom voices, regeneration, and rendering."""

from __future__ import annotations

import base64
import io
import json
import math
import shutil
import struct
import wave
import zipfile
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from studio.api import create_app
from studio.config import Config
from studio.db import Job, StageArtifact, bootstrap, create_schema, db
from studio.worker import Worker


def _pcm_bytes(duration_s: float = 0.5, rate: int = 24_000, freq: float = 440.0) -> bytes:
    n = int(duration_s * rate)
    return b"".join(struct.pack("<h", int(4000 * math.sin(2 * math.pi * freq * i / rate))) for i in range(n))


def _wav_bytes(duration_s: float = 0.5, rate: int = 24_000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        w.writeframes(_pcm_bytes(duration_s, rate))
    return buf.getvalue()


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, content in files.items():
            zf.writestr(path, content)
    return buf.getvalue()


def _sign_in(client: TestClient, email: str, password: str, workspace: str):
    resp = client.post(
        "/api/v1/auth/login",
        headers={"X-Studio-Request": "1"},
        json={"email": email, "password": password, "workspace": workspace},
    )
    assert resp.status_code == 200, resp.text


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg is required")
def test_elevenlabs_end_to_end_connection_discovery_audition_narration_render_and_regeneration(tmp_path, monkeypatch):
    conf = Config(
        database_url=f"sqlite:///{tmp_path / 'voice.db'}",
        data_dir=tmp_path,
        permit_http=True,
        encryption_key=Fernet.generate_key().decode(),
    )
    create_schema(conf)
    bootstrap(conf, "Workspace One", "admin1@example.test", "A very long secure password 1")
    bootstrap(conf, "Workspace Two", "admin2@example.test", "A very long secure password 2")

    el_secret = "sk_el_super_secret_test_value"
    openai_secret = "fixture-openai-key"
    synth_calls = []

    project_files = {
        "index.html": b"<!doctype html><html><body><canvas id='c' width='720' height='1280'></canvas><script type='module' src='./src/main.js'></script></body></html>",
        "src/main.js": b"""
const c = document.getElementById('c');
const ctx = c.getContext('2d');
window.__AVS_RENDER_FRAME__ = (frame, t, dur, w, h) => {
  ctx.fillStyle = '#1f3652';
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = '#ffd166';
  ctx.fillRect(80, 200, 200 + Math.sin(t) * 40, 120);
};
window.__AVS_READY__ = true;
""",
        "audio/music.wav": _wav_bytes(6.0, 48_000),
        "audio/sfx.wav": _wav_bytes(6.0, 48_000),
    }
    zip_data = _zip_bytes(project_files)

    original_client = httpx.Client

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if req.url.host == "api.elevenlabs.io":
            assert req.headers.get("xi-api-key") == el_secret
            if req.url.path == "/v1/user/subscription":
                return httpx.Response(200, json={"tier": "creator", "character_count": 0, "character_limit": 100000, "can_use_instant_voice_cloning": True})
            if req.url.path == "/v1/models":
                return httpx.Response(200, json=[{
                    "model_id": "eleven_multilingual_v2",
                    "name": "Eleven Multilingual v2",
                    "can_do_text_to_speech": True,
                    "can_use_style": True,
                    "languages": [{"language_id": "en"}],
                }])
            if req.url.path == "/v1/voices":
                return httpx.Response(200, json={"voices": [{
                    "voice_id": "el_narrator_1",
                    "name": "Maya Studio",
                    "category": "premade",
                    "preview_url": "https://storage.googleapis.com/eleven-public-prod/maya.wav",
                    "verified_languages": [{"language": "en", "model_id": "eleven_multilingual_v2"}],
                }]})
            if req.url.path == "/v1/voices/el_narrator_1":
                return httpx.Response(200, json={
                    "voice_id": "el_narrator_1",
                    "name": "Maya Studio",
                    "category": "premade",
                    "preview_url": "https://storage.googleapis.com/eleven-public-prod/maya.wav",
                    "verified_languages": [{"language": "en", "model_id": "eleven_multilingual_v2"}],
                })
            if req.url.path == "/v1/text-to-speech/el_narrator_1/with-timestamps":
                body = json.loads(req.content)
                synth_calls.append(body["text"])
                is_updated = "Updated" in body["text"]
                pcm = _pcm_bytes(1.1 if is_updated else 0.8, 24_000, freq=660.0 if is_updated else 440.0)
                return httpx.Response(
                    200,
                    headers={"character-cost": str(len(body["text"])), "request-id": f"el-req-{len(synth_calls)}"},
                    json={
                        "audio_base64": base64.b64encode(pcm).decode(),
                        "alignment": {
                            "characters": list("Hi"),
                            "character_start_times_seconds": [0.0, 0.1],
                            "character_end_times_seconds": [0.1, 0.25],
                        },
                    },
                )
        if req.url.host == "storage.googleapis.com":
            return httpx.Response(200, content=_wav_bytes(0.4, 24_000), headers={"content-type": "audio/wav"})
        if req.url.host == "api.openai.com":
            if req.url.path == "/v1/responses":
                spec_json = {
                    "schema_version": "1.0.0",
                    "job_id": json.loads(req.content)["input"].split('"job_id": "')[1].split('"')[0],
                    "title": "Ocean Signals",
                    "language": "en",
                    "topic": "Ocean Signals",
                    "genre": "educational",
                    "style_id": "motion_graphics",
                    "format": {"width": 720, "height": 1280, "fps": 24},
                    "duration_target_seconds": 6,
                    "hook": "Why the deep ocean glows",
                    "story_beats": ["Hook", "Reveal"],
                    "scenes": [
                        {
                            "id": "scene-1",
                            "start_seconds": 0,
                            "end_seconds": 3.0,
                            "purpose": "Hook",
                            "visual_direction": "Deep blue glow",
                            "narration": "Deep water hides living light.",
                            "camera": "Slow push",
                            "animation": "Glow pulse",
                            "transition": "Fade",
                            "sfx": [],
                            "music_cue": "Ambient",
                            "caption_text": "Deep water hides living light.",
                            "source_claim_ids": ["c1"],
                        },
                        {
                            "id": "scene-2",
                            "start_seconds": 3.0,
                            "end_seconds": 6.0,
                            "purpose": "Explain",
                            "visual_direction": "Gold sparks",
                            "narration": "Chemicals spark bright flashes.",
                            "camera": "Hold",
                            "animation": "Spark",
                            "transition": "Cut",
                            "sfx": [],
                            "music_cue": "Ambient",
                            "caption_text": "Chemicals spark bright flashes.",
                            "source_claim_ids": ["c1"],
                        },
                    ],
                    "source_claims": [{"id": "c1", "claim": "Marine organisms glow.", "source_urls": ["https://example.test/ocean"], "confidence": 0.9}],
                    "audio_plan": {"voice_id": "el_narrator_1", "music_rights_profile": "original"},
                    "publishing": {"requires_human_approval": True, "suggested_title": "Ocean Signals", "suggested_caption": "Caption"},
                }
                packet = {"video_spec": spec_json, "director_brief_md": "Detailed director brief " * 25}
                return httpx.Response(200, json={
                    "status": "completed",
                    "model": "gpt-5.4-mini",
                    "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(packet)}]}],
                    "usage": {"input_tokens": 100, "output_tokens": 200},
                })
            if req.url.path == "/v1/agents/sessions":
                return httpx.Response(200, json={"id": "sess_voice_test", "model": "gpt-6-sol", "environment": {"id": "env_mock"}})
            if req.url.path == "/v1/agents/sessions/sess_voice_test":
                return httpx.Response(200, json={"id": "sess_voice_test", "status": "idle", "spend_control": {"consumed": 5}})
            if req.url.path == "/v1/agents/sessions/sess_voice_test/turns":
                return httpx.Response(200, json={"data": [{"id": "turn_1", "status": "completed"}], "has_more": False})
            if req.url.path == "/v1/agents/sessions/sess_voice_test/artifacts":
                import hashlib
                with db(conf) as sess:
                    j = sess.query(Job).first()
                    manifest = {
                        "schema_version": "2.0.0",
                        "job_id": j.id,
                        "attempt_id": j.attempt_ref,
                        "video_spec_sha256": hashlib.sha256(b"s").hexdigest(),
                        "director_brief_sha256": hashlib.sha256(b"b").hexdigest(),
                        "provider_id": "openai_agents",
                        "provider_model_id": "gpt-6-sol",
                        "remote_session_id": "sess_voice_test",
                        "runtime": {"engine": "web_canvas", "version": "1.0.0", "render_command": "avs-web-render --entry index.html", "working_directory": ".", "output": "video.mp4"},
                        "generated_source_files": [{"path": p, "sha256": hashlib.sha256(b).hexdigest(), "purpose": "code"} for p, b in project_files.items()],
                        "assets": [],
                        "requested_settings": {},
                        "applied_settings": {},
                        "render_mode": "hybrid",
                        "status": "project_ready",
                        "rendered_mp4_sha256": None,
                        "source_artifact_sha256": hashlib.sha256(zip_data).hexdigest(),
                    }
                    man_bytes = json.dumps(manifest).encode()
                return httpx.Response(200, json={"data": [
                    {"id": "f1", "path": "/workspace/outputs/project.zip", "turn_id": "turn_1", "size_bytes": len(zip_data)},
                    {"id": "f2", "path": "/workspace/outputs/production-manifest.json", "turn_id": "turn_1", "size_bytes": len(man_bytes)},
                ], "has_more": False})
            if req.url.path == "/v1/agents/sessions/sess_voice_test/artifacts/f1/content":
                return httpx.Response(200, content=zip_data)
            if req.url.path == "/v1/agents/sessions/sess_voice_test/artifacts/f2/content":
                import hashlib
                with db(conf) as sess:
                    j = sess.query(Job).first()
                    manifest = {
                        "schema_version": "2.0.0",
                        "job_id": j.id,
                        "attempt_id": j.attempt_ref,
                        "video_spec_sha256": hashlib.sha256(b"s").hexdigest(),
                        "director_brief_sha256": hashlib.sha256(b"b").hexdigest(),
                        "provider_id": "openai_agents",
                        "provider_model_id": "gpt-6-sol",
                        "remote_session_id": "sess_voice_test",
                        "runtime": {"engine": "web_canvas", "version": "1.0.0", "render_command": "avs-web-render --entry index.html", "working_directory": ".", "output": "video.mp4"},
                        "generated_source_files": [{"path": p, "sha256": hashlib.sha256(b).hexdigest(), "purpose": "code"} for p, b in project_files.items()],
                        "assets": [],
                        "requested_settings": {},
                        "applied_settings": {},
                        "render_mode": "hybrid",
                        "status": "project_ready",
                        "rendered_mp4_sha256": None,
                        "source_artifact_sha256": hashlib.sha256(zip_data).hexdigest(),
                    }
                    return httpx.Response(200, content=json.dumps(manifest).encode())
        return httpx.Response(404, json={"error": {"message": f"Unhandled {url}"}})

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setattr("studio.worker.dossier", lambda topic, budget, seed=None: {
        "sources": [
            {"url": "https://example.test/ocean", "publisher": "Ocean Press", "title": "Ocean", "excerpt": "Marine organisms glow."},
            {"url": "https://example.test/light", "publisher": "Marine Lab", "title": "Bioluminescence", "excerpt": "Chemicals emit light."},
        ]
    })

    app = create_app(conf)
    headers = {"X-Studio-Request": "1"}
    with TestClient(app) as c1, TestClient(app) as c2:
        _sign_in(c1, "admin1@example.test", "A very long secure password 1", "workspace-one")
        _sign_in(c2, "admin2@example.test", "A very long secure password 2", "workspace-two")

        # Save ElevenLabs + OpenAI connections in Workspace One
        el_conn = c1.post("/api/v1/connections", headers=headers, json={"provider_id": "elevenlabs", "credentials": {"api_key": el_secret}})
        assert el_conn.status_code == 200
        assert el_secret not in el_conn.text  # Secret never leaked
        el_conn_id = el_conn.json()["data"]["id"]

        c1.post("/api/v1/connections", headers=headers, json={"provider_id": "openai", "credentials": {"api_key": openai_secret}})
        c1.post("/api/v1/connections", headers=headers, json={"provider_id": "openai_agents", "credentials": {"api_key": openai_secret}})

        # Probe ElevenLabs connection -> discovers models and voices
        tested = c1.post(f"/api/v1/connections/{el_conn_id}/test", headers=headers)
        assert tested.status_code == 200
        assert tested.json()["data"]["status"] == "ready"
        assert tested.json()["data"]["voices_count"] == 1
        assert el_secret not in tested.text

        # Voice discovery & workspace isolation
        voices_resp = c1.get("/api/v1/speech/voices?provider_id=elevenlabs", headers=headers)
        assert voices_resp.status_code == 200
        assert voices_resp.json()["data"]["voices"][0]["voice_id"] == "el_narrator_1"
        assert c2.get("/api/v1/speech/voices?provider_id=elevenlabs", headers=headers).json()["data"]["voices"] == []

        # Free audition works and caches
        aud1 = c1.post("/api/v1/speech/audition", headers=headers, json={
            "provider_id": "elevenlabs", "model_id": "eleven_multilingual_v2", "voice_id": "el_narrator_1", "language": "en",
        })
        assert aud1.status_code == 200
        assert aud1.headers["x-avs-speech-paid"] == "0"
        assert aud1.content.startswith(b"RIFF")
        aud2 = c1.post("/api/v1/speech/audition", headers=headers, json={
            "provider_id": "elevenlabs", "model_id": "eleven_multilingual_v2", "voice_id": "el_narrator_1", "language": "en",
        })
        assert aud2.headers["x-avs-speech-cached"] == "1"

        # Create video with explicit VoiceConfiguration snapshot
        job_resp = c1.post(
            "/api/v1/videos",
            headers=headers | {"Idempotency-Key": str(uuid4())},
            json={
                "topic": "Ocean Signals",
                "target_duration_seconds": 6,
                "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
                "stage2": {"provider": "openai_agents", "model": "gpt-6-sol"},
                "voice_config": {
                    "provider_id": "elevenlabs",
                    "model_id": "eleven_multilingual_v2",
                    "voice_id": "el_narrator_1",
                    "language": "en",
                    "stability": 0.65,
                },
                "generation": {"preset": "fast", "max_cost": 5, "render": {"narration": True, "caption": True, "music": "auto"}},
                "execution": {"workflow_engine": "legacy"},
            },
        )
        assert job_resp.status_code == 202, job_resp.text
        job_id = job_resp.json()["data"]["job_id"]

        # Run worker through full pipeline: queued -> researching -> scripting -> generating -> rendering -> qa -> awaiting_review
        worker = Worker(conf)
        for _ in range(15):
            with db(conf, write=True) as s:
                s.get(Job, job_id).next_at = "2000-01-01T00:00:00+00:00"
            worker.process_one()
            with db(conf) as s:
                if s.get(Job, job_id).status in {"awaiting_review", "failed", "blocked_external"}:
                    break

        detail = c1.get(f"/api/v1/videos/{job_id}").json()["data"]
        assert detail["status"] == "awaiting_review", detail.get("error")
        assert len(detail["versions"]) == 1
        v1_sha = detail["versions"][0]["sha256"]
        assert len(detail["stage_artifacts"]) == 2
        assert detail["stage_artifacts"][0]["provider_id"] == "elevenlabs"
        assert detail["stage_artifacts"][0]["sample_rate"] == 48_000
        assert any(u["stage"] == "narration" and u["provider"] == "elevenlabs" for u in detail["usage"])

        # Targeted regeneration of scene-1 only: preserves scene-2, creates immutable new StageArtifact, schedules render -> v2
        synth_calls.clear()
        regen = c1.post(
            f"/api/v1/videos/{job_id}/narration/regenerate",
            headers=headers | {"Idempotency-Key": str(uuid4())},
            json={
                "scope": "scene",
                "scene_ids": ["scene-1"],
                "narration_overrides": {"scene-1": "Updated deep ocean light narration."},
            },
        )
        assert regen.status_code == 202, regen.text
        assert regen.json()["data"]["regenerated_scenes"] == ["scene-1"]
        assert regen.json()["data"]["re_render_scheduled"] is True
        assert synth_calls == ["Updated deep ocean light narration."]

        for _ in range(8):
            with db(conf, write=True) as s:
                s.get(Job, job_id).next_at = "2000-01-01T00:00:00+00:00"
            worker.process_one()
            with db(conf) as s:
                if s.get(Job, job_id).status in {"awaiting_review", "failed", "blocked_external"}:
                    break

        after = c1.get(f"/api/v1/videos/{job_id}").json()["data"]
        assert after["status"] == "awaiting_review"
        assert len(after["versions"]) == 2
        assert after["versions"][0]["sha256"] != v1_sha
        with db(conf) as s:
            artifacts = s.query(StageArtifact).filter(StageArtifact.job_id == job_id).all()
            assert len(artifacts) == 3  # 2 original immutable + 1 new regenerated artifact


def test_custom_voice_consent_isolation_and_revocation_safety(tmp_path, monkeypatch):
    conf = Config(
        database_url=f"sqlite:///{tmp_path / 'cv.db'}",
        data_dir=tmp_path,
        permit_http=True,
        encryption_key=Fernet.generate_key().decode(),
    )
    create_schema(conf)
    bootstrap(conf, "Org Alpha", "a@example.test", "A very long secure password 1")
    bootstrap(conf, "Org Beta", "b@example.test", "A very long secure password 2")

    original_client = httpx.Client

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/user/subscription":
            return httpx.Response(200, json={"can_use_instant_voice_cloning": True})
        if req.url.path == "/v1/voices/add":
            return httpx.Response(200, json={"voice_id": "el_cloned_99"})
        if req.url.path == "/v1/voices/el_cloned_99" and req.method == "DELETE":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(404)

    monkeypatch.setattr(httpx, "Client", lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs))

    app = create_app(conf)
    headers = {"X-Studio-Request": "1"}
    sample_b64 = base64.b64encode(_wav_bytes(1.0, 24_000)).decode()

    with TestClient(app) as ca, TestClient(app) as cb:
        _sign_in(ca, "a@example.test", "A very long secure password 1", "org-alpha")
        _sign_in(cb, "b@example.test", "A very long secure password 2", "org-beta")

        ca.post("/api/v1/connections", headers=headers, json={"provider_id": "elevenlabs", "credentials": {"api_key": "el-key"}})

        # Blocked when workspace policy has cloning disabled
        r1 = ca.post("/api/v1/speech/custom-voices/clone", headers=headers, json={
            "provider_id": "elevenlabs", "name": "Speaker", "audio_base64": sample_b64,
            "consent_verified": True, "consent_reference": "doc-1", "rights_declaration": "Signed release form 2026-12-12",
        })
        assert r1.status_code == 403
        assert r1.json()["error"]["code"] == "VOICE_CLONING_DISABLED"

        # Enable cloning in Org Alpha settings, still blocked if consent missing
        ca.patch("/api/v1/settings", headers=headers, json={"allow_voice_cloning": True})
        r2 = ca.post("/api/v1/speech/custom-voices/clone", headers=headers, json={
            "provider_id": "elevenlabs", "name": "Speaker", "audio_base64": sample_b64,
            "consent_verified": False,
        })
        assert r2.status_code == 422
        assert r2.json()["error"]["code"] == "CONSENT_REQUIRED"

        # Valid consented clone succeeds
        r3 = ca.post("/api/v1/speech/custom-voices/clone", headers=headers, json={
            "provider_id": "elevenlabs", "name": "Speaker", "audio_base64": sample_b64,
            "consent_verified": True, "consent_reference": "doc-1", "rights_declaration": "Signed release form 2026-12-12",
        })
        assert r3.status_code == 201
        cv_id = r3.json()["data"]["id"]

        # Org Beta cannot see or revoke Org Alpha's custom voice
        assert cb.get("/api/v1/speech/custom-voices").json()["data"] == []
        assert cb.post(f"/api/v1/speech/custom-voices/{cv_id}/revoke", headers=headers).status_code == 404

        # Revoke custom voice -> validation fails safely rather than silently replacing voice
        rev = ca.post(f"/api/v1/speech/custom-voices/{cv_id}/revoke", headers=headers)
        assert rev.status_code == 200
        assert rev.json()["data"]["status"] == "revoked"
        val = ca.post("/api/v1/speech/validate", headers=headers, json={
            "provider_id": "elevenlabs", "voice_id": "el_cloned_99",
        })
        assert val.status_code == 422
        assert val.json()["error"]["code"] == "CUSTOM_VOICE_UNAVAILABLE"
