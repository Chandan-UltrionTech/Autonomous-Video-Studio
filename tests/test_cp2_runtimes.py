"""W09: runtime registry, runtime lock, scene fingerprints/invalidation and a real Manim render in a pinned,
network-disabled image (opt-in via STUDIO_MANIM_IMAGE). The Manim scene below is fixture source, not agent-authored."""
import os
import subprocess

import pytest
from studio import runtime_adapters as ra
from studio.contracts import Error


def test_registry_lock_and_license_gate(monkeypatch):
    monkeypatch.delenv("STUDIO_REMOTION_LICENSE_DETERMINATION", raising=False)
    probes = ra.available_runtimes()
    assert set(probes) == {"web_canvas", "webgl_three_gsap", "python_frame", "manim", "remotion"}
    assert not probes["remotion"].available and "license" in probes["remotion"].detail
    assert "hyperframes" not in ra.ADAPTERS
    with pytest.raises(Error):
        ra.commit_runtime({"runtime": "remotion"}, probes)
    with pytest.raises(Error):
        ra.commit_runtime({"runtime": "hyperframes"}, probes)
    locked = ra.commit_runtime({"runtime": "web_canvas"}, {"web_canvas": ra.ProbeResult("web_canvas", True, "ok")})
    ra.enforce_committed_runtime(locked, "web_canvas")
    with pytest.raises(Error) as exc:
        ra.enforce_committed_runtime(locked, "manim")
    assert exc.value.code == "RUNTIME_LOCKED"
    with pytest.raises(Error):
        ra.ADAPTERS["web_canvas"].validate_files({"../index.html": "a" * 64})
    with pytest.raises(Error):
        ra.ADAPTERS["manim"].validate_files({"main.py": "a" * 64})


def test_fingerprints_separate_visual_audio_and_transitions():
    base = dict(runtime="web_canvas", image="sha256:" + "1" * 64, source_files={"s1.js": "a"}, shared={"rig": "r1"},
                frame_range=(0, 48), render_config={"w": 720}, seed=1)
    cue = [{"id": "n1", "role": "speech", "start": 0, "asset": "x"}]
    s1 = ra.scene_fingerprints(scene_id="s1", audio_cues=cue, neighbours=(None, "s2"), **base)
    s2 = ra.scene_fingerprints(scene_id="s2", audio_cues=[], neighbours=("s1", None), **base)
    audio_edit = ra.scene_fingerprints(scene_id="s1", audio_cues=[cue[0] | {"asset": "y"}], neighbours=(None, "s2"), **base)
    rig_edit = {k: ra.scene_fingerprints(scene_id=k, audio_cues=[], **(base | {"shared": {"rig": "r2"}})) for k in ("s1", "s2")}
    changed = ra.invalidated({"s1": s1, "s2": s2}, {"s1": audio_edit, "s2": s2})
    assert changed == {"visual": set(), "audio": {"s1"}, "transition": set()}  # audio-only edit keeps visuals
    assert ra.invalidated({"s1": s1, "s2": s2}, rig_edit)["visual"] == {"s1", "s2"}  # shared rig invalidates consumers


def test_runtime_profile_enforces_dependencies_and_source(monkeypatch):
    package = {"vendor/runtime.js": b"pinned", "vendor/license.txt": b"license"}
    monkeypatch.setattr(ra, "browser_bundle", lambda: package)
    locked = {"runtime": "webgl_three_gsap", "probe": {"lock_sha256": ra.WEBGL_LOCK}}
    manifest = {"runtime": {"engine": "web_canvas"}, "generated_source_files": [{"path": "src/main.js"}]}
    assert len(ra.validate_runtime_package(locked, manifest, package)) == 1
    for entries in ({"vendor/runtime.js": b"pinned"}, package | {"vendor/runtime.js": b"changed"}):
        with pytest.raises(Error, match="vendor"):
            ra.validate_runtime_package(locked, manifest, entries)
    with pytest.raises(Error, match="authorship"):
        ra.validate_runtime_package(locked, manifest | {"generated_source_files": [{"path": "vendor/runtime.js"}]}, package)
    with pytest.raises(Error, match="fixed"):
        ra.validate_runtime_package({"runtime": "python_frame"}, manifest, package)


SCENE = b'''
from manim import *

class GlowCycle(Scene):
    def construct(self):
        self.camera.background_color = "#0f2233"
        tail = Circle(radius=0.6, color="#ffd36e", fill_opacity=0.9)
        o2 = Dot(color="#6ec2ff").shift(LEFT * 3)
        label = Text("luciferin + O2", font_size=28).to_edge(DOWN)
        self.play(FadeIn(tail), Write(label), run_time=0.5)
        self.play(o2.animate.move_to(tail.get_center()), tail.animate.scale(1.4).set_opacity(1.0), run_time=1.0)
        self.play(Flash(tail, color="#fff3b0"), run_time=0.5)
'''


@pytest.mark.skipif(not os.getenv("STUDIO_MANIM_IMAGE"), reason="Set STUDIO_MANIM_IMAGE to the pinned Manim image ID.")
def test_real_manim_render_offline(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "scene.py").write_bytes(SCENE)
    receipt = ra.render_manim(project, "GlowCycle", tmp_path / "out", width=320, height=180, fps=12)
    video = tmp_path / "out" / "video.mp4"
    frames = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-map", "0:v:0", "-f", "framemd5", "-"],
                            capture_output=True, check=True).stdout.splitlines()
    hashes = [r.rsplit(b",", 1)[-1] for r in frames if r and not r.startswith(b"#")]
    assert receipt["mp4_sha256"] and len(hashes) >= 20 and len(set(hashes)) > 10  # real motion, real frame count
    with pytest.raises(Error):
        ra.render_manim(project, "glow; rm -rf /", tmp_path / "bad")


def test_remotion_rejects_unverified_image(monkeypatch):
    monkeypatch.setenv("STUDIO_REMOTION_LICENSE_DETERMINATION", "free_tier_eligible")
    monkeypatch.setenv("STUDIO_REMOTION_IMAGE", "remotion:latest")
    monkeypatch.setattr(ra, "_docker", lambda: "docker")
    calls = []

    def failed(command, **kwargs):
        calls.append(command)
        raise subprocess.TimeoutExpired(command, 120)

    monkeypatch.setattr(subprocess, "run", failed)
    assert not ra.ADAPTERS["remotion"].probe().available and not calls
    monkeypatch.setenv("STUDIO_REMOTION_IMAGE", "sha256:" + "a"*64)
    assert not ra.ADAPTERS["remotion"].probe().available
    assert {"--pull=never", "--network=none", "--read-only", "--cap-drop=ALL", "--user=65534:65534"} <= set(calls[0])


@pytest.mark.skipif(not os.getenv("STUDIO_REMOTION_IMAGE"), reason="Requires a licensed local Remotion image")
def test_real_remotion_offline(tmp_path, monkeypatch):
    original = ra._remotion_fixture

    def record(image):
        data = original(image)
        (tmp_path / "orbit.mp4").write_bytes(data)
        return data

    monkeypatch.setattr(ra, "_remotion_fixture", record)
    result = ra.ADAPTERS["remotion"].probe()
    assert result.available, result.detail
    hashes = subprocess.check_output(["ffmpeg", "-v", "error", "-xerror", "-i", str(tmp_path / "orbit.mp4"),
                                      "-f", "framemd5", "-"]).splitlines()
    frames = [line.rsplit(b",", 1)[-1] for line in hashes if line and not line.startswith(b"#")]
    assert len(frames) == result.evidence["frames"] == 24 and len(set(frames)) >= 20


@pytest.mark.parametrize("engine", ["manim", "remotion"])
def test_motion_profiles_reject_drift_and_injection(monkeypatch, engine):
    adapter = ra.ADAPTERS[engine]
    image = "sha256:" + "a" * 64
    monkeypatch.setenv(adapter.image_env, image)
    monkeypatch.setenv("STUDIO_REMOTION_LICENSE_DETERMINATION", "free_tier_eligible")
    lock = ra.commit_runtime({"runtime": engine}, {engine: ra.ProbeResult(engine, True, "", {"image": image})})
    runtime = dict(engine=engine, version=adapter.version, working_directory=".", output="video.mp4",
                   render_command=f"avs-{engine} Main")
    entry = adapter.entrypoints[0]
    manifest = dict(runtime=runtime, render_mode="hybrid", generated_source_files=[{"path": entry, "sha256": "a" * 64}])
    assert ra.validate_runtime_package(lock, manifest, {entry: b"source"}) == set()
    for change in ({"version": "latest"}, {"render_command": f"avs-{engine} Main; touch x"}, {"output": "../x"}):
        with pytest.raises(Error):
            ra.validate_runtime_package(lock, manifest | {"runtime": runtime | change}, {entry: b"source"})
    for extra in ["node_modules/pkg/main.js", "manim.cfg", "package.json", "avs-render.json", "src/hidden.py"]:
        with pytest.raises(Error):
            ra.validate_runtime_package(lock, manifest, {entry: b"source", extra: b"x"})
    monkeypatch.setenv(adapter.image_env, "sha256:" + "b" * 64)
    with pytest.raises(Error) as exc:
        ra.validate_runtime_package(lock, manifest, {entry: b"source"})
    assert exc.value.code == "RUNTIME_LOCKED"


def test_motion_cancellation_removes_only_owned_container(tmp_path, monkeypatch):
    import sys

    from studio.media import motion, motion_guard

    cleanup = []
    monkeypatch.setenv("STUDIO_MOTION_LEASE_DIR", str(tmp_path / "leases"))
    monkeypatch.setattr(motion_guard, "_remove", lambda identity: cleanup.append(identity) or True)

    def cancel(done, total):
        raise Error("LEASE_LOST", "cancel", 409)

    with (tmp_path / "source").open("wb+") as source, pytest.raises(Error) as exc:
        with motion_guard.attempt() as (name, label):
            motion._execute([sys.executable, "-c", "import time; time.sleep(30)"],
                            source, tmp_path / "out", 5, cancel, 24)
    assert exc.value.code == "LEASE_LOST"
    assert cleanup == [label.split("=")[1]]
    assert name == "avs-motion-" + cleanup[0][:32]


def test_motion_service_rejects_untrusted_runtime_options():
    from studio.media.motion_service import validate_request

    profiles = {"manim": "sha256:" + "a" * 64}
    header = dict(profile="manim", image=profiles["manim"], outputs=["motion.mp4"], identity="Main",
                  width=720, height=1280, fps=24, duration=6)
    validate_request(header, profiles)
    for patch in ({"outputs": ["../file"]}, {"image": "latest"}, {"duration": float("nan")}, {"width": 9999},
                  {"profile": "status"}, {"identity": "Main;curl"}, {"fps": True}, {"audio": True}):
        with pytest.raises(ValueError):
            validate_request(header | patch, profiles)


def test_required_runtime_never_falls_back(monkeypatch):
    from pydantic import ValidationError
    from studio.contracts import ExecutionFeatures
    from studio.media import motion

    with pytest.raises(ValidationError):
        ExecutionFeatures(required_runtime="manim")
    with pytest.raises(ValidationError):
        ExecutionFeatures(required_runtime="remotion", graph_version="3.0.0", scene_parallel=True)
    requested = ExecutionFeatures(required_runtime="manim", graph_version="3.0.0").model_dump()
    probes = {"web_canvas": ra.ProbeResult("web_canvas", True, "available")}
    monkeypatch.setattr(ra, "available_runtimes", lambda: probes)
    ra.preflight_required_runtime({})
    with pytest.raises(Error, match="manim"):
        ra.preflight_required_runtime(requested)
    probes["manim"] = ra.ProbeResult("manim", True, "available")
    monkeypatch.setattr(motion, "isolated_runtime", lambda: None)
    with pytest.raises(Error, match="isolation"):
        ra.preflight_required_runtime(requested)
    monkeypatch.setattr(motion, "isolated_runtime", lambda: "runsc")
    ra.preflight_required_runtime(requested)
