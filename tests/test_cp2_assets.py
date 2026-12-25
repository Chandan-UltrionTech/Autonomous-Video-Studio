"""W05/W06: compound asset library, content-addressed storage (local + S3-compatible), bindings, GC, tenancy."""
import hashlib
import io
import json
import os
import shutil
import socket
import struct
import subprocess
import time
import wave

import pytest
from sqlalchemy import select
from studio.config import Config
from studio.contracts import Error
from studio.db import AssetBlob, User, Workspace, bootstrap, create_schema, db, uid
from studio.production_assets import library
from studio.production_assets.blobstore import (
    LocalBlobStore,
    S3BlobStore,
    final_key,
    sign_download,
    verify_download,
)

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4" fill="#ffd36e"/></svg>'
RIG = json.dumps({"joints": ["body", "wing_l", "wing_r"], "coordinate_system": "svg-y-down"}).encode()
ANIM = json.dumps({"action": "wingbeat", "keys": [[0, -20], [0.5, 25], [1, -20]]}).encode()


def wav_bytes(seconds=5.0, rate=48000, freq=440):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        import math
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / rate)))
                               for i in range(int(seconds * rate))))
    return buf.getvalue()


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def env(tmp_path):
    conf = Config(data_dir=tmp_path, database_url=f"sqlite:///{(tmp_path / 'x.db').as_posix()}")
    create_schema(conf)
    bootstrap(conf, "Alpha Studio", "a@example.com", "correct horse battery")
    bootstrap(conf, "Beta Studio", "b@example.com", "correct horse battery")
    with db(conf) as s:
        ws = {w.slug: w.id for w in s.scalars(select(Workspace))}
        users = {u.workspace_id: u.id for u in s.scalars(select(User))}
    return conf, LocalBlobStore(tmp_path / "blobs"), ws["alpha-studio"], ws["beta-studio"], users


def manifest(kind="character", components=None, deps=None, origin="user_upload"):
    return {"kind": kind, "name": "Firefly", "components": components, "dependencies": deps or [],
            "compatibility": {"runtimes": ["web_canvas"], "coordinate_system": "svg-y-down"},
            "rights": {"license": "user_owned", "allowed_uses": ["production", "derivative"]},
            "provenance": {"origin": origin}, "tags": ["mascot", "insect"]}


def register_audio(s, store, ws, owner, audio):
    return library.register_version(s, store, workspace_id=ws, owner_id=owner, manifest=manifest(
        "ambience", [{"path": "night.wav", "role": "audio", "sha256": sha(audio), "format": "wav"}]),
        files={"night.wav": io.BytesIO(audio)})


def test_compound_character_lifecycle_and_large_audio(env, tmp_path):
    conf, store, ws, other, users = env
    audio = wav_bytes()
    assert len(audio) > 384 * 1024  # larger than the historical inline transport cap
    with db(conf, write=True) as s:
        amb = register_audio(s, store, ws, users[ws], audio)
        v1 = library.register_version(s, store, workspace_id=ws, owner_id=users[ws], manifest=manifest(components=[
            {"path": "design.svg", "role": "geometry", "sha256": sha(SVG), "format": "svg"},
            {"path": "rig.json", "role": "rig", "sha256": sha(RIG), "format": "json"},
            {"path": "actions/wingbeat.json", "role": "animation", "sha256": sha(ANIM), "format": "json"}],
            deps=[{"version_id": amb.id, "relationship": "audio"}]),
            files={"design.svg": io.BytesIO(SVG), "rig.json": io.BytesIO(RIG), "actions/wingbeat.json": io.BytesIO(ANIM)})
        rig2 = json.dumps({"joints": ["body", "wing_l", "wing_r", "antenna"], "coordinate_system": "svg-y-down"}).encode()
        blobs = {c["path"]: c for c in library.inspect(s, workspace_id=ws, version_id=v1.id)["components"]}
        geometry_blob = s.scalar(select(AssetBlob).where(AssetBlob.sha256 == sha(SVG)))
        v2 = library.register_version(s, store, workspace_id=ws, owner_id=users[ws], parent_id=v1.id, manifest=manifest(components=[
            {"path": "design.svg", "role": "geometry", "sha256": sha(SVG), "format": "svg"},
            {"path": "rig.json", "role": "rig", "sha256": sha(rig2), "format": "json"},
            {"path": "actions/wingbeat.json", "role": "animation", "sha256": sha(ANIM), "format": "json"}],
            deps=[{"version_id": amb.id, "relationship": "audio"}]),
            files={"rig.json": io.BytesIO(rig2), "actions/wingbeat.json": io.BytesIO(ANIM)},
            existing_blobs={"design.svg": geometry_blob.id})
        assert (v1.number, v2.number, v2.family_id) == (1, 2, v1.family_id)
        assert blobs["rig.json"]["size"] == len(RIG)
        found = library.search(s, workspace_id=ws, query="firefly", kind="character", runtime="web_canvas")
        assert {r["id"] for r in found} == {v1.id, v2.id}

    # Content-addressed dedup: the shared geometry was stored once.
    with db(conf) as s:
        assert s.query(AssetBlob).filter(AssetBlob.sha256 == sha(SVG)).count() == 1
        files = library.materialize(s, store, workspace_id=ws, version_ids=[v2.id], dest=tmp_path / "ws")
    paths = {f.path: f for f in files}
    assert f"assets/{amb.id}/night.wav" in paths  # required dependency closure travels with the character
    assert (tmp_path / "ws" / f"assets/{v2.id}/rig.json").read_bytes() == rig2
    assert (tmp_path / "ws" / f"assets/{amb.id}/night.wav").read_bytes() == audio


def test_tenant_isolation_and_tamper_detection(env, tmp_path):
    conf, store, ws, other, users = env
    audio = wav_bytes(1)
    with db(conf, write=True) as s:
        amb = register_audio(s, store, ws, users[ws], audio)
        blob = s.scalar(select(AssetBlob).where(AssetBlob.workspace_id == ws))
    with db(conf) as s:
        for fn in (lambda: library.inspect(s, workspace_id=other, version_id=amb.id),
                   lambda: library.materialize(s, store, workspace_id=other, version_ids=[amb.id], dest=tmp_path / "o")):
            with pytest.raises(Error) as exc:
                fn()
            assert exc.value.code == "NOT_FOUND"
        assert library.search(s, workspace_id=other, query="firefly") == []
    with db(conf, write=True) as s, pytest.raises(Error):
        # A foreign workspace cannot reference another tenant's blob by id even with the right digest.
        library.register_version(s, store, workspace_id=other, owner_id=users[other], manifest=manifest(
            "ambience", [{"path": "a.wav", "role": "audio", "sha256": sha(audio), "format": "wav"}]),
            existing_blobs={"a.wav": blob.id})
    path = store._final(blob.object_key)
    os.chmod(path, 0o644)
    path.write_bytes(audio[:-10] + b"\x00" * 10)  # same size, different bytes
    with db(conf) as s, pytest.raises(Error) as exc:
        library.materialize(s, store, workspace_id=ws, version_ids=[amb.id], dest=tmp_path / "t")
    assert exc.value.code == "ARTIFACT_INVALID"


def test_manifest_and_content_validation(env):
    conf, store, ws, _, users = env
    evil = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    bad = [
        (manifest(components=[{"path": "../x.svg", "role": "geometry", "sha256": sha(SVG), "format": "svg"}]), {"../x.svg": SVG}),
        (manifest(components=[{"path": "rig.json", "role": "rig", "sha256": sha(RIG), "format": "json"}]), {"rig.json": RIG}),
        (manifest(components=[{"path": "d.svg", "role": "geometry", "sha256": sha(evil), "format": "svg"}]), {"d.svg": evil}),
        (manifest(components=[{"path": "d.svg", "role": "geometry", "sha256": sha(b"x"), "format": "svg"}]), {"d.svg": SVG}),
        (manifest("music", [{"path": "m.wav", "role": "audio", "sha256": sha(SVG), "format": "wav"}]), {"m.wav": SVG}),
    ]
    for m, files in bad:
        with db(conf, write=True) as s, pytest.raises(Error):
            library.register_version(s, store, workspace_id=ws, owner_id=users[ws], manifest=m,
                                     files={k: io.BytesIO(v) for k, v in files.items()})


def test_dependency_cycles_quarantine_and_binding(env):
    conf, store, ws, _, users = env
    with db(conf, write=True) as s:
        a = register_audio(s, store, ws, users[ws], wav_bytes(0.5))
        agent = library.register_version(s, store, workspace_id=ws, owner_id=users[ws], manifest=manifest(
            components=[{"path": "d.svg", "role": "geometry", "sha256": sha(SVG), "format": "svg"}],
            deps=[{"version_id": a.id, "relationship": "audio"}], origin="agent_created"),
            files={"d.svg": io.BytesIO(SVG)})
        assert library.search(s, workspace_id=ws, kind="character") == []  # quarantined until reviewed
        from cp2_helpers import make_job

        job = make_job(s, ws, users[ws])
        with pytest.raises(Error) as exc:
            library.bind(s, workspace_id=ws, job_id=job.id, version_id=agent.id, purpose="hero", destination="assets/hero")
        assert exc.value.code == "ASSET_NOT_APPROVED"
        child = library.register_version(s, store, workspace_id=ws, owner_id=users[ws], manifest=manifest(
            components=[{"path": "design.svg", "role": "geometry", "sha256": sha(SVG), "format": "svg"}],
            deps=[{"version_id": agent.id, "relationship": "character"}]), files={"design.svg": io.BytesIO(SVG)})
        with pytest.raises(Error) as dep:
            library.bind(s, workspace_id=ws, job_id=job.id, version_id=child.id, purpose="hero", destination="assets/child")
        assert dep.value.code == "ASSET_NOT_APPROVED"
        library.promote_reviewed(s, workspace_id=ws, version_id=agent.id, decision="available")
        binding = library.bind(s, workspace_id=ws, job_id=job.id, version_id=agent.id, purpose="hero",
                               destination="assets/hero")
        assert library.bind(s, workspace_id=ws, job_id=job.id, version_id=agent.id, purpose="hero",
                            destination="assets/hero").id == binding.id  # idempotent exact-version pin
        assert library.dependency_closure(s, ws, [agent.id], required_only=True) == [agent.id, a.id]
        # A dependency cycle among required edges is rejected atomically.
        from studio.db import AssetVersionDependency
        s.add(AssetVersionDependency(id=uid(), workspace_id=ws, from_version_id=a.id, to_version_id=agent.id,
                                     relationship="character", required=True))
        s.flush()
        with pytest.raises(Error) as exc:
            library._reject_cycles(s, ws, a.id)
        assert exc.value.code == "ASSET_DEPENDENCY_CYCLE"
        s.rollback()


def test_gc_keeps_referenced_and_sweeps_orphans(env):
    conf, store, ws, _, users = env
    orphan_bytes = SVG.replace(b"#ffd36e", b"#000000")
    with db(conf, write=True) as s:
        register_audio(s, store, ws, users[ws], wav_bytes(0.5))
        orphan = library.ingest_blob(s, store, workspace_id=ws, stream=io.BytesIO(orphan_bytes), fmt="svg")
        for blob in s.scalars(select(AssetBlob)):
            blob.created_at = "2000-01-01T00:00:00+00:00"
    with db(conf, write=True) as s:
        result = library.collect_garbage(s, store, workspace_id=ws, holder="gc-test", grace_seconds=60)
    assert result["swept"] == [orphan.id] and result["kept_referenced"] == 1
    assert not store.exists(orphan.object_key)


def test_local_store_immutability_and_tokens(tmp_path):
    store = LocalBlobStore(tmp_path)
    ws = "0" * 8 + "-0000-0000-0000-" + "0" * 12
    staged = store.stage(io.BytesIO(b"abc"), expected_size=3, expected_sha256=sha(b"abc"), max_bytes=10)
    ref = store.promote(staged, final_key(ws, sha(b"abc")))
    again = store.promote(store.stage(io.BytesIO(b"abc"), expected_size=None, expected_sha256=None, max_bytes=10), ref.object_key)
    assert again == ref
    with pytest.raises(Error):
        store.stage(io.BytesIO(b"x" * 11), expected_size=None, expected_sha256=None, max_bytes=10)
    with pytest.raises(Error):
        store.stage(io.BytesIO(b"abc"), expected_size=3, expected_sha256="0" * 64, max_bytes=10)
    assert store.list_staging(0) == []  # failed stages leave no partial files
    token = sign_download(b"k", workspace_id=ws, blob_id="b1", ttl_seconds=60)
    verify_download(b"k", token, workspace_id=ws, blob_id="b1")
    for kwargs in ({"blob_id": "b2"}, {"now": time.time() + 120}):
        with pytest.raises(Error):
            verify_download(b"k", token, workspace_id=ws, **({"blob_id": "b1"} | kwargs))


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def minio(local_test_network):
    image = os.getenv("AVS_TEST_MINIO_IMAGE")
    docker = shutil.which("docker.exe" if os.name == "nt" else "docker")
    if not image or not docker:
        pytest.skip("Set AVS_TEST_MINIO_IMAGE to a local MinIO image to run S3 parity tests.")
    port = _free_port()
    name = f"avs-minio-{port}"
    # Keep object data across runsc restarts and remove the anonymous volume on teardown.
    subprocess.run([docker, "run", "--pull=never", "-d", "--rm", "--name", name, "-p", f"127.0.0.1:{port}:9000",
                    "--volume", "/data",
                    "-e", "MINIO_ROOT_USER=avstestuser", "-e", "MINIO_ROOT_PASSWORD=avstestsecret123",
                    image, "server", "/data"], check=True, capture_output=True)
    try:
        store = S3BlobStore(f"http://127.0.0.1:{port}", "avs-test", "avstestuser", "avstestsecret123")
        for _ in range(60):
            try:
                store.ensure_bucket()
                break
            except Error:
                time.sleep(0.5)
        else:
            pytest.fail("MinIO did not start")
        yield store, docker, name
    finally:
        subprocess.run([docker, "rm", "-f", "-v", name], check=True, capture_output=True)


def test_s3_parity_multipart_immutability_and_restart(minio):
    store, docker, name = minio
    ws = "1" * 8 + "-1111-1111-1111-" + "1" * 12
    big = os.urandom(store.PART + 1024 * 1024)  # forces multipart
    staged = store.stage(io.BytesIO(big), expected_size=len(big), expected_sha256=sha(big), max_bytes=len(big))
    ref = store.promote(staged, final_key(ws, sha(big)))
    with store.open_verified(ref) as reader:
        assert hashlib.sha256(reader.read()).hexdigest() == sha(big)
    other = store.stage(io.BytesIO(b"different"), expected_size=None, expected_sha256=None, max_bytes=100)
    with pytest.raises(Error) as exc:
        store.promote(other, ref.object_key)  # conditional create refuses overwrite of immutable key
    assert exc.value.code == "ARTIFACT_IMMUTABLE"
    url = store.presign_get(ref.object_key, 60)
    import httpx
    assert httpx.get(url).status_code == 200 and "X-Amz-Signature" in url
    assert httpx.get(url.replace("X-Amz-Signature=", "X-Amz-Signature=0")).status_code == 403

    original, calls = store._call, {"parts": 0}

    def flaky(method, key, **kw):
        if "partNumber" in (kw.get("query") or {}):
            calls["parts"] += 1
            if calls["parts"] == 2:
                raise Error("STORAGE_UNAVAILABLE", "injected network failure", 503)
        return original(method, key, **kw)

    store._call = flaky
    try:
        with pytest.raises(Error):
            store.stage(io.BytesIO(big), expected_size=None, expected_sha256=None, max_bytes=len(big))
    finally:
        store._call = original
    assert store.list_incomplete_uploads() == []  # interrupted multipart was aborted
    subprocess.run([docker, "restart", name], check=True, capture_output=True)
    for _ in range(60):
        try:
            assert store.exists(ref.object_key)
            break
        except Error:
            time.sleep(0.5)
    with store.open_verified(ref) as reader:
        assert hashlib.sha256(reader.read()).hexdigest() == sha(big)


def test_reviewed_audio_worker_replay_and_mix(env, tmp_path, monkeypatch):
    import httpx
    from cp2_helpers import make_job
    from studio.contracts import digest
    from studio.media.catalog_audio import acquire_stems
    from studio.media.sandbox_runner import _mix_audio_timeline
    from studio.tools import acquisition
    from test_cp2_audio_timeline import _write, clicks
    from test_cp2_tools import _factory

    conf, _, ws, _, users = env
    tracks = {"music": _write(tmp_path / "click.wav", clicks(seconds=2)).read_bytes(), "sfx": wav_bytes(2)}
    entries = [{"role": k, "origin": "licensed_catalog" if k == "music" else "generated_provider",
                "license": "cc0", "sha256": sha(v), "url": f"https://audio.example/{k}", "name": k}
               for k, v in tracks.items()]
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({ws: entries}))
    monkeypatch.setenv("STUDIO_AUDIO_CATALOG", str(catalog))
    with db(conf, write=True) as s:
        job = make_job(s, ws, users[ws])
        job.config = {"execution": {item["role"] + "_catalog_sha256": digest(item) for item in entries}}
    calls = []

    def handler(request):
        role = request.url.path[1:]
        calls.append(role)
        return httpx.Response(200, content=tracks[role])

    fetch = acquisition.fetch
    monkeypatch.setattr(acquisition, "fetch", lambda url, policy: fetch(
        url, policy, resolver=lambda *_: ["8.8.8.8"], transport_factory=_factory(handler)))
    stems = acquire_stems(conf, job, tmp_path)
    assert acquire_stems(conf, job, tmp_path) == stems
    assert calls == ["music", "sfx"]
    assert all(item["rights"]["license"] == "CC0-1.0" for item in stems)
    inv = {"catalog_stems": stems, "stem_mix_version": "1.1", "stem_fingerprints": {},
           "audio_timeline": {"total_samples": 96000, "cues": []}}
    mixed, _, info, _ = _mix_audio_timeline({"duration_target_seconds": 2, "scenes": [{"id": "s", "start_seconds": .25}]},
                                            inv, tmp_path, tmp_path, {}, run_audio_script=False)
    assert mixed.is_file() and info["onset_alignment"][0]["aligned"]
    assert {s["sha256"] for s in info["stems"]} == {sha(v) for v in tracks.values()}
