from uuid import uuid4

from fastapi.testclient import TestClient
from studio.api import create_app
from studio.config import Config
from studio.db import Job, JobEvent, StageArtifact, bootstrap, create_schema, db
from studio.storage import store_file


def test_authenticated_job_creation_replays_and_is_tenant_scoped(tmp_path, monkeypatch):
    config = Config(database_url=f"sqlite:///{tmp_path / 'test.db'}", data_dir=tmp_path, permit_http=True)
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
        templates = a.get("/api/v1/templates")
        assert templates.status_code == 200, templates.text
        mascot = next(row for row in templates.json()["data"] if row["id"] == "mascot")
        assert "marin" in mascot["voice_ids"] and "onyx" not in mascot["voice_ids"]
        assert a.get("/api/v1/voices/marin/preview").status_code == 404
        assert response.status_code == 202, response.text
        job_id = response.json()["data"]["job_id"]
        project_id = response.json()["data"]["project_id"]
        replay = a.post("/api/v1/videos", headers=headers, json=job)
        assert replay.json()["data"]["job_id"] == job_id
        assert replay.json()["data"]["project_id"] == project_id
        assert a.get(f"/api/v1/projects/{project_id}").json()["data"]["name"] == job["topic"]
        assert b.get(f"/api/v1/projects/{project_id}").status_code == 404
        assert a.post("/api/v1/videos", headers=headers, json={"topic": "Different topic"}).status_code == 409
        assert b.get(f"/api/v1/videos/{job_id}").status_code == 404
        assert a.get(f"/api/v1/videos/{job_id}/events").json()["data"][0]["status"] == "queued"
        assert b.get("/api/v1/videos").json()["data"] == []
        monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "isolated-test")
        monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "isolated-test")
        monkeypatch.delenv("GOOGLE_OAUTH_REDIRECT_URI", raising=False)
        callback = a.get("/api/v1/publish-accounts/youtube/callback", follow_redirects=False)
        assert callback.status_code == 303
        assert "oauth_error=YOUTUBE_OAUTH_STATE" in callback.headers["location"]

        updated = a.put("/api/v1/model-preferences", headers=headers, json={
            "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "reasoning_effort": "low"},
        })
        assert updated.status_code == 200, updated.text
        assert b.get("/api/v1/model-preferences").json()["data"]["stage2"] is None
        default_job = a.post("/api/v1/videos", headers=headers | {"Idempotency-Key": str(uuid4())}, json=job)
        assert default_job.status_code == 202, default_job.text
        saved = a.get("/api/v1/videos/" + default_job.json()["data"]["job_id"]).json()["data"]
        assert saved["config"]["stage2"]["provider"] == "auto"
        assert saved["applied"]["model_selection"]["stage2"] == {
            "provider": "openai_agents", "model": "gpt-6-sol", "reasoning_effort": "low",
            "connection_id": None, "execution_mode": "hybrid",
        }
        override = job | {"stage2": {"provider": "openai_agents", "model": "gpt-6-astra"}}
        overridden = a.post("/api/v1/videos", headers=headers | {"Idempotency-Key": str(uuid4())}, json=override)
        assert overridden.status_code == 202, overridden.text
        saved = a.get("/api/v1/videos/" + overridden.json()["data"]["job_id"]).json()["data"]
        selection = saved["applied"]["model_selection"]["stage2"]
        assert selection["model"] == "gpt-6-astra"
        assert selection.get("reasoning_effort") is None
        preflight = a.post("/api/v1/videos/preflight", headers=headers, json=job)
        assert preflight.status_code == 503
        assert preflight.json()["error"]["code"] == "AUTH_REQUIRED"
        assert len(a.get("/api/v1/videos").json()["data"]) == 3
        preset = a.post("/api/v1/production-presets", headers=headers, json={"name": "Science explainer", "video": job})
        assert preset.status_code == 201, preset.text
        saved_preset = preset.json()["data"]
        assert saved_preset["video"]["topic"] is None
        assert saved_preset["video"]["stage1"]["provider"] == "openai"
        assert b.get("/api/v1/production-presets").json()["data"] == []
        with db(config, write=True) as session:
            row = session.get(Job, job_id)
            artifact_id = str(uuid4())
            wav = tmp_path / "fixture.wav"
            wav.write_bytes(b"RIFF")
            checksum, size = store_file(config, f"{row.workspace_id}/{artifact_id}", wav)
            session.add(StageArtifact(
                id=artifact_id, job_id=row.id, attempt_ref=str(uuid4()), scene_id="scene-1",
                sha256=checksum, size=size,
            ))
            notice = JobEvent(
                job_id=row.id, status="generating", message="Narration is available to play.",
                details={"notification_kind": "narration_ready", "artifact_id": artifact_id},
            )
            session.add(notice)
            session.flush()
        assert a.get(f"/api/v1/stage-artifacts/{artifact_id}").content == b"RIFF"
        assert b.get(f"/api/v1/stage-artifacts/{artifact_id}").status_code == 404
        assert b.put(f"/api/v1/notifications/{notice.id}/read", headers=headers).status_code == 404
        assert b.get("/api/v1/notifications").json()["data"] == []


def test_creative_project_defaults_reservations_and_workspace_scope(tmp_path):
    conf = Config(data_dir=tmp_path, permit_http=True)
    create_schema(conf)
    app = create_app(conf)
    headers = {"X-Studio-Request": "1"}
    login = {"email": "producer@example.test", "password": "A dedicated test password"}
    for name in ("Primary", "Other"):
        bootstrap(conf, name, login["email"], login["password"])
    with TestClient(app) as first, TestClient(app) as second:
        for person, workspace in ((first, "primary"), (second, "other")):
            assert person.post("/api/v1/auth/login", headers=headers, json=login | {"workspace": workspace}).is_success
        project_input = {
            "name": "Explainers", "brief": "Use diagram reveals.", "style_id": "doodle", "budget_cents": 400
        }
        project_headers = headers | {"Idempotency-Key": "project-creation"}
        created = first.post("/api/v1/projects", headers=project_headers, json=project_input)
        assert created.status_code == 201, created.text
        project_id = created.json()["data"]["id"]
        replay = first.post("/api/v1/projects", headers=project_headers, json=project_input)
        assert replay.json()["data"]["id"] == project_id
        conflict = first.post("/api/v1/projects", headers=project_headers, json=project_input | {"name": "New name"})
        assert conflict.status_code == 409, conflict.text

        video = {"project_id": project_id, "topic": "Water cycle", "generation": {"max_cost": 2}}
        endpoint = "/api/v1/videos"
        filtered = f"{endpoint}?project_id={project_id}"
        assert second.get(filtered).status_code == 404
        assert second.get("/api/v1/projects").json()["data"] == []
        assert second.post(endpoint, headers=headers | {"Idempotency-Key": "steal"}, json=video).status_code == 404
        for key, controls in (("infer-style", {}), ("override", {"style_id": "mascot"})):
            queued = first.post(endpoint, headers=headers | {"Idempotency-Key": key}, json=video | controls)
            assert queued.status_code == 202, queued.text
            assert queued.json()["data"]["project_id"] == project_id
        idempotency = first.post(
            endpoint, headers=headers | {"Idempotency-Key": "infer-style"}, json=video | {"style_id": "motion_graphics"}
        )
        assert idempotency.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
        quota = first.post(endpoint, headers=headers | {"Idempotency-Key": "over-budget"}, json=video)
        assert quota.json()["error"]["code"] == "PROJECT_BUDGET_EXCEEDED"
        jobs = first.get(filtered).json()["data"]
        assert len(jobs) == 2
        assert {item["config"]["style_id"] for item in jobs} == {"doodle", "mascot"}
        assert {item["config"]["brief"] for item in jobs} == {project_input["brief"]}
