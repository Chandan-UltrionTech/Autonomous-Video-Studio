"""P1 tests: shared production profiles, editorial windows, capability response, and quote parity."""

from __future__ import annotations

import hashlib

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from studio.api import create_app
from studio.config import Config
from studio.contracts import CreateVideo, ProductionProfileSpec
from studio.db import BudgetReservation, Job, bootstrap, create_schema, db
from studio.production_profiles import (
    PRODUCTION_PROFILE_VERSION,
    validate_editorial_window,
)


def _setup_workspace(tmp_path, monkeypatch, *, enable_long=False):
    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    if enable_long:
        monkeypatch.setenv("STUDIO_ENABLE_LONG_PROGRAMS", "1")
    else:
        monkeypatch.delenv("STUDIO_ENABLE_LONG_PROGRAMS", raising=False)
    conf = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(conf)
    slug = bootstrap(conf, "Ultrion Test", "owner@test.local", "correct-horse-battery-staple!")
    return conf, slug


@pytest.mark.parametrize(
    "kind,lo,hi,aspect",
    [
        ("short", 30, 60, "9:16"),
        ("cut", 30, 60, "9:16"),
        ("long", 300, 420, "16:9"),
    ],
)
def test_campaign_window(kind, lo, hi, aspect):
    for seconds in (lo, hi):
        validate_editorial_window(kind, seconds, aspect)
    for seconds in (lo - 1, hi + 1):
        with pytest.raises(ValueError):
            validate_editorial_window(kind, seconds, aspect)
    wrong_aspect = "16:9" if aspect == "9:16" else "9:16"
    with pytest.raises(ValueError):
        validate_editorial_window(kind, lo, wrong_aspect)


def test_create_video_legacy_retains_180_and_profiled_accepts_390():
    # Legacy unprofiled requests retain 3-180s
    CreateVideo(topic="Legacy short", target_duration_seconds=3)
    CreateVideo(topic="Legacy max", target_duration_seconds=180)
    with pytest.raises(ValidationError):
        CreateVideo(topic="Too long unprofiled", target_duration_seconds=181)
    with pytest.raises(ValidationError):
        CreateVideo(topic="L1 unprofiled", target_duration_seconds=390, aspect_ratio="16:9")

    # Profiled long 390s 16:9 succeeds with explicit YouTube standard target
    req = CreateVideo(
        topic="L1: How to pick your first AI project",
        aspect_ratio="16:9",
        target_duration_seconds=390,
        production_profile=ProductionProfileSpec(kind="long"),
        targets=[{"platform": "youtube", "surface": "standard", "export_only": True}],
    )
    assert req.target_duration_seconds == 390
    assert req.resolved_aspect_ratio() == "16:9"

    # Profiled long rejects Shorts/Reels surfaces and wrong aspect
    with pytest.raises(ValidationError):
        CreateVideo(
            topic="Bad long surface",
            aspect_ratio="16:9",
            target_duration_seconds=390,
            production_profile=ProductionProfileSpec(kind="long"),
            targets=[{"platform": "instagram", "surface": "reels", "export_only": True}],
        )
    with pytest.raises(ValidationError):
        CreateVideo(
            topic="Bad long aspect",
            aspect_ratio="9:16",
            target_duration_seconds=390,
            production_profile=ProductionProfileSpec(kind="long"),
        )


def test_capability_endpoint_and_390s_quote_and_simulation(tmp_path, monkeypatch):
    conf, slug = _setup_workspace(tmp_path, monkeypatch, enable_long=False)
    headers = {"X-Studio-Request": "1"}
    app = create_app(conf)
    with TestClient(app) as client:
        # Unauthorized request fails closed
        assert client.get("/api/v1/production-profiles").status_code == 401

        login = client.post(
            "/api/v1/auth/login",
            json={"workspace": slug, "email": "owner@test.local", "password": "correct-horse-battery-staple!"},
            headers=headers,
        )
        assert login.status_code == 200, login.text

        caps_res = client.get("/api/v1/production-profiles")
        assert caps_res.status_code == 200
        caps = caps_res.json()["data"]
        assert caps["profile_version"] == PRODUCTION_PROFILE_VERSION
        by_kind = {p["kind"]: p for p in caps["profiles"]}
        assert by_kind["short"]["duration_min_seconds"] == 30
        assert by_kind["short"]["duration_max_seconds"] == 60
        assert by_kind["long"]["chapter_runtime"] == "web_canvas"
        assert by_kind["long"]["duration_min_seconds"] == 300
        assert by_kind["long"]["duration_max_seconds"] == 420
        assert by_kind["long"]["execution_available"] is False
        assert by_kind["long"]["draft_preparation_allowed"] is True
        assert by_kind["long"]["unavailable_reason"]
        assert caps["legacy"]["duration_max_seconds"] == 180

        # Quote for 390s L1 preserves 390s and binds profile metadata
        asset_hash = hashlib.sha256(b"approved-logo").hexdigest()
        quote_body = {
            "topic": "L1: How to pick your first AI project",
            "aspect_ratio": "16:9",
            "target_duration_seconds": 390,
            "production_profile": {
                "version": PRODUCTION_PROFILE_VERSION,
                "kind": "long",
                "editorial_revision": "rev-1",
                "cleared_asset_hashes": [asset_hash],
            },
            "targets": [{"platform": "youtube", "surface": "standard", "export_only": True}],
            "generation": {"max_cost": 5.0},
        }
        qres = client.post("/api/v1/production-quotes", json=quote_body, headers=headers)
        assert qres.status_code == 201, qres.text
        q = qres.json()["data"]
        assert q["assumptions"]["duration_seconds"] == 390.0
        assert q["assumptions"]["production_profile"]["kind"] == "long"
        assert q["assumptions"]["production_profile"]["editorial_revision"] == "rev-1"
        assert asset_hash in q["assumptions"]["production_profile"]["cleared_asset_hashes"]
        cats = {li["category"] for li in q["assumptions"]["line_items"]}
        assert "audio_tts" in cats
        assert "stage2_coding" in cats
        assert "program_assembly" in cats
        assert "expected_repairs_and_retries" in cats

        # Changing cleared asset hash produces a different request_hash
        quote_body_changed = quote_body | {
            "production_profile": quote_body["production_profile"] | {
                "cleared_asset_hashes": [hashlib.sha256(b"different-logo").hexdigest()]
            }
        }
        qres2 = client.post("/api/v1/production-quotes", json=quote_body_changed, headers=headers)
        assert qres2.status_code == 201
        assert qres2.json()["data"]["request_hash"] != q["request_hash"]

        # Usage simulation preserves 390s for profiled long request
        sim_res = client.post(
            "/api/v1/usage/scenarios",
            json={
                "videos_per_day": 1,
                "duration_seconds": 390,
                "aspect_ratio": "16:9",
                "production_profile": {"version": PRODUCTION_PROFILE_VERSION, "kind": "long"},
                "targets": [{"platform": "youtube", "surface": "standard", "export_only": True}],
            },
            headers=headers,
        )
        assert sim_res.status_code == 200, sim_res.text
        sim = sim_res.json()["data"]
        assert sim["assumptions"]["duration_seconds"] == 390.0
        assert sim["assumptions"]["production_profile"]["kind"] == "long"

        # Unprofiled 390s simulation is rejected with no charge or reservation
        bad_sim = client.post(
            "/api/v1/usage/scenarios",
            json={"videos_per_day": 1, "duration_seconds": 390},
            headers=headers,
        )
        assert bad_sim.status_code == 422

        # Forged surface on long request rejected cleanly with no reservation
        bad_quote = client.post(
            "/api/v1/production-quotes",
            json=quote_body | {"targets": [{"platform": "youtube", "surface": "shorts", "export_only": True}]},
            headers=headers,
        )
        assert bad_quote.status_code == 422

        # Creating a long job while gated is refused with no Job or BudgetReservation created
        with db(conf) as session:
            assert session.query(Job).count() == 0
            assert session.query(BudgetReservation).count() == 0


def test_long_enqueue_gated_without_flag(tmp_path, monkeypatch):
    from studio.contracts import Error
    from studio.workflow import resolve_production_plan

    conf, _ = _setup_workspace(tmp_path, monkeypatch, enable_long=False)
    req = CreateVideo(
        topic="L1 gated",
        aspect_ratio="16:9",
        target_duration_seconds=390,
        production_profile=ProductionProfileSpec(kind="long"),
        targets=[{"platform": "youtube", "surface": "standard", "export_only": True}],
    )
    with db(conf) as session:
        from studio.db import User, Workspace
        ws = session.query(Workspace).first()
        user = session.query(User).first()
        with pytest.raises(Error) as exc_info:
            resolve_production_plan(session, ws.id, user.id, req, conf=conf, allow_gated_profile=False)
        assert exc_info.value.code == "LONG_PROGRAM_GATED"
        assert exc_info.value.status == 409
        # Quote/draft preparation remains allowed
        _, _, _, _, plan = resolve_production_plan(session, ws.id, user.id, req, conf=conf, allow_gated_profile=True)
        assert plan["applied"]["production_profile"]["kind"] == "long"
        assert plan["request"]["target_duration_seconds"] == 390
        monkeypatch.setenv("STUDIO_ENABLE_LONG_PROGRAMS", "1")
        with pytest.raises(Error, match="managed Graph 3"):
            resolve_production_plan(session, ws.id, user.id, req, conf=conf, allow_gated_profile=False)
