"""Runtime adapter registry backed by actual probes, not a manifest enum.

Each adapter declares its pinned image/dependencies, validates a manifest's file graph and exposes a probe that
reports whether the runtime can really render on this host. Supported runtimes are offered to planning only when
their probe passed. The committed runtime is frozen after plan commitment. HyperFrames is not offered.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable

from .contracts import Error, canonical, digest, utcnow

_SCENE = re.compile(r"[A-Z][A-Za-z0-9_]{0,63}\Z")


@dataclass
class ProbeResult:
    runtime: str
    available: bool
    detail: str
    evidence: dict = field(default_factory=dict)
    probed_at: str = field(default_factory=lambda: utcnow().isoformat())


@dataclass(frozen=True)
class RuntimeAdapter:
    id: str
    version: str
    entrypoints: tuple[str, ...]
    license_gate: str | None
    probe: Callable[[], ProbeResult]
    image_env: str | None = None
    full_timeline_only: bool = False

    def validate_files(self, files: dict[str, str]) -> None:
        """``files`` maps relative path -> sha256. Rejects traversal and missing entry points."""
        for path, sha in files.items():
            p = PurePosixPath(path)
            if p.is_absolute() or ".." in p.parts or "\\" in path or not re.fullmatch(r"[a-f0-9]{64}", sha):
                raise Error("SPEC_INVALID", f"Unsafe or unhashed project file: {path[:80]}", 422)
        if not any(e in files for e in self.entrypoints):
            raise Error("SPEC_INVALID", f"{self.id} projects need one of: {', '.join(self.entrypoints)}.", 422)


def _docker():
    return shutil.which("docker.exe" if os.name == "nt" else "docker")


def _probe_web_canvas() -> ProbeResult:
    from .media.sandbox_runner import dynamic_renderer_status

    ready = dynamic_renderer_status()["web_canvas_ready"]
    return ProbeResult("web_canvas", ready, "Offline Playwright Chromium frame renderer" if ready else "Browser renderer unavailable")


WEBGL_LOCK = "79ae6a86688136eaf4fdb308a4f03d4faa3f90810371f322d1c11e188509ba8e"


def browser_bundle() -> dict[str, bytes]:
    """Verify the exact bytes being returned, including the license."""
    vendor = Path(os.environ.get("STUDIO_WEBGL_VENDOR_DIR") or "")
    try:
        lock = (vendor / "lock.json").read_bytes()
        if hashlib.sha256(lock).hexdigest() != WEBGL_LOCK:
            raise ValueError
        files = {}
        for package in json.loads(lock).values():
            for name, expected in package["files"].items():
                path = vendor / Path(name).name
                if path.is_symlink() or not path.is_file():
                    raise ValueError
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() != expected:
                    raise ValueError
                files[name] = data
        return files
    except (OSError, ValueError):
        raise Error("RUNTIME_LOCKED", "The reviewed WebGL bundle is unavailable or changed.", 409) from None


def _probe_webgl() -> ProbeResult:
    base = _probe_web_canvas()
    vendor = Path(os.getenv("STUDIO_WEBGL_VENDOR_DIR", ""))
    lock = vendor / "lock.json"
    if not base.available or not lock.is_file():
        return ProbeResult("webgl_three_gsap", False, "Pinned three/gsap vendor bundle (STUDIO_WEBGL_VENDOR_DIR) not configured.")
    try:
        browser_bundle()
    except Error as exc:
        return ProbeResult("webgl_three_gsap", False, str(exc))
    return ProbeResult("webgl_three_gsap", True, "Pinned vendor bundle present; headless WebGL via SwiftShader",
                       {"lock_sha256": WEBGL_LOCK})


def _probe_python_frame() -> ProbeResult:
    from .media.sandbox_runner import dynamic_renderer_status

    ready = dynamic_renderer_status()["python_frame_ready"]
    return ProbeResult("python_frame", ready, "Isolated Python worker" if ready else "Python sandbox unavailable")


def _probe_manim() -> ProbeResult:
    image, docker = os.getenv("STUDIO_MANIM_IMAGE", ""), _docker()
    if not docker or not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
        return ProbeResult("manim", False, "Pin STUDIO_MANIM_IMAGE to an immutable image ID.")
    out = subprocess.run([docker, "run", "--rm", "--pull=never", "--network=none", "--entrypoint", "manim", image,
                          "--version"], capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
    return ProbeResult("manim", out.returncode == 0 and b"v0.19.0" in out.stdout, out.stdout.decode(errors="replace").strip()[:120] or "probe failed",
                       {"image": image})


def _probe_remotion() -> ProbeResult:
    if os.getenv("STUDIO_REMOTION_LICENSE_DETERMINATION") not in {"free_tier_eligible", "company_license"}:
        return ProbeResult("remotion", False, "Disabled pending Remotion license determination.")
    image = os.getenv("STUDIO_REMOTION_IMAGE", "")
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", image) or not _docker():
        return ProbeResult("remotion", False, "Pin STUDIO_REMOTION_IMAGE to a local immutable image ID.")
    try:
        movie = _remotion_fixture(image)
    except (OSError, subprocess.SubprocessError, Error):
        return ProbeResult("remotion", False, "Offline Remotion 4 composition check failed.")
    return ProbeResult("remotion", True, "Rendered and decoded the offline Orbit fixture.",
                       {"image": image, "version": "4.0.550", "frames": 24,
                        "mp4_sha256": hashlib.sha256(movie).hexdigest()})


def _remotion_fixture(image: str) -> bytes:
    """Execute only the image's built-in smoke scene. No project, host mounts or credentials."""
    script = """
set -eu
test "$(node -p "require('remotion/package.json').version")" = 4.0.550
node_modules/.bin/remotion render index.jsx Orbit /tmp/orbit.mp4 --browser-executable=/opt/remotion/chrome \
  --concurrency=1 --log=error --codec=h264 --crf=18 --muted >&2
test "$(ffprobe -v error -select_streams v:0 -count_frames -show_entries stream=width,height,nb_read_frames \
  -of csv=p=0 /tmp/orbit.mp4 | cut -d, -f1-3)" = 320,180,24
ffmpeg -v error -xerror -i /tmp/orbit.mp4 -f framemd5 /tmp/frames
test "$(grep -v '^#' /tmp/frames | cut -d, -f6 | sort -u | wc -l)" -ge 20
cat /tmp/orbit.mp4
"""
    result = subprocess.run([_docker(), "run", "--rm", "--pull=never", "--network=none", "--read-only",
                             "--user=65534:65534", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                             "--pids-limit=256", "--cpus=2", "--memory=1500m",
                             "--tmpfs=/tmp:rw,nosuid,nodev,size=512m", "--entrypoint=sh", image, "-c", script],
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=120, check=True)
    if result.stdout[4:8] != b"ftyp":
        raise Error("RENDER_FAILED", "Missing Remotion MP4.", 422)
    return result.stdout


ADAPTERS = {a.id: a for a in [
    RuntimeAdapter("web_canvas", "1.0.0", ("index.html",), None, _probe_web_canvas),
    RuntimeAdapter("webgl_three_gsap", "1.0.0", ("index.html",), None, _probe_webgl),
    RuntimeAdapter("python_frame", "1.0.0", ("render.py", "src/render.py"), None, _probe_python_frame, "STUDIO_PYTHON_SANDBOX_IMAGE"),
    RuntimeAdapter("manim", "0.19.0", ("scene.py",), None, _probe_manim, "STUDIO_MANIM_IMAGE", full_timeline_only=False),
    RuntimeAdapter("remotion", "4.0.550", ("src/index.tsx",), "remotion_license", _probe_remotion, "STUDIO_REMOTION_IMAGE",
                   full_timeline_only=False),
]}


def available_runtimes() -> dict[str, ProbeResult]:
    from .media.render_socket import socket_status

    endpoint = os.getenv("STUDIO_MOTION_SOCKET")
    remote = socket_status(endpoint) if endpoint else {}
    results = {}
    for adapter in ADAPTERS.values():
        try:
            if endpoint and adapter.id in {"manim", "remotion"}:
                image = remote.get(adapter.id)
                ready = bool(isinstance(image, str) and re.fullmatch("sha256:[0-9a-f]{64}", image)
                             and image == os.getenv(adapter.image_env) and (adapter.id != "remotion" or
                             os.getenv("STUDIO_REMOTION_LICENSE_DETERMINATION") in {"company_license", "free_tier_eligible"}))
                results[adapter.id] = ProbeResult(adapter.id, ready, "Pinned runsc worker" if ready else
                    "Motion service, license or image pin unavailable.", {"image": image} if ready else {})
            else:
                results[adapter.id] = adapter.probe()
        except Exception as exc:  # a broken probe means unavailable, never assumed working
            results[adapter.id] = ProbeResult(adapter.id, False, f"probe error: {type(exc).__name__}")
    return results


def preflight_required_runtime(execution):
    required = execution.get("required_runtime")
    if not required:
        return
    from .media.motion import isolated_runtime

    probe = available_runtimes().get(required)
    if not probe or not probe.available:
        detail = probe.detail if probe else "unknown renderer"
        raise Error("UNSUPPORTED_CAPABILITY", f"Required runtime {required} unavailable: {detail}", 409)
    if required in {"manim", "remotion"} and not isolated_runtime():
        raise Error("UNSUPPORTED_CAPABILITY", "The required motion renderer lacks runsc isolation.", 409)
    return probe


def commit_runtime(plan: dict, probes: dict[str, ProbeResult]) -> dict:
    runtime = plan.get("runtime")
    if runtime not in ADAPTERS:
        raise Error("UNSUPPORTED_CAPABILITY", "The proposed runtime is not registered.", 409)
    if not probes.get(runtime) or not probes[runtime].available:
        raise Error("UNSUPPORTED_CAPABILITY", f"{runtime} is not available on this deployment: "
                    f"{probes.get(runtime).detail if probes.get(runtime) else 'no probe'}", 409)
    return {"runtime": runtime, "adapter_version": ADAPTERS[runtime].version, "probe": probes[runtime].evidence,
            "locked_at": utcnow().isoformat(), "full_timeline_only": ADAPTERS[runtime].full_timeline_only}


def enforce_committed_runtime(committed: dict, manifest_runtime: str) -> None:
    if committed and committed.get("runtime") != manifest_runtime:
        raise Error("RUNTIME_LOCKED", "The production runtime is fixed after plan commitment.", 409)


def validate_runtime_package(committed, manifest, entries):
    """Map integrated profiles onto project v2 engines. Return required browser read digests."""
    engine = manifest["runtime"]["engine"]
    if engine in {"manim", "remotion"}:
        adapter = ADAPTERS[engine]
        runtime = manifest["runtime"]
        image = (committed.get("probe") or {}).get("image", "")
        if (not isinstance(image, str) or committed.get("runtime") != engine or committed.get("adapter_version") != adapter.version
                or not re.fullmatch(r"sha256:[a-f0-9]{64}", image) or image != os.getenv(adapter.image_env)):
            raise Error("RUNTIME_LOCKED", "Motion renderer or pinned image changed. Replan before rendering.", 409)
        if engine == "remotion" and os.getenv("STUDIO_REMOTION_LICENSE_DETERMINATION") not in {
                "free_tier_eligible", "company_license"}:
            raise Error("RUNTIME_NOT_READY", "Remotion license determination required.", 409)
        if (runtime["version"] != adapter.version or runtime["working_directory"] != "."
                or runtime["output"] != "video.mp4" or manifest["render_mode"] != "hybrid"
                or not re.fullmatch(f"avs-{engine} [A-Z][A-Za-z0-9_]{{0,63}}", runtime["render_command"])):
            raise Error("SOURCE_UNVERIFIED", "Invalid motion profile version, command or output.", 422)
        if ({"src/audio_gen.py", "audio_gen.py"} & entries.keys()
                and "audio/final_mix.wav" not in entries
                and not {"audio/music.wav", "audio/sfx.wav"}.issubset(entries)):
            raise Error("SOURCE_UNVERIFIED", "Package rendered motion audio stems with the synthesis source.", 422)
        files = {item["path"]: item["sha256"] for item in manifest["generated_source_files"]}
        if "avs-scenes.json" in entries:
            from .media.scene_motion import scene_ids
            ids = scene_ids(entries["avs-scenes.json"])
            roots = {f"scenes/{i:03}" for i in range(len(ids))}
            for name in entries:
                path = PurePosixPath(name)
                if (name.startswith("scenes/") and "/".join(path.parts[:2]) not in roots
                        or name in adapter.entrypoints):
                    raise Error("SOURCE_UNVERIFIED", "Unexpected entry in independent scene project.", 422)
            for index in range(len(ids)):
                prefix = f"scenes/{index:03}/"
                adapter.validate_files({k[len(prefix):]: v for k, v in files.items() if k.startswith(prefix)})
        else:
            adapter.validate_files(files)
        for name in entries:
            path = PurePosixPath(name)
            if ("node_modules" in path.parts or path.name in {"package.json", "manim.cfg", "avs-render.json"}
                    or path.name.startswith("remotion.config.") or path.suffix in {".so", ".node"}
                    or (path.suffix in {".js", ".jsx", ".ts", ".tsx", ".py", ".mjs"} and name not in files)):
                raise Error("SOURCE_UNVERIFIED", "Unpinned dependency, configuration or undeclared source.", 422)
    if committed.get("runtime") != "webgl_three_gsap":
        enforce_committed_runtime(committed, manifest["runtime"]["engine"])
        return set()
    if manifest["runtime"]["engine"] != "web_canvas" or (committed.get("probe") or {}).get("lock_sha256") != WEBGL_LOCK:
        raise Error("RUNTIME_LOCKED", "WebGL requires the committed browser engine and bundle.", 409)
    files = browser_bundle()
    if any(entries.get(name) != data for name, data in files.items()):
        raise Error("RUNTIME_LOCKED", "Include the complete pinned vendor directory without modifications.", 409)
    if not any(item["path"].endswith((".js", ".mjs", ".html")) and not item["path"].startswith("vendor/")
               for item in manifest["generated_source_files"]):
        raise Error("SOURCE_UNVERIFIED", "Vendor dependencies alone cannot establish source authorship.", 422)
    return {hashlib.sha256(data).hexdigest() for name, data in files.items() if name.endswith(".js")}


# ---------------------------------------------------------------------------------------------------------------------
# Scene fingerprints: separate visual and audio closures so audio-only edits need not re-render visuals.
# ---------------------------------------------------------------------------------------------------------------------


def scene_fingerprints(*, runtime: str, image: str, scene_id: str, source_files: dict[str, str], shared: dict[str, str],
                       frame_range: tuple[int, int], render_config: dict, audio_cues: list[dict], seed: int | None,
                       neighbours: tuple[str | None, str | None] = (None, None)) -> dict:
    visual = digest({"runtime": runtime, "image": image, "scene": scene_id, "source": source_files, "shared": shared,
                     "frames": list(frame_range), "config": render_config, "seed": seed,
                     "visual_cues": [c for c in audio_cues if c.get("visual_anchor")]})
    audio = digest({"scene": scene_id, "cues": audio_cues, "frames": list(frame_range)})
    transition = digest({"visual": visual, "neighbours": list(neighbours)})
    return {"visual": visual, "audio": audio, "transition": transition}


def invalidated(previous: dict[str, dict], current: dict[str, dict]) -> dict[str, set[str]]:
    """Return which layers of which scenes must be re-produced."""
    out = {"visual": set(), "audio": set(), "transition": set()}
    for scene, fp in current.items():
        old = previous.get(scene, {})
        for layer in out:
            if old.get(layer) != fp[layer]:
                out[layer].add(scene)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Manim adapter: agent-authored scene.py rendered in a pinned, network-disabled image.
# ---------------------------------------------------------------------------------------------------------------------


def render_manim(project_dir: Path, scene_class: str, out_dir: Path, *, width=640, height=360, fps=24,
                 image: str | None = None, timeout=600) -> dict:
    image = image or os.getenv("STUDIO_MANIM_IMAGE", "")
    docker = _docker()
    if not _SCENE.fullmatch(scene_class) or not (project_dir / "scene.py").is_file():
        raise Error("SPEC_INVALID", "Manim projects need scene.py and a CamelCase Scene class name.", 422)
    if not docker or not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
        raise Error("RUNTIME_NOT_READY", "Pin STUDIO_MANIM_IMAGE to an immutable image ID.", 409)
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tar = Path(tmp) / "p.tar"
        import tarfile
        with tarfile.open(tar, "w") as t:
            for file in sorted(project_dir.rglob("*")):
                if file.is_symlink():
                    raise Error("SPEC_INVALID", "Symlinks are not permitted in Manim projects.", 422)
                if file.is_file():
                    t.add(file, arcname=file.relative_to(project_dir).as_posix())
        script = (f"set -e; mkdir -p /tmp/p && tar -xf - -C /tmp/p && cd /tmp/p && "
                  f"manim render -q l --format mp4 -r {int(width)},{int(height)} --fps {int(fps)} "
                  f"--media_dir /tmp/media --disable_caching scene.py {scene_class} >/tmp/log 2>&1 || "
                  f"(cat /tmp/log >&2; exit 3); "
                  # Manim also emits one partial MP4 per animation. Require a single final scene.
                  f"set -- /tmp/media/videos/scene/*/{scene_class}.mp4; "
                  'test "$#" -eq 1 && test -s "$1" && test ! -L "$1" && cat "$1"')
        with tar.open("rb") as stdin:
            out = subprocess.run([docker, "run", "--rm", "-i", "--pull=never", "--network=none", "--read-only",
                                  "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534",
                                  "--memory=2048m", "--pids-limit=256", "--tmpfs=/tmp:rw,size=1024m",
                                  "--env", "HOME=/tmp", "--entrypoint", "sh", image, "-c", script],
                                 stdin=stdin, capture_output=True, timeout=timeout)
    if out.returncode or not out.stdout.startswith(b"\x00\x00\x00") or b"ftyp" not in out.stdout[:12]:
        raise Error("RENDER_FAILED", "Manim render failed: " + out.stderr.decode(errors="replace")[-800:], 422)
    video = out_dir / "video.mp4"
    video.write_bytes(out.stdout)
    receipt = {"runtime": "manim", "image": image, "scene": scene_class, "fps": fps, "size": [width, height],
               "mp4_sha256": hashlib.sha256(out.stdout).hexdigest()}
    (out_dir / "render-receipt.json").write_bytes(canonical(receipt))
    return receipt


def describe() -> str:
    return json.dumps({k: {"version": a.version, "license_gate": a.license_gate} for k, a in ADAPTERS.items()})
