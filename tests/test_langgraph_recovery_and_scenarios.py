"""Recovery, end-to-end production scenarios, publishing gate, and offline benchmark tests for LangGraph."""

from __future__ import annotations

import json
import math
import struct
import subprocess
import time
import wave
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from studio.agents.contracts import EvidenceClaim, EvidenceLedger
from studio.agents.graphs import production as lg_prod
from studio.agents.runtime import AgentRuntime
from studio.agents.services.artifact_store import save_creative_artifact
from studio.agents.services.run_manager import ensure_production_run
from studio.agents.services.speech_checkpoint import checkpoint_speech
from studio.agents.specialists.researcher import run_fact_checker
from studio.agents.specialists.video_coder import _scene_operation
from studio.api import create_app
from studio.autopilot import schedule
from studio.benchmark import build_comparison_report, summarize_benchmark_run
from studio.config import Config
from studio.contracts import Error, utcnow
from studio.db import (
    AgentRun,
    Artifact,
    Job,
    ProductionRun,
    Project,
    ProviderOperation,
    Rule,
    Usage,
    Version,
    bootstrap,
    create_schema,
    db,
)
from studio.media.sandbox_runner import dynamic_renderer_status
from studio.providers.speech import OpenAIRealtimeSpeech
from studio.storage import artifact_path
from studio.worker import Worker

from tests.test_langgraph_multi_agent import _install_fixture_providers


def _setup_client(tmp_path: Path, monkeypatch, slug_name: str = "LG Recovery"):
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-openai-key")
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    monkeypatch.setenv("STUDIO_ENCRYPTION_KEY", "b" * 32)
    env_slug = slug_name.lower().replace(" ", "-")
    conf = Config(data_dir=tmp_path, permit_http=True, environment_workspace=env_slug)
    create_schema(conf)
    slug = bootstrap(conf, slug_name, "admin@lg.test", "Very Secure Password 123")
    app = create_app(conf)
    client = TestClient(app, base_url="http://127.0.0.1:5173")
    login = client.post(
        "/api/v1/auth/login",
        headers={"x-studio-request": "1"},
        json={"email": "admin@lg.test", "password": "Very Secure Password 123", "workspace": slug},
    )
    assert login.status_code == 200
    proj = client.post(
        "/api/v1/projects",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={"schema_version": "1.0.0", "name": f"{slug_name} Project"},
    )
    assert proj.status_code in (200, 201), proj.text
    return conf, client, proj.json()["data"]["id"]


def test_graph_speech_replays_completed_bytes_and_blocks_ambiguous_or_unfunded_work(tmp_path: Path, monkeypatch):
    conf, client, project_id = _setup_client(tmp_path, monkeypatch, "Speech Restart")
    queued = client.post("/api/v1/videos", headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
                         json={"topic": "Short narration", "project_id": project_id})
    assert queued.status_code == 202
    job_id = queued.json()["data"]["job_id"]
    with db(conf) as session:
        job = session.get(Job, job_id)
    run = ensure_production_run(conf, job=job)
    runtime = AgentRuntime(conf, workspace_id=job.workspace_id, project_id=project_id, job_id=job_id, production_run_id=run.id)
    attempt_ref = uuid4().hex
    calls = []
    output = tmp_path / "narration.wav"

    def successful_synthesis():
        calls.append("completed")
        output.write_bytes(b"fixture speech response")
        return {"usage": {"audio_seconds": 3}, "cost_usd": 0.01, "cost_basis": "estimated"}

    def invoke(text, call):
        return checkpoint_speech(runtime, attempt_ref, "openai_realtime", "gpt-realtime-2.1-mini",
                                 output, {"text": text}, call)

    response = invoke("The first line.", successful_synthesis)
    output.unlink()
    assert invoke("The first line.", successful_synthesis) == response
    assert output.read_bytes() == b"fixture speech response"
    assert calls == ["completed"]

    def ambiguous_synthesis():
        calls.append("ambiguous")
        raise OSError("Fixture lost the provider response.")

    for _ in range(2):
        with pytest.raises(Error) as problem:
            invoke("Another line.", ambiguous_synthesis)
        assert problem.value.code == "REMOTE_SUBMISSION_UNKNOWN"
    assert calls == ["completed", "ambiguous"]
    with db(conf, write=True) as session:
        row = session.get(Job, job_id)
        row.applied = row.applied | {"narration_reserved_usd": row.reserved}
    with pytest.raises(Error) as problem:
        invoke("Over budget.", successful_synthesis)
    assert problem.value.code == "QUOTA_EXCEEDED"
    assert calls == ["completed", "ambiguous"]
    with db(conf) as session:
        assert len(list(session.scalars(select(Usage).where(Usage.job_id == job_id)))) == 2


def test_scene_operation_domain_and_budget_continuation(tmp_path: Path, monkeypatch):
    conf, client, project_id = _setup_client(tmp_path, monkeypatch, "Scene Continuation")
    headers = {"x-studio-request": "1", "Idempotency-Key": uuid4().hex}
    result = client.post("/api/v1/videos", headers=headers, json={"topic": "Firefly", "project_id": project_id})
    assert result.status_code == 202, result.text
    job_id = result.json()["data"]["job_id"]
    parent_ref, attempt_ref = uuid4().hex, uuid4().hex
    with db(conf, write=True) as session:
        job = session.get(Job, job_id)
        job.status, job.resume_status, job.stage2_provider = "failed", "generating", "openai_agents"
        job.error = {"code": "REMOTE_SESSION_BUDGET_EXCEEDED"}
        job.attempt_ref = parent_ref
        job.applied = job.applied | {"managed_reserved_cents": 94, "managed_attempt_committed_cents": 94}
        operation = ProviderOperation(
            workspace_id=job.workspace_id, project_id=project_id, job_id=job.id, domain="scene_coding",
            provider_id="openai_agents", model_id="gpt-6-sol", operation_type="author_source",
            idempotency_key=attempt_ref, attempt_ref=attempt_ref, state="failed", dispatch_attempted=True,
            remote_operation_id="sess_fixture", observed_cost_usd=0.12, cost_basis="provider_reported",
            request_snapshot={"coding_attempt": parent_ref, "budget_cents": 11, "scene_id": "scene-3"},
        )
        session.add(operation)
        session.flush()
        operation_id = operation.id
    assert client.get(f"/api/v1/video-generation/operations?project_id={project_id}").json()["data"] == []
    path = f"/api/v1/video-generation/operations/{operation_id}"
    for suffix in ("poll", "authorize", "cancel"):
        assert client.post(f"{path}/{suffix}", headers=headers).status_code == 404
    assert client.get(f"{path}/media").status_code == 404

    continuation = client.get(f"/api/v1/videos/{job_id}").json()["data"]["coding_continuation"]
    assert continuation["sessions"] == [
        {"operation_id": operation_id, "scene_id": "scene-3", "minimum_additional_cents": 2},
    ]
    endpoint = f"/api/v1/videos/{job_id}/continue"
    assert client.post(endpoint, headers=headers, json={"additional_cents": 5}).status_code == 409
    assert client.post(endpoint, headers=headers, json={"operation_id": operation_id, "additional_cents": 1}).status_code == 422
    assert client.post(endpoint, headers=headers, json={"operation_id": operation_id, "additional_cents": 5}).status_code == 202
    assert client.post(endpoint, headers=headers, json={"operation_id": operation_id, "additional_cents": 5}).status_code == 409

    with db(conf) as session:
        job = session.get(Job, job_id)
        assert job.applied["managed_reserved_cents"] == 99
    run = ensure_production_run(conf, job=job)
    runtime = AgentRuntime(conf, workspace_id=job.workspace_id, project_id=project_id, job_id=job_id, production_run_id=run.id)
    calls = []
    monkeypatch.setattr("studio.agents.specialists.video_coder.continue_openai_budget", lambda _, remote, limit: calls.append((remote, limit)))

    class Driver:
        def poll_execution(self, creds, remote):
            assert remote == "sess_fixture"
            if not calls:
                return {"status": "failed", "error_code": "REMOTE_SESSION_BUDGET_EXCEEDED"}
            return {"status": "completed", "usage": {"provider_cost_usd": 0.14, "cost_status": "observed"}}

    _scene_operation(conf, runtime, job, driver=Driver(), creds={}, provider="openai_agents", model="gpt-6-sol",
                     attempt_ref=attempt_ref, inputs={})
    assert calls == [("sess_fixture", 16)]
    with db(conf) as session:
        operation = session.get(ProviderOperation, operation_id)
        assert operation.request_snapshot["budget_cents"] == 16 and operation.state == "completed"
        assert operation.error is None


def test_scheduled_langgraph_autopilot_renders_and_waits_for_review(tmp_path: Path, monkeypatch):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required")
    conf, client, project_id = _setup_client(tmp_path, monkeypatch, "LG Autopilot")
    _install_fixture_providers(monkeypatch)
    monkeypatch.setattr("studio.autopilot.trend_candidates", lambda region, *_: [{
        "topic": "Why do fireflies glow?", "region": region, "published_at": utcnow().isoformat(),
        "sources": [
            {"url": "https://doi.org/10.1000/firefly1", "title": "Bioluminescence", "publisher": "Science Press",
             "excerpt": "Luciferin reacts with oxygen and luciferase.", "kind": "crossref", "published_at": None},
            {"url": "https://example.test/firefly", "title": "Firefly light", "publisher": "Fixture Publisher",
             "excerpt": "Fireflies communicate with light signals.", "kind": "publisher_rss", "published_at": None},
        ],
        "search_count_floor": None, "signal": "fixture",
    }])
    response = client.post("/api/v1/autopilot/rules", headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex}, json={
        "name": "Scheduled science", "enabled": True, "local_time": "00:00",
        "video": {
            "project_id": project_id, "target_duration_seconds": 6,
            "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
            "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "execution_mode": "hybrid"},
            "generation": {"preset": "fast", "max_cost": 3},
            "execution": {"workflow_engine": "langgraph_v1"},
        },
    })
    assert response.status_code == 201, response.text
    rule_id = response.json()["data"]["id"]
    schedule(conf)
    schedule(conf)
    with db(conf) as session:
        rule = session.get(Rule, rule_id)
        job_id = rule.last_result["job_id"]
        assert session.get(Job, job_id).topic is None
    assert Worker(conf).process_one()
    assert not Worker(conf).process_one()
    job = client.get(f"/api/v1/videos/{job_id}").json()["data"]
    assert job["entry_mode"] == "autonomous"
    assert job["topic"] == "Why do fireflies glow?"
    assert job["status"] == "awaiting_review", job.get("error")
    assert job["versions"][0]["qa"]["authored_source_verified"]
    assert not job["reviews"]
    with db(conf) as session:
        assert session.get(Rule, rule_id).last_result["status"] == "awaiting_review"


def test_langgraph_crash_recovery_resumes_without_reexecuting_completed_specialists(tmp_path: Path, monkeypatch):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required")

    conf, client, project_id = _setup_client(tmp_path, monkeypatch, "Checkpoint Recovery Studio")
    _install_fixture_providers(monkeypatch)

    real_storyboard = lg_prod.run_storyboard
    storyboard_calls = 0

    def flaky_storyboard(*args, **kwargs):
        nonlocal storyboard_calls
        storyboard_calls += 1
        result = real_storyboard(*args, **kwargs)
        if storyboard_calls == 1:
            raise RuntimeError("Simulated worker crash after the storyboard model response was saved")
        return result

    monkeypatch.setattr(lg_prod, "run_storyboard", flaky_storyboard)

    queued = client.post(
        "/api/v1/videos",
        headers={"x-studio-request": "1", "Idempotency-Key": f"lg-recover-{uuid4().hex}"},
        json={
            "schema_version": "1.0.0",
            "entry_mode": "manual",
            "project_id": project_id,
            "topic": "Why do fireflies glow?",
            "brief": "Explain firefly pulse intervals clearly.",
            "language": "en",
            "style_id": "animated_documentary",
            "target_duration_seconds": 6,
            "aspect_ratio": "9:16",
            "stage1": {"provider": "openai", "model": "gpt-5.4-mini", "reasoning_effort": "low"},
            "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "reasoning_effort": "low", "execution_mode": "hybrid"},
            "stage3": {"destination_account_ids": [], "approval_required": True},
            "generation": {"preset": "fast", "max_cost": 5.0, "review_creative_plan": False},
            "execution": {"workflow_engine": "langgraph_v1", "scene_parallel": False, "creative_critic": False},
        },
    )
    assert queued.status_code == 202, queued.text
    job_id = queued.json()["data"]["job_id"]

    # First run crashes inside storyboard after director, researcher, fact_checker, reference_continuity, screenwriter complete
    worker = Worker(conf)
    assert worker.process_one() is True

    with db(conf) as session:
        job_after_crash = session.get(Job, job_id)
        assert job_after_crash is not None
        assert job_after_crash.status in ("failed", "blocked_external"), (
            f"status={job_after_crash.status} error={job_after_crash.error}"
        )
        run = session.scalar(select(ProductionRun).where(ProductionRun.job_id == job_id))
        assert run is not None
        assert run.status == "failed"
        original_thread_id = run.thread_id
        completed_before_retry = [
            ar.agent_id
            for ar in session.scalars(select(AgentRun).where(AgentRun.production_run_id == run.id, AgentRun.status == "completed")).all()
        ]
        usage_count_before_retry = len(session.scalars(select(Usage).where(Usage.job_id == job_id)).all())

    assert "director" in completed_before_retry, f"status={job_after_crash.status} error={job_after_crash.error} run_err={run.error}"
    assert "researcher" in completed_before_retry
    assert "screenwriter" in completed_before_retry
    assert "storyboard" in completed_before_retry

    # Operator retries the failed job; SqliteSaver resumes at the failed checkpoint with the exact same thread_id
    retried = client.post(
        f"/api/v1/videos/{job_id}/retry",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
    )
    assert retried.status_code in (200, 202), retried.text
    assert worker.process_one() is True

    with db(conf) as session:
        job_done = session.get(Job, job_id)
        assert job_done is not None
        assert job_done.status == "awaiting_review"
        assert job_done.active_version_id is not None
        run_done = session.scalar(select(ProductionRun).where(ProductionRun.job_id == job_id))
        assert run_done is not None
        assert run_done.thread_id == original_thread_id
        assert run_done.status == "completed"
        all_agent_runs = session.scalars(select(AgentRun).where(AgentRun.production_run_id == run_done.id)).all()
        counts_by_node: dict[tuple[str, str], int] = {}
        for row in all_agent_runs:
            key = (row.agent_id, row.node_name)
            counts_by_node[key] = counts_by_node.get(key, 0) + 1
        # Completed upstream specialists did NOT re-execute or double-charge after crash recovery
        assert counts_by_node[("director", "creative_director")] == 1
        assert counts_by_node[("director", "creative_consistency")] == 1
        assert counts_by_node[("researcher", "research")] == 1
        assert counts_by_node[("fact_checker", "fact_check")] == 1
        assert counts_by_node[("screenwriter", "screenwriting")] == 1
        assert counts_by_node[("storyboard", "storyboard_planning")] == 1
        assert sum(1 for r in all_agent_runs if r.agent_id == "video_coder") == 1
        assert len(session.scalars(select(Usage).where(Usage.job_id == job_id)).all()) > usage_count_before_retry

    # Security check: cannot publish a LangGraph-produced version without explicit human approval
    from studio.contracts import Error as StudioError
    from studio.contracts import PublicationInput
    from studio.db import Account, User
    from studio.workflow import enqueue_publication

    with db(conf, write=True) as session:
        owner = session.scalar(select(User).where(User.workspace_id == job_done.workspace_id))
        assert owner is not None
        acct = Account(
            workspace_id=job_done.workspace_id,
            platform="youtube",
            remote_account_id="UC_LG_TEST",
            name="LG Test Channel",
            status="ready",
            encrypted="",
        )
        session.add(acct)
        session.flush()
        acct_id = acct.id
        with pytest.raises(StudioError) as pub_exc:
            enqueue_publication(
                session,
                conf,
                owner,
                PublicationInput(job_id=job_id, account_id=acct_id),
                uuid4().hex,
            )
        assert pub_exc.value.code == "APPROVAL_REQUIRED"
    pub = client.post(
        "/api/v1/publications",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={"job_id": job_id, "account_id": acct_id},
    )
    assert pub.status_code in (403, 409)

    # A narration-only revision remixes the existing video stream and requires a fresh review.
    narrated = "Fireflies make light without much heat."
    spoken = []

    def revised_speech(self, text, direction, destination):
        spoken.append(text)
        with wave.open(str(destination), "wb") as wav:
            wav.setparams((1, 2, 24_000, 0, "NONE", "not compressed"))
            wav.writeframes(b"".join(
                struct.pack("<h", int(7000 * math.sin(2 * math.pi * 360 * i / 24_000))) for i in range(18_000)
            ))

    monkeypatch.setattr(OpenAIRealtimeSpeech, "synthesize", revised_speech)
    scene_id = job_done.spec["scenes"][0]["id"]
    regen = client.post(
        f"/api/v1/videos/{job_id}/narration/regenerate",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={"scope": "scene", "scene_ids": [scene_id], "narration_overrides": {scene_id: narrated}},
    )
    assert regen.status_code == 202, regen.text
    assert regen.json()["data"]["re_render_scheduled"]
    assert spoken == [narrated]
    assert Worker(conf).process_one()
    assert Worker(conf).process_one()
    with db(conf) as session:
        job_revised = session.get(Job, job_id)
        assert job_revised.status == "awaiting_review", job_revised.error
        previous = session.get(Version, job_done.active_version_id)
        revised = session.get(Version, job_revised.active_version_id)
        assert revised.id != previous.id
        assert revised.sha256 != previous.sha256
        assert revised.provenance["parent_version_id"] == previous.id
        assert revised.provenance["source_artifact_sha256"] == previous.provenance["source_artifact_sha256"]
        assert revised.qa["passed"] and revised.qa["base_video_stream_reused"]
        assert list(session.scalars(select(ProductionRun.id).where(ProductionRun.job_id == job_id))) == [run_done.id]
        assert list(session.scalars(select(AgentRun.id).where(AgentRun.production_run_id == run_done.id))) == [
            agent.id for agent in all_agent_runs
        ]
        paths = {
            (artifact.version_id, artifact.kind): artifact_path(conf, artifact.storage_key)
            for artifact in session.scalars(select(Artifact).where(
                Artifact.version_id.in_([previous.id, revised.id]),
                Artifact.kind.in_(["video", "captions", "asset_inventory"]),
            ))
        }
    assert narrated in paths[revised.id, "captions"].read_text("utf-8")
    before_assets = {item["scene_id"]: item for item in json.loads(paths[previous.id, "asset_inventory"].read_bytes())["assets"]}
    after_assets = {item["scene_id"]: item for item in json.loads(paths[revised.id, "asset_inventory"].read_bytes())["assets"]}
    assert before_assets[scene_id]["sha256"] != after_assets[scene_id]["sha256"]
    assert before_assets[scene_id]["duration_seconds"] != after_assets[scene_id]["duration_seconds"]
    assert {key: value for key, value in after_assets.items() if key != scene_id} == {
        key: value for key, value in before_assets.items() if key != scene_id
    }
    def stream_hash(path, stream):
        return subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", stream, "-c", "copy",
             "-f", "hash", "-"], check=True, capture_output=True, text=True,
        ).stdout.strip()

    assert stream_hash(paths[previous.id, "video"], "0:v:0") == stream_hash(paths[revised.id, "video"], "0:v:0")
    assert stream_hash(paths[previous.id, "video"], "0:a:0") != stream_hash(paths[revised.id, "video"], "0:a:0")


def test_documentary_fact_check_corroboration_and_legacy_vs_langgraph_benchmark(tmp_path: Path, monkeypatch):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required")

    conf, client, project_id = _setup_client(tmp_path, monkeypatch, "Benchmark Studio")
    _install_fixture_providers(monkeypatch)
    wrapped_client_factory = httpx.Client

    def legacy_and_lg_client(**kw):
        inner = wrapped_client_factory(**kw)
        orig_transport = inner._transport

        def legacy_handler(req: httpx.Request) -> httpx.Response:
            if req.url.host == "api.openai.com" and req.url.path == "/v1/responses":
                payload = json.loads(req.content)
                schema_props = payload["text"]["format"]["schema"]["properties"]
                if "video_spec" in schema_props:
                    studio_data = json.loads(payload["input"].split("\nSTUDIO DATA\n", 1)[1].split("\nFix this", 1)[0])
                    jid = studio_data["fixed"]["job_id"]
                    packet = {
                        "video_spec": {
                            "schema_version": "1.0.0",
                            "job_id": jid,
                            "title": "Why do fireflies glow?",
                            "language": "en",
                            "topic": studio_data["fixed"]["topic"],
                            "genre": studio_data["fixed"].get("genre") or "science",
                            "style_id": "mascot",
                            "format": studio_data["fixed"]["format"],
                            "duration_target_seconds": 6,
                            "hook": "Watch the lantern pulse.",
                            "story_beats": ["Hook: firefly glow", "Payoff: luciferin light"],
                            "scenes": [
                                {
                                    "id": "scene-1",
                                    "start_seconds": 0,
                                    "end_seconds": 6,
                                    "purpose": "Explain bioluminescence",
                                    "visual_direction": "Glowing firefly hovering over twilight meadow",
                                    "narration": "Fireflies mix luciferin and oxygen to emit cool light.",
                                    "camera": "Push in",
                                    "animation": "Wing flutter and glow pulse",
                                    "transition": "Hold",
                                    "sfx": ["shimmer@1.0"],
                                    "music_cue": "Warm pad",
                                    "caption_text": "Fireflies mix luciferin and oxygen to emit cool light.",
                                    "source_claim_ids": ["c1"],
                                }
                            ],
                            "source_claims": [
                                {
                                    "id": "c1",
                                    "claim": "Luciferin reacts with oxygen.",
                                    "source_urls": ["https://doi.org/10.1000/firefly1"],
                                    "confidence": 0.92,
                                }
                            ],
                            "audio_plan": {"voice_id": "system", "music_rights_profile": "original"},
                            "publishing": {
                                "requires_human_approval": True,
                                "suggested_title": "Why do fireflies glow?",
                                "suggested_caption": "Science explainer",
                            },
                        },
                        "director_brief_md": "B" * 350 + "\nMascot explainer brief for coding agent.",
                    }
                    return httpx.Response(
                        200,
                        json={
                            "status": "completed",
                            "model": payload["model"],
                            "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(packet)}]}],
                            "usage": {"input_tokens": 300, "output_tokens": 180},
                        },
                    )
            return orig_transport.handle_request(req)

        inner._transport = httpx.MockTransport(legacy_handler)
        return inner

    monkeypatch.setattr(httpx, "Client", legacy_and_lg_client)

    # Scenario B citation checks leave unsupported conclusions open even with two publishers.
    with db(conf) as session:
        proj_row = session.get(Project, project_id)
        assert proj_row is not None
        ws_id = proj_row.workspace_id
    doc_q = client.post(
        "/api/v1/videos",
        headers={"x-studio-request": "1", "Idempotency-Key": f"doc-seed-{uuid4().hex}"},
        json={
            "schema_version": "1.0.0",
            "entry_mode": "manual",
            "project_id": project_id,
            "topic": "Nipah virus public health ecology",
            "language": "en",
            "style_id": "animated_documentary",
            "target_duration_seconds": 6,
            "aspect_ratio": "9:16",
            "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
            "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "execution_mode": "hybrid"},
            "stage3": {"destination_account_ids": [], "approval_required": True},
            "generation": {"preset": "fast", "max_cost": 2.0},
            "execution": {"workflow_engine": "langgraph_v1"},
        },
    )
    assert doc_q.status_code == 202, doc_q.text
    base_job_id = doc_q.json()["data"]["job_id"]
    with db(conf) as session:
        loaded_job = session.get(Job, base_job_id)
        assert loaded_job is not None
    run = ensure_production_run(conf, job=loaded_job, graph_name="creative_production", workflow_engine="langgraph_v1", feature_flags={})
    rt = AgentRuntime(conf, workspace_id=ws_id, project_id=project_id, job_id=base_job_id, production_run_id=run.id)
    ledger = EvidenceLedger(
        topic="Nipah virus ecology",
        sources=[
            {"url": "https://who.example/nipah", "title": "WHO Fact Sheet", "publisher": "WHO", "summary": "Case fatality rate 40-75%."},
            {"url": "https://cdc.example/nipah", "title": "CDC Brief", "publisher": "CDC", "summary": "Fruit bats are reservoir hosts."},
        ],
        claims=[
            EvidenceClaim(
                id="c-corroborated",
                claim="Nipah virus outbreak mortality ranges from 40% to 75% across clinical cohorts.",
                source_urls=["https://who.example/nipah", "https://cdc.example/nipah"],
                publishers=["WHO", "CDC"],
                sensitive=True,
                confidence=0.9,
            ),
            EvidenceClaim(
                id="c-single-pub",
                claim="Nipah virus clinical vaccine trial phase 2 reduced mortality by 50%.",
                source_urls=["https://who.example/nipah"],
                publishers=["WHO"],
                sensitive=True,
                confidence=0.65,
            ),
        ],
    )
    seed_ledger = save_creative_artifact(
        conf,
        workspace_id=ws_id,
        project_id=project_id,
        job_id=base_job_id,
        production_run_id=run.id,
        agent_run_id=None,
        artifact_type="evidence_ledger",
        payload=ledger.model_dump(mode="json"),
        producer_agent="researcher",
    )
    _, checked = run_fact_checker(conf, runtime=rt, job=loaded_job, ledger=ledger, evidence_ledger_id=seed_ledger.id)
    by_id = {c.id: c for c in checked.claims}
    assert by_id["c-corroborated"].verification_status == "unreviewed"
    assert by_id["c-single-pub"].verification_status == "insufficient_corroboration"

    # Run Legacy vs LangGraph offline benchmark comparison using deterministic fixture providers
    # Cancel the doc_q helper job so worker claims benchmark jobs deterministically
    client.post(f"/api/v1/videos/{base_job_id}/cancel", headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex})
    Worker(conf).process_one()
    results = []
    for engine, suffix in [("legacy", "legacy"), ("langgraph_v1", "langgraph")]:
        q = client.post(
            "/api/v1/videos",
            headers={"x-studio-request": "1", "Idempotency-Key": f"bench-{suffix}-{uuid4().hex}"},
            json={
                "schema_version": "1.0.0",
                "entry_mode": "manual",
                "project_id": project_id,
                "topic": "Why do fireflies glow?",
                "brief": "Explain firefly bioluminescence clearly.",
                "language": "en",
                "style_id": "mascot",
                "target_duration_seconds": 6,
                "aspect_ratio": "9:16",
                "stage1": {"provider": "openai", "model": "gpt-5.4-mini", "reasoning_effort": "low"},
                "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "reasoning_effort": "low", "execution_mode": "hybrid"},
                "stage3": {"destination_account_ids": [], "approval_required": True},
                "generation": {"preset": "fast", "max_cost": 2.0, "review_creative_plan": False},
                "execution": {"workflow_engine": engine, "creative_critic": False},
            },
        )
        assert q.status_code == 202, q.text
        jid = q.json()["data"]["job_id"]
        t0 = time.monotonic()
        worker = Worker(conf)
        for _ in range(20):
            with db(conf, write=True) as session:
                j = session.get(Job, jid)
                if j is None or j.status in ("awaiting_review", "failed", "blocked_external"):
                    break
                j.next_at = "2000-01-01T00:00:00+00:00"
            worker.process_one()
        detail = client.get(f"/api/v1/videos/{jid}").json()["data"]
        assert detail["status"] == "awaiting_review", f"engine={engine} status={detail['status']} error={detail.get('error')}"
        ver = detail["versions"][0]
        cost = sum(u.get("amount") or 0.0 for u in detail.get("usage", []) if isinstance(u.get("amount"), (int, float)))
        results.append(
            summarize_benchmark_run(
                case_id="mascot",
                backend_id=f"openai_agents_{engine}",
                model_id="gpt-6-sol",
                measurement_basis="offline_fixture",
                started_at=t0,
                total_cost_usd=round(cost, 6),
                source_valid=True,
                render_success=True,
                repair_attempts=0,
                interventions=0,
                qa_report=ver["qa"],
                mp4_sha256=ver["sha256"],
            )
        )

    report = build_comparison_report(results, live_authorized=False)
    assert report["live_savings_unmeasured"] is True
    assert set(report["summary_by_backend"].keys()) == {"openai_agents_legacy", "openai_agents_langgraph_v1"}
    assert report["summary_by_backend"]["openai_agents_legacy"]["qa_passes"] == 1
    assert report["summary_by_backend"]["openai_agents_langgraph_v1"]["qa_passes"] == 1
