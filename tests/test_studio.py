from uuid import uuid4

from fastapi.testclient import TestClient
from studio.api import create_app
from studio.config import Config
from studio.db import bootstrap, create_schema


def test_authenticated_job_creation_replays_and_is_tenant_scoped(tmp_path):
    config = Config(database_url=f"sqlite:///{tmp_path / 'test.db'}", data_dir=tmp_path)
    create_schema(config)
    bootstrap(config, "Studio A", "producer@example.com", "A very long test password")
    bootstrap(config, "Studio B", "another@example.com", "A different test password")
    application = create_app(config)
    headers = {"X-Studio-Request": "1", "Idempotency-Key": str(uuid4())}
    job = {"topic": "How fireflies make light", "stage1": {"provider": "openai"}}
    with TestClient(application) as a, TestClient(application) as b:
        assert a.get("/api/v1/videos").status_code == 401
        for client, email, password, slug in [
            (a, "producer@example.com", "A very long test password", "studio-a"),
            (b, "another@example.com", "A different test password", "studio-b"),
        ]:
            response = client.post(
                "/api/v1/auth/login",
                headers=headers,
                json={
                    "email": email,
                    "password": password,
                    "workspace": slug,
                },
            )
            assert response.status_code == 200, response.text
        response = a.post("/api/v1/videos", headers=headers, json=job)
        assert response.status_code == 202, response.text
        job_id = response.json()["data"]["job_id"]
        replay = a.post("/api/v1/videos", headers=headers, json=job)
        assert replay.json()["data"]["job_id"] == job_id
        assert a.post("/api/v1/videos", headers=headers, json={"topic": "Different topic"}).status_code == 409
        assert b.get(f"/api/v1/videos/{job_id}").status_code == 404
        assert a.get(f"/api/v1/videos/{job_id}/events").json()["data"][0]["status"] == "queued"
        assert b.get("/api/v1/videos").json()["data"] == []
