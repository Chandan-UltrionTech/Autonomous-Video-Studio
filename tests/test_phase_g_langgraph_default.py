"""Phase G tests: head-to-head legacy vs langgraph_v1 PostgreSQL comparison, new-job default, legacy preservation."""

from __future__ import annotations

import json
import os
import time
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select
from studio.api import create_app
from studio.config import Config
from studio.contracts import ExecutionFeatures, Settings
from studio.db import Job, ProductionRun, User, Version, Workspace, bootstrap, create_schema, db
from studio.media.sandbox_runner import dynamic_renderer_status
from studio.worker import Worker

from tests.test_langgraph_multi_agent import _install_fixture_providers


def _isolated_pg_url(base_dsn: str) -> tuple[str, str, str]:
    import psycopg
    from sqlalchemy.engine import make_url

    base_url = make_url(base_dsn)
    temp_db = f"avs_phaseg_{uuid4().hex[:8]}"
    admin_dsn = base_url.set(database="postgres", drivername="postgresql").render_as_string(hide_password=False)
    iso_dsn = base_url.set(database=temp_db).render_as_string(hide_password=False)
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{temp_db}"')
    return temp_db, admin_dsn, iso_dsn


def _drop_pg_db(temp_db: str, admin_dsn: str) -> None:
    import psycopg

    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
            (temp_db,),
        )
        conn.execute(f'DROP DATABASE IF EXISTS "{temp_db}"')


def test_langgraph_v1_is_default_for_new_jobs_and_preserves_legacy_history(tmp_path):
    assert ExecutionFeatures().workflow_engine == "langgraph_v1"
    assert Settings().default_workflow_engine == "langgraph_v1"

    conf = Config(
        database_url=f"sqlite:///{tmp_path / 'phase_g_hist.db'}",
        data_dir=tmp_path,
        permit_http=True,
        encryption_key=Fernet.generate_key().decode(),
        environment_workspace="phase-g-hist",
    )
    create_schema(conf)
    slug = bootstrap(conf, "Phase G Hist", "admin@phaseg.test", "A very secure Phase G password 123")
    with db(conf, write=True) as session:
        ws = session.scalar(select(Workspace).where(Workspace.slug == slug))
        user = session.scalar(select(User).where(User.workspace_id == ws.id))
        old_job = Job(
            workspace_id=ws.id,
            user_id=user.id,
            idempotency_key="hist-legacy-1",
            request_hash="l" * 64,
            topic="Historical Legacy Job",
            status="awaiting_review",
            reserved=2.0,
            applied={"execution": {"workflow_engine": "legacy"}},
            config={"entry_mode": "manual", "generation": {"max_cost": 2.0}},
        )
        session.add(old_job)
        session.flush()
        old_id = old_job.id

    app = create_app(conf)
    h = {"X-Studio-Request": "1"}
    with TestClient(app) as client:
        assert client.post(
            "/api/v1/auth/login",
            headers=h,
            json={"email": "admin@phaseg.test", "password": "A very secure Phase G password 123", "workspace": slug},
        ).status_code == 200
        client.post("/api/v1/connections", headers=h, json={"provider_id": "openai", "credentials": {"api_key": "k1"}})
        client.post("/api/v1/connections", headers=h, json={"provider_id": "openai_agents", "credentials": {"api_key": "k2"}})
        created = client.post(
            "/api/v1/videos",
            headers=h | {"Idempotency-Key": uuid4().hex},
            json={"topic": "New Default Job", "target_duration_seconds": 6},
        )
        assert created.status_code == 202, created.text
        new_id = created.json()["data"]["job_id"]

    with db(conf) as session:
        assert session.get(Job, new_id).applied["execution"]["workflow_engine"] == "langgraph_v1"
        assert session.get(Job, old_id).applied["execution"]["workflow_engine"] == "legacy"


def test_head_to_head_legacy_vs_langgraph_on_postgresql(tmp_path, monkeypatch):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required")
    pg_dsn = os.getenv("STUDIO_TEST_POSTGRES_DSN")
    if not pg_dsn:
        pytest.skip("STUDIO_TEST_POSTGRES_DSN required for PG comparison benchmark")

    temp_db, admin_dsn, iso_dsn = _isolated_pg_url(pg_dsn)
    try:
        conf = Config(
            database_url=iso_dsn,
            data_dir=tmp_path,
            permit_http=True,
            encryption_key=Fernet.generate_key().decode(),
            environment_workspace="phase-g-cmp",
        )
        create_schema(conf)
        slug = bootstrap(conf, "Phase G Compare", "cmp@phaseg.test", "A very secure Phase G password 123")
        # Wrap httpx.Client so BOTH LangGraph specialist schemas and legacy single-shot story schema succeed
        _install_fixture_providers(monkeypatch)

        class DualEngineTransport(httpx.BaseTransport):
            def __init__(self, inner):
                self.inner = inner

            def handle_request(self, req: httpx.Request) -> httpx.Response:
                if req.url.host == "api.openai.com" and req.url.path == "/v1/responses":
                    payload = json.loads(req.content)
                    props = payload.get("text", {}).get("format", {}).get("schema", {}).get("properties", {})
                    if "video_spec" in props and "director_brief_md" in props:
                        inp_txt = payload.get("input", "")
                        studio_data, _ = json.JSONDecoder().raw_decode(inp_txt.split("\nSTUDIO DATA\n", 1)[1].lstrip())
                        legacy_jid = studio_data["fixed"]["job_id"]
                        out = {
                            "video_spec": {
                                "schema_version": "1.0.0",
                                "job_id": legacy_jid,
                                "title": "Why Fireflies Glow",
                                "language": studio_data["fixed"]["language"],
                                "topic": studio_data["fixed"]["topic"],
                                "genre": studio_data["fixed"]["genre"],
                                "style_id": studio_data["fixed"]["style_id"],
                                "format": studio_data["fixed"]["format"],
                                "duration_target_seconds": studio_data["fixed"]["duration_target_seconds"],
                                "hook": "Why do fireflies shine in twilight?",
                                "story_beats": ["Luciferin light", "Cold efficiency"],
                                "scenes": [
                                    {
                                        "id": "scene-1",
                                        "start_seconds": 0,
                                        "end_seconds": 6,
                                        "purpose": "Explain cold bioluminescence",
                                        "visual_direction": "Glowing firefly in twilight",
                                        "narration": "Fireflies create cold light using luciferin.",
                                        "camera": "Slow push-in",
                                        "animation": "Wing beat and abdominal pulse",
                                        "transition": "Crossfade",
                                        "sfx": ["shimmer@0.5"],
                                        "music_cue": "Warm twilight synth",
                                        "caption_text": "Fireflies create cold light.",
                                        "source_claim_ids": ["c1"],
                                    }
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
                                "audio_plan": {"voice_id": "system", "music_rights_profile": "original"},
                                "publishing": {
                                    "requires_human_approval": True,
                                    "suggested_title": "Why Fireflies Glow",
                                    "suggested_caption": "Cold bioluminescent light.",
                                },
                            },
                            "director_brief_md": "D" * 320 + "\nDetailed brief for coding agent with twilight scenes and synchronized cold-light visual timing.",
                        }
                        return httpx.Response(200, json={
                            "status": "completed", "model": "gpt-5.4-mini",
                            "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(out)}]}],
                            "usage": {"input_tokens": 90, "output_tokens": 110},
                        })
                return self.inner.handle_request(req)

        patched_client = httpx.Client

        def dual_client(**kw):
            c = patched_client(**kw)
            c._transport = DualEngineTransport(c._transport)
            return c

        monkeypatch.setattr(httpx, "Client", dual_client)
        app = create_app(conf)
        h = {"X-Studio-Request": "1"}

        metrics = {}
        with TestClient(app) as client:
            assert client.post(
                "/api/v1/auth/login",
                headers=h,
                json={"email": "cmp@phaseg.test", "password": "A very secure Phase G password 123", "workspace": slug},
            ).status_code == 200
            client.post("/api/v1/connections", headers=h, json={"provider_id": "openai", "credentials": {"api_key": "k1"}})
            client.post("/api/v1/connections", headers=h, json={"provider_id": "openai_agents", "credentials": {"api_key": "k2"}})

            for engine in ("legacy", "langgraph_v1"):
                t0 = time.monotonic()
                q = client.post(
                    "/api/v1/production-quotes",
                    headers=h,
                    json={
                        "topic": "Why Fireflies Glow",
                        "target_duration_seconds": 6,
                        "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
                        "stage2": {"provider": "openai_agents", "model": "gpt-6-sol"},
                        "execution": {"workflow_engine": engine, "creative_critic": False},
                        "generation": {"max_cost": 3.0},
                        "ceiling_usd": 3.0,
                    },
                )
                assert q.status_code == 201, q.text
                qd = q.json()["data"]
                assert client.post(f"/api/v1/production-quotes/{qd['id']}/authorize", headers=h | {"Idempotency-Key": uuid4().hex}).status_code == 200
                r = client.post(
                    "/api/v1/videos",
                    headers=h | {"Idempotency-Key": uuid4().hex},
                    json={
                        "topic": "Why Fireflies Glow",
                        "target_duration_seconds": 6,
                        "quote_id": qd["id"],
                        "quote_hash": qd["quote_hash"],
                        "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
                        "stage2": {"provider": "openai_agents", "model": "gpt-6-sol"},
                        "execution": {"workflow_engine": engine, "creative_critic": False},
                        "generation": {"max_cost": 3.0},
                    },
                )
                assert r.status_code == 202, r.text
                jid = r.json()["data"]["job_id"]
                for _ in range(14):
                    with db(conf, write=True) as s:
                        jrow = s.get(Job, jid)
                        if jrow.status in {"awaiting_review", "failed", "blocked_external"}:
                            break
                        jrow.next_at = "2000-01-01T00:00:00+00:00"
                    Worker(conf).process_one()
                elapsed = round(time.monotonic() - t0, 3)
                with db(conf) as s:
                    row = s.get(Job, jid)
                    assert row.status == "awaiting_review", (engine, row.error)
                    ver = s.get(Version, row.active_version_id)
                    pr = s.scalar(select(ProductionRun).where(ProductionRun.job_id == jid))
                    metrics[engine] = {
                        "status": row.status,
                        "elapsed_s": elapsed,
                        "qa_passed": ver.qa.get("passed"),
                        "scene_provenance_count": len(ver.provenance.get("scene_provenance") or []),
                        "source_count": len(row.research.get("sources") or []),
                        "retries": int(row.step_attempt or 0),
                        "production_run_status": pr.status if pr else None,
                    }
        print("PHASE_G_COMPARE:", metrics)
        assert metrics["legacy"]["qa_passed"] is True
        assert metrics["langgraph_v1"]["qa_passed"] is True
        assert metrics["langgraph_v1"]["scene_provenance_count"] >= 1
        assert metrics["langgraph_v1"]["source_count"] >= 2
        assert metrics["langgraph_v1"]["production_run_status"] == "completed"
    finally:
        _drop_pg_db(temp_db, admin_dsn)
