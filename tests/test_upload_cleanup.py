"""Real hard exits around simulated Files API acceptance. No provider network."""
import base64
import hashlib
import json
import multiprocessing
import os

import httpx
import pytest
from cp2_helpers import make_job
from sqlalchemy import select
from studio import upload_cleanup as cleanup
from studio.config import Config
from studio.db import Job, UploadCleanup, User, Workspace, bootstrap, create_schema, db, now
from studio.evaluation.av_provider import GeminiAVEvaluator

CREDS = {"api_key": "fixture-cleanup-key"}
DATA = b"offline media bytes"
SHA = hashlib.sha256(DATA).hexdigest()


def _die(conf, job_id, phase):
    path = conf.data_dir / "synthetic.mp4"
    path.write_bytes(DATA)
    provider = conf.data_dir / "observed.json"

    def accept(req):
        if req.url.path == "/upload/v1beta/files":
            provider.write_text(json.dumps({"displayName": json.loads(req.content)["file"]["display_name"],
                                            "name": "files/own", "mimeType": "video/mp4", "sizeBytes": str(len(DATA)),
                                            "sha256Hash": base64.b64encode(bytes.fromhex(SHA)).decode()}))
            return httpx.Response(200, headers={"x-goog-upload-url": "https://generativelanguage.googleapis.com/up"})
        if req.url.path == "/up":
            assert req.read() == DATA
            if phase == "response_lost":
                os._exit(73)
            return httpx.Response(200, json={"file": {"name": "files/own", "state": "PROCESSING"}})
        assert req.url.path == "/v1beta/files/own"
        os._exit(73)

    model = GeminiAVEvaluator("gemini-3.5-flash-lite", sleep=lambda _: None)
    model._http = lambda creds: httpx.Client(base_url="https://generativelanguage.googleapis.com/v1beta/",
                                            transport=httpx.MockTransport(accept))
    with cleanup.tracking(conf, job_id, "gemini", CREDS, "environment"):
        model.upload(CREDS, path, "video/mp4")


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    conf = Config(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path.as_posix()}/test.db",
                  environment_workspace="cleanup")
    create_schema(conf)
    bootstrap(conf, "Cleanup", "tester@example.test", "test-only long password")
    with db(conf, write=True) as session:
        job_id = make_job(session, session.scalar(select(Workspace.id)), session.scalar(select(User.id))).id
    monkeypatch.setenv("GEMINI_API_KEY", CREDS["api_key"])
    return conf, job_id


def _due(conf):
    with db(conf, write=True) as session:
        row = session.scalar(select(UploadCleanup))
        row.due_at = now()
        return row


def _offline(monkeypatch, handler):
    monkeypatch.setattr(cleanup.spending, "no_spend", lambda: False)
    monkeypatch.setattr(cleanup, "client", lambda *args: httpx.Client(
        base_url="https://example.invalid/v1beta/", transport=httpx.MockTransport(handler)))


@pytest.mark.parametrize("phase", ["response_lost", "polling"])
def test_worker_crash_cleanup(fixture, phase, monkeypatch):
    conf, job_id = fixture
    child = multiprocessing.get_context("spawn").Process(target=_die, args=(conf, job_id, phase))
    child.start()
    child.join(45)
    assert child.exitcode == 73
    info = json.loads((conf.data_dir / "observed.json").read_text())
    ticket = _due(conf)
    assert ticket.marker == info["displayName"]
    assert bool(ticket.resource) == (phase == "polling")
    monkeypatch.setattr(cleanup.spending, "no_spend", lambda: True)
    assert not cleanup.recover_one(conf)
    calls = []

    def handler(req):
        calls.append(req.method)
        if req.method == "GET":
            assert phase == "response_lost"
            if "pageToken" not in req.url.params:
                return httpx.Response(200, json={"files": [info | {"displayName": "unrelated"}], "nextPageToken": "more"})
            return httpx.Response(200, json={"files": [info]})
        assert req.method == "DELETE" and req.url.path.endswith("/files/own")
        assert not cleanup.recover_one(conf)
        if calls.count("DELETE") == 1:
            raise httpx.ReadTimeout("response lost")
        return httpx.Response(404, json={})

    _offline(monkeypatch, handler)
    if phase == "response_lost":
        assert cleanup.recover_one(conf) and _due(conf).cursor == "more"
    assert cleanup.recover_one(conf)
    assert _due(conf).resource == "files/own"
    assert cleanup.recover_one(conf)
    assert _due(conf).state == "deleted"
    assert not cleanup.recover_one(conf)
    assert calls.count("DELETE") == 2


def test_changed_credential_and_digest_are_not_deletion_authority(fixture, monkeypatch):
    conf, job_id = fixture
    with cleanup.tracking(conf, job_id, "gemini", CREDS, "environment"):
        marker, _ = cleanup.begin("fixture", SHA, len(DATA), "video/mp4")
    calls = []

    def handler(req):
        calls.append(req.method)
        return httpx.Response(200, json={"files": [{"displayName": marker, "name": "files/other",
                              "sizeBytes": len(DATA), "mimeType": "video/mp4", "sha256Hash": "AAAA"}]})

    _offline(monkeypatch, handler)
    _due(conf)
    monkeypatch.setenv("GEMINI_API_KEY", "rotated")
    cleanup.recover_one(conf)
    assert not calls
    monkeypatch.setenv("GEMINI_API_KEY", CREDS["api_key"])
    _due(conf)
    cleanup.recover_one(conf)
    assert calls == ["GET"] and _due(conf).state == "retry"


@pytest.mark.parametrize("provider", ["openai_agents", "claude_managed"])
def test_managed_inputs_live_until_delivery(fixture, monkeypatch, provider):
    conf, job_id = fixture
    with cleanup.tracking(conf, job_id, provider, CREDS):
        _, ticket = cleanup.begin("script.py", SHA, len(DATA), "text/plain")
        cleanup.recorded(ticket, "file_own")
    monkeypatch.setattr(cleanup, "resolve", lambda *args: (provider, "environment", CREDS))
    calls = []

    def handler(req):
        calls.append((req.method, req.url.path))
        return httpx.Response(200, json={})

    _offline(monkeypatch, handler)
    _due(conf)
    assert not cleanup.recover_one(conf)
    with db(conf, write=True) as session:
        session.get(Job, job_id).status = "awaiting_review"
    _due(conf)
    assert cleanup.recover_one(conf)
    assert calls == [("DELETE", "/v1beta/files/file_own")]
    assert _due(conf).state == "deleted"


def test_cleanup_worker_claim_expires_and_active_owner_is_respected(fixture, monkeypatch):
    conf, job_id = fixture
    with cleanup.tracking(conf, job_id, "gemini", CREDS, "environment"):
        _, ticket = cleanup.begin("fixture", SHA, len(DATA), "video/mp4")
        cleanup.recorded(ticket, "files/own")
    _due(conf)
    with db(conf, write=True) as session:
        session.get(Job, job_id).lease_until = "2999-01-01"
    assert cleanup._claim(conf) is None
    with db(conf, write=True) as session:
        session.get(Job, job_id).lease_until = None
    _due(conf)
    lost_claim = cleanup._claim(conf)
    assert lost_claim and not cleanup._claim(conf)
    _due(conf)
    seen = []

    def handler(req):
        seen.append(req.method)
        return httpx.Response(200, json={})

    _offline(monkeypatch, handler)
    assert cleanup.recover_one(conf)
    assert _due(conf).state == "deleted" and seen == ["DELETE"]


@pytest.mark.parametrize("committed", [True, False])
def test_staging_crash_fences_late_adoption(fixture, monkeypatch, committed):
    conf, job_id = fixture
    provider = "openai_agents"
    with cleanup.tracking(conf, job_id, provider, CREDS, staging=True) as tickets:
        _, ticket = cleanup.begin("input.mp4", SHA, len(DATA), "video/mp4")
        cleanup.recorded(ticket, "file_upload")
    assert _due(conf).state == "staging"
    if committed:
        with db(conf, write=True) as session:
            cleanup.adopt(session, tickets, job_id)
        assert cleanup._claim(conf) is None
        assert _due(conf).state == "pending"
        return
    assert cleanup._claim(conf).state == "orphan"
    with pytest.raises(cleanup.Error) as exc, db(conf, write=True) as session:
        cleanup.adopt(session, tickets, job_id)
    assert exc.value.code == "LEASE_LOST"
    _due(conf)
    monkeypatch.setattr(cleanup, "resolve", lambda *args: (provider, "environment", CREDS))
    calls = []

    def handler(req):
        calls.append(req.method)
        return httpx.Response(200, json={})

    _offline(monkeypatch, handler)
    assert cleanup.recover_one(conf)
    assert calls == ["DELETE"] and _due(conf).state == "deleted"


@pytest.mark.parametrize("provider, cursor, page, size", [
    ("openai_agents", "after", {"last_id": "another", "has_more": True}, "bytes"),
    ("claude_managed", "page", {"next_page": "another"}, "size_bytes"),
])
def test_staging_lost_response_discovery(fixture, monkeypatch, provider, cursor, page, size):
    conf, job_id = fixture
    with cleanup.tracking(conf, job_id, provider, CREDS, staging=True):
        marker, _ = cleanup.begin("input.mp4", SHA, len(DATA), "video/mp4")
    monkeypatch.setattr(cleanup, "resolve", lambda *args: (provider, "environment", CREDS))
    deleted = []

    def handler(req):
        if req.method == "DELETE":
            deleted.append(req.url.path)
            return httpx.Response(200, json={})
        if cursor not in req.url.params:
            unrelated = {"filename": "input.mp4", "id": "another", size: len(DATA)}
            return httpx.Response(200, json={"data": [unrelated], **page})
        assert req.url.params[cursor] == "another"
        return httpx.Response(200, json={"data": [{"filename": marker, "id": "owned", size: len(DATA)}]})

    _offline(monkeypatch, handler)
    _due(conf)
    assert cleanup.recover_one(conf)
    assert _due(conf).cursor == "another" and not deleted
    assert cleanup.recover_one(conf)
    assert _due(conf).state == "deleted"
    assert len(deleted) == 1 and deleted[0].endswith("/files/owned")
