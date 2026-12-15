"""Phase B tests: versioned capability registry, model/effort enforcement, durable coding lifecycle, source validation."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select
from studio import providers
from studio.agents.capabilities import capability_registry_snapshot, validate_agent_model_capability
from studio.api import create_app
from studio.config import Config
from studio.contracts import Error, canonical
from studio.db import Job, ProviderOperation, User, Workspace, bootstrap, create_schema, db
from studio.manifest import validate_project_bundle
from studio.providers.capability_registry import CAPABILITY_REGISTRY_VERSION, get_model_capability
from studio.providers.http import ProviderError
from studio.worker import Worker

REQUIRED_CAPABILITY_FIELDS = {
    "registry_version",
    "provider_id",
    "model_id",
    "supports_managed_coding",
    "supported_reasoning_efforts",
    "supported_environments",
    "supports_artifacts",
    "supports_session_resumption",
    "usage_reporting",
    "billing_precision",
    "supported_service_tiers",
    "entitlement_status",
    "capability_verification_status",
    "last_verified_at",
}


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, content in files.items():
            zf.writestr(path, content)
    return buf.getvalue()


def _setup_ws(tmp_path: Path):
    conf = Config(
        database_url=f"sqlite:///{tmp_path / 'phase_b.db'}",
        data_dir=tmp_path,
        permit_http=True,
        encryption_key=Fernet.generate_key().decode(),
        environment_workspace="phase-b",
    )
    create_schema(conf)
    slug = bootstrap(conf, "Phase B", "admin@phaseb.test", "A very secure Phase B password 123")
    with db(conf) as session:
        ws = session.scalar(select(Workspace).where(Workspace.slug == slug))
        user = session.scalar(select(User).where(User.workspace_id == ws.id))
    return conf, slug, ws.id, user


def test_versioned_capability_registry_and_providers_endpoint(tmp_path):
    snap = capability_registry_snapshot()
    assert snap["registry_version"] == CAPABILITY_REGISTRY_VERSION
    assert len(snap["models"]) >= 10
    for item in snap["models"]:
        assert REQUIRED_CAPABILITY_FIELDS <= set(item.keys())
        assert item["registry_version"] == CAPABILITY_REGISTRY_VERSION

    # Dynamic entitlement classification
    unconf = get_model_capability("claude_managed", "claude-sonnet-5-5", credentials={"api_key": "k"})
    assert unconf["entitlement_status"] == "unconfigured"
    entitled = get_model_capability(
        "openai_agents",
        "gpt-6-sol",
        credentials={"api_key": "k"},
        readiness_report={"status": "ready", "models": ["gpt-6-sol"], "last_verified_at": "2026-12-14T00:00:00+00:00"},
    )
    assert entitled["entitlement_status"] == "entitled"
    assert entitled["capability_verification_status"] == "live_session_verified"

    conf, slug, _, _ = _setup_ws(tmp_path)
    app = create_app(conf)
    h = {"X-Studio-Request": "1"}
    with TestClient(app) as client:
        assert client.post(
            "/api/v1/auth/login",
            headers=h,
            json={"email": "admin@phaseb.test", "password": "A very secure Phase B password 123", "workspace": slug},
        ).status_code == 200
        resp = client.get("/api/v1/providers")
        assert resp.status_code == 200
        oa = next(p for p in resp.json()["data"] if p["provider_id"] == "openai_agents")
        assert oa["capability_registry_version"] == CAPABILITY_REGISTRY_VERSION
        assert any(m["model_id"] == "gpt-6-sol" for m in oa["model_capabilities"])


def test_model_and_effort_enforced_fail_closed_before_dispatch():
    for pid in ("openai_agents", "claude_managed", "self_managed_openai"):
        driver = providers.get_coding_driver(pid)
        with pytest.raises(ProviderError) as exc_model:
            driver.validate_model("unregistered-model-9000", None)
        assert exc_model.value.code == "UNSUPPORTED_MODEL_SETTING"

        with pytest.raises(ProviderError) as exc_agent:
            validate_agent_model_capability(
                role="video_coder",
                provider=pid,
                model="unregistered-model-9000",
                reasoning_effort=None,
                requires_coding=True,
            )
        assert exc_agent.value.code == "UNSUPPORTED_MODEL_SETTING"

    # Unsupported reasoning effort on valid model also fails closed
    with pytest.raises(ProviderError) as exc_eff:
        validate_agent_model_capability(
            role="video_coder",
            provider="openai_agents",
            model="gpt-6-astra",
            reasoning_effort="none",
            requires_coding=True,
        )
    assert exc_eff.value.code == "UNSUPPORTED_MODEL_SETTING"


def test_legacy_coding_durable_provider_operation_lifecycle_and_recovery(tmp_path, monkeypatch):
    conf, _, ws_id, user = _setup_ws(tmp_path)
    with db(conf, write=True) as session:
        job = Job(
            workspace_id=ws_id,
            user_id=user.id,
            idempotency_key="phase-b-durable",
            request_hash="a" * 64,
            topic="How Bioluminescence Works",
            status="generating",
            reserved=2.0,
            attempt=1,
            stage2_provider="openai_agents",
            stage2_connection="environment",
            config={
                "entry_mode": "manual",
                "generation": {"max_cost": 2.0, "max_iterations": 2, "timeout_seconds": 300, "preset": "fast"},
                "stage1": {"provider": "openai"},
                "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "reasoning_effort": "medium"},
            },
            applied={"render": {"width": 720, "height": 1280, "fps": 24, "narration": False, "caption": True, "music": "auto"}},
            spec={
                "schema_version": "1.0.0",
                "job_id": "j",
                "topic": "How Bioluminescence Works",
                "title": "Bioluminescence",
                "genre": "educational",
                "style_id": "motion_graphics",
                "language": "en",
                "duration_target_seconds": 4,
                "format": {"width": 720, "height": 1280, "fps": 24},
                "hook": "Hook",
                "story_beats": ["One", "Two"],
                "scenes": [
                    {
                        "id": "s1",
                        "start_seconds": 0,
                        "end_seconds": 4,
                        "purpose": "Explain",
                        "visual_direction": "Glow orb",
                        "narration": "Cold chemical light.",
                        "camera": "Static",
                        "animation": "Pulse",
                        "transition": "Cut",
                        "sfx": [],
                        "music_cue": "Soft ambient",
                        "caption_text": "Cold chemical light.",
                        "source_claim_ids": ["c1"],
                    }
                ],
                "source_claims": [{"id": "c1", "claim": "Luciferin emits light.", "source_urls": ["https://example.test"], "confidence": 0.9}],
                "audio_plan": {"voice_id": "system", "music_rights_profile": "original"},
                "publishing": {"requires_human_approval": True, "suggested_title": "Bioluminescence", "suggested_caption": "Cap"},
            },
            research={"topic": "How Bioluminescence Works", "sources": [{"url": "https://example.test", "publisher": "Pub", "title": "T", "excerpt": "E"}]},
            brief="B" * 320,
        )
        session.add(job)
        session.flush()
        jid = job.id

    proj_files = {
        "index.html": b"<!doctype html><html><body><canvas id='c'></canvas><script type='module' src='./src/main.js'></script></body></html>",
        "src/main.js": b"window.__AVS_RENDER_FRAME__ = () => {}; window.__AVS_READY__ = true;",
    }
    zip_data = _zip_bytes(proj_files)
    start_calls = []

    from studio.providers.coding_driver import ManagedCodingDriver

    class AmbiguousThenRecoveredDriver(ManagedCodingDriver):
        def __init__(self):
            super().__init__("openai_agents")

        def validate_model(self, model, effort):
            pass

        def start_execution(self, creds, ref, inputs, *, model=None):
            start_calls.append(ref)
            raise Error("REMOTE_SUBMISSION_UNKNOWN", "Timeout after POST session", 409, True)

        def recover_submission(self, creds, ref):
            return {"remote_id": "sess_recovered_b", "model": "gpt-6-sol", "reasoning_effort": "medium"}

        def poll_execution(self, creds, remote_id):
            return {
                "status": "completed",
                "events": ["Completed"],
                "usage": {"provider_cost_usd": 0.14, "cost_basis": "provider_reported"},
            }

        def collect_outputs(self, creds, remote_id):
            with db(conf) as s:
                j = s.get(Job, jid)
                manifest = {
                    "schema_version": "2.0.0",
                    "job_id": j.id,
                    "attempt_id": j.attempt_ref,
                    "video_spec_sha256": hashlib.sha256(canonical(j.spec)).hexdigest(),
                    "director_brief_sha256": hashlib.sha256((j.brief or "").encode("utf-8")).hexdigest(),
                    "provider_id": "openai_agents",
                    "provider_model_id": "gpt-6-sol",
                    "remote_session_id": remote_id,
                    "runtime": {
                        "engine": "web_canvas",
                        "version": "1.0.0",
                        "render_command": "avs-web-render --entry index.html",
                        "working_directory": ".",
                        "output": "video.mp4",
                    },
                    "generated_source_files": [
                        {"path": k, "sha256": hashlib.sha256(v).hexdigest(), "purpose": "scene animation"}
                        for k, v in proj_files.items()
                    ],
                    "assets": [],
                    "requested_settings": {},
                    "applied_settings": {},
                    "render_mode": "hybrid",
                    "status": "project_ready",
                    "rendered_mp4_sha256": None,
                    "source_artifact_sha256": hashlib.sha256(zip_data).hexdigest(),
                }
            return {"project.zip": zip_data, "production-manifest.json": json.dumps(manifest).encode("utf-8")}

    monkeypatch.setattr("studio.providers.get_coding_driver", lambda _pid: AmbiguousThenRecoveredDriver())
    monkeypatch.setattr("studio.connections.resolve", lambda *a, **kw: ("openai_agents", "c1", {"api_key": "k"}))
    monkeypatch.setattr("studio.worker.resolve", lambda *a, **kw: ("openai_agents", "c1", {"api_key": "k"}))

    # Tick 1: start_execution times out -> marks ProviderOperation.state == "unknown", Job stays generating with next_at backoff
    Worker(conf).process_one()
    assert len(start_calls) == 1
    with db(conf, write=True) as session:
        j = session.get(Job, jid)
        assert j.dispatch_attempted is True
        assert j.remote_id is None
        op = session.scalar(select(ProviderOperation).where(ProviderOperation.job_id == jid, ProviderOperation.domain == "coding_session"))
        assert op is not None and op.state == "unknown"
        j.next_at = "2000-01-01T00:00:00+00:00"

    # Tick 2: Worker recovers existing session via recover_submission without calling start_execution again
    Worker(conf).process_one()
    assert len(start_calls) == 1
    with db(conf, write=True) as session:
        j = session.get(Job, jid)
        assert j.remote_id == "sess_recovered_b"
        op = session.scalar(select(ProviderOperation).where(ProviderOperation.job_id == jid, ProviderOperation.domain == "coding_session"))
        assert op.state == "running"
        assert op.remote_operation_id == "sess_recovered_b"
        j.next_at = "2000-01-01T00:00:00+00:00"

    # Tick 3: Worker polls completed session, validates source bundle, collects outputs, finalizes ProviderOperation
    Worker(conf).process_one()
    assert len(start_calls) == 1
    with db(conf) as session:
        j = session.get(Job, jid)
        assert j.status == "rendering"
        op = session.scalar(select(ProviderOperation).where(ProviderOperation.job_id == jid, ProviderOperation.domain == "coding_session"))
        assert op.state == "completed"
        assert op.observed_cost_usd == pytest.approx(0.14)
        assert op.cost_basis == "provider_reported"
        assert "manifest_sha256" in op.result_metadata


def test_source_validation_rejects_traversal_and_missing_entry():
    bad_zip = _zip_bytes({"../escape.js": b"console.log(1)", "index.html": b"<html></html>"})
    manifest = {
        "schema_version": "2.0.0",
        "job_id": uuid4().hex,
        "attempt_id": "a1",
        "video_spec_sha256": "a" * 64,
        "director_brief_sha256": "b" * 64,
        "provider_id": "openai_agents",
        "provider_model_id": "gpt-6-sol",
        "remote_session_id": "sess_1",
        "runtime": {
            "engine": "web_canvas",
            "version": "1.0.0",
            "render_command": "avs-web-render --entry index.html",
            "working_directory": ".",
            "output": "video.mp4",
        },
        "generated_source_files": [{"path": "index.html", "sha256": hashlib.sha256(b"<html></html>").hexdigest(), "purpose": "entry"}],
        "assets": [],
        "requested_settings": {},
        "applied_settings": {},
        "render_mode": "hybrid",
        "status": "project_ready",
        "rendered_mp4_sha256": None,
        "source_artifact_sha256": hashlib.sha256(bad_zip).hexdigest(),
    }
    with pytest.raises(Exception) as exc:
        validate_project_bundle(manifest, bad_zip)
    assert getattr(exc.value, "code", None) in {"SOURCE_UNVERIFIED", "ARTIFACT_INVALID", "UNSAFE_ARCHIVE"}
