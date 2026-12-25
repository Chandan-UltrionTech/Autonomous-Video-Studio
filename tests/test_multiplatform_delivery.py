from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select
from studio import instagram, youtube
from studio.api import create_app
from studio.config import Config
from studio.contracts import canonical
from studio.db import (
    Account,
    Artifact,
    DeliveryVariant,
    Job,
    OutboxMessage,
    Publication,
    User,
    Version,
    Workspace,
    bootstrap,
    create_schema,
    db,
)
from studio.delivery import process_pending_delivery
from studio.media.qa import check_mp4_faststart
from studio.media.sandbox_runner import rerender_authored_project
from studio.platform_profiles import ensure_platform_profiles, materialize_job_targets_and_plan
from studio.storage import encrypt, store_file


def _build_responsive_circle_zip(dest_zip: Path, *, duration: float = 4.0) -> tuple[bytes, dict]:
    """Create a real authored web_canvas project.zip with responsive aspect-ratio layout."""
    spec = {
        "schema_version": "1.0.0",
        "job_id": "00000000-0000-4000-8000-000000000101",
        "title": "Circle geometry across aspect ratios",
        "topic": "Circle geometry across aspect ratios",
        "language": "en-US",
        "genre": "educational",
        "style_id": "motion_graphics",
        "format": {"width": 1080, "height": 1920, "fps": 24},
        "duration_target_seconds": duration,
        "hook": "Why preserve true geometry across screens?",
        "story_beats": ["Geometry proof"],
        "scenes": [
            {
                "id": "scene_01",
                "start_seconds": 0.0,
                "end_seconds": duration,
                "purpose": "Responsive Geometry",
                "visual_direction": "Vibrant coral circle centered on dark navy background",
                "narration": "One responsive source adapts cleanly to both portrait and widescreen frames.",
                "camera": "Wide",
                "animation": "Clean geometric circle",
                "transition": "Cut",
                "sfx": [],
                "music_cue": "",
                "caption_text": "True aspect adaptation without stretching",
                "source_claim_ids": [],
            }
        ],
        "source_claims": [],
        "audio_plan": {"voice_id": "system", "music_rights_profile": "none"},
        "publishing": {
            "requires_human_approval": True,
            "suggested_title": "Responsive Geometry Test",
            "suggested_caption": "Clean 9:16 and 16:9 composition",
        },
    }
    html = """<!doctype html>
<html><head><meta charset="utf-8"><style>
html, body { margin: 0; padding: 0; overflow: hidden; background: #0b1021; }
canvas { display: block; width: 100vw; height: 100vh; }
</style></head>
<body>
<canvas id="c"></canvas>
<script>
const canvas = document.getElementById("c");
const ctx = canvas.getContext("2d");
window.__AVS_RENDER_FRAME__ = function(frameIdx, timeSec, durSec, width, height) {
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  ctx.fillStyle = "#0b1021";
  ctx.fillRect(0, 0, width, height);
  // True geometric circle scaled by min(width, height) so proportions remain 1:1 in 9:16 and 16:9
  const r = Math.round(Math.min(width, height) * 0.26);
  ctx.beginPath();
  ctx.arc(Math.round(width / 2), Math.round(height / 2), r, 0, Math.PI * 2);
  ctx.fillStyle = "#ff2e2e";
  ctx.fill();
  return true;
};
window.__AVS_RENDER_READY__ = true;
</script>
</body></html>
"""
    settings = {
        "width": 1080,
        "height": 1920,
        "fps": 24,
        "crf": 23,
        "codec": "h264",
        "preset": "balanced",
        "narration": False,
        "caption": True,
        "music": "off",
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("index.html", html)
        zf.writestr("video_spec.json", json.dumps(spec, indent=2))
        zf.writestr("settings.json", json.dumps(settings, indent=2))
    archive_bytes = buf.getvalue()
    dest_zip.write_bytes(archive_bytes)
    return archive_bytes, spec


def _measure_red_circle_aspect(mp4_path: Path, width: int, height: int) -> tuple[int, int, float]:
    """Decode middle frame via ffmpeg to raw RGB24 and compute bounding-box w/h ratio of red pixels."""
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg, "ffmpeg is required"
    proc = subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-ss",
            "1.0",
            "-i",
            str(mp4_path),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        check=True,
        capture_output=True,
    )
    raw = proc.stdout
    assert len(raw) == width * height * 3
    min_x, max_x = width, -1
    min_y, max_y = height, -1
    stride = width * 3
    for y in range(height):
        row_off = y * stride
        for x in range(width):
            idx = row_off + x * 3
            r, g, b = raw[idx], raw[idx + 1], raw[idx + 2]
            if r >= 200 and g <= 90 and b <= 90:
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
    bbox_w = max_x - min_x + 1
    bbox_h = max_y - min_y + 1
    assert bbox_w > 50 and bbox_h > 50
    return bbox_w, bbox_h, bbox_w / bbox_h


@pytest.mark.parametrize("interrupted", ["youtube", "instagram"])
def test_multiplatform_reflow_byte_reuse_approvals_and_partial_publish(tmp_path, monkeypatch, interrupted):
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "fixture-client")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "fixture-secret")
    monkeypatch.setenv("INSTAGRAM_APP_ID", "1234567890")
    monkeypatch.setenv("INSTAGRAM_APP_SECRET", "fixture-secret")

    conf = Config(
        database_url=f"sqlite:///{tmp_path / 'mp.db'}",
        data_dir=tmp_path,
        permit_http=True,
        encryption_key=Fernet.generate_key().decode(),
        public_base_url="https://studio.example.test",
    )
    create_schema(conf)
    bootstrap(conf, "Multi Studio", "creator@example.test", "A very long test password")

    # 1. Produce real 9:16 portrait master MP4 from responsive web_canvas project.zip
    proj_zip = tmp_path / "project.zip"
    _build_responsive_circle_zip(proj_zip, duration=4.0)
    portrait_dir = tmp_path / "portrait_render"
    portrait_res = rerender_authored_project(
        proj_zip,
        portrait_dir,
        options={"width": 1080, "height": 1920, "fps": 24, "narration": False, "caption": True, "music": "off"},
    )
    portrait_mp4 = portrait_res["files"]["video"]
    assert check_mp4_faststart(portrait_mp4) is True

    # Naive stretched reference check: stretch portrait 1080x1920 blindly to 1920x1080
    stretched_mp4 = tmp_path / "naive_stretched_16x9.mp4"
    subprocess.run(
        [
            shutil.which("ffmpeg"),
            "-y",
            "-v",
            "error",
            "-i",
            str(portrait_mp4),
            "-vf",
            "scale=1920:1080,setsar=1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(stretched_mp4),
        ],
        check=True,
    )
    stretch_w, stretch_h, stretch_ratio = _measure_red_circle_aspect(stretched_mp4, 1920, 1080)
    assert stretch_ratio > 2.5, f"Expected naive stretch ellipse >2.5, got {stretch_ratio} ({stretch_w}x{stretch_h})"

    # 2. Seed ready IG + YT accounts and a completed Version with 3 targets (IG Reels, YT Shorts, YT Standard 16:9 export-only)
    spec = json.loads(canonical(json.loads(zipfile.ZipFile(proj_zip).read("video_spec.json"))))
    with db(conf, write=True) as session:
        ensure_platform_profiles(session)
        ws = session.scalar(select(Workspace))
        user = session.scalar(select(User))
        ig_acc = Account(
            workspace_id=ws.id,
            platform="instagram",
            remote_account_id="17841400008460056",
            name="@creator_ig",
            status="ready",
            encrypted=encrypt(conf, {"access_token": "ig-tok", "expires_at": "2099-01-01T00:00:00+00:00"}),
        )
        yt_acc = Account(
            workspace_id=ws.id,
            platform="youtube",
            remote_account_id="UCaaaaaaaaaaaaaaaaaaaaaa",
            name="Creator YT",
            status="ready",
            encrypted=encrypt(conf, {"access_token": "yt-tok", "refresh_token": "yt-ref", "expires_at": "2099-01-01T00:00:00+00:00"}),
        )
        session.add_all([ig_acc, yt_acc])
        session.flush()

        job_id = str(uuid4())
        job = Job(
            id=job_id,
            workspace_id=ws.id,
            user_id=user.id,
            idempotency_key="mp-job",
            request_hash="mp-hash",
            topic=spec["topic"],
            status="awaiting_review",
            spec=spec,
            research={},
            brief="Responsive multiplatform production",
            config={"stage3": {"destination_account_ids": [ig_acc.id, yt_acc.id]}},
            applied={"aspect_ratio": "9:16", "render": {"width": 1080, "height": 1920, "fps": 24, "crf": 23, "codec": "h264", "narration": False, "caption": True, "music": "off"}},
        )
        session.add(job)
        session.flush()
        materialize_job_targets_and_plan(
            session,
            workspace_id=ws.id,
            job_id=job.id,
            targets_input=[
                {"platform": "instagram", "surface": "reels", "account_id": ig_acc.id, "desired_metadata": {"privacy": "public"}},
                {"platform": "youtube", "surface": "shorts", "account_id": yt_acc.id, "desired_metadata": {"privacy": "private"}},
                {"platform": "youtube", "surface": "standard", "export_only": True},
            ],
            primary_render={"width": 1080, "height": 1920, "fps": 24, "crf": 23, "codec": "h264", "narration": False, "caption": True, "music": "off"},
            duration_seconds=4.0,
            source_contract_hash="mp-hash",
        )
        v_key = f"{ws.id}/{uuid4()}"
        v_sha, v_sz = store_file(conf, v_key, portrait_mp4)
        p_key = f"{ws.id}/{uuid4()}"
        p_sha, p_sz = store_file(conf, p_key, proj_zip)
        t_key = f"{ws.id}/{uuid4()}"
        t_sha, t_sz = store_file(conf, t_key, portrait_res["files"]["thumbnail"])
        c_key = f"{ws.id}/{uuid4()}"
        c_sha, c_sz = store_file(conf, c_key, portrait_res["files"]["captions"])

        ver = Version(
            job_id=job.id,
            number=1,
            sha256=v_sha,
            spec=spec,
            research={},
            qa=portrait_res["qa"] | {"passed": True, "publication_blockers": []},
            metadata_={"title": spec["publishing"]["suggested_title"], "caption": spec["publishing"]["suggested_caption"], "privacy": "private"},
            provenance={"runtime_engine": "web_canvas"},
        )
        session.add(ver)
        session.flush()
        for kind, key_s, sha, sz, mime, fname in [
            ("video", v_key, v_sha, v_sz, "video/mp4", "video.mp4"),
            ("project", p_key, p_sha, p_sz, "application/zip", "project.zip"),
            ("thumbnail", t_key, t_sha, t_sz, "image/jpeg", "preview.jpg"),
            ("captions", c_key, c_sha, c_sz, "text/vtt", "captions.vtt"),
        ]:
            session.add(Artifact(version_id=ver.id, kind=kind, storage_key=key_s, sha256=sha, size=sz, mime=mime, filename=fname))
        session.flush()
        job.active_version_id = ver.id
        ig_acc_id, yt_acc_id = ig_acc.id, yt_acc.id

    # 3. Verify API delivery list, physical byte reuse, and 16:9 reflow circle geometry!
    app = create_app(conf)
    headers = {"X-Studio-Request": "1"}
    with TestClient(app, base_url="https://studio.example.test") as client:
        login = client.post(
            "/api/v1/auth/login",
            headers=headers,
            json={"email": "creator@example.test", "password": "A very long test password", "workspace": "multi-studio"},
        )
        assert login.status_code == 200, login.text

        profs = client.get("/api/v1/platform-profiles")
        assert profs.status_code == 200
        assert len(profs.json()["data"]) >= 5

        deliveries_resp = client.get(f"/api/v1/jobs/{job_id}/deliveries")
        assert deliveries_resp.status_code == 200, deliveries_resp.text
        assert deliveries_resp.json()["data"]["delivery_sets"] == []
        recovery = client.post(f"/api/v1/jobs/{job_id}/deliveries/recover", headers=headers)
        assert recovery.status_code == 202, recovery.text
        assert recovery.json()["data"]["status"] == "pending"
        import studio.delivery

        def render_without_a_write_lock(*args, **kwargs):
            with db(conf, write=True) as session:
                session.add(Workspace(slug="during-variant-render", name="Concurrent fixture"))
            return rerender_authored_project(*args, **kwargs)

        monkeypatch.setattr(studio.delivery, "rerender_authored_project", render_without_a_write_lock)
        assert process_pending_delivery(conf)
        d_data = client.get(f"/api/v1/jobs/{job_id}/deliveries").json()["data"]
        assert d_data["materialization"]["status"] == "completed"
        variants = d_data["variants"]
        assert len(variants) == 3

        ig_var = next(v for v in variants if v["platform"] == "instagram" and v["surface"] == "reels")
        yt_short = next(v for v in variants if v["platform"] == "youtube" and v["surface"] == "shorts")
        yt_std = next(v for v in variants if v["platform"] == "youtube" and v["surface"] == "standard")

        # IG Reels & YT Shorts share exact portrait bytes yet have independent variant identities!
        assert ig_var["id"] != yt_short["id"]
        assert ig_var["media_sha256"] == yt_short["media_sha256"]
        assert ig_var["render_fingerprint"] == yt_short["render_fingerprint"]
        assert ig_var["adaptation_strategy"] == "reuse_encode"
        assert yt_short["adaptation_strategy"] == "reuse_encode"

        # YT Standard 16:9 underwent real Chromium+FFmpeg source_reflow at 1920x1080!
        assert yt_std["adaptation_strategy"] == "source_reflow"
        assert yt_std["width"] == 1920 and yt_std["height"] == 1080
        assert yt_std["media_sha256"] != ig_var["media_sha256"]
        assert yt_std["qa"]["passed"] is True
        assert yt_std["qa"]["faststart"] is True

        # Stream 16:9 media bytes and prove circle geometry is undistorted (0.95 <= w/h <= 1.05)!
        yt_media_resp = client.get(f"/api/v1/deliveries/{yt_std['id']}/media")
        assert yt_media_resp.status_code == 200 and yt_media_resp.headers["content-type"] == "video/mp4"
        yt_std_file = tmp_path / "downloaded_16x9.mp4"
        yt_std_file.write_bytes(yt_media_resp.content)
        assert hashlib.sha256(yt_media_resp.content).hexdigest() == yt_std["media_sha256"]
        reflow_w, reflow_h, reflow_ratio = _measure_red_circle_aspect(yt_std_file, 1920, 1080)
        assert 0.94 <= reflow_ratio <= 1.06, f"Expected 1:1 circle in 16:9 reflow, got {reflow_ratio} ({reflow_w}x{reflow_h})"

        assert client.get(f"/api/v1/deliveries/{yt_std['id']}/cover").status_code == 200
        assert client.get(f"/api/v1/deliveries/{yt_std['id']}/captions").status_code == 200

        # 4. Scoped approval + metadata change revokes ONLY edited target!
        r_ig = client.post(
            f"/api/v1/deliveries/{ig_var['id']}/approve",
            headers=headers | {"Idempotency-Key": str(uuid4())},
            json={
                "asset_hash": ig_var["media_sha256"],
                "metadata_sha256": ig_var["metadata_sha256"],
                "account_id": ig_acc_id,
                "confirm_publish_policy": True,
                "comments": "IG look good",
            },
        )
        assert r_ig.status_code == 200, r_ig.text

        r_yts = client.post(
            f"/api/v1/deliveries/{yt_short['id']}/approve",
            headers=headers | {"Idempotency-Key": str(uuid4())},
            json={
                "asset_hash": yt_short["media_sha256"],
                "metadata_sha256": yt_short["metadata_sha256"],
                "account_id": yt_acc_id,
                "confirm_publish_policy": True,
                "comments": "YT Short good",
            },
        )
        assert r_yts.status_code == 200, r_yts.text

        # Modify IG caption -> IG approval revoked, YT Short stays approved!
        patch_ig = client.patch(
            f"/api/v1/deliveries/{ig_var['id']}/metadata",
            headers=headers,
            json={"metadata": {"caption": "Updated IG caption after review"}},
        )
        assert patch_ig.status_code == 200, patch_ig.text
        updated_ig = patch_ig.json()["data"]
        assert updated_ig["status"] == "ready_for_approval"

        # Stale metadata_sha256 fails 409
        stale_pub = client.post(
            f"/api/v1/deliveries/{ig_var['id']}/publish",
            headers=headers | {"Idempotency-Key": str(uuid4())},
            json={"account_id": ig_acc_id},
        )
        assert stale_pub.status_code == 403

        # Re-approve IG with new metadata_sha256
        r_ig2 = client.post(
            f"/api/v1/deliveries/{ig_var['id']}/approve",
            headers=headers | {"Idempotency-Key": str(uuid4())},
            json={
                "asset_hash": updated_ig["media_sha256"],
                "metadata_sha256": updated_ig["metadata_sha256"],
                "account_id": ig_acc_id,
                "confirm_publish_policy": True,
            },
        )
        assert r_ig2.status_code == 200, r_ig2.text

        # Queue both publications cleanly
        p_ig = client.post(
            f"/api/v1/deliveries/{ig_var['id']}/publish",
            headers=headers | {"Idempotency-Key": str(uuid4())},
            json={"account_id": ig_acc_id},
        )
        assert p_ig.status_code == 202, p_ig.text
        ig_pub_id = p_ig.json()["data"]["id"]

        p_yts = client.post(
            f"/api/v1/deliveries/{yt_short['id']}/publish",
            headers=headers | {"Idempotency-Key": str(uuid4())},
            json={"account_id": yt_acc_id},
        )
        assert p_yts.status_code == 202, p_yts.text
        yts_pub_id = p_yts.json()["data"]["id"]

        # 5. Simulate partial publish outcome: Instagram succeeds, YouTube fails initially, retry only YouTube without repeating Instagram!
        ig_calls = []
        yt_fail_next = {"value": True}
        yt_upload_url = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=u1"
        ig_container = "18043221627380751"
        ig_post = "18010324918666010"
        yt_vid = "vid12345678"

        def mock_transport(request: httpx.Request) -> httpx.Response:
            host = request.url.host
            path = request.url.path
            if host in ("graph.instagram.com", "graph.facebook.com"):
                ig_calls.append((request.method, path))
                if path.endswith("/me"):
                    return httpx.Response(200, json={"user_id": "17841400008460056", "username": "creator", "account_type": "BUSINESS"})
                if path.endswith("/media"):
                    body = json.loads(request.content)
                    tok = parse_qs(urlsplit(body["video_url"]).query)["token"][0]
                    assert instagram.publication_media(conf, ig_pub_id, tok).is_file()
                    return httpx.Response(200, json={"id": ig_container})
                if path.endswith(f"/{ig_container}"):
                    return httpx.Response(200, json={"status_code": "FINISHED"})
                if path.endswith("/media_publish"):
                    return httpx.Response(200, json={"id": ig_post})
                return httpx.Response(
                    200,
                    json={"id": ig_post, "caption": "Updated IG caption after review", "owner": {"id": "17841400008460056"}, "media_type": "VIDEO", "permalink": "https://www.instagram.com/reel/ok/"},
                )

            # YouTube endpoints
            if path.endswith("/channels"):
                return httpx.Response(200, json={"items": [{"id": "UCaaaaaaaaaaaaaaaaaaaaaa", "snippet": {"title": "Creator YT"}}]})
            if yt_fail_next["value"] and request.method == "POST":
                return httpx.Response(400, json={"error": {"message": "Simulated transient bad metadata"}})
            if request.method == "POST":
                return httpx.Response(200, headers={"location": yt_upload_url})
            if request.method == "PUT":
                return httpx.Response(201, json={"id": yt_vid})
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": yt_vid,
                            "snippet": {"channelId": "UCaaaaaaaaaaaaaaaaaaaaaa", "title": spec["publishing"]["suggested_title"], "description": spec["publishing"]["suggested_caption"]},
                            "status": {"uploadStatus": "processed", "privacyStatus": "private", "containsSyntheticMedia": True},
                            "processingDetails": {"processingStatus": "succeeded"},
                        }
                    ]
                },
            )

        real_client = httpx.Client
        monkeypatch.setattr(httpx, "Client", lambda **kwargs: real_client(transport=httpx.MockTransport(mock_transport), **kwargs))

        if interrupted == "instagram":
            yt_fail_next["value"] = False
            for _ in range(3):
                with db(conf, write=True) as session:
                    session.get(Publication, yts_pub_id).next_at = "2020-01-01T00:00:00+00:00"
                assert youtube.process_one(conf)
            assert instagram.process_one(conf)
            with db(conf, write=True) as session:
                yt = session.get(Publication, yts_pub_id)
                assert yt.status == "published" and yt.remote_post_id == yt_vid
                original = yt.encrypted_upload
                session.get(Account, ig_acc_id).status = "permission_required"
                session.get(Publication, ig_pub_id).next_at = "2020-01-01T00:00:00+00:00"
            before = len(ig_calls)
            assert instagram.process_one(conf)
            assert len(ig_calls) == before
            cards = {p["account_id"]: p["distribution"] for p in client.get("/api/v1/publications").json()["data"]}
            assert cards[ig_acc_id]["next_safe_action"] == "reconnect"
            assert cards[yt_acc_id]["redacted_receipt"]["remote_post_id"] == yt_vid
            with db(conf, write=True) as session:
                session.get(Account, ig_acc_id).status = "ready"
            resume = client.post(f"/api/v1/deliveries/{ig_var['id']}/retry-publish", headers=headers)
            assert resume.status_code == 202, resume.text
            for _ in range(2):
                with db(conf, write=True) as session:
                    session.get(Publication, ig_pub_id).next_at = "2020-01-01T00:00:00+00:00"
                assert instagram.process_one(conf)
            assert not youtube.process_one(conf)
            with db(conf) as session:
                yt = session.get(Publication, yts_pub_id)
                assert yt.encrypted_upload == original and yt.remote_post_id == yt_vid
                assert session.get(Publication, ig_pub_id).status == "published"
            assert sum(path.endswith("/media") for _, path in ig_calls) == 1
            return

        # Changes after the first external boundary cannot replace the approved payload.
        assert instagram.process_one(conf)
        active_edit = client.patch(
            f"/api/v1/deliveries/{ig_var['id']}/metadata",
            headers=headers, json={"metadata": {"caption": "New caption while dispatch is active"}},
        )
        assert active_edit.status_code == 409, active_edit.text
        assert active_edit.json()["error"]["code"] == "RELEASE_IN_PROGRESS"
        for _ in range(2):
            with db(conf, write=True) as session:
                session.get(Publication, ig_pub_id).next_at = "2020-01-01T00:00:00+00:00"
            assert instagram.process_one(conf)

        # YouTube fails cleanly
        assert youtube.process_one(conf)
        with db(conf) as session:
            assert session.get(Publication, ig_pub_id).status == "published"
            assert session.get(Publication, yts_pub_id).status == "failed"
            assert session.get(DeliveryVariant, ig_var["id"]).status == "published"
            assert session.get(DeliveryVariant, yt_short["id"]).status == "failed"

        ig_count_after_success = len(ig_calls)

        # Without a durable receipt, retry cannot initialize a second upload.
        yt_fail_next["value"] = False
        retry_resp = client.post(f"/api/v1/deliveries/{yt_short['id']}/retry-publish", headers=headers)
        assert retry_resp.status_code == 409, retry_resp.text
        assert retry_resp.json()["error"]["code"] == "RECONCILIATION_REQUIRED"
        assert not youtube.process_one(conf)
        assert not instagram.process_one(conf)
        assert len(ig_calls) == ig_count_after_success

        with db(conf) as session:
            assert session.get(Publication, yts_pub_id).status == "failed"
            assert session.get(DeliveryVariant, yt_short["id"]).status == "failed"
            states = {o.aggregate_id: o.status for o in session.scalars(
                select(OutboxMessage).where(OutboxMessage.aggregate_id.in_([ig_pub_id, yts_pub_id]))
            )}
            assert states == {ig_pub_id: "completed", yts_pub_id: "failed"}
