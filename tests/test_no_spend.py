"""No provider credentials, external requests or billable dispatches are needed here."""
import ast
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from studio import autopilot, instagram, intelligence, paid_intelligence, spending, worker, youtube
from studio.api import create_app
from studio.config import Config
from studio.contracts import Error
from studio.db import BudgetReservation, Job, bootstrap, create_schema, db
from studio.providers import http, speech
from studio.workspace import service


@pytest.mark.parametrize("value", [None, "", "false", "off", "1", " 0", "0"])
def test_fail_closed(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("STUDIO_NO_SPEND", raising=False)
    else:
        monkeypatch.setenv("STUDIO_NO_SPEND", value)
    assert spending.no_spend() is (value != "0")


def test_no_remote_client_or_turn_on_retries(monkeypatch, tmp_path):
    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    def trap(*args, **kwargs):
        pytest.fail("network client created")

    monkeypatch.setattr(httpx, "Client", trap)
    monkeypatch.setattr(httpx, "AsyncClient", trap)
    monkeypatch.setattr(speech, "connect", trap)
    calls = []
    for provider in ("openai", "openai_agents", "anthropic", "claude_managed", "gemini"):
        calls.append(lambda p=provider: http.client(p, {"api_key": "fixture"}))
    calls.extend([
        spending.async_http_client, youtube._client, instagram._client,
        lambda: speech.OpenAIRealtimeSpeech("fixture", "alloy").synthesize("Hi", "", tmp_path / "a.wav"),
        lambda: service.run_turn(None, None, {}, "id", None, purpose="refine", expected=[],
                                 staging=tmp_path, principal_policy={}),
        lambda: autopilot.enqueue_rule(None, None, None, "id"),
    ])
    for call in calls * 2:
        with pytest.raises(Error) as blocked:
            call()
        assert (blocked.value.code, blocked.value.status, blocked.value.retriable) == ("NO_SPEND_MODE", 409, False)
    for queue in (worker.Worker.process_one, worker._process_one_video_op, autopilot.schedule,
                  intelligence.process_discovery, paid_intelligence.process_paid_intelligence,
                  youtube.process_one, instagram.process_one):
        assert queue(None) is False
    assert worker.claim(None, "test") is None


def test_application_http_clients_cannot_skip_gate():
    root = Path(__file__).parents[1] / "backend" / "studio"
    for file in root.rglob("*.py"):
        if file == root / "spending.py":
            continue
        for node in ast.walk(ast.parse(file.read_text(encoding="utf8"))):
            if isinstance(node, ast.Call):
                assert ast.unparse(node.func) not in {
                    "httpx." + name for name in ("Client", "AsyncClient", "request", "get", "post", "stream", "put")
                }, file


def test_manual_requests_stay_local_without_a_reservation(monkeypatch, tmp_path):
    monkeypatch.delenv("STUDIO_NO_SPEND", raising=False)
    conf = Config(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path.as_posix()}/local.db",
                  permit_http=True, public_base_url="http://127.0.0.1:5173")
    create_schema(conf)
    email, password = "admin@local.test", "Local Test Password 123"
    slug = bootstrap(conf, "Local", email, password)
    client = TestClient(create_app(conf), base_url=conf.public_base_url)
    headers = {"x-studio-request": "1"}
    assert client.post("/api/v1/auth/login", headers=headers, json={
        "workspace": slug, "email": email, "password": password}).status_code == 200
    for path in ("/api/v1/me", "/health/live"):
        assert client.get(path).json()["data"]["no_spend"] is True
    ready = client.get("/api/v1/providers/readiness").json()["data"]
    assert ready["no_spend"] and not ready["can_create_videos"]
    assert client.get("/api/v1/home/summary").json()["data"]["readiness"] == ready
    project = client.post("/api/v1/projects", headers=headers | {"Idempotency-Key": uuid4().hex},
                          json={"schema_version": "1.0.0", "name": "Draft"}).json()["data"]
    request = {
        "schema_version": "1.0.0", "entry_mode": "manual", "project_id": project["id"],
        "topic": "How do fireflies glow?", "genre": "science", "style_id": "mascot", "language": "en",
        "target_duration_seconds": 6, "aspect_ratio": "9:16",
        "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
        "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "execution_mode": "hybrid"},
        "stage3": {"destination_account_ids": [], "approval_required": True},
        "generation": {"preset": "fast", "max_cost": 5.0},
    }
    headers.update({"Idempotency-Key": uuid4().hex, "STUDIO_NO_SPEND": "0"})
    assert client.post("/api/v1/videos/preflight", headers=headers, json=request).json()["error"]["code"] == "NO_SPEND_MODE"
    for _ in range(2):
        result = client.post("/api/v1/videos", headers=headers, json=request)
        assert result.status_code == 409, result.text
        assert result.json()["error"]["code"] == "NO_SPEND_MODE"
    with db(conf) as session:
        for table in (Job, BudgetReservation):
            assert session.scalar(select(func.count()).select_from(table)) == 0
    from studio.db import User
    from studio.finance import authorize_budget_reservation

    with pytest.raises(Error) as blocked, db(conf, write=True) as session:
        actor = session.scalar(select(User))
        authorize_budget_reservation(session, workspace_id=actor.workspace_id, actor_id=actor.id,
                                     project_id=None, job_id=None, quote_id=None, amount_micro_usd=10,
                                     idempotency_key="blocked")
    assert blocked.value.code == "NO_SPEND_MODE"


def test_local_rehearsal_api(tmp_path, monkeypatch):
    import base64
    import io
    import wave

    from studio.media import rehearsal

    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    conf = Config(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path.as_posix()}/rehearse.db",
                  permit_http=True, public_base_url="http://127.0.0.1:5173")
    create_schema(conf)
    email, password = "admin@local.test", "Local Test Password 123"
    slug = bootstrap(conf, "Local", email, password)
    client = TestClient(create_app(conf), base_url=conf.public_base_url)
    headers = {"x-studio-request": "1"}
    url = "/api/v1/voices/local-rehearsal"
    body = {"schema_version": "1.0.0", "text": "Look closely.\nThe light flickers."}
    assert client.post(url, headers=headers, json=body).status_code == 401
    assert client.post("/api/v1/auth/login", headers=headers, json={
        "workspace": slug, "email": email, "password": password}).status_code == 200
    for text in (" ", "a\n" * 6, "a" * 321, "<speak>markup</speak>"):
        assert client.post(url, headers=headers, json=body | {"text": text}).status_code == 422
    with monkeypatch.context() as m:
        m.setattr(rehearsal, "speech_engine", lambda: None)
        assert client.post(url, headers=headers, json=body).status_code == 503
    if not rehearsal.speech_engine():
        pytest.skip("No local system voice installed")
    with rehearsal.REHEARSAL_LOCK:
        assert client.post(url, headers=headers, json=body).status_code == 429
    result = client.post(url, headers=headers, json=body)
    assert result.status_code == 200, result.text[:200]
    assert "no-store" in result.headers["cache-control"]
    take = result.json()["data"]
    first, last = take["cues"]
    assert 0 <= first["start_seconds"] < first["end_seconds"] <= last["start_seconds"] < last["end_seconds"]
    assert take["srt"].count(" --> ") == 2
    with wave.open(io.BytesIO(base64.b64decode(take["wav_base64"]))) as audio:
        assert audio.getframerate() == 48000 and audio.getnchannels() == 1
        assert take["duration_seconds"] == round(audio.getnframes() / 48000, 3)
    with db(conf) as session:
        for table in (Job, BudgetReservation):
            assert session.scalar(select(func.count()).select_from(table)) == 0


def test_local_admin_switch(monkeypatch, tmp_path):
    from datetime import timedelta

    from studio.db import Audit, User

    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path.as_posix()}/toggle.db")
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    monkeypatch.setenv("PUBLIC_BASE_URL", "http://127.0.0.1:5173")
    monkeypatch.delenv("STUDIO_NO_SPEND", raising=False)
    conf = Config()
    create_schema(conf)
    email, password = "admin@local.test", "Local Test Password 123"
    slug = bootstrap(conf, "Local", email, password)
    client = TestClient(create_app(conf), base_url=conf.public_base_url)
    headers = {"x-studio-request": "1"}
    path = "/api/v1/settings/no-spend"
    change = {"schema_version": "1.0.0", "no_spend": False, "revision": 0, "accept_charges": True}

    def post(**values):
        return client.post(path, headers=headers, json=change | values)

    assert post().status_code in (401, 403)
    login = client.post("/api/v1/auth/login", headers=headers, json={
        "workspace": slug, "email": email, "password": password})
    assert login.json()["data"]["spending_control"]["revision"] == 0
    assert post(accept_charges=False).status_code == 409
    assert post(no_spend="false").status_code == 422
    assert spending.no_spend()
    off = post().json()["data"]
    assert not off["no_spend"] and off["spending_control"]["expires_at"]
    assert not spending.no_spend()
    assert client.get("/health/live").json()["data"]["no_spend"] is False
    assert post().status_code == 409
    assert post(no_spend=True, accept_charges=False).json()["data"]["no_spend"]
    assert spending.no_spend() and post().status_code == 409
    with db(conf) as session:
        revision = session.scalar(select(func.max(Audit.id)).where(Audit.action == spending.ACTION))
    assert post(revision=revision).status_code == 200
    clock = spending.utcnow()
    monkeypatch.setattr(spending, "utcnow", lambda: clock + timedelta(minutes=16))
    assert spending.no_spend()
    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    assert post().status_code == 403
    monkeypatch.delenv("STUDIO_NO_SPEND")
    with db(conf, write=True) as session:
        session.scalar(select(User)).roles = ["reviewer"]
    assert post().status_code == 403
    with db(conf, write=True) as session:
        session.scalar(select(User)).roles = ["admin"]
    bootstrap(conf, "Second", email, password)
    assert post().status_code == 403 and spending.no_spend()
