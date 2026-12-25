import hashlib
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from backend.studio import instagram, youtube
from backend.studio.config import Config
from backend.studio.contracts import Error, ReleaseMetadata, digest
from backend.studio.db import (
    Account,
    Artifact,
    Job,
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

ACCOUNT = "17841400008460056"
CONTAINER = "18043221627380751"
POST = "18010324918666010"
REEL = "https://www.instagram.com/reel/verified-123/"
MEDIA = b"immutable approved test media"


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setenv("INSTAGRAM_APP_ID", "1234567890")
    monkeypatch.setenv("INSTAGRAM_APP_SECRET", "fixture-secret")
    cfg = Config(data_dir=tmp_path, database_url="", encryption_key=Fernet.generate_key().decode(),
                 public_base_url="https://studio.example.test")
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

    def install(handler):
        monkeypatch.setattr(httpx, "Client", lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))

    return install


def _queued(context, privacy="public"):
    cfg, actor = context
    body_hash = hashlib.sha256(MEDIA).hexdigest()
    stored_key = f"{uid()}/{uid()}"
    asset = artifact_path(cfg, stored_key)
    asset.parent.mkdir(parents=True)
    asset.write_bytes(MEDIA)
    with db(cfg, write=True) as session:
        account = Account(workspace_id=actor.workspace_id, platform="instagram", remote_account_id=ACCOUNT, name="Test", status="ready",
                          encrypted=encrypt(cfg, {"access_token": "fixture-instagram-access", "expires_at": "2099-01-01T00:00:00+00:00"}))
        job = Job(workspace_id=actor.workspace_id, user_id=actor.id, idempotency_key="job", request_hash="job", status="approved",
                  config={}, applied={})
        session.add_all((account, job))
        session.flush()
        version = Version(job_id=job.id, number=1, sha256=body_hash, spec={}, research={}, qa={"passed": True}, metadata_={}, provenance={})
        session.add(version)
        session.flush()
        job.active_version_id = version.id
        approved = ReleaseMetadata(title="Studio only", caption="Approved caption", privacy=privacy, account_ids=[account.id]).binding()
        review = Review(job_id=job.id, version_id=version.id, workspace_id=actor.workspace_id, reviewer_id=actor.id,
                        decision="approve", asset_hash=body_hash, metadata_hash=digest(approved), release=approved,
                        comments="", idempotency_key="review", request_hash="review")
        session.add_all((review, Artifact(version_id=version.id, kind="video", storage_key=stored_key, sha256=body_hash,
                                          size=len(MEDIA), mime="video/mp4", filename="video.mp4")))
        session.flush()
        item = Publication(workspace_id=actor.workspace_id, job_id=job.id, version_id=version.id,
                           review_id=review.id, account_id=account.id, user_id=actor.id, asset_hash=body_hash,
                           metadata_hash=review.metadata_hash, idempotency_key="pub", request_hash="pub", status="queued")
        session.add(item)
        session.flush()
    return item.id, asset


def _due(cfg, publication_id):
    with db(cfg, write=True) as session:
        session.get(Publication, publication_id).next_at = now()


def test_instagram_business_oauth_confirms_professional_channel(context, outgoing):
    cfg, actor = context
    url = instagram.authorize(cfg, actor)
    query = parse_qs(urlsplit(url).query)
    assert set(query["scope"][0].split(",")) == {"instagram_business_basic", "instagram_business_content_publish"}
    state = query["state"][0]
    with pytest.raises(Error):
        instagram.callback(cfg, state, "code", browser_state="wrong")

    def respond(request):
        if request.url.host == "api.instagram.com":
            return httpx.Response(200, json={"data": [{"user_id": "123456", "access_token": "short-token", "permissions": "instagram_business_basic,instagram_business_content_publish"}]})
        if request.url.path == "/access_token":
            assert request.url.params["grant_type"] == "ig_exchange_token"
            return httpx.Response(200, json={"access_token": "long-lived-test-token", "expires_in": 5_183_000})
        return httpx.Response(200, json={"user_id": ACCOUNT, "username": "test-creator", "account_type": "MEDIA_CREATOR"})

    outgoing(respond)
    instagram.callback(cfg, state, "code", browser_state=state)
    with pytest.raises(Error):
        instagram.callback(cfg, state, "code", browser_state=state)
    with db(cfg) as session:
        account = session.scalar(select(Account))
        assert account.remote_account_id == ACCOUNT
        assert "long-lived" not in account.encrypted


@pytest.mark.parametrize("disconnect", [False, True])
def test_approved_reel_uses_scoped_url_and_waits_for_verified_permalink(context, outgoing, disconnect):
    cfg, _ = context
    publication_id, asset = _queued(context)
    captured = {}
    if disconnect:
        from backend.studio.distribution import publication_projection
        from backend.studio.publication_policy import retry_publication

        with db(cfg, write=True) as session:
            account = session.get(Account, session.get(Publication, publication_id).account_id)
            saved = account.encrypted
            account.encrypted = encrypt(cfg, {"expires_at": "2000"})
        outgoing(lambda request: pytest.fail("Expired credentials must fail before transport"))
        assert instagram.process_one(cfg)
        with db(cfg, write=True) as session:
            item = session.get(Publication, publication_id)
            account = session.get(Account, item.account_id)
            assert publication_projection(session, cfg, item, account)["distribution"]["overall_status"] == "blocked_auth"
            account.status, account.encrypted = "ready", saved
            card = publication_projection(session, cfg, item, account)["distribution"]
            assert card["next_safe_action"] == "retry_preflight"
            assert retry_publication(session, cfg, item, "instagram").status == "queued"

    def respond(request):
        if request.url.path.endswith("/me"):
            return httpx.Response(200, json={"user_id": ACCOUNT, "username": "account", "account_type": "BUSINESS"})
        if request.url.path.endswith("/media"):
            import json
            body = json.loads(request.content)
            assert body["media_type"] == "REELS" and body["caption"] == "Approved caption"
            assert body["is_ai_generated"] is True
            assert "upload_type" not in body
            captured["token"] = parse_qs(urlsplit(body["video_url"]).query)["token"][0]
            assert instagram.publication_media(cfg, publication_id, captured["token"]) == asset
            return httpx.Response(200, json={"id": CONTAINER})
        if request.url.path.endswith(f"/{CONTAINER}"):
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if request.url.path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": POST})
        assert request.url.path.endswith(f"/{POST}")
        return httpx.Response(200, json={"id": POST, "caption": "Approved caption", "owner": {"id": ACCOUNT}, "media_type": "VIDEO", "permalink": REEL})

    outgoing(respond)
    assert not youtube.process_one(cfg)
    assert instagram.process_one(cfg)
    with db(cfg) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "uploading" and item.remote_post_id is None
        assert CONTAINER not in item.encrypted_upload
    _due(cfg, publication_id)
    assert instagram.process_one(cfg)
    with db(cfg) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "processing" and item.remote_post_id == POST and item.remote_url is None
    _due(cfg, publication_id)
    assert instagram.process_one(cfg)
    with db(cfg) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "published" and item.remote_url == REEL
    with pytest.raises(Error):
        instagram.publication_media(cfg, publication_id, captured["token"])


def test_private_instagram_metadata_fails_before_network(context, outgoing):
    cfg, _ = context
    publication_id, _ = _queued(context, "private")
    outgoing(lambda request: pytest.fail(f"An incompatible private Reel made a {request.method} request"))
    assert instagram.process_one(cfg)
    with db(cfg) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "failed"

def test_lost_instagram_publish_receipt_requires_channel_reconciliation(context, outgoing):
    from backend.studio.publication_policy import retry_publication

    cfg, _ = context
    publication_id, _ = _queued(context)
    publish_calls = []

    def respond(request):
        if request.url.path.endswith("/me"):
            return httpx.Response(200, json={"user_id": ACCOUNT, "username": "account", "account_type": "BUSINESS"})
        if request.url.path.endswith("/media"):
            return httpx.Response(200, json={"id": CONTAINER})
        if request.url.path.endswith(f"/{CONTAINER}"):
            return httpx.Response(200, json={"status_code": "FINISHED"})
        assert request.url.path.endswith("/media_publish")
        publish_calls.append(request)
        raise httpx.ReadTimeout("fixture response lost", request=request)

    outgoing(respond)
    assert instagram.process_one(cfg)
    _due(cfg, publication_id)
    assert instagram.process_one(cfg)
    with db(cfg, write=True) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "needs_reconciliation"
        with pytest.raises(Error) as rejected:
            retry_publication(session, cfg, item, "instagram")
        assert rejected.value.code == "RECONCILIATION_REQUIRED"
    assert not instagram.process_one(cfg)
    assert len(publish_calls) == 1


def test_long_master_rejected_at_instagram_dispatch(context, outgoing):
    cfg, _ = context
    publication_id, _ = _queued(context)
    with db(cfg, write=True) as session:
        item = session.get(Publication, publication_id)
        session.get(Job, item.job_id).config = {"production_profile": {"kind": "long"}, "target_duration_seconds": 390}
    outgoing(lambda request: pytest.fail("Long master reached Instagram transport"))
    assert instagram.process_one(cfg)
    with db(cfg) as session:
        assert session.get(Publication, publication_id).status == "failed"
