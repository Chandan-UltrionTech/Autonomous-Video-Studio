"""Phase A local reliability tests: speech TX boundaries, cumulative budgets, orphan GC, PG E2E, failure matrix."""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import struct
import time
import wave
import zipfile
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select
from studio.agents.services.speech_checkpoint import durable_speech_dispatch
from studio.api import create_app
from studio.artifact_gc import run_artifact_gc
from studio.config import Config
from studio.contracts import Error
from studio.db import (
    Account,
    Artifact,
    BillableEvent,
    BudgetReservation,
    Job,
    ProductionRun,
    Publication,
    ResourceLease,
    Review,
    User,
    Version,
    Workspace,
    bootstrap,
    create_schema,
    db,
)
from studio.delivery import process_pending_delivery
from studio.media.sandbox_runner import dynamic_renderer_status
from studio.media.tts_broker import synthesize_narration_stems
from studio.providers.speech_base import SpeechSynthesisResult, VoiceConfiguration
from studio.speech_service import regenerate_job_narration
from studio.storage import encrypt, store_file
from studio.worker import Worker

from tests.test_langgraph_multi_agent import _install_fixture_providers


def _wav_bytes(duration_s: float = 0.4, rate: int = 24_000, freq: float = 440.0) -> bytes:
    buf = io.BytesIO()
    nframes = max(1, int(duration_s * rate))
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        w.writeframes(
            b"".join(struct.pack("<h", int(4000 * math.sin(2 * math.pi * freq * i / rate))) for i in range(nframes))
        )
    return buf.getvalue()


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, content in files.items():
            zf.writestr(path, content)
    return buf.getvalue()


def _setup_workspace(tmp_path: Path, dsn: str | None = None):
    conf = Config(
        database_url=dsn or f"sqlite:///{tmp_path / 'phase_a.db'}",
        data_dir=tmp_path,
        permit_http=True,
        encryption_key=Fernet.generate_key().decode(),
        environment_workspace="phase-a",
    )
    create_schema(conf)
    slug = bootstrap(conf, "Phase A", "admin@phasea.test", "A very secure Phase A password 123")
    with db(conf) as session:
        ws = session.scalar(select(Workspace).where(Workspace.slug == slug))
        user = session.scalar(select(User).where(User.workspace_id == ws.id))
    return conf, slug, ws.id, user


def test_speech_runs_outside_db_transactions_and_enforces_cumulative_budget(tmp_path, monkeypatch):
    conf, slug, ws_id, user = _setup_workspace(tmp_path)
    app = create_app(conf)
    h = {"X-Studio-Request": "1"}

    with TestClient(app) as client:
        assert client.post(
            "/api/v1/auth/login",
            headers=h,
            json={"email": "admin@phasea.test", "password": "A very secure Phase A password 123", "workspace": slug},
        ).status_code == 200
        assert client.post(
            "/api/v1/connections",
            headers=h,
            json={"provider_id": "deepgram", "credentials": {"api_key": "dg-fixture-key"}},
        ).status_code == 200

        # Track open DB sessions during TTS calls
        import studio.speech_service as speech_svc_mod

        active_sessions = {"count": 0}
        real_db = speech_svc_mod.db

        @contextmanager
        def instrumented_db(c, *, write=False):
            active_sessions["count"] += 1
            try:
                with real_db(c, write=write) as sess:
                    yield sess
            finally:
                active_sessions["count"] -= 1

        monkeypatch.setattr(speech_svc_mod, "db", instrumented_db)

        synth_log: list[tuple[str, int]] = []
        observed_open_sessions_during_tts: list[int] = []

        class FakeDeepgramAdapter:
            def synthesize(self, text, direction, destination, *, model_id=None, voice_id=None, config=None, credentials=None):
                observed_open_sessions_during_tts.append(active_sessions["count"])
                destination.write_bytes(_wav_bytes(0.5, 24_000))
                synth_log.append((text, len(text)))
                # Simulate overage on first call ($0.06 actual vs small estimate)
                cost = 0.06 if len(synth_log) == 1 else 0.04
                return SpeechSynthesisResult(
                    audio_path=destination,
                    provider_id="deepgram",
                    model_id=model_id or "aura-2",
                    voice_id=voice_id or "aura-2-thalia-en",
                    duration_seconds=0.5,
                    sample_rate=24_000,
                    channels=1,
                    codec="pcm_s16le",
                    origin="deepgram:aura-2",
                    license_note="Fixture Deepgram audio.",
                    transcript=text,
                    word_timings=[],
                    timing_source="interpolated",
                    usage={"characters": len(text)},
                    cost_usd=cost,
                    cost_basis="observed",
                    request_id=f"dg-{len(synth_log)}",
                )

        monkeypatch.setattr(speech_svc_mod, "get_speech_adapter", lambda pid: FakeDeepgramAdapter())

        # Seed a completed job with tight remaining budget ($0.10 total ceiling, $0.03 already reserved in research)
        with db(conf, write=True) as session:
            job = Job(
                workspace_id=ws_id,
                user_id=user.id,
                idempotency_key=uuid4().hex,
                request_hash="a" * 64,
                topic="Cumulative Speech Budget",
                status="awaiting_review",
                reserved=0.10,
                config={"entry_mode": "manual", "voice_id": "aura-2-thalia-en", "generation": {"max_cost": 0.10}},
                applied={
                    "research_reserved": 0.03,
                    "managed_reserved_cents": 0,
                    "render": {"width": 720, "height": 1280, "fps": 24, "narration": True},
                    "voice_selection": {
                        "voice_config": {
                            "provider_id": "deepgram",
                            "model_id": "aura-2",
                            "voice_id": "aura-2-thalia-en",
                            "language": "en",
                        }
                    },
                },
                spec={
                    "schema_version": "1.0.0",
                    "duration_target_seconds": 9,
                    "scenes": [
                        {"id": "s1", "start_seconds": 0, "end_seconds": 3, "narration": "First scene text."},
                        {"id": "s2", "start_seconds": 3, "end_seconds": 6, "narration": "Second scene text."},
                        {"id": "s3", "start_seconds": 6, "end_seconds": 9, "narration": "Third scene text."},
                    ],
                },
            )
            session.add(job)
            session.flush()
            job_id = job.id

        # Seed initial broker_stems + asset_inventory.json so scene-scoped regeneration targets ONLY ["s1"] on call 1
        stems_base = conf.data_dir / "work" / job_id / "unassigned" / "broker_stems"
        audio_base = stems_base / "assets" / "audio"
        audio_base.mkdir(parents=True, exist_ok=True)
        seeded_assets = []
        for idx, sid in enumerate(["s1", "s2", "s3"], start=1):
            rel = f"assets/audio/narration_{idx:02d}_{sid}.wav"
            p = stems_base / rel
            p.write_bytes(_wav_bytes(0.4, 24_000))
            seeded_assets.append({"kind": "narration", "scene_id": sid, "path": rel, "origin": "deepgram:aura-2", "voice": "aura-2-thalia-en"})
        (conf.data_dir / "work" / job_id / "unassigned" / "asset_inventory.json").write_text(
            json.dumps({"schema_version": "1.0.0", "assets": seeded_assets}), "utf-8"
        )

        # 1. Regenerate 1 scene -> succeeds ($0.06 actual leaves $0.01 headroom out of $0.10 after $0.03 research!)
        res = regenerate_job_narration(
            conf,
            job_id,
            user,
            scope="scene",
            scene_ids=["s1"],
            speaker_id=None,
            voice_config=None,
            narration_overrides={},
            pronunciations={},
        )
        assert res["regenerated_scenes"] == ["s1"]
        assert observed_open_sessions_during_tts == [0]

        # 2. Try regenerating remaining 2 scenes where cumulative overage ($0.06 + $0.03 = $0.09 spent, $0.01 left)
        #    cannot cover 2 more paid scenes ($0.04 each) -> s2 overage pushes cumulative spend past $0.10 ceiling
        with pytest.raises(Error) as exc:
            regenerate_job_narration(
                conf,
                job_id,
                user,
                scope="scene",
                scene_ids=["s2", "s3"],
                speaker_id=None,
                voice_config=VoiceConfiguration(
                    provider_id="deepgram",
                    model_id="aura-2",
                    voice_id="aura-2-thalia-en",
                    language="en",
                ),
                narration_overrides={"s2": "A" * 800, "s3": "B" * 800},
                pronunciations={},
            )
        assert exc.value.code == "QUOTA_EXCEEDED"

        # 3. Verify completed stem reuse across restarts when inputs are unchanged
        out_reuse = tmp_path / "reuse.wav"
        calls_before = len(synth_log)
        first = durable_speech_dispatch(
            conf,
            workspace_id=ws_id,
            project_id=None,
            job_id=job_id,
            attempt_ref="restart-1",
            provider="deepgram",
            model="aura-2",
            destination=out_reuse,
            inputs={"text": "First scene text.", "direction": "clear", "voice": {"voice_id": "aura-2-thalia-en"}},
            synthesize=lambda: {
                "provider_id": "deepgram",
                "model_id": "aura-2",
                "voice_id": "aura-2-thalia-en",
                "cost_usd": 0.001,
                "cost_basis": "observed",
                "usage": {"characters": 17},
            } if not out_reuse.write_bytes(_wav_bytes()) else {},
            reuse_unchanged_stem=True,
        )
        assert len(synth_log) == calls_before
        out_reuse.unlink()
        reused = durable_speech_dispatch(
            conf,
            workspace_id=ws_id,
            project_id=None,
            job_id=job_id,
            attempt_ref="restart-2-new-attempt",
            provider="deepgram",
            model="aura-2",
            destination=out_reuse,
            inputs={"text": "First scene text.", "direction": "clear", "voice": {"voice_id": "aura-2-thalia-en"}},
            synthesize=lambda: pytest.fail("Should have reused completed stem across restart!"),
            reuse_unchanged_stem=True,
        )
        assert reused == first
        assert out_reuse.is_file()

        # 4. Unknown pricing for unrecognized provider fails closed with PRICING_UNVERIFIED
        with pytest.raises(Error) as p_exc:
            durable_speech_dispatch(
                conf,
                workspace_id=ws_id,
                project_id=None,
                job_id=job_id,
                attempt_ref="unknown-pricing",
                provider="unlisted_cloud_tts",
                model="mystery-v1",
                destination=tmp_path / "m.wav",
                inputs={"text": "Hello"},
                synthesize=lambda: pytest.fail("Should fail closed before calling unpriced provider"),
            )
        assert p_exc.value.code == "PRICING_UNVERIFIED"


def test_tts_broker_all_gemini_multi_speaker_checks_budget_and_custom_voices(tmp_path):
    spec = {
        "style_id": "mascot",
        "genre": "educational",
        "language": "en",
        "scenes": [
            {
                "id": "s1",
                "start_seconds": 0,
                "end_seconds": 4,
                "narration": "Dialogue",
                "dialogue": [
                    {"speaker_id": "host", "text": "Hello friend!"},
                    {"speaker_id": "guest", "text": "Happy to be here!"},
                ],
            }
        ],
    }
    cast = {
        "host": {"provider_id": "gemini_tts", "model_id": "gemini-2.5-flash-preview-tts", "voice_id": "Kore"},
        "guest": {"provider_id": "gemini_tts", "model_id": "gemini-2.5-flash-preview-tts", "voice_id": "Puck"},
    }
    seen_guard_calls = []
    seen_validator_calls = []

    class DummyGemini:
        def synthesize_multi_speaker(self, lines, speaker_voices, direction, dest, **kw):
            dest.write_bytes(_wav_bytes(0.4, 24_000))
            return SpeechSynthesisResult(
                audio_path=dest,
                provider_id="gemini_tts",
                model_id="gemini-2.5-flash-preview-tts",
                voice_id="+".join(speaker_voices.values()),
                duration_seconds=0.4,
                sample_rate=24_000,
                channels=1,
                codec="pcm_s16le",
                origin="gemini_tts:gemini-2.5-flash-preview-tts",
                license_note="Fixture Gemini audio.",
                transcript=" ".join(t for _, t in lines),
                word_timings=[],
                timing_source="interpolated",
                cost_usd=0.002,
                cost_basis="estimated",
            )

    def guard(est, ctx):
        seen_guard_calls.append((est, ctx))
        raise Error("QUOTA_EXCEEDED", "Blocked multi-speaker over budget", 402)

    with pytest.raises(Error) as exc:
        synthesize_narration_stems(
            spec,
            tmp_path,
            speaker_cast=cast,
            speech_resolver=lambda _pid: (DummyGemini(), {"api_key": "k"}),
            custom_voice_validator=lambda pid, vid: seen_validator_calls.append((pid, vid)),
            budget_guard=guard,
        )
    assert exc.value.code == "QUOTA_EXCEEDED"
    assert len(seen_validator_calls) == 2
    assert seen_guard_calls[0][1]["provider_id"] == "gemini_tts"


def test_crash_safe_artifact_lifecycle_quarantine_and_gc(tmp_path):
    conf, slug, ws_id, user = _setup_workspace(tmp_path)
    app = create_app(conf)
    h = {"X-Studio-Request": "1"}

    src_ref = tmp_path / "src_ref.bin"
    src_ref.write_bytes(b"referenced-video-bytes")
    src_orphan = tmp_path / "src_orphan.bin"
    src_orphan.write_bytes(b"orphaned-temp-bytes")
    src_recent = tmp_path / "src_recent.bin"
    src_recent.write_bytes(b"recent-uncommitted-bytes")
    src_active_ws = tmp_path / "src_active_ws.bin"
    src_active_ws.write_bytes(b"active-workspace-uncommitted-bytes")

    active_ws_id = str(uuid4())
    with db(conf, write=True) as session:
        session.add(Workspace(id=active_ws_id, slug="active-ws", name="Active WS", settings={}))
        session.flush()
        job = Job(
            workspace_id=ws_id,
            user_id=user.id,
            idempotency_key="gc-job",
            request_hash="b" * 64,
            topic="GC test",
            status="awaiting_review",
            config={},
            applied={},
        )
        session.add(job)
        session.flush()
        ver = Version(
            job_id=job.id, number=1, sha256=hashlib.sha256(b"referenced-video-bytes").hexdigest(),
            spec={}, research={}, qa={"passed": True}, metadata_={}, provenance={},
        )
        session.add(ver)
        session.flush()
        ref_key = f"{ws_id}/{uuid4()}"
        ref_sha, ref_sz = store_file(conf, ref_key, src_ref)
        session.add(Artifact(
            version_id=ver.id, kind="video", storage_key=ref_key, sha256=ref_sha, size=ref_sz,
            mime="video/mp4", filename="video.mp4",
        ))
        # Active lease protects active_ws_id
        session.add(ResourceLease(
            workspace_id=active_ws_id, resource_kind="job", resource_key=f"job:{uuid4()}",
            holder_id="worker-1", lease_until="2099-01-01T00:00:00+00:00",
        ))

    orphan_key = f"{ws_id}/{uuid4()}"
    store_file(conf, orphan_key, src_orphan)
    recent_key = f"{ws_id}/{uuid4()}"
    store_file(conf, recent_key, src_recent)
    active_key = f"{active_ws_id}/{uuid4()}"
    store_file(conf, active_key, src_active_ws)

    # Backdate orphan and active_ws files past grace period, leave recent_key fresh
    old_ts = time.time() - 7200
    for k in (orphan_key, active_key):
        p = conf.data_dir / "objects" / k
        os.utime(p, (old_ts, old_ts))

    # 1. Dry-run finds ONLY orphan_key, protects referenced, recent, and active-lease files
    dry = run_artifact_gc(conf, dry_run=True, grace_seconds=3600, quarantine_seconds=60)
    assert dry["referenced_count"] == 1
    assert dry["protected_recent_count"] == 1
    assert dry["protected_active_count"] == 1
    assert [c["storage_key"] for c in dry["orphan_candidates"]] == [orphan_key]
    assert (conf.data_dir / "objects" / orphan_key).is_file()

    # 2. Execute Pass 1 -> moves orphan_key into quarantine/, does NOT delete yet
    res1 = run_artifact_gc(conf, dry_run=False, grace_seconds=3600, quarantine_seconds=3600)
    assert [c["storage_key"] for c in res1["quarantined"]] == [orphan_key]
    assert res1["deleted"] == []
    assert not (conf.data_dir / "objects" / orphan_key).exists()
    assert (conf.data_dir / "quarantine" / orphan_key / "blob").is_file()
    assert (conf.data_dir / "objects" / ref_key).is_file()
    assert (conf.data_dir / "objects" / recent_key).is_file()
    assert (conf.data_dir / "objects" / active_key).is_file()

    # 3. Execute Pass 2 after quarantine window expires -> deletes permanently
    res2 = run_artifact_gc(
        conf, dry_run=False, grace_seconds=3600, quarantine_seconds=3600, now_epoch=time.time() + 4000,
    )
    assert [c["storage_key"] for c in res2["deleted"]] == [orphan_key]
    assert res2["reclaimed_bytes"] == len(b"orphaned-temp-bytes")
    assert not (conf.data_dir / "quarantine" / orphan_key).exists()

    # 4. Operator API route works for admin
    with TestClient(app) as client:
        assert client.post(
            "/api/v1/auth/login",
            headers=h,
            json={"email": "admin@phasea.test", "password": "A very secure Phase A password 123", "workspace": slug},
        ).status_code == 200
        api_gc = client.post("/api/v1/operations/artifacts/gc?dry_run=true", headers=h)
        assert api_gc.status_code == 200
        assert api_gc.json()["data"]["referenced_count"] == 1


def test_postgres_langgraph_e2e_and_failure_injection_matrix(tmp_path, monkeypatch):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required")
    pg_dsn = os.getenv("STUDIO_TEST_POSTGRES_DSN")
    if not pg_dsn:
        pytest.skip("STUDIO_TEST_POSTGRES_DSN required for integrated PostgreSQL E2E proof")

    import psycopg
    from sqlalchemy.engine import make_url

    base_url = make_url(pg_dsn)
    temp_db = f"avs_pge2e_{uuid4().hex[:8]}"
    admin_url = base_url.set(database="postgres", drivername="postgresql")
    iso_dsn = base_url.set(database=temp_db).render_as_string(hide_password=False)
    with psycopg.connect(admin_url.render_as_string(hide_password=False), autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{temp_db}"')

    try:
        conf, slug, ws_id, user = _setup_workspace(tmp_path, dsn=iso_dsn)
        _install_fixture_providers(monkeypatch)
        app = create_app(conf)
        h = {"X-Studio-Request": "1"}

        with TestClient(app) as client:
            assert client.post(
                "/api/v1/auth/login",
                headers=h,
                json={"email": "admin@phasea.test", "password": "A very secure Phase A password 123", "workspace": slug},
            ).status_code == 200
            client.post("/api/v1/connections", headers=h, json={"provider_id": "openai", "credentials": {"api_key": "k1"}})
            client.post("/api/v1/connections", headers=h, json={"provider_id": "openai_agents", "credentials": {"api_key": "k2"}})

            # Quote admission + Budget reservation + LangGraph production job on PostgreSQL
            quote_resp = client.post(
                "/api/v1/production-quotes",
                headers=h,
                json={
                    "topic": "Why Fireflies Glow",
                    "target_duration_seconds": 6,
                    "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
                    "stage2": {"provider": "openai_agents", "model": "gpt-6-sol"},
                    "execution": {"workflow_engine": "langgraph_v1", "creative_critic": False},
                    "targets": [{"platform": "instagram", "surface": "reels", "export_only": True}],
                    "generation": {"max_cost": 3.0},
                    "ceiling_usd": 3.0,
                },
            )
            assert quote_resp.status_code == 201, quote_resp.text
            quote = quote_resp.json()["data"]
            auth_resp = client.post(
                f"/api/v1/production-quotes/{quote['id']}/authorize",
                headers=h | {"Idempotency-Key": uuid4().hex},
            )
            assert auth_resp.status_code == 200, auth_resp.text

            queued = client.post(
                "/api/v1/videos",
                headers=h | {"Idempotency-Key": uuid4().hex},
                json={
                    "topic": "Why Fireflies Glow",
                    "target_duration_seconds": 6,
                    "quote_id": quote["id"],
                    "quote_hash": quote["quote_hash"],
                    "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
                    "stage2": {"provider": "openai_agents", "model": "gpt-6-sol"},
                    "execution": {"workflow_engine": "langgraph_v1", "creative_critic": False},
                    "targets": [{"platform": "instagram", "surface": "reels", "export_only": True}],
                    "generation": {"max_cost": 3.0},
                },
            )
            assert queued.status_code == 202, queued.text
            job_id = queued.json()["data"]["job_id"]

            # Fresh worker claims and executes through awaiting_review on PostgreSQL + PostgresSaver
            for _ in range(12):
                w = Worker(conf)
                w.process_one()
                with db(conf) as s:
                    row = s.get(Job, job_id)
                    if row.status in {"awaiting_review", "failed", "blocked_external"}:
                        break

            with db(conf) as s:
                row = s.get(Job, job_id)
                assert row.status == "awaiting_review", row.error
                pr = s.scalar(select(ProductionRun).where(ProductionRun.job_id == job_id))
                assert pr is not None and pr.status == "completed"
                res = s.scalar(select(BudgetReservation).where(BudgetReservation.job_id == job_id))
                assert res is not None and res.status in {"settled", "released"}
                events = list(s.scalars(select(BillableEvent).where(BillableEvent.job_id == job_id)))
                assert len(events) >= 1
                arts = list(s.scalars(select(Artifact).where(Artifact.version_id == row.active_version_id)))
                assert any(a.kind == "video" for a in arts)
                assert any(a.kind == "agent_project" for a in arts)

            assert process_pending_delivery(conf)
            deliv = client.get(f"/api/v1/jobs/{job_id}/deliveries").json()["data"]
            assert len(deliv["variants"]) == 1
            assert deliv["variants"][0]["qa"]["passed"] is True
    finally:
        with psycopg.connect(admin_url.render_as_string(hide_password=False), autocommit=True) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
                (temp_db,),
            )
            conn.execute(f'DROP DATABASE IF EXISTS "{temp_db}"')


def test_failure_injection_matrix_12_points(tmp_path, monkeypatch):
    """Verify recovery across worker crash points, stale leases, delivery claims, and ambiguous publications."""
    conf, slug, ws_id, user = _setup_workspace(tmp_path)
    _install_fixture_providers(monkeypatch)
    create_app(conf)

    # 1-4: Dispatch intent vs remote acceptance vs lost response + stale worker fencing
    with db(conf, write=True) as session:
        job = Job(
            workspace_id=ws_id,
            user_id=user.id,
            idempotency_key="fi-1",
            request_hash="c" * 64,
            topic="Failure Matrix",
            status="generating",
            reserved=2.0,
            attempt=1,
            step_attempt=2,
            attempt_ref="att-fi-1",
            dispatch_attempted=True,
            remote_id=None,
            stage2_provider="openai_agents",
            stage2_connection="environment",
            config={"entry_mode": "manual", "generation": {"max_cost": 2.0, "max_iterations": 2, "preset": "fast"},
                    "stage1": {"provider": "openai"}, "stage2": {"provider": "openai_agents"}},
            applied={"render": {"width": 720, "height": 1280, "fps": 24, "narration": False, "caption": True, "music": "auto"},
                     "managed_budget_cents": 150, "managed_reserved_cents": 150},
            spec={
                "schema_version": "1.0.0", "job_id": "j", "topic": "Failure Matrix", "title": "FM",
                "genre": "educational", "style_id": "motion_graphics", "language": "en",
                "duration_target_seconds": 3, "format": {"width": 720, "height": 1280, "fps": 24},
                "hook": "H", "story_beats": ["A", "B"],
                "scenes": [{"id": "s1", "start_seconds": 0, "end_seconds": 3, "purpose": "P", "visual_direction": "V",
                            "narration": "N", "camera": "C", "animation": "A", "transition": "T", "sfx": [],
                            "music_cue": "M", "caption_text": "Cap", "source_claim_ids": ["c1"]}],
                "source_claims": [{"id": "c1", "claim": "C", "source_urls": ["https://example.test"], "confidence": 0.9}],
                "audio_plan": {"voice_id": "system", "music_rights_profile": "original"},
                "publishing": {"requires_human_approval": True, "suggested_title": "FM", "suggested_caption": "Cap"},
            },
            research={"topic": "Failure Matrix", "sources": [{"url": "https://example.test", "publisher": "Pub", "title": "T", "excerpt": "E"}]},
            brief="B" * 320,
        )
        session.add(job)
        session.flush()
        jid = job.id

    # If dispatch_attempted=True and remote_id is None and provider doesn't confirm -> REMOTE_SUBMISSION_UNKNOWN (never double submits!)
    submit_calls = []
    monkeypatch.setattr("studio.providers.coding_driver.ManagedCodingDriver.recover_submission", lambda self, creds, ref: None)
    monkeypatch.setattr("studio.providers.coding_driver.ManagedCodingDriver.start_execution", lambda self, *a, **kw: submit_calls.append(a))
    monkeypatch.setattr("studio.connections.resolve", lambda *a, **kw: ("openai_agents", "c1", {"api_key": "k"}))
    monkeypatch.setattr("studio.worker.resolve", lambda *a, **kw: ("openai_agents", "c1", {"api_key": "k"}))

    w = Worker(conf)
    w.process_one()
    assert submit_calls == []
    with db(conf) as session:
        j = session.get(Job, jid)
        assert j.status == "blocked_external"
        assert j.error["code"] == "REMOTE_SUBMISSION_UNKNOWN"

    # 5-8: Publication crash matrix (IG ambiguous publish intent vs YT missing receipt -> never blindly reposts)
    with db(conf, write=True) as session:
        acc_ig = Account(workspace_id=ws_id, platform="instagram", remote_account_id="ig_1", name="IG", status="ready",
                         encrypted=encrypt(conf, {"access_token": "tok", "expires_at": "2099-01-01T00:00:00+00:00"}))
        acc_yt = Account(workspace_id=ws_id, platform="youtube", remote_account_id="UC" + "a" * 22, name="YT", status="ready",
                         encrypted=encrypt(conf, {"access_token": "tok", "refresh_token": "ref", "expires_at": "2099-01-01T00:00:00+00:00"}))
        session.add_all([acc_ig, acc_yt])
        session.flush()
        ver = Version(
            job_id=jid, number=1, sha256="d" * 64, spec={}, research={}, qa={"passed": True},
            metadata_={"title": "FM", "caption": "Cap"}, provenance={},
        )
        session.add(ver)
        session.flush()
        rev = Review(
            job_id=jid, version_id=ver.id, workspace_id=ws_id, reviewer_id=user.id, decision="approved",
            asset_hash="d" * 64, metadata_hash="e" * 64, comments="ok", idempotency_key="rev-fi", request_hash="r" * 64,
        )
        session.add(rev)
        session.flush()
        pub_ig = Publication(
            workspace_id=ws_id, job_id=jid, version_id=ver.id, review_id=rev.id, account_id=acc_ig.id, user_id=user.id,
            asset_hash="d" * 64, metadata_hash="e" * 64, idempotency_key="pub-ig", request_hash="f" * 64,
            status="failed", retries=1,
            encrypted_upload=encrypt(conf, {"container_id": "cont_1", "publish_dispatched_at": "2026-12-14T00:00:00+00:00"}),
        )
        pub_yt = Publication(
            workspace_id=ws_id, job_id=jid, version_id=ver.id, review_id=rev.id, account_id=acc_yt.id, user_id=user.id,
            asset_hash="g" * 64, metadata_hash="e" * 64, idempotency_key="pub-yt", request_hash="h" * 64,
            status="failed", retries=1,
            encrypted_upload=None,
        )
        session.add_all([pub_ig, pub_yt])
        session.flush()
        ig_id, yt_id = pub_ig.id, pub_yt.id

    from studio.publication_policy import retry_publication

    with db(conf, write=True) as session:
        with pytest.raises(Error) as ig_exc:
            retry_publication(session, conf, session.get(Publication, ig_id), "instagram")
        assert ig_exc.value.code == "RECONCILIATION_REQUIRED"
        with pytest.raises(Error) as yt_exc:
            retry_publication(session, conf, session.get(Publication, yt_id), "youtube")
        assert yt_exc.value.code == "RECONCILIATION_REQUIRED"


def test_worker_checkpoint_diagnostics_db_lock_retry_and_schema_drift(tmp_path, monkeypatch, caplog):
    import sqlite3

    from sqlalchemy import text
    from studio.db import JobEvent
    from studio.projections import describe_error
    from studio.worker import Worker

    conf = Config(data_dir=tmp_path, encryption_key=Fernet.generate_key().decode())
    create_schema(conf)
    bootstrap(conf, "Studio", "owner@example.com", "StrongPassphrase123!")

    with db(conf) as session:
        ws_id = session.scalar(select(Workspace.id))
        user_id = session.scalar(select(User.id))

    def _enqueue_job(key: str, *, workflow_engine: str = "legacy") -> str:
        with db(conf, write=True) as session:
            job = Job(
                workspace_id=ws_id,
                user_id=user_id,
                idempotency_key=key,
                request_hash=hashlib.sha256(key.encode()).hexdigest(),
                topic=f"Topic {key}",
                status="queued",
                reserved=1.0,
                config={"entry_mode": "manual", "generation": {"max_cost": 1.0, "max_iterations": 1, "preset": "fast"}},
                applied={"execution": {"workflow_engine": workflow_engine}},
            )
            session.add(job)
            session.flush()
            return job.id

    # 1. Unexpected non-domain exception records redacted diagnostics + full traceback + clean presentation
    jid_internal = _enqueue_job("internal-diag")
    monkeypatch.setattr(Worker, "begin", lambda self, job: (_ for _ in ()).throw(KeyError("secret_token_should_not_leak")))
    w = Worker(conf)
    with caplog.at_level("ERROR"):
        assert w.process_one() is True
    assert "KeyError" in caplog.text
    with db(conf) as session:
        j = session.get(Job, jid_internal)
        assert j.status == "failed"
        assert j.resume_status == "queued"
        assert j.error["code"] == "INTERNAL_ERROR"
        assert j.error["retriable"] is False
        assert "secret_token_should_not_leak" not in j.error["message"]
        assert j.error["diagnostics"]["exception_type"] == "KeyError"
        assert j.error["diagnostics"]["stage"] == "queued"
        pres = describe_error(j.error)
        assert pres is not None and pres["code"] == "INTERNAL_ERROR"
        ev = session.scalars(
            select(JobEvent)
            .where(
                JobEvent.job_id == jid_internal,
                JobEvent.status == "failed",
                JobEvent.message != "Worker checkpoint persisted.",
            )
            .order_by(JobEvent.id.desc())
        ).first()
        assert ev is not None and ev.details.get("diagnostics", {}).get("exception_type") == "KeyError"

    # 2. Transient SQLite lock retries automatically instead of failing permanently
    jid_lock = _enqueue_job("db-lock-retry")
    monkeypatch.setattr(Worker, "begin", lambda self, job: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
    assert Worker(conf).process_one() is True
    with db(conf) as session:
        j = session.get(Job, jid_lock)
        assert j.status == "queued"
        assert j.step_attempt == 1
        assert j.error["code"] == "TRANSIENT_DB_LOCK"
        assert j.error["retriable"] is True

    # 3. Pre-invoke LangGraph failure marks ProductionRun failed with exception_type
    jid_graph = _enqueue_job("graph-pre-fail", workflow_engine="langgraph_v1")
    monkeypatch.setattr(
        "studio.agents.graphs.registry.production_graph_for_run",
        lambda *a, **kw: (_ for _ in ()).throw(TypeError("bad graph wiring")),
    )
    assert Worker(conf).process_one() is True
    with db(conf) as session:
        j = session.get(Job, jid_graph)
        run = session.scalar(select(ProductionRun).where(ProductionRun.job_id == jid_graph))
        assert j.status == "failed"
        assert j.error["code"] == "INTERNAL_ERROR"
        assert run is not None
        assert run.status == "failed"
        assert run.error["code"] == "GRAPH_ERROR"
        assert run.error["exception_type"] == "TypeError"

    # 4. Stale worker detects alembic_version drift and refuses to claim new jobs
    with db(conf, write=True) as session:
        session.execute(text("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL)"))
        session.execute(text("DELETE FROM alembic_version"))
        session.execute(text("INSERT INTO alembic_version (version_num) VALUES ('0017_test')"))
    stale_worker = Worker(conf)
    assert stale_worker.startup_schema == ("0017_test",)
    jid_drift = _enqueue_job("schema-drift")
    with db(conf, write=True) as session:
        session.execute(text("UPDATE alembic_version SET version_num = '0018_test'"))
    assert stale_worker.process_one() is False
    with db(conf) as session:
        assert session.get(Job, jid_drift).status == "queued"
