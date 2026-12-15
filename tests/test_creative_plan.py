from fastapi.testclient import TestClient
from studio import worker
from studio.api import create_app
from studio.config import Config
from studio.db import Job, bootstrap, create_schema, db


def test_requested_plan_approval_gates_coding_and_binds_to_current_draft(tmp_path, monkeypatch):
    config = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(config)
    password = "A controlled test password"
    workspace = bootstrap(config, "Example Studio", "producer@example.test", password)
    monkeypatch.setattr(worker, "resolve", lambda *_: ("openai", "environment", {}))

    def prepare(job, provider, credentials, charge):
        feedback = (job.applied.get("creative_plan") or {}).get("feedback", "")
        return (
            {
                "title": "Butterflies",
                "scenes": [{"id": "intro", "start_seconds": 0, "end_seconds": 6}],
                "hook": feedback or "Start outside",
            },
            "fixture",
            "Fixture direction",
        )

    monkeypatch.setattr(worker, "prepare", prepare)
    executor = worker.Worker(config)
    headers = {"X-Studio-Request": "1", "Idempotency-Key": "plan-job"}
    with TestClient(create_app(config)) as client:
        assert (
            client.post(
                "/api/v1/auth/login",
                headers=headers,
                json={
                    "email": "producer@example.test",
                    "password": password,
                    "workspace": workspace,
                },
            ).status_code
            == 200
        )
        queued = client.post(
            "/api/v1/videos",
            headers=headers,
            json={
                "topic": "Butterflies",
                "execution": {"workflow_engine": "legacy"},
                "generation": {"review_creative_plan": True},
            },
        )
        identifier = queued.json()["data"]["job_id"]
        with db(config, write=True) as session:
            job = session.get(Job, identifier)
            job.status = "scripting"
            job.applied = job.applied | {"reference_observations": [{"asset_id": "motion-ref"}]}
        job_url = f"/api/v1/videos/{identifier}"
        decision_url = job_url + "/creative-plan/review"
        assert executor.process_one()
        assert not executor.process_one()
        waiting = client.get(job_url).json()["data"]
        assert waiting["status"] == "awaiting_plan_review"
        first = waiting["creative_plan"]
        request = {"plan_id": first["id"], "plan_sha256": first["sha256"]}
        invalid = client.post(
            decision_url,
            headers=headers,
            json=request
            | {
                "decision": "regenerate",
                "reference_assignments": [{"scene_id": "intro", "asset_ids": ["foreign"]}],
            },
        )
        assert invalid.status_code == 422
        assignments = [{"scene_id": "intro", "asset_ids": ["motion-ref"]}]
        rejected = client.post(
            decision_url,
            headers=headers,
            json=request
            | {
                "decision": "regenerate",
                "feedback": "Start with a wing close-up",
                "reference_assignments": assignments,
            },
        )
        assert rejected.status_code == 200 and rejected.json()["data"]["status"] == "scripting"
        assert executor.process_one()
        assert not executor.process_one()
        second = client.get(job_url).json()["data"]
        assert second["spec"]["hook"] == "Start with a wing close-up"
        assert second["creative_plan"]["number"] == 2
        assert second["creative_plan"]["reference_assignments"] == assignments
        assert client.post(decision_url, headers=headers, json=request | {"decision": "approve"}).status_code == 409
        current = {
            "plan_id": second["creative_plan"]["id"],
            "plan_sha256": second["creative_plan"]["sha256"],
        }
        assert client.post(decision_url, headers=headers, json=current | {"decision": "regenerate"}).status_code == 409
        approved = client.post(decision_url, headers=headers, json=current | {"decision": "approve"})
        assert approved.status_code == 200 and approved.json()["data"]["status"] == "generating"
        assert client.post(decision_url, headers=headers, json=current | {"decision": "approve"}).status_code == 200
