"""Tests for increased coding timeouts, safe Stage 2 telemetry, render progress, and upload cleanup grace."""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

from studio.agents.registry import SPECIALIST_CONTRACTS
from studio.contracts import Generation, utcnow
from studio.db import Job, UploadCleanup, db, uid
from studio.projections import build_job_progress
from studio.providers.production import _summarize_claude_telemetry
from studio.upload_cleanup import _claim

from tests.test_langgraph_recovery_and_scenarios import _setup_client


def test_default_coding_timeout_is_1800_seconds():
    gen = Generation()
    assert gen.timeout_seconds == 1800
    assert SPECIALIST_CONTRACTS["video_coder"].timeout_seconds == 1800


def test_summarize_claude_telemetry_extracts_safe_details_and_redacts_secrets():
    record = {
        "status": "running",
        "usage": {
            "active_seconds": 612.44,
            "output_tokens": 58120,
            "cache_read_input_tokens": 410000,
            "list_cost": {"currency": "USD", "amount": "104"},
        },
    }
    history = [
        {
            "type": "agent.tool_use",
            "name": "read",
            "input": {"file_path": "/work/sheet2.png"},
            "created_at": "2026-12-24T12:00:05Z",
        },
        {
            "type": "agent.tool_use",
            "name": "bash",
            "input": {"command": "ANTHROPIC_API_KEY=sk-ant-secret123456 python3 src/audio_gen.py"},
            "created_at": "2026-12-24T12:00:03Z",
        },
        {
            "type": "agent.tool_use",
            "name": "write",
            "input": {"file_path": "/work/proj/src/scenes/scene_03.js", "content": "secret code"},
            "created_at": "2026-12-24T12:00:01Z",
        },
        {
            "type": "agent.message",
            "content": [{"type": "text", "text": "Use sk-ant-api03-verysecretvalue here"}],
            "created_at": "2026-12-24T11:59:59Z",
        },
    ]
    usage_out = {"provider_cost_usd": 1.04, "cost_status": "estimated"}
    activity, telemetry = _summarize_claude_telemetry(record, history, usage_out)

    assert telemetry["provider_status"] == "running"
    assert telemetry["phase_hint"] == "visual_review"
    assert telemetry["current_action"] == "Inspecting sheet2.png"
    assert telemetry["active_seconds"] == 612.4
    assert telemetry["output_tokens"] == 58120
    assert telemetry["estimated_cost_usd"] == 1.04
    assert telemetry["tool_calls_count"] == 3
    assert "src/scenes/scene_03.js" in telemetry["files_touched"]
    joined = " ".join(activity) + " " + str(telemetry)
    assert "sk-ant-secret123456" not in joined
    assert "sk-ant-api03-verysecretvalue" not in joined
    assert "secret code" not in joined
    assert "Synthesizing audio stems (audio_gen.py)" in activity


def test_upload_cleanup_defers_delete_during_timeout_grace(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_NO_SPEND", "0")
    conf, client, project_id = _setup_client(tmp_path, monkeypatch, "Cleanup Grace")
    queued = client.post(
        "/api/v1/videos",
        headers={"X-Studio-Request": "1", "Idempotency-Key": uuid4().hex},
        json={"topic": "Timeout cleanup test", "project_id": project_id, "generation": {"max_cost": 4.0}},
    )
    assert queued.status_code == 202, queued.text
    job_id = queued.json()["data"]["job_id"]

    with db(conf, write=True) as session:
        job = session.get(Job, job_id)
        job.status = "failed"
        job.remote_id = "sesn_timeout_123"
        job.error = {"code": "TIMEOUT", "message": "Timed out"}
        job.updated_at = utcnow().isoformat()
        session.add(
            UploadCleanup(
                id=uid(),
                workspace_id=job.workspace_id,
                job_id=job.id,
                provider="claude_managed",
                credential_hash="a" * 64,
                marker="avs-test",
                media_hash="b" * 64,
                size=10,
                mime="application/json",
                state="pending",
                due_at=(utcnow() - timedelta(seconds=10)).isoformat(),
            )
        )
    assert _claim(conf) is None


def test_build_job_progress_surfaces_coding_and_render_progress(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_NO_SPEND", "0")
    conf, client, project_id = _setup_client(tmp_path, monkeypatch, "Progress View")
    queued = client.post(
        "/api/v1/videos",
        headers={"X-Studio-Request": "1", "Idempotency-Key": uuid4().hex},
        json={"topic": "Detailed progress test", "project_id": project_id, "generation": {"max_cost": 4.0}},
    )
    assert queued.status_code == 202, queued.text
    job_id = queued.json()["data"]["job_id"]

    with db(conf, write=True) as session:
        job = session.get(Job, job_id)
        job.status = "generating"
        job.spec = {"scenes": [{"id": f"scene-{i}"} for i in range(6)]}
        job.applied = (job.applied or {}) | {
            "managed_budget_cents": 300,
            "provider_telemetry": {
                "provider_status": "running",
                "phase_hint": "visual_review",
                "current_action": "Inspecting sheet2.png",
                "active_seconds": 320.5,
                "output_tokens": 22000,
                "estimated_cost_usd": 0.42,
                "tool_calls_count": 11,
                "files_touched": ["src/lib.js", "src/scenes/scene_01.js"],
                "recent_actions": [
                    {"label": "Inspecting sheet2.png", "phase": "visual_review", "occurred_at": None}
                ],
            },
        }
        session.flush()
        prog = build_job_progress(session, job)
        assert prog["coding_progress"]["budget_usd"] == 3.0
        assert prog["coding_progress"]["phase_hint"] == "visual_review"
        assert prog["current_task"]["title"] == "Coding agent — Visual review"
        assert prog["current_task"]["explanation"] == "Inspecting sheet2.png"

        job.status = "rendering"
        job.applied = job.applied | {
            "render_progress": {
                "done": 675,
                "total": 1350,
                "percent": 50,
                "phase": "rendering_frames",
                "fps": 3.0,
                "eta_seconds": 225,
                "started_at": utcnow().isoformat(),
                "updated_at": utcnow().isoformat(),
            }
        }
        prog_r = build_job_progress(session, job)
        assert prog_r["units"] == {"completed": 675, "total": 1350, "label": "frames rendered"}
        assert "675 of 1350 frames (50%)" in prog_r["current_task"]["explanation"]
        assert prog_r["render_progress"]["eta_seconds"] == 225
        assert prog_r["narration_progress"] == {"completed": 0, "total": 6}
        assert isinstance(prog_r["stage_runs"], list)
