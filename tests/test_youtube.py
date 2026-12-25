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


def _campaign_target(cfg, session, actor, job, version, account, stored_key):
    from PIL import Image

    from backend.studio.campaigns import (
        apply_import,
        create_campaign,
        load_seed,
        pin_job_to_idea_revision,
        preview_import,
    )
    from backend.studio.db import CampaignIdea, DeliverySet, DeliveryVariant, ProductionTarget
    from backend.studio.delivery import approve_delivery_variant, enqueue_variant_publish
    from backend.studio.platform_profiles import resolve_profile
    from backend.studio.release_reservations import reserve_release_slot

    ws = actor.workspace_id
    reviewer = User(workspace_id=ws, email="fixture-reviewer@example.test", password_hash="fixture", roles=["reviewer"])
    session.add(reviewer)
    session.flush()
    camp = create_campaign(session, ws, campaign_key="ultrion-tech-v1", name="Fixture", audience="Fixture",
                           brand_name="Ultrion Tech")
    seed = load_seed()
    apply_import(session, ws, camp, actor.id, seed, preview_import(session, ws, camp, seed)["preview_digest"])
    camp.approver_user_id = reviewer.id
    camp.allowed_account_ids = [account.id]
    idea = session.query(CampaignIdea).filter_by(campaign_id=camp.id, bank_id="L1").one()
    job.config = {"production_profile": {"kind": "long", "editorial_revision": idea.current_revision_id}}
    pin_job_to_idea_revision(session, ws, job.id, idea.current_revision_id)
    profile = resolve_profile(session, platform="youtube", surface="standard")
    target = ProductionTarget(workspace_id=ws, job_id=job.id, platform_profile_id=profile.id,
                              profile_snapshot_hash=profile.profile_hash, publish_account_id=account.id)
    group = DeliverySet(workspace_id=ws, job_id=job.id, source_version_id=version.id,
                        set_number=1, manifest_sha256=version.sha256)
    session.add_all([target, group])
    session.flush()
    key = f"{ws}/{uid()}"
    cover = artifact_path(cfg, key)
    cover.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1280, 720), "green").save(cover, "PNG")
    variant = DeliveryVariant(
        job_id=job.id, workspace_id=ws, account_id=account.id, delivery_set_id=group.id, target_id=target.id,
        source_version_id=version.id, media_sha256=version.sha256, platform="youtube", surface="standard",
        width=1280, height=720, fps=30, codec="h264", duration_ms=390000, storage_key=stored_key,
        metadata_sha256=digest({}), profile_snapshot_hash=profile.profile_hash, adaptation_strategy="copy",
        render_fingerprint=version.sha256, file_size=len(MEDIA), cover_storage_key=key,
        cover_sha256=hashlib.sha256(cover.read_bytes()).hexdigest(), qa_json={"passed": True},
    )
    session.add(variant)
    session.flush()
    slot = reserve_release_slot(session, workspace_id=ws, campaign_id=camp.id, account_id=account.id,
                                variant_id=variant.id, scheduled_at=now(), created_by=actor.id)
    meta = {"title": "Approved title", "caption": "Approved description", "privacy": "public",
            "scheduled_at": slot.scheduled_at_utc}
    approve_delivery_variant(session, cfg, variant=variant, actor=reviewer, asset_hash=version.sha256,
                             metadata=meta, metadata_sha256=None, account_id=account.id, cover_sha256=variant.cover_sha256,
                             confirm_publish_policy=True, comments="fixture", idempotency_key="approve-master")
    item, _ = enqueue_variant_publish(session, cfg, variant=variant, actor=actor, account_id=account.id,
                                      scheduled_at=slot.scheduled_at_utc, idempotency_key="release-master")
    return item.id


def _queued(context, *, campaign=False):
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
        if campaign:
            return _campaign_target(cfg, session, actor, job, version, account, stored_key), asset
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


@pytest.mark.parametrize("campaign,mismatch", [(False, False), (True, False), (True, True)])
def test_upload_persists_receipt_before_bytes_and_verifies_processing(context, outgoing, campaign, mismatch):
    from backend.studio.distribution import publication_projection

    cfg, _ = context
    media_requests, covers = [], []

    def respond(request):
        path = request.url.path
        if path.endswith("/channels"):
            return httpx.Response(200, json={"items": [{"id": CHANNEL, "snippet": {"title": "Fixture"}}]})
        if path.endswith("/thumbnails/set"):
            assert campaign and request.url.params["videoId"] == VIDEO_ID
            covers.append(request.content)
            if len(covers) == 1:
                raise httpx.ReadTimeout("fixture lost thumbnail response")
            return httpx.Response(200, json={"items": [{"default": {"url": "https://example.invalid/thumb"}}]})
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
                            "privacyStatus": "public" if campaign and not mismatch else "private",
                            "containsSyntheticMedia": True,
                        },
                        "processingDetails": {"processingStatus": "succeeded"},
                    }
                ]
            },
        )

    outgoing(respond)
    publication_id, _ = _queued(context, campaign=campaign)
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
    if mismatch:
        with db(cfg) as session:
            item = session.get(Publication, publication_id)
            card = publication_projection(session, cfg, item, session.get(Account, item.account_id))["distribution"]
            assert item.status == "needs_reconciliation" and item.remote_url is None
            assert card["overall_status"] == "visibility_mismatch" and card["observed_visibility"] == "private"
            assert not covers and len(media_requests) == 1 and UPLOAD not in str(card)
        return
    if campaign:
        from backend.studio.db import CampaignCreativeRelease
        from backend.studio.storage import decrypt

        with db(cfg, write=True) as session:
            item = session.get(Publication, publication_id)
            assert item.remote_post_id == VIDEO_ID and item.status == "processing"
            card = publication_projection(session, cfg, item, session.get(Account, item.account_id))["distribution"]
            assert card["thumbnail_status"] == "failed" and card["redacted_receipt"]["remote_post_id"] == VIDEO_ID
            assert session.query(CampaignCreativeRelease).count() == 0
            item.next_at = now()
        assert youtube.process_one(cfg)
        assert len(covers) == 2 and covers[0] == covers[1]
    with db(cfg) as session:
        item = session.get(Publication, publication_id)
        assert item.status == "published"
        if campaign:
            assert decrypt(cfg, item.encrypted_upload)["cover_applied"] == hashlib.sha256(covers[1]).hexdigest()
            assert session.query(CampaignCreativeRelease).one().creative_key == item.version_id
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


def test_thumbnail_replay_uses_existing_remote_id_only(tmp_path):
    from io import BytesIO

    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (320, 180), "white").save(buf, "PNG")
    payload = buf.getvalue()
    calls = []

    def send(request):
        calls.append(request.url.path)
        assert request.url.params["videoId"] == "abc12345678"
        assert request.content == payload
        if len(calls) == 1:
            raise httpx.ReadTimeout("lost receipt")
        return httpx.Response(200, json={"items": [{"default": {"url": "https://example.invalid/cover"}}]})

    with httpx.Client(transport=httpx.MockTransport(send)) as client:
        with pytest.raises(Error):
            youtube._set_cover(client, "dummy", "abc12345678", payload)
        youtube._set_cover(client, "dummy", "abc12345678", payload)
    assert calls == ["/upload/youtube/v3/thumbnails/set"] * 2


def test_revoked_campaign_account_never_dispatches(context, outgoing):
    from backend.studio.distribution import publication_projection

    cfg, _ = context
    calls = []
    outgoing(lambda request: calls.append(request))
    identifier, _ = _queued(context, campaign=True)
    with db(cfg, write=True) as session:
        item = session.get(Publication, identifier)
        session.get(Account, item.account_id).status = "permission_required"
    assert youtube.process_one(cfg)
    with db(cfg) as session:
        item = session.get(Publication, identifier)
        card = publication_projection(session, cfg, item, session.get(Account, item.account_id))["distribution"]
        assert card["next_safe_action"] == "reconnect"
        assert not calls and "fixture-access" not in str(card)


@pytest.mark.parametrize("failure", ["expired", "disconnected"])
def test_campaign_dual_worker_reconnect_without_duplicate(context, outgoing, monkeypatch, failure):
    """OFFLINE_VERIFIED. Shared approved S1 bytes, separate receipts, no external HTTP."""
    from backend.studio import instagram
    from backend.studio.campaigns import (
        apply_import,
        create_campaign,
        load_seed,
        pin_job_to_idea_revision,
        preview_import,
    )
    from backend.studio.db import (
        CampaignCreativeRelease,
        CampaignIdea,
        DeliverySet,
        DeliveryVariant,
        ProductionTarget,
    )
    from backend.studio.delivery import approve_delivery_variant, enqueue_variant_publish
    from backend.studio.distribution import publication_projection
    from backend.studio.platform_profiles import resolve_profile
    from backend.studio.publication_policy import retry_publication
    from backend.studio.release_reservations import reserve_release_slot

    cfg, actor = context
    ws = actor.workspace_id
    monkeypatch.setenv("INSTAGRAM_APP_ID", "1234567890")
    monkeypatch.setenv("INSTAGRAM_APP_SECRET", "fixture-only")
    remote, container, post = "17841400008460056", "18043221627380751", "18010324918666010"
    key, sha = f"{ws}/{uid()}", hashlib.sha256(MEDIA).hexdigest()
    path = artifact_path(cfg, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(MEDIA)
    ids = {}
    token = encrypt(cfg, {"access_token": "fixture", "refresh_token": "fixture",
                          "expires_at": "2099-01-01T00:00:00+00:00"})
    with db(cfg, write=True) as session:
        reviewer = User(workspace_id=ws, email="review@test.invalid", password_hash="fixture", roles=["reviewer"])
        accounts = [Account(workspace_id=ws, platform=p, remote_account_id=r, name=p, status="ready", encrypted=token)
                    for p, r in [("youtube", CHANNEL), ("instagram", remote)]]
        session.add_all([reviewer, *accounts])
        session.flush()
        campaign = create_campaign(session, ws, campaign_key="ultrion-tech-v1", name="Ultrion Tech",
                                   audience="Fixture", brand_name="Ultrion Tech")
        seed = load_seed()
        apply_import(session, ws, campaign, actor.id, seed, preview_import(session, ws, campaign, seed)["preview_digest"])
        campaign.approver_user_id = reviewer.id
        campaign.allowed_account_ids = [a.id for a in accounts]
        idea = session.query(CampaignIdea).filter_by(campaign_id=campaign.id, bank_id="S1").one()
        job = Job(workspace_id=ws, user_id=actor.id, idempotency_key="dual", request_hash=sha, status="approved",
                  config={"production_profile": {"kind": "short", "editorial_revision": idea.current_revision_id}},
                  applied={})
        session.add(job)
        session.flush()
        pin_job_to_idea_revision(session, ws, job.id, idea.current_revision_id)
        version = Version(job_id=job.id, number=1, sha256=sha, spec={}, research={}, qa={"passed": True},
                          metadata_={}, provenance={})
        session.add(version)
        session.flush()
        job.active_version_id = version.id
        group = DeliverySet(workspace_id=ws, job_id=job.id, source_version_id=version.id, set_number=1, manifest_sha256=sha)
        session.add(group)
        session.flush()
        for account, surface in zip(accounts, ("shorts", "reels"), strict=True):
            profile = resolve_profile(session, platform=account.platform, surface=surface)
            target = ProductionTarget(workspace_id=ws, job_id=job.id, platform_profile_id=profile.id,
                                      profile_snapshot_hash=profile.profile_hash, publish_account_id=account.id)
            session.add(target)
            session.flush()
            variant = DeliveryVariant(
                job_id=job.id, workspace_id=ws, account_id=account.id, delivery_set_id=group.id, target_id=target.id,
                source_version_id=version.id, media_sha256=sha, platform=account.platform, surface=surface,
                width=1080, height=1920, fps=30, codec="h264", duration_ms=45000, storage_key=key,
                metadata_sha256=digest({}), profile_snapshot_hash=profile.profile_hash, adaptation_strategy="copy",
                render_fingerprint=sha, file_size=len(MEDIA), qa_json={"passed": True})
            session.add(variant)
            session.flush()
            slot = reserve_release_slot(session, workspace_id=ws, campaign_id=campaign.id, account_id=account.id,
                                        variant_id=variant.id, scheduled_at=now(), created_by=actor.id)
            meta = {"title": "Approved title", "caption": "Approved description", "privacy": "public",
                    "scheduled_at": slot.scheduled_at_utc}
            approve_delivery_variant(session, cfg, variant=variant, actor=reviewer, asset_hash=sha,
                                     metadata=meta, metadata_sha256=None, account_id=account.id,
                                     confirm_publish_policy=True, comments="fixture", idempotency_key="approve-"+surface)
            item, _ = enqueue_variant_publish(session, cfg, variant=variant, actor=actor, account_id=account.id,
                                              scheduled_at=slot.scheduled_at_utc, idempotency_key="release-"+surface)
            ids[account.platform] = item.id
        if failure == "expired":
            accounts[1].encrypted = encrypt(cfg, {"expires_at": "2000"})
        else:
            accounts[1].status, accounts[1].encrypted = "disconnected", ""

    sent = []

    def respond(request):
        path = request.url.path
        if path.endswith("/channels"):
            return httpx.Response(200, json={"items": [{"id": CHANNEL, "snippet": {"title": "Fixture"}}]})
        if path.endswith("/me"):
            return httpx.Response(200, json={"user_id": remote, "username": "test", "account_type": "BUSINESS"})
        if path.endswith("/media"):
            sent.append("container")
            return httpx.Response(200, json={"id": container})
        if path.endswith("/"+container):
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if path.endswith("/media_publish"):
            sent.append("reel")
            return httpx.Response(200, json={"id": post})
        if path.endswith("/"+post):
            return httpx.Response(200, json={"id": post, "caption": "Approved description", "owner": {"id": remote},
                                            "media_type": "VIDEO", "permalink": "https://www.instagram.com/reel/fixture/"})
        if request.method == "POST":
            sent.append("session")
            return httpx.Response(200, headers={"location": UPLOAD})
        if request.method == "PUT":
            if request.headers["content-range"].startswith("bytes */"):
                return httpx.Response(308)
            assert request.content == MEDIA
            sent.append("video")
            return httpx.Response(201, json={"id": VIDEO_ID})
        assert request.url.params["id"] == VIDEO_ID
        return httpx.Response(200, json={"items": [{"id": VIDEO_ID, "snippet": {
            "channelId": CHANNEL, "title": "Approved title", "description": "Approved description"},
            "status": {"uploadStatus": "processed", "privacyStatus": "public", "containsSyntheticMedia": True},
            "processingDetails": {"processingStatus": "succeeded"}}]})

    outgoing(respond)

    def drive(worker, platform):
        for _ in range(3):
            with db(cfg, write=True) as session:
                session.get(Publication, ids[platform]).next_at = now()
            assert worker.process_one(cfg)

    drive(youtube, "youtube")
    assert instagram.process_one(cfg)
    with db(cfg, write=True) as session:
        yt, ig = (session.get(Publication, ids[p]) for p in ("youtube", "instagram"))
        assert yt.status == "published" and yt.remote_post_id == VIDEO_ID
        account = session.get(Account, ig.account_id)
        assert publication_projection(session, cfg, ig, account)["distribution"]["overall_status"] == "blocked_auth"
        account.status, account.encrypted = "ready", token
        session.flush()
        retry_publication(session, cfg, ig, "instagram")
        with pytest.raises(Error, match="No safe retry"):
            retry_publication(session, cfg, yt, "youtube")
    assert not youtube.process_one(cfg)
    drive(instagram, "instagram")
    with db(cfg) as session:
        assert {row.remote_post_id for row in session.query(Publication) if row.status == "published"} == {VIDEO_ID, post}
        assert session.query(CampaignCreativeRelease).count() == 1
    assert sent == ["session", "video", "container", "reel"]
