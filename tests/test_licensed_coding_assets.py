from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import pytest
from studio.agents.services.licensed_assets import licensed_coding_assets
from studio.agents.services.scene_scheduler import build_combined_scene_project_archive
from studio.contracts import Error
from studio.providers.production import _inputs
from studio.storage import artifact_path


def test_only_pinned_same_project_reuse_assets_reach_coding(tmp_path):
    identifier, workspace_id = str(uuid4()), str(uuid4())
    data = b"\x89PNG\r\n\x1a\nfixture"
    conf = SimpleNamespace(data_dir=tmp_path)
    path = artifact_path(conf, f"{workspace_id}/{identifier}")
    path.parent.mkdir(parents=True)
    path.write_bytes(data)
    asset = SimpleNamespace(project_id="project", mime="image/png", role="source", rights="authorized_reuse",
                            sha256=sha256(data).hexdigest(), size=len(data))
    observation = {"asset_id": identifier, "rights": asset.rights, "mime": asset.mime, "role": asset.role, "sha256": asset.sha256}
    job = SimpleNamespace(workspace_id=workspace_id, project_id="project", applied={"reference_observations": [observation]})
    session = SimpleNamespace(get=lambda *_: asset)
    assert not licensed_coding_assets(conf, session, job, scene_asset_ids=set())
    files = _inputs({"licensed_assets": licensed_coding_assets(conf, session, job, scene_asset_ids={identifier})})
    assert files[f"authorized_assets/{identifier}.png"] == data
    assert b"user_attestation" in files["authorized_asset_inventory.json"]
    asset.project_id = "different"
    with pytest.raises(Error) as error:
        licensed_coding_assets(conf, session, job)
    assert error.value.code == "REFERENCE_MEDIA_CHANGED"
    observation["rights"] = "inspiration_only"
    assert not licensed_coding_assets(conf, session, job)


def test_combined_preview_archive_keeps_scene_asset_provenance():
    image = b"\x89PNG\r\n\x1a\nfixture"
    asset = {
        "path": "assets/illustration.png", "sha256": sha256(image).hexdigest(), "kind": "image",
        "license": "CC0-1.0", "origin": "test fixture",
    }
    inputs = {
        "job_id": str(uuid4()), "attempt_id": str(uuid4()), "provider_id": "openai_agents",
        "provider_model_id": "gpt-6-sol", "remote_session_id": "fixture-session", "brief": "Fixture",
        "spec": {"scenes": [{"id": "intro", "start_seconds": 0, "end_seconds": 6}]},
        "render_options": {"width": 720, "height": 1280},
        "scene_sources": {"intro": {
            "src/scenes/scene.js": b"export function renderScene(ctx, t, dur, w, h) { ctx.fillRect(0, 0, w, h); }",
            "assets/illustration.png": image,
        }},
        "scene_assets": {"intro": [asset]},
    }
    archive, manifest = build_combined_scene_project_archive(**inputs)
    assert manifest["assets"] == [asset | {"path": "src/scenes/scene_01/assets/illustration.png"}]
    assert build_combined_scene_project_archive(**inputs)[0] == archive


def test_licensed_catalog_sourcing_exclusions_isolation_and_stage2_export(tmp_path, monkeypatch):
    import io
    import json
    import zipfile

    from fastapi.testclient import TestClient
    from PIL import Image
    from sqlalchemy import select
    from studio.api import create_app
    from studio.config import Config
    from studio.contracts import canonical
    from studio.db import Job, MediaAsset, bootstrap, create_schema, db
    from studio.licensed_catalog import validate_catalog_license
    from studio.media.sandbox_runner import dynamic_renderer_status, render_authored_project

    buf = io.BytesIO()
    Image.new("RGBA", (32, 32), (24, 92, 84, 255)).save(buf, format="PNG")
    png_bytes = buf.getvalue()
    png_sha = sha256(png_bytes).hexdigest()

    # 1. License exclusion checks
    for bad in ("CC-BY-NC-4.0", "CC-BY-ND-4.0", "All Rights Reserved", "unknown", ""):
        with pytest.raises(Error) as exc:
            validate_catalog_license(bad)
        assert exc.value.code == "LICENSE_EXCLUDED"
    ok_lic = validate_catalog_license("CC-BY-4.0")
    assert ok_lic["license"] == "CC-BY-4.0"
    assert "commercial" in ok_lic["allowed_uses"]

    conf = Config(data_dir=tmp_path, database_url="", permit_http=True)
    create_schema(conf)
    bootstrap(conf, "Catalog WS", "cat@example.test", "CatalogPassphrase123!")
    bootstrap(conf, "Other WS", "other@example.test", "CatalogPassphrase123!")

    # Mock catalog network + sandbox image inspector (works even if Docker daemon isn't running)
    monkeypatch.setattr("studio.licensed_catalog.python_sandbox_ready", lambda: True)
    monkeypatch.setattr("studio.reference_routes.python_sandbox_ready", lambda: True)

    def fake_catalog_json(url, params):
        payload = {
            "results": [
                {
                    "id": "11111111-1111-4111-8111-111111111111",
                    "title": "Sun Diagram",
                    "foreign_landing_url": "https://commons.wikimedia.org/wiki/File:Sun.png",
                    "url": "https://upload.wikimedia.org/wikipedia/commons/sun.png",
                    "license": "by",
                    "license_version": "4.0",
                    "attribution": "Solar Observatory",
                },
                {
                    "id": "22222222-2222-4222-8222-222222222222",
                    "title": "Restricted Photo",
                    "foreign_landing_url": "https://commons.wikimedia.org/wiki/File:Restricted.png",
                    "url": "https://upload.wikimedia.org/wikipedia/commons/restricted.png",
                    "license": "by-nc",
                    "license_version": "4.0",
                    "attribution": "NonCommercial Author",
                },
                {
                    "id": "33333333-3333-4333-8333-333333333333",
                    "title": "NoDeriv Photo",
                    "foreign_landing_url": "https://commons.wikimedia.org/wiki/File:NoDeriv.png",
                    "url": "https://upload.wikimedia.org/wikipedia/commons/noderiv.png",
                    "license": "by-nd",
                    "license_version": "4.0",
                    "attribution": "NoDeriv Author",
                },
            ]
        }

        return next((item for item in payload["results"] if url.endswith("/" + item["id"] + "/")), payload)

    def fake_catalog_bytes(url, max_bytes):
        return png_bytes

    def fake_inspect(stage_dir, source):
        from studio.reference_media import ImageFacts

        out = stage_dir / "reference.png"
        out.write_bytes(source.read_bytes())
        return out, ImageFacts(width=32, height=32, original_format="PNG", palette_on_white=["#185c54"])

    monkeypatch.setattr("studio.licensed_catalog._fetch_catalog_json", fake_catalog_json)
    monkeypatch.setattr("studio.licensed_catalog._fetch_catalog_bytes", fake_catalog_bytes)
    monkeypatch.setattr("studio.licensed_catalog.inspect_image", fake_inspect)

    headers = {"X-Studio-Request": "1"}
    app = create_app(conf)
    with TestClient(app) as client, TestClient(app) as other:
        assert client.post("/api/v1/auth/login", headers=headers, json={
            "workspace": "catalog-ws", "email": "cat@example.test", "password": "CatalogPassphrase123!",
        }).status_code == 200
        assert other.post("/api/v1/auth/login", headers=headers, json={
            "workspace": "other-ws", "email": "other@example.test", "password": "CatalogPassphrase123!",
        }).status_code == 200

        proj = client.post("/api/v1/projects", headers=headers | {"Idempotency-Key": "p1"}, json={"name": "Catalog Proj"}).json()["data"]

        # Cross-workspace isolation on search & acquire
        assert other.post(f"/api/v1/projects/{proj['id']}/media/catalog/search", headers=headers, json={
            "catalog_id": "openverse", "query": "sun",
        }).status_code == 404

        search_res = client.post(f"/api/v1/projects/{proj['id']}/media/catalog/search", headers=headers, json={
            "catalog_id": "openverse", "query": "sun",
        })
        assert search_res.status_code == 200, search_res.text
        search_data = search_res.json()["data"]
        assert len(search_data["items"]) == 1
        assert search_data["items"][0]["external_id"] == "11111111-1111-4111-8111-111111111111"
        assert search_data["excluded_count"] == 2

        selected = search_data["items"][0]
        forged = {key: selected[key] for key in ("catalog_id", "external_id", "source_url", "download_url", "license", "attribution")}
        forged.update(label="Forged", license="CC0-1.0")
        assert client.post(f"/api/v1/projects/{proj['id']}/media/catalog/acquire", headers=headers, json=forged).status_code == 409

        # Reject excluded license on direct acquire
        bad_acq = client.post(f"/api/v1/projects/{proj['id']}/media/catalog/acquire", headers=headers, json={
            "catalog_id": "openverse",
            "external_id": "22222222-2222-4222-8222-222222222222",
            "label": "Restricted",
            "source_url": "https://commons.wikimedia.org/wiki/File:Restricted.png",
            "download_url": "https://upload.wikimedia.org/wikipedia/commons/restricted.png",
            "license": "CC-BY-NC-4.0",
            "attribution": "Author",
        })
        assert bad_acq.status_code == 422

        # Reject SSRF/disallowed URL
        ssrf_acq = client.post(f"/api/v1/projects/{proj['id']}/media/catalog/acquire", headers=headers, json={
            "catalog_id": "openverse",
            "external_id": "ssrf-1",
            "label": "Bad URL",
            "source_url": "https://127.0.0.1/evil.png",
            "download_url": "https://127.0.0.1/evil.png",
            "license": "CC0-1.0",
            "attribution": "None",
        })
        assert ssrf_acq.status_code == 422

        # Reject checksum mismatch on acquire
        item = search_data["items"][0]
        bad_sha_acq = client.post(f"/api/v1/projects/{proj['id']}/media/catalog/acquire", headers=headers, json={
            "catalog_id": "openverse",
            "external_id": item["external_id"],
            "label": item["title"],
            "source_url": item["source_url"],
            "download_url": item["download_url"],
            "license": item["license"],
            "attribution": item["attribution"],
            "expected_sha256": "0" * 64,
        })
        assert bad_sha_acq.status_code == 409

        # Valid acquire retains URL, content hash, license, attribution, allowed_uses
        acq = client.post(f"/api/v1/projects/{proj['id']}/media/catalog/acquire", headers=headers, json={
            "catalog_id": "openverse",
            "external_id": item["external_id"],
            "label": item["title"],
            "source_url": item["source_url"],
            "download_url": item["download_url"],
            "license": item["license"],
            "attribution": item["attribution"],
            "expected_sha256": png_sha,
        })
        assert acq.status_code == 201, acq.text
        asset_payload = acq.json()["data"]
        assert asset_payload["source_type"] == "licensed_catalog"
        assert asset_payload["provenance"]["source_url"] == item["source_url"]
        assert asset_payload["provenance"]["source_sha256"] == png_sha
        assert asset_payload["provenance"]["license"] == "CC-BY-4.0"
        assert asset_payload["provenance"]["attribution"] == "Solar Observatory"
        assert "commercial" in asset_payload["provenance"]["allowed_uses"]

        # Add an inspiration-only asset and verify it is excluded from Stage 2 licensed_coding_assets
        insp_id = str(uuid4())
        with db(conf, write=True) as session:
            me = session.scalar(select(MediaAsset).where(MediaAsset.id == asset_payload["id"]))
            insp = MediaAsset(
                id=insp_id, project_id=proj["id"], user_id=me.user_id, label="Inspo",
                source_type="upload", role="visual", rights="inspiration_only",
                source_sha256="a" * 64, sha256="b" * 64, size=100, mime="image/png", details={},
            )
            session.add(insp)
            ws_id = session.query(Job).count()  # just verify session alive
            assert ws_id >= 0

        # Enqueue job with both assets and verify licensed_coding_assets + Stage 2 _inputs + cross-workspace isolation
        job_resp = client.post("/api/v1/videos", headers=headers | {"Idempotency-Key": "j-cat"}, json={
            "topic": "Solar corona dynamics",
            "project_id": proj["id"],
            "reference_asset_ids": [asset_payload["id"], insp_id],
            "target_duration_seconds": 3,
        })
        assert job_resp.status_code == 202, job_resp.text
        job_id = job_resp.json()["data"]["job_id"]

        with db(conf) as session:
            job_row = session.get(Job, job_id)
            resolved = licensed_coding_assets(conf, session, job_row)
            assert len(resolved["assets"]) == 1
            entry = resolved["assets"][0]
            assert entry["source_url"] == item["source_url"]
            assert entry["license"] == "CC-BY-4.0"
            assert entry["attribution"] == "Solar Observatory"
            assert entry["source_sha256"] == png_sha
            assert "commercial" in entry["allowed_uses"]
            staged = _inputs({"licensed_assets": resolved})
            staged_inv = json.loads(staged["authorized_asset_inventory.json"].decode())
            assert len(staged_inv) == 1 and staged_inv[0]["source_url"] == item["source_url"]

            catalog_asset = session.get(MediaAsset, asset_payload["id"])
            original_details = catalog_asset.details
            old_provenance = dict(original_details["catalog_provenance"])
            old_provenance.pop("verified_upstream")
            catalog_asset.details = {**original_details, "catalog_provenance": old_provenance}
            with pytest.raises(Error, match="Reimport"):
                licensed_coding_assets(conf, session, job_row)
            catalog_asset.details = original_details

            # Cross-workspace isolation check in licensed_coding_assets
            foreign_job = SimpleNamespace(
                workspace_id="different-workspace", project_id=proj["id"], applied=job_row.applied,
            )
            with pytest.raises(Error) as ws_err:
                licensed_coding_assets(conf, session, foreign_job)
            assert ws_err.value.code == "REFERENCE_MEDIA_CHANGED"

        # Verify changed/missing asset file raises REFERENCE_MEDIA_CHANGED
        stored_file = artifact_path(conf, f"{job_row.workspace_id}/{asset_payload['id']}")
        stored_file.write_bytes(b"\x89PNG\r\n\x1a\ncorrupted")
        with db(conf) as session:
            job_row = session.get(Job, job_id)
            with pytest.raises(Error) as changed_err:
                licensed_coding_assets(conf, session, job_row)
            assert changed_err.value.code == "REFERENCE_MEDIA_CHANGED"
        # Restore valid bytes and test source export provenance via render_authored_project if renderer ready
        stored_file.write_bytes(png_bytes)
        if dynamic_renderer_status()["web_canvas_ready"]:
            spec = {
                "schema_version": "1.0.0", "job_id": job_id, "topic": "Solar corona", "genre": "educational",
                "style_id": "motion_graphics", "language": "en", "duration_target_seconds": 3,
                "format": {"width": 360, "height": 640, "fps": 24},
                "title": "Solar", "hook": "Sun", "story_beats": ["One", "Two"],
                "scenes": [{"id": "s1", "start_seconds": 0, "end_seconds": 3, "purpose": "Intro",
                            "visual_direction": "Draw sun", "narration": "Look.", "camera": "static",
                            "animation": "pulse", "transition": "cut", "sfx": [], "music_cue": "calm",
                            "caption_text": "Sun", "source_claim_ids": []}],
                "source_claims": [],
                "audio_plan": {"voice_id": "system", "music_rights_profile": "original"},
                "publishing": {"requires_human_approval": True, "suggested_title": "Solar", "suggested_caption": "Sun"},
            }
            js_src = (
                b"const c = document.createElement('canvas'); document.body.appendChild(c);\n"
                b"window.__AVS_RENDER_FRAME__ = async (i, t, d, w, h) => { c.width = w; c.height = h; "
                b"const x = c.getContext('2d'); x.fillStyle='#185c54'; x.fillRect(0,0,w,h); x.fillStyle='#fff'; x.fillRect(20,20,80,80); };\n"
                b"window.__AVS_READY__ = true;\n"
            )
            html_src = b"<!doctype html><html><body><script type='module' src='./src/main.js'></script></body></html>"
            zbuf = io.BytesIO()
            with zipfile.ZipFile(zbuf, "w") as zf:
                zf.writestr("index.html", html_src)
                zf.writestr("src/main.js", js_src)
                zf.writestr("authorized_assets/sun.png", png_bytes)
                zf.writestr("video_spec.json", canonical(spec))
                zf.writestr("settings.json", canonical({"width": 360, "height": 640, "fps": 24}))
            archive_bytes = zbuf.getvalue()
            manifest = {
                "schema_version": "2.0.0",
                "job_id": job_id,
                "attempt_id": str(uuid4()),
                "video_spec_sha256": sha256(canonical(spec)).hexdigest(),
                "director_brief_sha256": "c" * 64,
                "provider_id": "openai_agents",
                "provider_model_id": "gpt-6-sol",
                "remote_session_id": "fixture-session",
                "runtime": {"engine": "web_canvas", "version": "1.0.0", "render_command": "avs-web-render", "working_directory": ".", "output": "video.mp4"},
                "generated_source_files": [
                    {"path": "index.html", "sha256": sha256(html_src).hexdigest(), "purpose": "entry"},
                    {"path": "src/main.js", "sha256": sha256(js_src).hexdigest(), "purpose": "render"},
                ],
                "assets": [{k: entry[k] for k in ("path", "sha256", "source_sha256", "kind", "license", "origin", "source_url", "attribution", "allowed_uses", "license_basis") if k in entry} | {"path": "authorized_assets/sun.png"}],
                "requested_settings": {},
                "applied_settings": {},
                "render_mode": "hybrid",
                "status": "project_ready",
                "rendered_mp4_sha256": None,
                "source_artifact_sha256": sha256(archive_bytes).hexdigest(),
            }
            out_dir = tmp_path / "render_export"
            out_dir.mkdir()
            res = render_authored_project(
                spec, canonical(manifest), archive_bytes, out_dir,
                options={"width": 360, "height": 640, "fps": 24, "narration": False, "caption": False, "music": "off"},
                asset_inventory={"assets": [], "licensed_assets": [entry]},
            )
            assert res["manifest"]["licensed_assets"][0]["source_url"] == item["source_url"]
            with zipfile.ZipFile(res["files"]["project"], "r") as exported:
                exported_inv = json.loads(exported.read("authorized_asset_inventory.json").decode())
                assert exported_inv[0]["attribution"] == "Solar Observatory"
                assert exported_inv[0]["license"] == "CC-BY-4.0"


@pytest.mark.parametrize(("mime", "prefix"), [("audio/wav", b"RIFF1234WAVE"), ("video/mp4", b"0000ftypisom"),
                                             ("image/png", b"\x89PNG\r\n\x1a\n")])
def test_claude_streamed_source_transport(tmp_path, mime, prefix):
    from studio.agents.services.licensed_assets import source_transport

    raw = prefix + b"a" * 2_000_000
    identifier, workspace = str(uuid4()), str(uuid4())
    conf = SimpleNamespace(data_dir=tmp_path)
    path = artifact_path(conf, f"{workspace}/{identifier}")
    path.parent.mkdir(parents=True)
    path.write_bytes(raw)
    asset = SimpleNamespace(project_id="project", mime=mime, role="source", rights="authorized_reuse",
                            sha256=sha256(raw).hexdigest(), size=len(raw))
    observation = {"asset_id": identifier, "rights": asset.rights, "mime": mime, "role": "source",
                   "sha256": asset.sha256, "bytes": len(raw)}
    with pytest.raises(Error, match="Claude Managed"):
        source_transport([observation], "openai_agents")
    transport = source_transport([observation], "claude_managed")
    job = SimpleNamespace(workspace_id=workspace, project_id="project", applied={
        "reference_observations": [observation], "source_transport": transport})
    session = SimpleNamespace(get=lambda *_: asset)
    delivery = licensed_coding_assets(conf, session, job)
    files = _inputs({"licensed_assets": delivery})
    staged = files[delivery["assets"][0]["path"]]
    with staged.open() as stream:
        assert stream.read() == raw
    path.write_bytes(raw[:-1] + b"x")
    with pytest.raises(Error, match="integrity"), staged.open():
        pass
