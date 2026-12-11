from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from studio.api import create_app
from studio.config import Config
from studio.contracts import utcnow
from studio.db import Account, Artifact, Job, Review, User, Version, bootstrap, create_schema, db, passwords, uid
from studio.storage import store_file
from studio.worker import claim


def create_fixture(tmp_path):
    config = Config(database_url=f"sqlite:///{tmp_path / 'policy.db'}", data_dir=tmp_path, permit_http=True)
    create_schema(config)
    bootstrap(config, "Release Test", "reviewer@test.example", "Test release passphrase")
    return config


def sign_in(client, email="reviewer@test.example"):
    result = client.post(
        "/api/v1/auth/login",
        headers={"X-Studio-Request": "1"},
        json={
            "email": email,
            "password": "Test release passphrase",
            "workspace": "release-test",
        },
    )
    assert result.status_code == 200, result.text


def post(client, path, body=None, key=None):
    return client.post(
        "/api/v1/" + path, headers={"X-Studio-Request": "1", "Idempotency-Key": key or str(uuid4())}, json=body
    )


def isolated_review_fixture(config, client, tmp_path):
    job_id = post(client, "videos", {"topic": "Review isolation fixture"}).json()["data"]["job_id"]
    with db(config, write=True) as session:
        job = session.get(Job, job_id)
        account = Account(
            workspace_id=job.workspace_id,
            platform="youtube",
            remote_account_id="fixture-channel",
            name="Isolated fixture account",
            status="ready",
            encrypted="fixture-only",
        )
        viewer = User(
            workspace_id=job.workspace_id,
            email="viewer@test.example",
            roles=["viewer"],
            password_hash=passwords.hash("Test release passphrase"),
        )
        session.add_all([account, viewer])
        session.flush()
        source = tmp_path / "fixture-bytes"
        source.write_bytes(b"isolated approval fixture bytes; not a playable video")
        key = f"{job.workspace_id}/{uid()}"
        checksum, size = store_file(config, key, source)
        version = Version(
            job_id=job.id,
            number=1,
            sha256=checksum,
            spec={"scenes": [{"id": "scene-1"}]},
            research={},
            qa={"passed": True},
            metadata_={},
            provenance={},
        )
        session.add(version)
        session.flush()
        session.add(
            Artifact(
                version_id=version.id,
                kind="video",
                storage_key=key,
                sha256=checksum,
                size=size,
                mime="video/mp4",
                filename="video.mp4",
            )
        )
        job.active_version_id, job.status = version.id, "awaiting_review"
    return job_id, account.id, version.id, checksum


def test_exact_review_permission_metadata_and_revisions(tmp_path):
    config = create_fixture(tmp_path)
    app = create_app(config)
    with TestClient(app) as manager, TestClient(app) as viewer:
        sign_in(manager)
        job, account, version, checksum = isolated_review_fixture(config, manager, tmp_path)
        sign_in(viewer, "viewer@test.example")
        release = {"job_id": job, "account_id": account}
        review = {
            "decision": "approve",
            "asset_version_id": version,
            "artifact_sha256": checksum,
            "confirm_publish_policy": True,
            "metadata": {"title": "Fixture title", "privacy": "private", "account_ids": [account]},
        }
        assert post(manager, "publications", release).status_code == 403
        assert post(viewer, f"videos/{job}/reviews", review).status_code == 403
        assert post(manager, f"videos/{job}/reviews", review | {"artifact_sha256": "0" * 64}).status_code == 409
        approved = post(manager, f"videos/{job}/reviews", review)
        assert approved.status_code == 200, approved.text
        assert approved.json()["data"]["release"]["policy"] == "human-release-v1"
        mismatched_time = (utcnow() + timedelta(hours=1)).isoformat()
        assert post(manager, "publications", release | {"scheduled_at": mismatched_time}).status_code == 403
        key = str(uuid4())
        first = post(manager, "publications", release, key)
        assert first.status_code == 202, first.text
        assert post(manager, "publications", release, key).json()["data"]["id"] == first.json()["data"]["id"]
        assert post(manager, "publications", release).status_code == 409
        with db(config, write=True) as session:
            item = session.scalar(select(Review))
            assert item.revoked_at is None
        changed = review | {"metadata": review["metadata"] | {"title": "Changed release title"}}
        rereview = post(manager, f"videos/{job}/reviews", changed)
        assert rereview.status_code == 200, rereview.text
        assert rereview.json()["data"]["metadata_hash"] != approved.json()["data"]["metadata_hash"]
        ledger = manager.get("/api/v1/publications").json()["data"]
        assert ledger[0]["status"] == "canceled"
        revised = {name: review[name] for name in ("asset_version_id", "artifact_sha256")} | {
            "decision": "revision",
            "comments": "Clarify the first scene",
            "scene_ids": ["scene-1"],
        }
        assert post(manager, f"videos/{job}/reviews", revised).status_code == 200
        assert post(manager, "publications", release).status_code == 403
        current = manager.get(f"/api/v1/videos/{job}").json()["data"]
        assert current["status"] == "revision_requested"
        assert current["versions"][0]["sha256"] == checksum
        assert all(item["revoked_at"] for item in current["reviews"] if item["decision"] == "approve")


def test_expired_lease_is_reclaimed_with_same_remote_session(tmp_path):
    config = create_fixture(tmp_path)
    with TestClient(create_app(config)) as client:
        sign_in(client)
        identifier = post(client, "videos", {"topic": "Persistent queue"}).json()["data"]["job_id"]
    with db(config, write=True) as session:
        job = session.get(Job, identifier)
        job.status, job.remote_id, job.attempt_ref = "generating", "existing-session", uid()
        job.dispatch_attempted = True
    first, second = uid(), uid()
    assert claim(config, first) == identifier
    assert claim(config, second) is None
    with db(config, write=True) as session:
        job = session.get(Job, identifier)
        job.lease_until = (utcnow() - timedelta(seconds=1)).isoformat()
    assert claim(config, second) == identifier
    with db(config) as session:
        job = session.get(Job, identifier)
        assert job.remote_id == "existing-session" and job.dispatch_attempted
