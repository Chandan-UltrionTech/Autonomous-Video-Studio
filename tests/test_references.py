import base64
import hashlib
import json
import os
import subprocess
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin
from studio import reference_media, reference_routes, story
from studio.agents.services.reference_resolver import resolve_reference_bundle
from studio.api import create_app
from studio.config import Config
from studio.contracts import Error
from studio.db import Job, bootstrap, create_schema, db
from studio.media.inspect_reference_image import normalize
from studio.providers import research as research_provider
from studio.storage import artifact_path, store_file


def test_immutable_storage_checks_pinned_bytes_before_promotion(tmp_path):
    config = Config(data_dir=tmp_path)
    source = tmp_path / "asset.png"
    source.write_bytes(b"changed bytes")
    key = f"{uuid4()}/{uuid4()}"
    destination = artifact_path(config, key)
    with pytest.raises(Error) as captured:
        store_file(config, key, source, expected_sha256=hashlib.sha256(b"approved data").hexdigest())
    assert captured.value.code == "ARTIFACT_INVALID"
    assert list(destination.parent.iterdir()) == []


@pytest.mark.parametrize("runtime", ["fixture", "docker"])
def test_image_upload_normalization_preview_and_tenant_checks(tmp_path, monkeypatch, runtime):
    if runtime == "docker":
        if os.getenv("AVS_TEST_REFERENCE_CONTAINER") != "1":
            pytest.skip("Set AVS_TEST_REFERENCE_CONTAINER=1 and configure the approved sandbox image.")
        assert reference_routes.python_sandbox_ready(), "The configured isolated reference image must be available."
    config = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(config)
    credentials = {"email": "operator@example.test", "password": "A dedicated test password"}
    for name in ("Studio One", "Studio Two"):
        bootstrap(config, name, credentials["email"], credentials["password"])
    headers = {"X-Studio-Request": "1", "Idempotency-Key": "new-project"}
    raw = {**headers, "Content-Type": "application/octet-stream", "X-Studio-Reference-Label": "Yellow%20palette"}

    def run_trusted_fixture(project, script, arguments, outputs, **kwargs):
        assert script.is_relative_to(project)
        assert arguments == ["upload.bin", "/job/output/reference.png", "/job/output/facts.json"]
        try:
            normalize(project / "upload.bin", outputs["reference.png"], outputs["facts.json"])
        except (OSError, ValueError) as error:
            raise Error("SOURCE_UNVERIFIED", "Fixture decoder rejected the image.", 422) from error

    if runtime == "fixture":
        monkeypatch.setattr(reference_media, "run_project_python", run_trusted_fixture)
        monkeypatch.setattr(reference_routes, "python_sandbox_ready", lambda: False)
    app = create_app(config)
    with TestClient(app) as first, TestClient(app) as other:
        for client, workspace in ((first, "studio-one"), (other, "studio-two")):
            assert client.post(
                "/api/v1/auth/login", headers=headers, json=credentials | {"workspace": workspace}
            ).is_success
        project = first.post("/api/v1/projects", headers=headers, json={"name": "Color references"}).json()["data"]
        path = f"/api/v1/projects/{project['id']}/media"
        upload = path + "?role=brand&rights=inspiration_only"
        assert first.get(path).json()["data"] == {"assets": [], "upload_ready": runtime == "docker"}
        if runtime == "fixture":
            assert first.post(upload, content=b"bad", headers=raw).status_code == 503
            monkeypatch.setattr(reference_routes, "python_sandbox_ready", lambda: True)
        assert other.post(upload, content=b"bad", headers=raw).status_code == 404

        monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", Image.MAX_IMAGE_PIXELS)
        assert first.post(upload, content=b"<svg/>", headers=raw).status_code == 422
        monkeypatch.setattr(reference_routes, "MAX_UPLOAD", 8)
        assert first.post(upload, content=b"123456789", headers=raw).status_code == 413
        monkeypatch.setattr(reference_routes, "MAX_UPLOAD", reference_media.MAX_UPLOAD)
        assert (
            first.post(path + "?role=source&rights=inspiration_only", content=b"bytes", headers=raw).status_code == 422
        )

        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("Private metadata", "Never part of the normalized reference")
        original = BytesIO()
        Image.new("RGBA", (60, 30), "#f2bf17").save(original, format="PNG", pnginfo=metadata)
        payload = original.getvalue()
        created = first.post(upload, content=payload, headers=raw)
        assert created.status_code == 201, created.text
        asset = created.json()["data"]
        draft_url = asset["url"] + "/speech-draft"
        assert first.post(draft_url, headers=headers).status_code == 422
        assert other.post(draft_url, headers=headers).status_code == 404
        assert asset["source_sha256"] == hashlib.sha256(payload).hexdigest()
        assert asset["details"] == {
            "width": 60,
            "height": 30,
            "original_format": "PNG",
            "palette_on_white": ["#f2bf17"],
        }
        assert first.post(upload, content=payload, headers=raw).json()["data"]["id"] == asset["id"]
        assert (
            first.post(upload.replace("inspiration_only", "authorized_reuse"), content=payload, headers=raw).status_code
            == 409
        )
        assert first.get(path).json()["data"]["assets"] == [asset]

        assert other.get(asset["url"]).status_code == 404
        assert other.get(path).status_code == 404
        preview = first.get(asset["url"])
        assert preview.headers["Content-Type"] == "image/png"
        assert preview.headers["Cache-Control"] == "private, no-store"
        assert hashlib.sha256(preview.content).hexdigest() == asset["sha256"]
        assert b"Private metadata" not in preview.content
        assert first.get(asset["url"], headers={"Range": "bytes=0-7"}).content == b"\x89PNG\r\n\x1a\n"
        assert len(list((Path(tmp_path) / "objects").glob("*/*"))) == 1
        queue = {"topic": "Art color", "project_id": project["id"], "reference_asset_ids": [asset["id"]]}
        queued = first.post("/api/v1/videos", json=queue, headers=headers)
        assert queued.status_code == 202, queued.text
        job_id = queued.json()["data"]["job_id"]
        job = first.get(f"/api/v1/videos/{job_id}").json()["data"]
        observations = job["applied"]["reference_observations"]
        assert observations == [
            {
                "asset_id": asset["id"],
                "role": "brand",
                "sha256": asset["sha256"],
                "mime": "image/png",
                "bytes": asset["bytes"],
                "rights": "inspiration_only",
                "observed": asset["details"],
                "use": "visual_inspiration",
            }
        ]
        another = first.post(
            "/api/v1/projects", headers=headers | {"Idempotency-Key": "different"}, json={"name": "Other project"}
        ).json()["data"]
        denied = first.post(
            "/api/v1/videos",
            json=queue | {"project_id": another["id"]},
            headers=headers | {"Idempotency-Key": str(uuid4())},
        )
        assert denied.status_code == 404
        interpretation_url = asset["url"] + "/interpretations"
        interpretation_input = {
            "expected_revision": 0,
            "note": "Turn the palette into a warm dusk.",
            "decision": "accepted",
        }
        assert other.post(interpretation_url, headers=headers, json=interpretation_input).status_code == 404
        assert first.post(interpretation_url, headers=headers, json=interpretation_input).status_code == 201
        assert first.post(interpretation_url, headers=headers, json=interpretation_input).status_code == 409
        second_job = first.post(
            "/api/v1/videos",
            json=queue,
            headers=headers | {"Idempotency-Key": str(uuid4())},
        ).json()["data"]["job_id"]
        snapshot = first.get(f"/api/v1/videos/{second_job}").json()["data"]["applied"]["reference_observations"][0]
        assert snapshot["interpretation"]["note"] == interpretation_input["note"]
        assert snapshot["observed"] == asset["details"]
        assert (
            first.post(
                interpretation_url,
                headers=headers,
                json={
                    "expected_revision": 1,
                    "note": "",
                    "decision": "rejected",
                },
            ).status_code
            == 201
        )
        assert len(first.get(interpretation_url).json()["data"]) == 2
        persisted = first.get(f"/api/v1/videos/{second_job}").json()["data"]["applied"]["reference_observations"][0]
        assert persisted == snapshot

        library = "/api/v1/production-library/assets"
        assert first.get(library).json()["data"]["items"] == []
        reusable = first.post(path + "?role=source&rights=authorized_reuse", content=payload, headers=raw).json()["data"]
        assert [item["id"] for item in first.get(library, params={"q": "Yellow"}).json()["data"]["items"]] == [reusable["id"]]
        assert other.get(library).json()["data"]["items"] == []
        reuse_url = f"{library}/{reusable['id']}/reuse"
        reuse = {"project_id": another["id"], "expected_sha256": reusable["sha256"], "confirm_reuse_rights": True}
        assert other.post(reuse_url, headers=headers, json=reuse).status_code == 404
        assert first.post(reuse_url, headers=headers, json=reuse | {"confirm_reuse_rights": False}).status_code == 422
        assert first.post(reuse_url, headers=headers, json=reuse | {"expected_sha256": "0" * 64}).status_code == 409
        original = next((Path(tmp_path) / "objects").glob(f"*/{reusable['id']}"))
        source_bytes = original.read_bytes()
        original.write_bytes(b"X" + source_bytes[1:])
        assert first.post(reuse_url, headers=headers, json=reuse).status_code == 409
        original.write_bytes(source_bytes)
        copied = first.post(reuse_url, headers=headers, json=reuse)
        assert copied.status_code == 201, copied.text
        reference = copied.json()["data"]
        assert reference["id"] != reusable["id"]
        assert reference["sha256"] == reusable["sha256"]
        assert reference["details"]["reused_from_asset_id"] == reusable["id"]
        assert first.post(reuse_url, headers=headers, json=reuse).json()["data"]["id"] == reference["id"]
        assert first.delete(reusable["url"], headers=headers).is_success
        assert first.get(reference["url"]).content == preview.content
        pin = {"name": "Lantern prop", "expected_sha256": reference["sha256"], "confirm_reuse_rights": True}
        url = f"{library}/{reference['id']}/versions"
        assert other.post(url, headers=headers, json=pin).status_code == 404
        saved = first.post(url, headers=headers, json=pin)
        assert saved.status_code == 201, saved.text
        v1 = saved.json()["data"]
        assert first.post(url, headers=headers, json=pin).json()["data"] == v1
        assert first.delete(reference["url"], headers=headers).status_code == 409
        changed = BytesIO()
        Image.new("RGB", (60, 30), "#e47d21").save(changed, format="PNG")
        second = first.post(path + "?role=source&rights=authorized_reuse",
                            content=changed.getvalue(), headers=raw).json()["data"]
        update = pin | {"parent_id": v1["id"], "expected_sha256": second["sha256"]}
        v2 = first.post(f"{library}/{second['id']}/versions", headers=headers, json=update).json()["data"]
        assert v2["number"] == 2 and v2["family_id"] == v1["family_id"]
        versions = first.get(library, params={"q": "Lantern prop"}).json()["data"]["items"]
        assert {item["version"]["number"] for item in versions} == {1, 2}
        assert first.get(reference["url"]).content == preview.content


@pytest.mark.parametrize("timed", [False, True])
def test_reference_observations_reach_the_creative_request(monkeypatch, timed):
    request = {
        "genre": "educational",
        "style_id": "doodle",
        "language": "en",
        "target_duration_seconds": 8,
        "audience": "General audience",
        "brief": "",
        "generation": {"max_iterations": 1},
        "stage1": {"model": "fixture-model"},
    }
    observation = {
        "asset_id": "ref",
        "role": "brand",
        "use": "visual_inspiration",
        "observed": {"palette_on_white": ["#f2bf17"], "width": 60, "height": 30, "original_format": "PNG"},
    }
    job = SimpleNamespace(
        config=request,
        applied={
            "render": {"width": 720, "height": 1280, "fps": 24},
            "max_output_tokens": 6000,
            "reference_observations": [observation],
        },
        id="fixture",
        topic="Color theory",
        research={"sources": []},
        revision=None,
    )
    if timed:
        observation["observed"] = {"duration_seconds": 4, "visual_change_seconds": [2.0]}
        observation["interpretation"] = {"note": "Pause at the midpoint.", "revision": 1, "decision": "accepted"}
        job.applied["creative_plan"] = {
            "decision": "regenerate",
            "reference_assignments": [
                {"scene_id": "intro", "asset_ids": ["ref"]},
            ],
        }
        job.spec = {"scenes": [{"id": "intro", "start_seconds": 0, "end_seconds": 8}]}
    monkeypatch.setattr(story, "research_model", lambda *_: "fixture-model")
    monkeypatch.setattr(story, "rate", lambda *_: (1.0, 1.0))

    def inspect_prompt(provider, credentials, model, prompt, schema, settings):
        guidance, studio_data = prompt.split("\nSTUDIO DATA\n", 1)
        assert "Distinguish measured colors" in guidance
        data = json.loads(studio_data)
        if timed:
            assert data["scene_reference_observations"] == {"intro": [observation]}
            assert data["exact_scene_schedule"][0]["id"] == "intro"
            assert "timed_reference_observations" not in data
        else:
            assert data["image_reference_observations"] == [observation]
        raise RuntimeError("Captured the provider request.")

    monkeypatch.setattr(story, "generate_spec", inspect_prompt)
    with pytest.raises(RuntimeError, match="Captured the provider request"):
        story.prepare(job, "openai", {}, lambda *_: None)


@pytest.mark.parametrize(("kind", "extension"), [("video", "mp4"), ("audio", "wav"), ("audio", "mp3")])
def test_timed_reference_upload_with_real_container(tmp_path, monkeypatch, kind, extension):
    if os.getenv("AVS_TEST_REFERENCE_CONTAINER") != "1":
        pytest.skip("Set AVS_TEST_REFERENCE_CONTAINER=1 and configure the approved sandbox image.")
    assert reference_routes.python_sandbox_ready(), "The configured isolated reference image must be available."
    path = tmp_path / f"fixture.{extension}"
    args = (
        [
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=160x96:r=12:d=0.75[blue];color=c=yellow:s=160x96:r=12:d=1.25[yellow];"
            "[blue][yellow]concat=n=2:v=1:a=0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
        ]
        if (kind == "video")
        else [
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100",
            "-c:a",
            "pcm_s16le" if extension == "wav" else "libmp3lame",
        ]
    )
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *args, "-t", "2", str(path)], check=True, timeout=25)
    config = Config(data_dir=tmp_path / "studio", permit_http=True, database_url="")
    create_schema(config)
    account = {"email": "studio@example.test", "password": "dedicated-test-fixture"}
    workspace = bootstrap(config, "Media Studio", account["email"], account["password"])
    headers = {"X-Studio-Request": "1", "Idempotency-Key": "timed"}
    with TestClient(create_app(config)) as client:
        assert client.post("/api/v1/auth/login", headers=headers, json=account | {"workspace": workspace}).is_success
        project_id = client.post("/api/v1/projects", headers=headers, json={"name": "Clip references"}).json()["data"][
            "id"
        ]
        upload_headers = headers | {
            "Content-Type": "application/octet-stream",
            "X-Studio-Reference-Label": "Reference%20clip",
        }
        response = client.post(
            f"/api/v1/projects/{project_id}/media?kind={kind}&role=rhythm&rights=inspiration_only",
            headers=upload_headers,
            content=path.read_bytes(),
        )
        assert response.status_code == 201, response.text
        asset = response.json()["data"]
        details = asset["details"]
        assert details["duration_seconds"] == pytest.approx(2, abs=0.1)
        if kind == "video":
            assert (details["width"], details["height"], details["fps"]) == (160, 96, 12)
            assert details["has_audio"] is False
            assert details["visual_change_seconds"] == [0.75]
            assert details["representative_seconds"] == [0.4, 0.75, 1.0, 1.6]
            assert details["edit_observations"]["sampling_fps"] == 4
            assert details["edit_observations"]["estimated_cut_seconds"] == [0.75]
            assert details["edit_observations"]["interval_lengths_seconds"] == [0.75, 1.25]
        else:
            assert details["sample_rate"] == 24000
            assert details["original_format"] == extension.upper()
        preview = client.get(asset["url"])
        assert preview.headers["Content-Type"] == ("video/mp4" if kind == "video" else "audio/wav")
        assert hashlib.sha256(preview.content).hexdigest() == asset["sha256"]
        assert client.get(asset["url"], headers={"Range": "bytes=0-11"}).status_code == 206
        job = client.post(
            "/api/v1/videos",
            headers=headers,
            json={"topic": "Movement", "project_id": project_id, "reference_asset_ids": [asset["id"]]},
        )
        assert job.status_code == 202, job.text
        applied = client.get(f"/api/v1/videos/{job.json()['data']['job_id']}").json()["data"]["applied"]
        assert applied["reference_observations"][0]["observed"] == details
        if kind == "video":
            with db(config) as session:
                saved_job = session.get(Job, job.json()["data"]["job_id"])
            no_consent, omitted, _ = resolve_reference_bundle(
                config, job=saved_job, provider="openai", model="gpt-5.4-mini", vision_requested=True,
            )
            assert omitted == [] and no_consent.references[0].analysis_basis == "measured_metadata_only"
            bundle, images, delivery = resolve_reference_bundle(
                config, job=saved_job, provider="openai", model="gpt-5.4-mini", vision_requested=False, video_frames_requested=True,
            )
            assert bundle.references[0].analysis_basis == "sampled_video_frames"
            assert delivery[0]["sample_seconds"] == details["representative_seconds"]
            assert len(images) == 1 and images[0]["asset_id"] == asset["id"]
            with Image.open(BytesIO(base64.b64decode(images[0]["image_url"].split(",", 1)[1]))) as sheet:
                assert sheet.size == (960, 408)
                first = sheet.getpixel((160, 90))
                last = sheet.getpixel((160, 294))
                assert first[2] > 200 and first[0] < 30
                assert last[0] > 200 and last[2] < 30

            def inspect_request(request):
                parts = json.loads(request.content)["input"][0]["content"]
                assert parts[2]["image_url"] == images[0]["image_url"]
                assert f"{len(details['representative_seconds'])} timestamped frames" in parts[1]["text"]
                return httpx.Response(200, json={
                    "status": "completed", "model": "gpt-5.4-mini",
                    "output": [{"type": "message", "content": [{"type": "output_text", "text": '{"checked":true}'}]}],
                })

            monkeypatch.setattr(research_provider, "client", lambda *_: httpx.Client(
                base_url="https://api.openai.com/v1", transport=httpx.MockTransport(inspect_request),
            ))
            result = research_provider.generate_spec(
                "openai", {}, "gpt-5.4-mini", "Review the sample frames.",
                {"type": "object", "required": ["checked"], "properties": {"checked": {"type": "boolean"}}},
                {"vision_images": images},
            )
            assert result["spec"] == {"checked": True}
