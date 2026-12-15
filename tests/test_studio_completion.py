"""Tests for semantic reference interpretation, cost settlement, creative QA, benchmark harness, and schemas."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from studio.api import create_app
from studio.benchmark import BENCHMARK_CASES, build_comparison_report, summarize_benchmark_run
from studio.config import Config
from studio.creative_qa import evaluate_creative_qa
from studio.db import Job, MediaAsset, ProviderOperation, TimelineRevision, Usage, bootstrap, create_schema, db
from studio.demo_seed import seed_ceo_demo
from studio.editor_service import edit_plan_schema
from studio.media.sandbox_runner import dynamic_renderer_status
from studio.timeline import timeline_schema


def test_schemas_are_valid_draft_2020_12():
    Draft202012Validator.check_schema(timeline_schema())
    Draft202012Validator.check_schema(edit_plan_schema())
    assert len(BENCHMARK_CASES) == 8


def test_semantic_reference_interpretation_and_cost_settlement_and_creative_qa(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    monkeypatch.setenv("STUDIO_ENCRYPTION_KEY", "a" * 32)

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
        json={"schema_version": "1.0.0", "name": "Settlement & QA Project", "budget_cents": 2000},
    ).json()["data"]

    with db(conf, write=True) as session:
        asset = MediaAsset(
            id=str(uuid4()),
            project_id=proj["id"],
            user_id=login["id"],
            label="Twilight reference clip",
            source_type="upload",
            role="atmosphere",
            rights="inspiration_only",
            source_sha256="a" * 64,
            sha256="a" * 64,
            size=1024,
            mime="video/mp4",
            details={
                "original_format": "MP4",
                "duration_seconds": 6.0,
                "width": 720,
                "height": 1280,
                "fps": 24.0,
                "has_audio": False,
                "visual_change_seconds": [1.5, 4.2],
                "mean_pixel_change": 0.14,
                "representative_seconds": [0.5, 3.0, 5.5],
            },
        )
        session.add(asset)
        job = Job(
            workspace_id=login["workspace_id"],
            project_id=proj["id"],
            user_id=login["id"],
            idempotency_key=uuid4().hex,
            request_hash="b" * 64,
            topic="Firefly glow",
            status="awaiting_review",
            config={"entry_mode": "manual", "generation": {"max_cost": 5.0}},
            applied={},
            reserved=5.0,
            active_version_id="v-1",
        )
        session.add(job)
        session.flush()
        op_pending = ProviderOperation(
            workspace_id=login["workspace_id"],
            project_id=proj["id"],
            domain="video_generation",
            provider_id="gemini_omni",
            model_id="gemini-omni-1.2-flash",
            operation_type="text_to_video",
            idempotency_key=uuid4().hex,
            attempt_ref=uuid4().hex,
            state="running",
            estimated_cost_usd=0.30,
            cost_basis="estimated",
        )
        session.add(op_pending)
        session.flush()
        session.add(Usage(workspace_id=login["workspace_id"], project_id=proj["id"], job_id=job.id, provider="openai", model="gpt-5.4-mini", stage="research", metrics={"outcome": "completed"}, amount=0.04, basis="estimated"))
        session.add(Usage(workspace_id=login["workspace_id"], project_id=proj["id"], job_id=job.id, provider="openai_agents", model="gpt-6-sol", stage="production", metrics={"outcome": "failed"}, amount=0.12, basis="provider_reported"))
        session.add(Usage(workspace_id=login["workspace_id"], project_id=proj["id"], operation_id=op_pending.id, provider="gemini_omni", model="gemini-omni-1.2-flash", stage="video_generation", metrics={"outcome": "pending"}, amount=None, basis="unavailable"))

    auto = client.post(
        f"/api/v1/projects/{proj['id']}/media/{asset.id}/interpretations/auto",
        headers={"x-studio-request": "1"},
    )
    assert auto.status_code == 201, auto.text
    rev = auto.json()["data"]
    assert rev["semantic"]["basis"] == "measured_facts_plus_conservative_inference"
    assert "visual shifts" in rev["semantic"]["transitions"].lower()

    usage_data = client.get(f"/api/v1/usage?project_id={proj['id']}").json()["data"]
    settlement = usage_data["settlement"]
    assert settlement["settlement_state"] == "pending_operations"
    assert settlement["pending_operations_count"] == 1
    assert settlement["pending_estimated_usd"] == 0.3
    assert settlement["failed_chargeable_usd"] == 0.12
    assert settlement["unpriced_records"] == 1
    # Unknown cost must never produce a misleading settled cost_per_completed_video_usd
    assert settlement["cost_per_completed_video_usd"] is None
    assert settlement["cost_per_video_status"] == "incomplete_pricing"

    cqa = evaluate_creative_qa(
        technical_qa={
            "passed": True,
            "ffprobe": {"format": {"duration": "6.0"}},
            "analysis": {"black_intervals_seconds": [], "silent_intervals_seconds": [4.0], "max_volume_dbfs": -0.1},
        },
        spec={"hook": "", "scenes": [{"id": "s1"}]},
        timeline={
            "tracks": [{"kind": "video", "clips": [{"id": "c1"}, {"id": "c2"}]}],
            "transitions": [{"kind": "cut"}],
            "captions": {"font_size": 24, "cues": [{"text": "Short"}]},
        },
    )
    ops = {s["op"] for s in cqa["repair_suggestions"]}
    assert {"replace_narration", "change_volume", "update_caption"} <= ops
    assert "change_transition" not in ops
    assert cqa["subjective_dimensions"]["hook_effectiveness"]["uncertainty"] == "subjective"

    rows = [
        summarize_benchmark_run(
            case_id=case["case_id"],
            backend_id="self_managed_openai",
            model_id="gpt-5.4-mini",
            measurement_basis="fixture_transport",
            started_at=0.0,
            total_cost_usd=0.015,
            source_valid=True,
            render_success=True,
            repair_attempts=0,
            interventions=0,
            qa_report={"passed": True, "ffprobe": {"format": {"duration": "6.0"}, "streams": [{"codec_type": "video", "width": 720, "height": 1280}]}},
            mp4_sha256="c" * 64,
        )
        for case in BENCHMARK_CASES
    ]
    report = build_comparison_report(rows, live_authorized=False)
    assert report["live_savings_unmeasured"] is True
    assert report["summary_by_backend"]["self_managed_openai"]["cases_run"] == 8


def test_ceo_demo_seeder_produces_playable_hybrid_and_edited_videos(tmp_path, monkeypatch):
    import pytest

    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Playwright + FFmpeg required for CEO demo seeder")
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    monkeypatch.setenv("STUDIO_ENCRYPTION_KEY", "a" * 32)
    conf = Config()
    create_schema(conf)
    bootstrap(conf, "Studio", "admin@studio.local", "correct-horse-battery-staple")
    seeded = seed_ceo_demo(conf, "studio")
    assert seeded["status"] == "seeded"
    again = seed_ceo_demo(conf, "studio")
    assert again["status"] == "already_seeded"
    assert again["project_id"] == seeded["project_id"]
    with db(conf) as session:
        revs = session.query(TimelineRevision).filter_by(project_id=seeded["project_id"]).all()
        assert len(revs) == 2
        assert all(r.status == "rendered" for r in revs)
