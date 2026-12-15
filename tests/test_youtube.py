import hashlib
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from backend.studio import youtube
from backend.studio.config import Config
from backend.studio.contracts import Error, ReleaseMetadata, digest
from backend.studio.db import (
    Account,
    Artifact,
    Job,
    OAuthState,
    Publication,
    Review,
    User,
    Version,
    Workspace,
    create_schema,
    db,
    now,
    uid,
)
from backend.studio.storage import artifact_path, encrypt

CHANNEL = "UCaaaaaaaaaaaaaaaaaaaaaa"
VIDEO_ID = "abcdefghijk"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=upload-123"
MEDIA = b"immutable approved test fixture"


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "fixture-client")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "fixture-secret")
    cfg = Config(
        data_dir=tmp_path,
        database_url="",
        encryption_key=Fernet.generate_key().decode(),
        public_base_url="https://studio.example.test",
    )
    create_schema(cfg)
    with db(cfg, write=True) as session:
        work = Workspace(slug="test", name="test")
        session.add(work)
        session.flush()
        actor = User(workspace_id=work.id, email="fixture@example.test", password_hash="fixture", roles=["admin"])
        session.add(actor)
        session.flush()
    return cfg, actor


@pytest.fixture
def outgoing(monkeypatch):
    real_client = httpx.Client

    def patch(handler):
        monkeypatch.setattr(
            httpx, "Client", lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs)
        )

    return patch


def _queued(context):
    cfg, actor = context
    body_hash = hashlib.sha256(MEDIA).hexdigest()
    stored_key = f"{uid()}/{uid()}"
    asset = artifact_path(cfg, stored_key)
    asset.parent.mkdir(parents=True)
    asset.write_bytes(MEDIA)
    with db(cfg, write=True) as session:
        account = Account(
            workspace_id=actor.workspace_id,
            platform="youtube",
            remote_account_id=CHANNEL,
            name="Test",
            status="ready",
            encrypted=encrypt(
                cfg,
                {
                    "access_token": "fixture-access",
                    "refresh_token": "fixture-refresh",
                    "expires_at": "2099-01-01T00:00:00+00:00",
                },
            ),
        )
        job = Job(
            workspace_id=actor.workspace_id,
            user_id=actor.id,
            idempotency_key="job",
            request_hash="job",
            status="approved",
            config={},
            applied={},
        )
        session.add_all((account, job))
        session.flush()
        version = Version(
            job_id=job.id,
            number=1,
            sha256=body_hash,
            spec={},
            research={},
            qa={"passed": True},
            metadata_={},
            provenance={},
        )
        session.add(version)
        session.flush()
        job.active_version_id = version.id
        approved = ReleaseMetadata(
            title="Approved title", caption="Approved description", account_ids=[account.id]
        ).binding()
        review = Review(
            job_id=job.id,
            version_id=version.id,
            workspace_id=actor.workspace_id,
            reviewer_id=actor.id,
            decision="approve",
            asset_hash=body_hash,
            metadata_hash=digest(approved),
            release=approved,
            comments="",
            idempotency_key="review",
            request_hash="review",
        )
        session.add_all(
            (
                review,
                Artifact(
                    version_id=version.id,
                    kind="video",
                    storage_key=stored_key,
                    sha256=body_hash,
                    size=len(MEDIA),
                    mime="video/mp4",
                    filename="video.mp4",
                ),
            )
        )
        session.flush()
        item = Publication(
            workspace_id=actor.workspace_id,
            job_id=job.id,
            version_id=version.id,
            review_id=review.id,
            account_id=account.id,
            user_id=actor.id,
            asset_hash=body_hash,
            metadata_hash=review.metadata_hash,
            idempotency_key="pub",
            request_hash="pub",
            status="queued",
        )
        session.add(item)
        session.flush()
    return item.id, asset


def test_oauth_consumes_hashed_state_and_requires_same_browser(context, outgoing):
    cfg, actor = context
    url = youtube.authorize(cfg, actor)
    query = parse_qs(urlsplit(url).query)
    state = query["state"][0]
    assert query["code_challenge_method"] == ["S256"]
    assert query["access_type"] == ["offline"]
    with db(cfg) as session:
        saved = session.scalar(select(OAuthState))
        assert saved.id != state
        assert state not in saved.encrypted
    with pytest.raises(Error):
        youtube.callback(cfg, state, "code", browser_state="other-browser")

    def respond(request):
        if request.url.host == "oauth2.googleapis.com":
            form = parse_qs(request.content.decode())
            assert form["grant_type"] == ["authorization_code"]
            assert len(form["code_verifier"][0]) >= 43
            return httpx.Response(
                200,
                json={
                    "access_token": "fixture-access",
                    "refresh_token": "fixture-refresh",
                    "expires_in": 3600,
                    "scope": "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly",
                },
            )
        assert request.url.path == "/youtube/v3/channels"
        assert request.url.params["mine"] == "true"
        return httpx.Response(200, json={"items": [{"id": CHANNEL, "snippet": {"title": "Test account"}}]})

    outgoing(respond)
    youtube.callback(cfg, state, "code", browser_state=state)
    with pytest.raises(Error):
        youtube.callback(cfg, state, "code", browser_state=state)
    with db(cfg) as session:
        account = session.scalar(select(Account))
        assert account.remote_account_id == CHANNEL
        assert "fixture-refresh" not in account.encrypted


def test_upload_persists_receipt_before_bytes_and_verifies_processing(context, outgoing):
    cfg, _ = context
    publication_id, _ = _queued(context)
    media_requests = []

    def respond(request):
        path = request.url.path
        if path.endswith("/channels"):
            return httpx.Response(200, json={"items": [{"id": CHANNEL, "snippet": {"title": "Fixture"}}]})
        if request.method == "POST":
            assert request.url.params["uploadType"] == "resumable"
            with db(cfg, write=True) as db_session:
                db_session.add(Workspace(slug="during-youtube-init", name="Concurrent fixture"))
            return httpx.Response(200, headers={"location": UPLOAD})
        if request.method == "PUT":
            content_range = request.headers["content-range"]
            if content_range.startswith("bytes */"):
                return httpx.Response(308, headers={"range": "bytes=0-9"})
            media_requests.append(request.content)
            with db(cfg, write=True) as db_session:
                db_session.add(Workspace(slug="during-youtube-chunk", name="Concurrent fixture"))
            assert request.content == MEDIA[10:]
            assert content_range == f"bytes 10-{len(MEDIA) - 1}/{len(MEDIA)}"
            return httpx.Response(201, json={"id": VIDEO_ID})
        assert request.url.params["id"] == VIDEO_ID
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": VIDEO_ID,
                        "snippet": {
                            "channelId": CHANNEL,
                            "title": "Approved title",
                            "description": "Approved description",
                        },
                        "status": {
                            "uploadStatus": "processed",
                            "privacyStatus": "private",
                            "containsSyntheticMedia": True,
                        },
                        "processingDetails": {"processingStatus": "succeeded"},
                    }
                ]
            },
        )

    outgoing(respond)
    assert youtube.process_one(cfg)
    with db(cfg) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "uploading"
        assert item.encrypted_upload and UPLOAD not in item.encrypted_upload
    assert media_requests == []
    assert youtube.process_one(cfg)
    with db(cfg, write=True) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "processing"
        assert item.remote_post_id == VIDEO_ID and item.remote_url is None
        item.next_at = now()
    assert youtube.process_one(cfg)
    with db(cfg) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "published"
        assert VIDEO_ID in item.remote_url
    assert len(media_requests) == 1
    assert not youtube.process_one(cfg)


def test_changed_bytes_prevent_any_provider_request(context, outgoing):
    cfg, _ = context
    publication_id, asset = _queued(context)
    asset.write_bytes(b"tampered")
    outgoing(lambda request: pytest.fail(f"Unapproved upload attempted {request.method}"))
    assert youtube.process_one(cfg)
    with db(cfg) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "failed"
        assert item.remote_post_id is None


def test_worker_recovers_final_upload_after_lost_response_without_resending(context, outgoing):
    cfg, _ = context
    publication_id, _ = _queued(context)
    calls = {"init": 0, "status": 0, "send": 0}

    def respond(request):
        if request.url.path.endswith("/channels"):
            return httpx.Response(200, json={"items": [{"id": CHANNEL, "snippet": {"title": "Fixture"}}]})
        if request.method == "POST":
            calls["init"] += 1
            return httpx.Response(200, headers={"location": UPLOAD})
        if request.headers["content-range"].startswith("bytes */"):
            calls["status"] += 1
            if calls["status"] > 1:
                return httpx.Response(201, json={"id": VIDEO_ID})
            return httpx.Response(308)
        calls["send"] += 1
        raise httpx.ReadTimeout("Response lost", request=request)

    outgoing(respond)
    assert youtube.process_one(cfg)
    assert youtube.process_one(cfg)
    with db(cfg, write=True) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "uploading"
        assert item.retries == 1
        item.next_at = now()
    assert youtube.process_one(cfg)
    with db(cfg) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "processing" and item.remote_post_id == VIDEO_ID
    assert calls == {"init": 1, "status": 2, "send": 1}


def test_restart_with_missing_initialization_receipt_never_creates_second_upload(context, outgoing):
    cfg, _ = context
    publication_id, _ = _queued(context)
    with db(cfg, write=True) as session:
        item = session.get(Publication, publication_id)
        item.lease_owner = uid()
        item.lease_until = "2000-01-01T00:00:00+00:00"
        item.status = "dispatching"
    outgoing(lambda request: pytest.fail(f"Unreconciled dispatch sent a new {request.method}"))
    assert youtube.process_one(cfg)
    with db(cfg) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "needs_reconciliation"
    assert not youtube.process_one(cfg)


def test_changed_approval_after_receipt_cannot_send_video_bytes(context, outgoing):
    cfg, _ = context
    publication_id, _ = _queued(context)

    def respond(request):
        if request.url.path.endswith("/channels"):
            return httpx.Response(200, json={"items": [{"id": CHANNEL, "snippet": {"title": "Fixture"}}]})
        assert request.method == "POST"
        return httpx.Response(200, headers={"location": UPLOAD})

    outgoing(respond)
    assert youtube.process_one(cfg)
    with db(cfg, write=True) as session:
        item = session.get(Publication, publication_id)
        review = session.get(Review, item.review_id)
        review.release = review.release | {"caption": "Altered after approval"}
    outgoing(lambda request: pytest.fail(f"Stale approval sent another {request.method}"))
    assert youtube.process_one(cfg)
    with db(cfg) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "failed"
        assert item.remote_post_id is None


def test_publisher_rejects_non_google_receipt(context, outgoing):
    cfg, _ = context
    publication_id, _ = _queued(context)

    def respond(request):
        if request.url.path.endswith("/channels"):
            return httpx.Response(200, json={"items": [{"id": CHANNEL, "snippet": {"title": "Fixture"}}]})
        assert request.url.host == "www.googleapis.com" and request.method == "POST"
        return httpx.Response(
            200, headers={"location": "https://evil.example/upload/youtube/v3/videos?upload_id=secret"}
        )

    outgoing(respond)
    assert youtube.process_one(cfg)
    with db(cfg) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "needs_reconciliation"
        assert item.encrypted_upload is None
        assert "evil.example" not in item.error

def test_youtube_validates_the_exact_bounded_chunk(tmp_path, monkeypatch):
    monkeypatch.setattr(youtube, "CHUNK_BYTES", 256 * 1024)
    original = bytes(range(256)) * 5000
    path = tmp_path / "approved.mp4"
    path.write_bytes(original)
    expected = hashlib.sha256(original).hexdigest()
    offset = 400_000
    assert youtube._verified_chunk(path, expected, offset, len(original)) == original[offset:offset + youtube.CHUNK_BYTES]
    path.write_bytes(b"x" + original[1:])
    with pytest.raises(Error) as stale:
        youtube._verified_chunk(path, expected, offset, len(original))
    assert stale.value.code == "APPROVAL_STALE"
