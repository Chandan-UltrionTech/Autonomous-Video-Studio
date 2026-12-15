"""Phase E tests: built-in evidence retrieval, 10-factor topic scoring, windowed dedup, Autopilot E2E."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select
from studio.api import create_app
from studio.autopilot import rank_candidate, ranked_topics, schedule, select_novel_topic
from studio.config import Config
from studio.contracts import AutopilotInput, digest, utcnow
from studio.db import (
    BudgetReservation,
    Job,
    ProductionQuote,
    Rule,
    Topic,
    User,
    Workspace,
    bootstrap,
    create_schema,
    db,
)
from studio.media.sandbox_runner import dynamic_renderer_status
from studio.research import dossier
from studio.worker import Worker

from tests.test_langgraph_multi_agent import _install_fixture_providers


def _setup_ws(tmp_path: Path):
    conf = Config(
        database_url=f"sqlite:///{tmp_path / 'phase_e.db'}",
        data_dir=tmp_path,
        permit_http=True,
        encryption_key=Fernet.generate_key().decode(),
        environment_workspace="phase-e",
    )
    create_schema(conf)
    slug = bootstrap(conf, "Phase E", "admin@phasee.test", "A very secure Phase E password 123")
    with db(conf) as session:
        ws = session.scalar(select(Workspace).where(Workspace.slug == slug))
        user = session.scalar(select(User).where(User.workspace_id == ws.id))
    return conf, slug, ws.id, user


def test_dossier_uses_only_existing_research_providers(monkeypatch):
    monkeypatch.setenv("FIRECRAWL_API_KEY", "unused-test-value")
    hosts = set()

    def handler(req: httpx.Request) -> httpx.Response:
        hosts.add(req.url.host)
        if req.url.host == "api.crossref.org":
            return httpx.Response(200, json={"message": {"items": [{
                "DOI": "10.1000/ff1",
                "title": ["Firefly Bioluminescence Chemistry"],
                "publisher": "Biochem Soc",
                "abstract": "Bioluminescent light reaction study.",
            }]}})
        assert req.url.host == "en.wikipedia.org"
        return httpx.Response(200, json={"query": {"search": [{
            "pageid": 123, "title": "Firefly", "snippet": "Bioluminescent beetles.",
        }]}})

    real_client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    result = dossier("Firefly bioluminescence", 4)
    assert hosts == {"api.crossref.org", "en.wikipedia.org"}
    assert {source["publisher"] for source in result["sources"]} == {"Wikipedia", "Biochem Soc"}


def test_ten_factor_ranking_rejects_weak_trend_bait_and_stale_claims():
    rule = AutopilotInput(
        name="Science Watch",
        enabled=True,
        categories=["science", "bioluminescence"],
        audience="Curious learners",
        max_age_hours=48,
        min_sources=2,
        min_evidence_quality=0.45,
    )
    now_dt = utcnow()
    candidates = [
        # High trend score, single weak source -> MUST BE REJECTED
        {
            "topic": "Viral mystery science clickbait",
            "published_at": now_dt.isoformat(),
            "region": "US",
            "signal": "trend",
            "search_count_floor": 2_000_000,
            "sources": [{"url": "https://tabloid.example.org/bait", "publisher": "Tabloid", "title": "Science", "excerpt": "Too short"}],
        },
        # Stale science candidate -> MUST BE REJECTED
        {
            "topic": "Old science orbital telescope",
            "published_at": (now_dt - timedelta(hours=96)).isoformat(),
            "region": "US",
            "signal": "nasa",
            "search_count_floor": 50_000,
            "sources": [
                {"url": "https://a.example.org/1", "publisher": "NASA", "title": "Orbit science", "excerpt": "Detailed NASA release on orbit mechanics and optics."},
                {"url": "https://b.example.org/2", "publisher": "Nature", "title": "Optics science", "excerpt": "Corroborated scientific journal abstract on telescope mirror."},
            ],
        },
        # High-risk clinical topic -> MUST BE REJECTED
        {
            "topic": "Clinical vaccine trial science news",
            "published_at": now_dt.isoformat(),
            "region": "US",
            "signal": "trend",
            "search_count_floor": 100_000,
            "sources": [
                {"url": "https://a.example.org/c1", "publisher": "MedA", "title": "Science", "excerpt": "Clinical study results."},
                {"url": "https://b.example.org/c2", "publisher": "MedB", "title": "Science", "excerpt": "Trial summary notes."},
            ],
        },
        # Strong visual science candidate -> MUST BE SELECTED
        {
            "topic": "Bioluminescence ocean reef science glow",
            "published_at": now_dt.isoformat(),
            "region": "US",
            "signal": "nasa_news_release",
            "search_count_floor": 12_000,
            "sources": [
                {"url": "https://a.example.org/bio1", "publisher": "Marine Lab", "title": "Ocean glow science", "excerpt": "Researchers mapped bioluminescence patterns across deep ocean reefs."},
                {"url": "https://b.example.org/bio2", "publisher": "Nature Oceans", "title": "Reef bioluminescence", "excerpt": "Corroborated imaging confirms fluorescent protein light emissions."},
            ],
        },
    ]
    out, rejections = [], []
    categories = {"science", "bioluminescence"}
    for cand in candidates:
        rank_candidate(cand, rule, categories, out, rejection_log=rejections)
    assert len(out) == 1
    assert out[0]["topic"] == "Bioluminescence ocean reef science glow"
    assert len(out[0]["score_components"]) >= 10
    reasons = {r["reason"] for r in rejections}
    assert {"insufficient_corroborating_sources", "stale_source_age", "sensitive_high_risk_topic"} <= reasons


def test_topic_dedup_suppresses_duplicates_but_allows_followup_developments():
    now_dt = utcnow()
    old_topic = Topic(
        workspace_id="ws",
        job_id="j1",
        fingerprint=digest(["eclipse", "solar"]),
        title="Total Solar Eclipse Mapping",
        evidence={"evidence_hash": digest(["https://a.example.org/1", "https://b.example.org/1"])},
        created_at=(now_dt - timedelta(hours=12)).isoformat(),
    )
    # 1. Exact same evidence within window -> suppressed
    dup = {
        "topic": "Total Solar Eclipse Mapping",
        "fingerprint": digest(["eclipse", "mapping", "solar", "total"]),
        "evidence_hash": digest(["https://a.example.org/1", "https://b.example.org/1"]),
        "published_at": (now_dt - timedelta(hours=2)).isoformat(),
        "sources": [{"url": "https://a.example.org/1"}, {"url": "https://b.example.org/1"}],
    }
    assert select_novel_topic([dup], [old_topic], ["Total Solar Eclipse Mapping"], dedup_window_hours=168) is None

    # 2. Same topic WITH materially new evidence >6h newer -> allowed as follow-up with distinct fingerprint
    followup = {
        "topic": "Total Solar Eclipse Mapping",
        "fingerprint": digest(["eclipse", "mapping", "solar", "total"]),
        "evidence_hash": digest(["https://a.example.org/new2", "https://b.example.org/new2"]),
        "published_at": now_dt.isoformat(),
        "sources": [{"url": "https://a.example.org/new2"}, {"url": "https://b.example.org/new2"}],
    }
    picked = select_novel_topic([followup], [old_topic], ["Total Solar Eclipse Mapping"], dedup_window_hours=168)
    assert picked is not None
    assert picked["is_followup"] is True
    assert picked["fingerprint"] != old_topic.fingerprint


def test_zero_suitable_topics_fails_cleanly(monkeypatch):
    rule = AutopilotInput(name="Empty", enabled=True, categories=["unicorns_xyz_999"])
    monkeypatch.setattr("studio.autopilot.trend_candidates", lambda *a, **kw: [])
    monkeypatch.setattr("studio.autopilot.nasa_candidates", lambda *a, **kw: [])
    assert ranked_topics(rule) == []


def test_scheduled_autopilot_uses_canonical_quote_and_stops_at_human_review(tmp_path, monkeypatch):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required")
    conf, slug, ws_id, _ = _setup_ws(tmp_path)
    _install_fixture_providers(monkeypatch)
    app = create_app(conf)
    h = {"X-Studio-Request": "1"}

    monkeypatch.setattr(
        "studio.agents.specialists.researcher.ranked_topics",
        lambda rule, **kw: [
            {
                "topic": "Why Fireflies Glow",
                "published_at": utcnow().isoformat(),
                "region": "US",
                "signal": "nasa_news_release",
                "search_count_floor": 5000,
                "score": 88.5,
                "evidence_hash": "e" * 64,
                "fingerprint": digest(["fireflies", "glow", "why"]),
                "sources": [
                    {"url": "https://doi.org/10.1000/firefly1", "publisher": "Journal of Bioluminescence", "title": "Firefly luminescence biochemistry", "excerpt": "Luciferin reacts with oxygen and luciferase."},
                    {"url": "https://en.wikipedia.org/wiki/Firefly", "publisher": "Wikipedia", "title": "Firefly", "excerpt": "Bioluminescent beetles producing cold light."},
                ],
            }
        ],
    )

    with TestClient(app) as client:
        assert client.post(
            "/api/v1/auth/login",
            headers=h,
            json={"email": "admin@phasee.test", "password": "A very secure Phase E password 123", "workspace": slug},
        ).status_code == 200
        client.post("/api/v1/connections", headers=h, json={"provider_id": "openai", "credentials": {"api_key": "k1"}})
        client.post("/api/v1/connections", headers=h, json={"provider_id": "openai_agents", "credentials": {"api_key": "k2"}})

        rule_resp = client.post(
            "/api/v1/autopilot/rules",
            headers=h | {"Idempotency-Key": uuid4().hex},
            json={
                "name": "Daily Science",
                "enabled": True,
                "timezone": "UTC",
                "local_time": "00:00",
                "region": "US",
                "audience": "Curious learners",
                "categories": ["science"],
                "max_daily_jobs": 2,
                "max_daily_spend": 6.0,
                "video": {
                    "entry_mode": "autonomous",
                    "target_duration_seconds": 6,
                    "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
                    "stage2": {"provider": "openai_agents", "model": "gpt-6-sol"},
                    "execution": {"workflow_engine": "langgraph_v1", "creative_critic": False},
                    "generation": {"max_cost": 2.5},
                },
            },
        )
        assert rule_resp.status_code == 201, rule_resp.text
        rule_id = rule_resp.json()["data"]["id"]

    # Duplicate scheduler execution on same day -> enqueues ONLY 1 job
    schedule(conf)
    schedule(conf)
    with db(conf) as session:
        jobs = list(session.scalars(select(Job).where(Job.workspace_id == ws_id)))
        assert len(jobs) == 1
        jid = jobs[0].id
        assert jobs[0].applied.get("production_plan") is not None
        assert session.scalar(select(ProductionQuote).where(ProductionQuote.workspace_id == ws_id)) is not None
        res = session.scalar(select(BudgetReservation).where(BudgetReservation.job_id == jid))
        assert res is not None and res.status == "active"

    for _ in range(12):
        Worker(conf).process_one()
        with db(conf) as session:
            row = session.get(Job, jid)
            if row.status in {"awaiting_review", "failed", "blocked_external"}:
                break

    with db(conf) as session:
        row = session.get(Job, jid)
        assert row.status == "awaiting_review", row.error
        assert row.topic == "Why Fireflies Glow"
        rule_row = session.get(Rule, rule_id)
        assert rule_row.last_day is not None
