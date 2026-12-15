from datetime import timedelta
from uuid import uuid4

from studio.agents.contracts import EvidenceClaim, EvidenceLedger
from studio.agents.specialists.researcher import eligible_evidence_claims
from studio.contracts import utcnow
from studio.research import dossier, source_entry
from studio.worker import Worker

from tests.test_langgraph_multi_agent import _install_fixture_providers
from tests.test_langgraph_recovery_and_scenarios import _setup_client


def test_source_ranking_favors_direct_fresh_and_independent_evidence(monkeypatch):
    from studio import research

    now = utcnow()
    evidence = "Swiggy shares closed at INR 230 in the latest session."
    primary = source_entry("https://exchange.example/swiggy", "Swiggy share price", evidence, "Exchange", "web_search", now.isoformat())
    duplicate = primary | {"url": primary["url"] + "?utm_source=redirect"}
    stale = source_entry(
        "https://archive.example/swiggy", "Swiggy share price", "Swiggy shares closed at INR 180.",
        "Archive", "web_search", (now - timedelta(days=40)).isoformat(),
    )
    independent = source_entry(
        "https://paper.example/swiggy", "Latest Swiggy stock price", "Swiggy stock ended the session at INR 230.",
        "Paper", "web_search", now.isoformat(),
    )
    generic = source_entry(
        "https://papers.example/prices", "Share price drivers", "What drives share prices?", "Papers", "scholarly_metadata",
    )
    monkeypatch.setattr(research, "crossref", lambda *_: [generic])
    monkeypatch.setattr(research, "wikipedia", lambda *_: [stale, duplicate, primary, independent])
    result = dossier("latest Swiggy share price", 2)
    assert {source["publisher"] for source in result["sources"]} == {"Exchange", "Paper"}


def test_graph_stops_after_one_followup_when_verified_claim_is_off_topic(tmp_path, monkeypatch):
    conf, client, project_id = _setup_client(tmp_path, monkeypatch)
    coding_inputs = []
    _install_fixture_providers(monkeypatch, coding_inputs=coding_inputs, claim_answers_topic=False)
    searches = []

    from studio import research

    real_crossref = research.crossref

    def track_crossref(query, count):
        searches.append(query)
        return real_crossref(query, count)

    monkeypatch.setattr(research, "crossref", track_crossref)
    request = {"topic": "Why fireflies glow", "project_id": project_id, "generation": {"max_cost": 5.0}}
    queued = client.post("/api/v1/videos", headers={"X-Studio-Request": "1", "Idempotency-Key": uuid4().hex}, json=request)
    assert queued.status_code == 202, queued.text
    job_url = f"/api/v1/videos/{queued.json()['data']['job_id']}"
    assert Worker(conf).process_one()
    job = client.get(job_url).json()["data"]
    assert job["status"] == "failed", job["error"]
    assert job["error"]["code"] == "EVIDENCE_REQUIRED"
    assert len(searches) == 2
    assert searches[0] != searches[1]
    run = client.get(f"{job_url}/production-run").json()["data"]
    assert run["run"]["current_node"] == "evidence_gate"
    assert not any(agent["agent_id"] == "screenwriter" for agent in run["agent_runs"])
    assert not coding_inputs


def test_market_gate_needs_dated_price_evidence_for_the_requested_company():
    url = "https://exchange.example/swiggy"
    quote = "Swiggy share price closed at INR 230."
    now = utcnow()
    ledger = EvidenceLedger(
        topic="latest Swiggy share price",
        claims=[EvidenceClaim(
            id="price", claim=quote, source_urls=[url], confidence=0.9, verification_status="verified",
            answers_topic=True, supporting_excerpts=[{"url": url, "quote": quote}],
        )],
        sources=[source_entry(url, "Swiggy share price", quote, "Exchange", "web_search")],
    )
    assert eligible_evidence_claims(ledger) == []
    ledger.sources[0]["published_at"] = (now - timedelta(days=30)).isoformat()
    assert eligible_evidence_claims(ledger) == []
    ledger.sources[0]["published_at"] = now.isoformat()
    assert eligible_evidence_claims(ledger) == ["price"]
    ledger.claims[0].claim = "Share prices depend on demand."
    assert eligible_evidence_claims(ledger) == []
