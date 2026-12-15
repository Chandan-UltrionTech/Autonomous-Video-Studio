import csv
from io import StringIO

from fastapi.testclient import TestClient
from sqlalchemy import select
from studio.api import create_app
from studio.config import Config
from studio.db import Job, Usage, User, Version, bootstrap, create_schema, db
from studio.worker import Worker


def test_project_costs_use_all_rows_and_enforce_scope_filters_and_revision_budget(tmp_path):
    config = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(config)
    login = {"email": "accounting@example.test", "password": "a-local-fixture-password"}
    first = bootstrap(config, "Primary Finance", login["email"], login["password"])
    second = bootstrap(config, "Other Finance", login["email"], login["password"])
    headers = {"X-Studio-Request": "1"}
    app = create_app(config)
    with TestClient(app) as client, TestClient(app) as other:
        for caller, workspace in ((client, first), (other, second)):
            assert caller.post("/api/v1/auth/login", json=login | {"workspace": workspace}, headers=headers).is_success
        project = client.post(
            "/api/v1/projects",
            json={"name": "=Reference Film", "budget_cents": 400},
            headers=headers | {"Idempotency-Key": "project"},
        ).json()["data"]["id"]

        def enqueue(caller, key, **settings):
            result = caller.post(
                "/api/v1/videos", json={"topic": "Story"} | settings, headers=headers | {"Idempotency-Key": key}
            )
            assert result.status_code == 202, result.text
            return result.json()["data"]["job_id"]

        first_id = enqueue(client, "first", project_id=project)
        second_id = enqueue(client, "second", project_id=project)
        foreign_id = enqueue(other, "foreign")
        unrelated_id = enqueue(client, "unrelated")
        with db(config, write=True) as session:
            first_job = session.get(Job, first_id)
            first_job.status = "awaiting_review"
            version = Version(
                job_id=first_job.id,
                number=1,
                sha256="a" * 64,
                spec={"scenes": [{"id": "s1"}]},
                research={},
                qa={"passed": True},
                metadata_={},
                provenance={},
            )
            session.add(version)
            session.flush()
            first_job.active_version_id = version.id

            def usage(job_id, provider, basis, amount, metrics=None, day="2026-12-12"):
                job = session.get(Job, job_id)
                return Usage(
                    job_id=job.id,
                    workspace_id=job.workspace_id,
                    stage="production",
                    provider=provider,
                    model="model-1",
                    basis=basis,
                    amount=amount,
                    metrics=metrics or {},
                    created_at=day + "T12:00:00+00:00",
                )

            session.add_all(
                [
                    *[usage(first_id, "openai_agents", "provider_reported", 0.25) for _ in range(205)],
                    usage(second_id, "claude_managed", "estimated", 1.5, {"attempt_ref": "r1", "outcome": "failed"}),
                    usage(second_id, "claude_managed", "unavailable", None, {"attempt_ref": "r2"}),
                    usage(first_id, "openai_agents", "observed", 0.0, day="2026-12-13"),
                    usage(foreign_id, "openai_agents", "provider_reported", 99),
                    usage(unrelated_id, "openai_agents", "provider_reported", 50),
                ]
            )
        scoped = {"project_id": project, "limit": 3}
        response = client.get("/api/v1/usage", params=scoped)
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert len(data["records"]) == 3 and data["page"]["total"] == 208
        assert data["summary"]["by_basis"] == {
            "provider_reported": {"amount": 51.25, "records": 205},
            "estimated": {"amount": 1.5, "records": 1},
            "observed": {"amount": 0.0, "records": 1},
            "unavailable": {"amount": None, "records": 1},
        }
        assert data["reservation"]["authorized_usd"] == 4
        failed = client.get(
            "/api/v1/usage",
            params=scoped
            | {
                "attempt_ref": "r1",
                "outcome": "failed",
                "basis": "estimated",
                "group_by": "provider",
            },
        ).json()["data"]
        assert [item["job_id"] for item in failed["records"]] == [second_id]
        assert failed["summary"]["groups"][0]["key"] == "claude_managed"
        date_filtered = client.get(
            "/api/v1/usage",
            params=scoped
            | {
                "from_date": "2026-12-12",
                "before_date": "2026-12-13",
                "offset": 205,
            },
        ).json()["data"]
        assert date_filtered["page"]["total"] == 207
        assert len(date_filtered["records"]) == 2
        assert other.get("/api/v1/usage", params=scoped).status_code == 404
        assert client.get("/api/v1/usage", params=scoped | {"job_id": unrelated_id}).status_code == 404
        csv_export = client.get("/api/v1/usage", params=scoped | {"format": "csv"})
        assert csv_export.status_code == 200
        rows = list(csv.DictReader(StringIO(csv_export.text)))
        assert len(rows) == 208 and rows[0]["project"] == "'=Reference Film"
        assert {row["job_id"] for row in rows} == {first_id, second_id}
        revision = client.post(
            f"/api/v1/videos/{first_id}/reviews",
            headers=headers | {"Idempotency-Key": "revision"},
            json={
                "decision": "revision",
                "asset_version_id": version.id,
                "artifact_sha256": version.sha256,
                "comments": "Revise the scene.",
            },
        )
        assert revision.status_code == 409, revision.text
        assert revision.json()["error"]["code"] == "PROJECT_BUDGET_EXCEEDED"
        assert client.get(f"/api/v1/videos/{first_id}").json()["data"]["status"] == "awaiting_review"


def test_managed_charge_checkpoints_reconcile_without_double_counting(tmp_path):
    config = Config(data_dir=tmp_path, database_url="")
    create_schema(config)
    email = "usage@example.test"
    bootstrap(config, "Usage", email, "a-local-fixture-password")
    worker = Worker(config)
    with db(config, write=True) as session:
        user = session.scalar(select(User).where(User.email == email))
        job = Job(
            workspace_id=user.workspace_id,
            user_id=user.id,
            idempotency_key="billable",
            request_hash="a" * 64,
            status="generating",
            config={},
            applied={"managed_reserved_cents": 500, "managed_attempt_committed_cents": 500},
            stage2_provider="openai_agents",
            remote_id="sample-session",
            attempt_ref="attempt-one",
            attempt=1,
        )
        session.add(job)
        session.flush()
        worker._checkpoint_session_usage(session, job, {"provider_cost_usd": 0.60, "cost_status": "estimated"}, False)
        worker._checkpoint_session_usage(session, job, {"provider_cost_usd": 0.50, "cost_status": "observed"}, True)
        worker._checkpoint_session_usage(session, job, {"input_tokens": 10}, True)
        (item,) = session.scalars(select(Usage).where(Usage.job_id == job.id))
        assert (item.amount, item.basis) == (0.5, "provider_reported")
        assert [entry["amount_usd"] for entry in item.metrics["charge_observations"]] == [0.6, 0.5]
        assert job.applied["managed_reserved_cents"] == 50
