"""Graph 3 isolated visual render for one project or independent scene. Only trusted worker commands cross the container boundary."""
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
import time
from fractions import Fraction
from math import ceil
from threading import Thread

from ..contracts import Error
from . import motion_guard
from .render_socket import INPUT_LIMIT, OUTPUT_LIMIT, execute, socket_path, socket_status


def isolated_runtime():
    if endpoint := os.getenv("STUDIO_MOTION_SOCKET"):
        return "runsc" if any(socket_status(endpoint).get(k) for k in ("manim", "remotion")) else None
    if socket_path() or not shutil.which("docker"):
        return None
    try:
        result = subprocess.run(["docker", "info", "--format", "{{json .Runtimes}}"],
                                capture_output=True, timeout=15, check=True)
        return "runsc" if "runsc" in json.loads(result.stdout) else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


_SCRIPT = """
set -eu
export HOME=/tmp
mkdir /tmp/project
cd /tmp/project
tar -xf - --no-same-owner --no-same-permissions
if [ "$1" = manim ]; then
  manim render --renderer cairo --format mp4 --disable_caching --media_dir /tmp/media \
    -r "$3,$4" --fps "$5" -o /tmp/result.mp4 scene.py "$2" >/tmp/log 2>&1
else
  ln -s /opt/remotion/node_modules node_modules
  node_modules/.bin/remotion render src/index.tsx "$2" /tmp/result.mp4 \
    --browser-executable=/opt/remotion/chrome --concurrency=1 --log=error --codec=h264 --muted >/tmp/log 2>&1
fi
test -f /tmp/result.mp4
cat /tmp/result.mp4
"""


def _execute(command, source, output, timeout, progress, total):
    overflow = []
    with subprocess.Popen(command, stdin=source, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        def collect():
            with output.open("xb") as stream:
                while chunk := child.stdout.read(65536):
                    if stream.tell() + len(chunk) > OUTPUT_LIMIT:
                        overflow.append(True)
                        child.kill()
                        return
                    stream.write(chunk)

        reader = Thread(target=collect, daemon=True)
        reader.start()
        try:
            deadline = time.monotonic() + timeout
            while child.poll() is None:
                if progress:
                    progress(0, total)
                if time.monotonic() >= deadline:
                    raise Error("RENDER_TIMEOUT", "Motion render exceeded its deadline.", 504)
                try:
                    child.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if child.poll() is None or overflow:
                child.kill()
            reader.join()
        if overflow or child.returncode:
            raise Error("RENDER_FAILED", "Isolated motion render failed. Check entry, fonts and dependencies.", 422)


def render_motion(project, output, lock, runtime, settings, duration, progress):
    isolation = isolated_runtime()
    if not isolation:
        raise Error("RUNTIME_NOT_READY", "Motion rendering requires a dedicated runsc worker.", 503)
    engine = runtime["engine"]
    image = lock["probe"]["image"]
    identity = runtime["render_command"].split()[1]
    width, height, fps = (settings[k] for k in ("width", "height", "fps"))
    total = round(fps * duration)
    props = dict(width=width, height=height, fps=fps, frames=total)
    if endpoint := os.getenv("STUDIO_MOTION_SOCKET"):
        execute(project, {"motion.mp4": output}, profile=engine, timeout=1800, endpoint=endpoint,
                heartbeat=(lambda: progress(0, total)) if progress else None, duration=duration, image=image,
                identity=identity, width=width, height=height, fps=fps)
    else:
        _local_render(project, output, props, engine, identity, image, isolation, duration, progress)
    return _verify_visual(output, props, runtime, image, identity, isolation, progress)


def _local_render(project, output, props, engine, identity, image, isolation, duration, progress, *, timeout=1800):
    width, height, fps, total = (props[k] for k in ("width", "height", "fps", "frames"))
    (project / "avs-render.json").write_text(json.dumps(props), "utf8")
    deadline = min(1800, ceil(min(timeout, max(120, duration * 15))))
    if deadline < 1:
        raise Error("RENDER_TIMEOUT", "No time remaining for render.", 504)
    with tempfile.TemporaryFile() as source:
        with tarfile.open(fileobj=source, mode="w") as archive:
            for file in sorted(project.rglob("*")):
                if file.is_symlink() or source.tell() + file.stat().st_size > INPUT_LIMIT:
                    raise Error("ARTIFACT_INVALID", "Unsafe or oversized motion input.", 422)
                if file.is_file():
                    archive.add(file, arcname=file.relative_to(project).as_posix(), recursive=False)
        source.seek(0)
        with motion_guard.attempt() as (name, label):
            command = ["docker", "run", "--rm", "-i", "--name", name, "--label", label, "--runtime", isolation, "--pull=never",
                       "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                       "--user=65534:65534", "--cpus=2", "--memory=2048m", "--pids-limit=256",
                       "--tmpfs=/tmp:rw,nosuid,nodev,size=1024m", "--entrypoint=/usr/bin/timeout", image,
                       "--signal=KILL", str(deadline), "/bin/sh", "-c", _SCRIPT,
                       "avs", engine, identity, str(width), str(height), str(fps)]
            _execute(command, source, output, deadline, progress, total)


def _verify_visual(output, props, runtime, image, identity, isolation, progress):
    width, height, fps, total = (props[k] for k in ("width", "height", "fps", "frames"))
    try:
        probe = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-f", "mov",
                                "-count_frames", "-show_entries", "stream=width,height,avg_frame_rate,nb_read_frames,codec_name",
                                "-of", "json", str(output)], timeout=90, capture_output=True, check=True)
        stream, = json.loads(probe.stdout)["streams"]
        if (stream["codec_name"] != "h264" or (stream["width"], stream["height"]) != (width, height)
                or Fraction(stream["avg_frame_rate"]) != fps or int(stream["nb_read_frames"]) != total):
            raise ValueError
    except (ValueError, KeyError, ZeroDivisionError, subprocess.SubprocessError):
        raise Error("RENDER_FAILED", "Expected a silent H.264 visual matching the exact timeline and dimensions.", 422) from None
    if progress:
        progress(total, total)
    with output.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    return dict(props, image=image, isolation=isolation, identity=identity, version=runtime["version"], visual_sha256=sha)
