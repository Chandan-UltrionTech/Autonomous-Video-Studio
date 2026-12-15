"""Phase F tests: bidirectional partial-failure isolation, IG scoped media audit, variant approval binding."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select
from studio import instagram, youtube
from studio.api import create_app
from studio.config import Config
from studio.contracts import ReleaseMetadata, digest
from studio.db import (
    Account,
    Artifact,
    Audit,
    DeliverySet,
    DeliveryVariant,
    Job,
    Publication,
    User,
    Version,
    Workspace,
    bootstrap,
    create_schema,
    db,
)
from studio.delivery import approve_delivery_variant, enqueue_variant_publish
from studio.platform_profiles import (
    ensure_platform_profiles,
    materialize_job_targets_and_plan,
)
from studio.storage import encrypt, store_file


def _seed_dual_variant_env(tmp_path: Path, monkeypatch=None):
    if monkeypatch is not None:
        monkeypatch.setenv("INSTAGRAM_APP_ID", "1234567890")
        monkeypatch.setenv("INSTAGRAM_APP_SECRET", "fixture-secret")
        monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "fixture-client")
        monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "fixture-secret")
    conf = Config(
        database_url=f"sqlite:///{tmp_path / 'phase_f.db'}",
        data_dir=tmp_path,
        permit_http=True,
        encryption_key=Fernet.generate_key().decode(),
        environment_workspace="phase-f",
        public_base_url="https://studio.example.test",
    )
    create_schema(conf)
    slug = bootstrap(conf, "Phase F", "pub@phasef.test", "A very secure Phase F password 123")
    with db(conf, write=True) as session:
        ws = session.scalar(select(Workspace).where(Workspace.slug == slug))
        user = session.scalar(select(User).where(User.workspace_id == ws.id))

        mp4 = tmp_path / "approved.mp4"
        mp4.write_bytes(b"\x00\x00\x00\x20ftypmp42" + b"X" * 512)
        vkey = f"{ws.id}/{uuid4()}"
        vsha, vsz = store_file(conf, vkey, mp4)

        acc_ig = Account(
            workspace_id=ws.id,
            platform="instagram",
            remote_account_id="17841400001",
            name="IG Reels",
            status="ready",
            encrypted=encrypt(conf, {"access_token": "ig-tok", "expires_at": "2099-01-01T00:00:00+00:00"}),
        )
        acc_yt = Account(
            workspace_id=ws.id,
            platform="youtube",
            remote_account_id="UC" + "f" * 22,
            name="YT Shorts",
            status="ready",
            encrypted=encrypt(conf, {"access_token": "yt-tok", "refresh_token": "yt-ref", "expires_at": "2099-01-01T00:00:00+00:00"}),
        )
        session.add_all([acc_ig, acc_yt])
        session.flush()

        job = Job(
            workspace_id=ws.id,
            user_id=user.id,
            idempotency_key="job-f",
            request_hash="a" * 64,
            topic="Lighthouse Fog",
            status="awaiting_review",
            reserved=2.0,
            applied={"render": {"width": 1080, "height": 1920, "fps": 30}},
            spec={"publishing": {"suggested_title": "Lighthouse", "suggested_caption": "Coastal beacon"}},
            research={},
            brief="Brief",
            config={"entry_mode": "manual", "generation": {"max_cost": 2.0}, "stage3": {"destination_account_ids": [acc_ig.id, acc_yt.id]}},
        )
        session.add(job)
        session.flush()

        ver = Version(
            job_id=job.id,
            number=1,
            sha256=vsha,
            spec=job.spec,
            research={},
            qa={"passed": True},
            metadata_={"title": "Lighthouse", "caption": "Coastal beacon", "privacy": "private", "account_ids": [acc_ig.id, acc_yt.id]},
            provenance={},
        )
        session.add(ver)
        session.flush()
        session.add(Artifact(version_id=ver.id, kind="video", storage_key=vkey, sha256=vsha, size=vsz, mime="video/mp4", filename="video.mp4"))
        job.active_version_id = ver.id

        ensure_platform_profiles(session)
        resolved_targets, _ = materialize_job_targets_and_plan(
            session,
            workspace_id=ws.id,
            job_id=job.id,
            targets_input=[
                {"platform": "instagram", "surface": "reels", "account_id": acc_ig.id, "export_only": False},
                {"platform": "youtube", "surface": "shorts", "account_id": acc_yt.id, "export_only": False},
            ],
            primary_render={"width": 1080, "height": 1920, "fps": 30},
            duration_seconds=10.0,
            source_contract_hash="s" * 64,
        )
        t_ig, t_yt = resolved_targets

        dset = DeliverySet(workspace_id=ws.id, job_id=job.id, source_version_id=ver.id, set_number=1, manifest_sha256="m" * 64, manifest_json={}, status="ready_for_review")
        session.add(dset)
        session.flush()

        meta_base = ReleaseMetadata(title="Lighthouse", caption="Coastal beacon", privacy="public", account_ids=[]).binding()
        var_ig = DeliveryVariant(
            delivery_set_id=dset.id, workspace_id=ws.id, job_id=job.id, source_version_id=ver.id, target_id=t_ig.id,
            platform="instagram", surface="reels", account_id=acc_ig.id, profile_snapshot_hash="p" * 64,
            render_fingerprint="f" * 64, adaptation_strategy="reuse_encode", storage_key=vkey, media_sha256=vsha,
            file_size=vsz, width=1080, height=1920, fps=30, codec="h264", duration_ms=10000,
            qa_json={"passed": True, "publication_blockers": []}, metadata_json=meta_base, metadata_sha256=digest(meta_base),
            status="ready_for_review",
        )
        var_yt = DeliveryVariant(
            delivery_set_id=dset.id, workspace_id=ws.id, job_id=job.id, source_version_id=ver.id, target_id=t_yt.id,
            platform="youtube", surface="shorts", account_id=acc_yt.id, profile_snapshot_hash="p" * 64,
            render_fingerprint="f" * 64, adaptation_strategy="reuse_encode", storage_key=vkey, media_sha256=vsha,
            file_size=vsz, width=1080, height=1920, fps=30, codec="h264", duration_ms=10000,
            qa_json={"passed": True, "publication_blockers": []}, metadata_json=meta_base, metadata_sha256=digest(meta_base),
            status="ready_for_review",
        )
        session.add_all([var_ig, var_yt])
        session.flush()

        for v, acc in ((var_ig, acc_ig), (var_yt, acc_yt)):
            approve_delivery_variant(
                session, conf, variant=v, actor=user, asset_hash=vsha,
                metadata=None, metadata_sha256=v.metadata_sha256, account_id=acc.id,
                confirm_publish_policy=True, idempotency_key=f"app-{v.id}", comments="Approve",
            )
        p_ig, _ = enqueue_variant_publish(session, conf, variant=var_ig, actor=user, account_id=acc_ig.id, scheduled_at=None, idempotency_key="pub-ig-1")
        p_yt, _ = enqueue_variant_publish(session, conf, variant=var_yt, actor=user, account_id=acc_yt.id, scheduled_at=None, idempotency_key="pub-yt-1")
        return conf, slug, ws.id, user.id, p_ig.id, p_yt.id, mp4.read_bytes()


def _due(conf, pub_id: str) -> None:
    with db(conf, write=True) as s:
        p = s.get(Publication, pub_id)
        if p is not None:
            p.next_at = "2000-01-01T00:00:00+00:00"


def test_partial_failure_ig_succeeds_yt_fails_retries_only_yt(tmp_path, monkeypatch):
    conf, _, _, _, ig_id, yt_id, _ = _seed_dual_variant_env(tmp_path, monkeypatch)
    ig_calls, yt_calls = [], []

    def ig_handler(req: httpx.Request) -> httpx.Response:
        ig_calls.append((req.method, req.url.path))
        if req.url.path.endswith("/me"):
            return httpx.Response(200, json={"user_id": "17841400001", "username": "account", "account_type": "BUSINESS"})
        if req.url.path.endswith("/media"):
            return httpx.Response(200, json={"id": "cont_ig_ok"})
        if req.url.path.endswith("/cont_ig_ok") and "status_code" in req.url.params.get("fields", ""):
            return httpx.Response(200, json={"status_code": "FINISHED"})
        if req.url.path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "18010324918666010"})
        return httpx.Response(200, json={
            "id": "18010324918666010",
            "caption": "Coastal beacon",
            "owner": {"id": "17841400001"},
            "media_type": "VIDEO",
            "permalink": "https://www.instagram.com/reel/ok999/",
        })

    yt_fail_phase = {"fail": True}

    def yt_handler(req: httpx.Request) -> httpx.Response:
        yt_calls.append((req.method, req.url.path))
        if req.url.path.endswith("/channels"):
            return httpx.Response(200, json={"items": [{"id": "UC" + "f" * 22}]})
        if "/upload/youtube" in req.url.path and req.method == "POST":
            return httpx.Response(200, headers={"location": "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=u1"})
        if "upload_id=u1" in str(req.url) and req.headers.get("Content-Range", "").startswith("bytes */"):
            return httpx.Response(308)
        if yt_fail_phase["fail"] and "upload_id=u1" in str(req.url):
            return httpx.Response(400, json={"error": {"errors": [{"reason": "invalidTitle"}], "message": "Invalid title"}})
        if "upload_id=u1" in str(req.url):
            return httpx.Response(200, json={"id": "ytVideo0001"})
        return httpx.Response(200, json={"items": [{
            "id": "ytVideo0001",
            "snippet": {"channelId": "UC" + "f" * 22, "title": "Lighthouse", "description": "Coastal beacon"},
            "status": {"uploadStatus": "processed", "privacyStatus": "public", "selfDeclaredMadeForKids": False},
            "processingDetails": {"processingStatus": "succeeded"},
        }]})

    real_client = httpx.Client
    monkeypatch.setattr(instagram, "_client", lambda: real_client(transport=httpx.MockTransport(ig_handler)))
    monkeypatch.setattr(youtube, "_client", lambda: real_client(transport=httpx.MockTransport(yt_handler)))

    for _ in range(3):
        instagram.process_one(conf)
        _due(conf, ig_id)
    for _ in range(2):
        youtube.process_one(conf)
        _due(conf, yt_id)

    with db(conf) as s:
        assert s.get(Publication, ig_id).status == "published"
        assert s.get(Publication, yt_id).status == "failed"

    ig_count_before_retry = len(ig_calls)
    yt_fail_phase["fail"] = False
    from studio.publication_policy import retry_publication

    with db(conf, write=True) as s:
        p_yt = s.get(Publication, yt_id)
        retry_publication(s, conf, p_yt, "youtube")
        p_yt.next_at = "2000-01-01T00:00:00+00:00"

    assert instagram.process_one(conf) is False
    assert len(ig_calls) == ig_count_before_retry

    for _ in range(4):
        youtube.process_one(conf)
        _due(conf, yt_id)
    with db(conf) as s:
        assert s.get(Publication, ig_id).status == "published"
        assert s.get(Publication, yt_id).status == "published"
        assert len(yt_calls) > 0


def test_partial_failure_yt_succeeds_ig_fails_retries_only_ig(tmp_path, monkeypatch):
    conf, _, _, _, ig_id, yt_id, _ = _seed_dual_variant_env(tmp_path, monkeypatch)
    ig_calls, yt_calls = [], []
    ig_fail_phase = {"fail": True}

    def yt_handler(req: httpx.Request) -> httpx.Response:
        yt_calls.append((req.method, req.url.path))
        if req.url.path.endswith("/channels"):
            return httpx.Response(200, json={"items": [{"id": "UC" + "f" * 22}]})
        if "/upload/youtube" in req.url.path and req.method == "POST":
            return httpx.Response(200, headers={"location": "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=u2"})
        if "upload_id=u2" in str(req.url) and req.headers.get("Content-Range", "").startswith("bytes */"):
            return httpx.Response(308)
        if "upload_id=u2" in str(req.url):
            return httpx.Response(200, json={"id": "ytVideo0002"})
        return httpx.Response(200, json={"items": [{
            "id": "ytVideo0002",
            "snippet": {"channelId": "UC" + "f" * 22, "title": "Lighthouse", "description": "Coastal beacon"},
            "status": {"uploadStatus": "processed", "privacyStatus": "public", "selfDeclaredMadeForKids": False},
            "processingDetails": {"processingStatus": "succeeded"},
        }]})

    def ig_handler(req: httpx.Request) -> httpx.Response:
        ig_calls.append((req.method, req.url.path))
        if req.url.path.endswith("/me"):
            return httpx.Response(200, json={"user_id": "17841400001", "username": "account", "account_type": "BUSINESS"})
        if req.url.path.endswith("/media"):
            return httpx.Response(200, json={"id": "cont_ig_2"})
        if req.url.path.endswith("/cont_ig_2") and "status_code" in req.url.params.get("fields", ""):
            return httpx.Response(200, json={"status_code": "ERROR" if ig_fail_phase["fail"] else "FINISHED"})
        if req.url.path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "18010324918666022"})
        return httpx.Response(200, json={
            "id": "18010324918666022",
            "caption": "Coastal beacon",
            "owner": {"id": "17841400001"},
            "media_type": "VIDEO",
            "permalink": "https://www.instagram.com/reel/ok222/",
        })

    real_client = httpx.Client
    monkeypatch.setattr(instagram, "_client", lambda: real_client(transport=httpx.MockTransport(ig_handler)))
    monkeypatch.setattr(youtube, "_client", lambda: real_client(transport=httpx.MockTransport(yt_handler)))

    for _ in range(4):
        youtube.process_one(conf)
        _due(conf, yt_id)
    for _ in range(2):
        instagram.process_one(conf)
        _due(conf, ig_id)

    with db(conf) as s:
        assert s.get(Publication, yt_id).status == "published"
        assert s.get(Publication, ig_id).status == "failed"

    yt_count_before_retry = len(yt_calls)
    ig_fail_phase["fail"] = False
    from studio.publication_policy import retry_publication

    with db(conf, write=True) as s:
        p_ig = s.get(Publication, ig_id)
        retry_publication(s, conf, p_ig, "instagram")
        p_ig.next_at = "2000-01-01T00:00:00+00:00"

    assert youtube.process_one(conf) is False
    assert len(yt_calls) == yt_count_before_retry

    for _ in range(3):
        instagram.process_one(conf)
        _due(conf, ig_id)
    with db(conf) as s:
        assert s.get(Publication, yt_id).status == "published"
        assert s.get(Publication, ig_id).status == "published"


def test_instagram_scoped_media_endpoint_validates_expiry_and_logs_audit(tmp_path):
    conf, _, ws_id, _, ig_id, _, raw_mp4 = _seed_dual_variant_env(tmp_path)
    good_tok = token_urlsafe(24)
    with db(conf, write=True) as s:
        pub = s.get(Publication, ig_id)
        pub.status = "uploading"
        pub.encrypted_upload = encrypt(
            conf,
            {
                "media_token_hash": sha256(good_tok.encode()).hexdigest(),
                "media_token_expires_at": "2099-01-01T00:00:00+00:00",
            },
        )

    app = create_app(conf)
    with TestClient(app) as client:
        # Bad token -> 403
        assert client.get(f"/api/v1/publications/{ig_id}/media?token=wrong").status_code == 403
        # Valid scoped token -> 200 with exact approved bytes + audit log
        ok = client.get(f"/api/v1/publications/{ig_id}/media?token={good_tok}")
        assert ok.status_code == 200
        assert ok.content == raw_mp4

    with db(conf) as s:
        aud = s.scalar(
            select(Audit).where(
                Audit.workspace_id == ws_id,
                Audit.action == "publication_media.retrieved",
                Audit.subject == ig_id,
            )
        )
        assert aud is not None
        assert aud.details["platform"] == "instagram"

    # Expired token -> 403
    with db(conf, write=True) as s:
        pub = s.get(Publication, ig_id)
        pub.encrypted_upload = encrypt(
            conf,
            {
                "media_token_hash": sha256(good_tok.encode()).hexdigest(),
                "media_token_expires_at": "2020-01-01T00:00:00+00:00",
            },
        )
    with TestClient(app) as client:
        assert client.get(f"/api/v1/publications/{ig_id}/media?token={good_tok}").status_code == 403
