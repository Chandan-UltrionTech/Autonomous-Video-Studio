"""Independent, content-addressed visual cuts for managed motion projects."""
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..contracts import Error
from ..manifest import extract_entries
from ..runtime_adapters import scene_fingerprints
from .motion import _verify_visual, isolated_runtime, render_motion
from .render_socket import OUTPUT_LIMIT


def scene_ids(raw):
    try:
        data = json.loads(raw)
        ids = data["scene_ids"]
        if (data != {"schema_version": "1.0.0", "scene_ids": ids} or not isinstance(ids, list)
                or not 1 <= len(ids) <= 64 or not all(isinstance(s, str) and s for s in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError
        return ids
    except (ValueError, KeyError, TypeError, RecursionError):
        raise Error("SOURCE_UNVERIFIED", "Invalid independent motion scene map.", 422) from None


def _hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _restore(folder, output):
    if folder is None or not folder.exists():
        return False
    try:
        source = folder / "visual.mp4"
        if source.stat().st_size > OUTPUT_LIMIT or source.is_symlink() or folder.is_symlink():
            raise ValueError
        shutil.copyfile(source, output)
        if _hash(output) != (folder / "sha256").read_text("ascii"):
            raise ValueError
    except (OSError, ValueError):
        raise Error("ARTIFACT_INVALID", "Motion scene cache integrity check failed.", 409) from None
    return True


def _publish(folder, output, sha):
    folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        staged = Path(temp) / "entry"
        staged.mkdir()
        shutil.copyfile(output, staged / "visual.mp4")
        (staged / "sha256").write_text(sha, "ascii")
        try:
            staged.rename(folder)
        except OSError:
            if not folder.is_dir() or _hash(folder / "visual.mp4") != sha:
                raise Error("ARTIFACT_INVALID", "Conflicting concurrent scene cache entry.", 409) from None


def _assemble(parts, output, fps, progress, total):
    # Force MOV demuxing on each untrusted input. Never interpret provider concat scripts.
    args = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n"]
    filters = []
    for i, part in enumerate(parts):
        args += ["-protocol_whitelist", "file", "-threads", "1", "-f", "mov", "-i", str(part)]
        filters.append(f"[{i}:v]setpts=PTS-STARTPTS,format=yuv420p[v{i}]")
    chain = "".join(f"[v{i}]" for i in range(len(parts)))
    filters.append(f"{chain}concat=n={len(parts)}:v=1:a=0,setpts=N/({fps}*TB)[out]")
    args += ["-filter_complex", ";".join(filters), "-map", "[out]", "-r", str(fps), "-an",
             "-c:v", "libx264", "-threads", "2", "-crf", "0", "-preset", "ultrafast", str(output)]
    with subprocess.Popen(args, stderr=subprocess.DEVNULL) as proc:
        try:
            for _ in range(900):
                try:
                    if proc.wait(timeout=1) == 0:
                        return
                    break
                except subprocess.TimeoutExpired:
                    if progress:
                        progress(total - 1, total)
            raise Error("RENDER_FAILED", "Motion scene assembly failed or timed out.", 422)
        finally:
            if proc.poll() is None:
                proc.kill()


def render_scenes(entries, output, lock, runtime, settings, spec, progress, cache):
    ids = scene_ids(entries["avs-scenes.json"])
    scenes = spec["scenes"]
    if ids != [s["id"] for s in scenes]:
        raise Error("SOURCE_UNVERIFIED", "Motion scene IDs must match the ordered video specification.", 422)
    isolation = isolated_runtime()
    if not isolation:
        raise Error("RUNTIME_NOT_READY", "Motion rendering requires a dedicated runsc worker.", 503)
    width, height, fps = (settings[k] for k in ("width", "height", "fps"))
    total = round(spec["duration_target_seconds"] * fps)
    image = lock["probe"]["image"]
    identity = runtime["render_command"].split()[1]
    shared = {k: v for k, v in entries.items() if k.startswith(("shared/", "assets/"))
              and not k.startswith("assets/audio/")}
    shared_hashes = {k: hashlib.sha256(v).hexdigest() for k, v in shared.items()}
    parts, receipts = [], []
    start = 0
    for i, scene in enumerate(scenes):
        end = round(scene["end_seconds"] * fps)
        if round(scene["start_seconds"] * fps) != start or end <= start or end > total:
            raise Error("SPEC_INVALID", "Scene boundaries must partition the frame budget.", 422)
        if end - start > fps * 180:
            raise Error("SPEC_INVALID", "A motion chapter exceeds 180 seconds.", 422)
        prefix = f"scenes/{i:03}/"
        local = {k[len(prefix):]: v for k, v in entries.items() if k.startswith(prefix)}
        if not local or shared.keys() & local.keys():
            raise Error("SOURCE_UNVERIFIED", "Missing or conflicting scene inputs.", 422)
        inputs = shared | local
        props = dict(width=width, height=height, fps=fps, frames=end - start)
        key = scene_fingerprints(
            runtime=runtime["engine"], image=image, scene_id=scene["id"],
            source_files={k: hashlib.sha256(v).hexdigest() for k, v in local.items()}, shared=shared_hashes,
            frame_range=(0, end - start), render_config={"profile": 1, "runtime": runtime, "isolation": isolation, **props},
            audio_cues=[], seed=None,
        )["visual"]
        folder = cache / key if cache else None
        part = output.parent / f"cut-{i:03}.mp4"
        if progress:
            progress(start, total)
        reused = _restore(folder, part)
        if reused:
            receipt = _verify_visual(part, props, runtime, image, identity, isolation, None)
        else:
            project = output.parent / f"cut-{i:03}"
            project.mkdir()
            extract_entries(inputs, project)

            def report(done, count, offset=start):
                if progress:
                    progress(min(total - 1, offset + done), total)

            receipt = render_motion(project, part, lock, runtime, settings, (end - start) / fps, report)
            if folder:
                _publish(folder, part, receipt["visual_sha256"])
        receipts.append(dict(scene_id=ids[i], start_frame=start, end_frame=end, fingerprint=key,
                             visual_sha256=receipt["visual_sha256"], reused=reused))
        parts.append(part)
        start = end
    if start != total:
        raise Error("SPEC_INVALID", "Motion scene coverage is incomplete.", 422)
    _assemble(parts, output, fps, progress, total)
    props = dict(width=width, height=height, fps=fps, frames=total)
    return _verify_visual(output, props, runtime, image, identity, isolation, progress) | {"scenes": receipts}
