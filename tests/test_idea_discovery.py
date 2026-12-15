from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from studio.api import create_app
from studio.config import Config
from studio.contracts import utcnow
from studio.db import IntelligenceOperation, Job, bootstrap, create_schema, db
from studio.intelligence import process_discovery


def test_discovery_queues_deduplicates_recovers_and_returns_scoped_evidence(tmp_path, monkeypatch):
    conf = Config(database_url=f"sqlite:///{tmp_path / 'discovery.db'}", data_dir=tmp_path, permit_http=True)
    create_schema(conf)
    password = "A long fixture password"
    bootstrap(conf, "First Studio", "first@example.test", password)
    bootstrap(conf, "Second Studio", "second@example.test", password)
    endpoint = "/api/v1/autopilot/discover"
    headers = {"X-Studio-Request": "1", "Idempotency-Key": "discovery-test"}
    calls = []

    def test_feed(region, max_age, min_sources):
        calls.append((region, max_age, min_sources))
        return [{
            "topic": "Ocean currents revealed",
            "published_at": utcnow().isoformat(),
            "sources": [
                {"url": f"https://{publisher.lower()}.example.org/article", "publisher": publisher,
                 "title": "Ocean currents", "excerpt": "A new survey observes warm ocean currents."}
                for publisher in ("First", "Second")
            ],
        }]

    monkeypatch.setattr("studio.autopilot.trend_candidates", test_feed)
    app = create_app(conf)
    with TestClient(app) as first, TestClient(app) as second:
        for client, slug in ((first, "first"), (second, "second")):
            response = client.post("/api/v1/auth/login", headers=headers, json={
                "workspace": f"{slug}-studio", "email": f"{slug}@example.test", "password": password,
            })
            assert response.status_code == 200
        filters = {"region": "IN", "categories": ["ocean"]}
        response = first.post(endpoint, headers=headers, json=filters)
        assert response.status_code == 202
        operation = response.json()["data"]
        assert operation["status"] == "queued"
        assert calls == []
        location = f"{endpoint}/{operation['id']}"
        assert second.get(location).status_code == 404
        assert first.post(endpoint, headers=headers, json=filters).json()["data"] == operation
        assert first.post(endpoint, headers=headers, json={"region": "GB"}).status_code == 409
        with db(conf, write=True) as session:
            row = session.get(IntelligenceOperation, operation["id"])
            row.status = "running"
            row.lease_token = "abandoned"
            row.next_at = (utcnow() - timedelta(seconds=1)).isoformat()
            row.attempts = 1

        assert process_discovery(conf)
        assert not process_discovery(conf)
        assert calls == [("IN", 168, 2)]
        result = first.get(location).json()["data"]
        assert result["status"] == "completed"
        assert result["schema_version"] == "1.0"
        assert result["generated_at"]
        assert result["candidates"][0]["topic"] == "Ocean currents revealed"
        assert len(result["candidates"][0]["sources"]) == 2
        with db(conf) as session:
            assert session.scalar(select(func.count(Job.id))) == 0
        candidate = result["candidates"][0]
        video = {"topic": candidate["topic"], "discovery_selection": {
            "operation_id": operation["id"], "candidate_id": candidate["candidate_id"],
        }}
        assert second.post("/api/v1/videos", headers=headers, json=video).status_code == 404
        assert first.post("/api/v1/videos", headers=headers, json=video | {"topic": "Unrelated"}).status_code == 422
        created = first.post("/api/v1/videos", headers=headers, json=video)
        assert created.status_code == 202, created.text
        with db(conf) as session:
            job = session.get(Job, created.json()["data"]["job_id"])
            assert job.research["discovery"]["sources"] == candidate["sources"]
        another = first.post(endpoint, headers=headers | {"Idempotency-Key": "cancel"}, json=filters).json()["data"]
        cancel_path = f"{endpoint}/{another['id']}/cancel"
        assert second.post(cancel_path, headers=headers).status_code == 404
        for _ in range(2):
            assert first.post(cancel_path, headers=headers).json()["data"]["status"] == "cancelled"
        assert not process_discovery(conf)
