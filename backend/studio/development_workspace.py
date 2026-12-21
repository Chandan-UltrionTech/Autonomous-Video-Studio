"""Attempt-scoped snapshots and mediated tool dispatch for the self-managed coding loop."""
import base64
import hashlib
import io
import json
import os
import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath

from .contracts import Error
from .development import _run

ACTIONS = ("python", "node", "typescript", "media", "preview")
TOOL = {
    "type": "function", "name": "development_preview",
    "description": "Run an offline experiment on current project files. For preview use index.html and seconds. "
                   "Other actions execute or inspect one relative file. Temporary guest edits are discarded.",
    "parameters": {"type": "object", "additionalProperties": False,
                   "properties": {"action": {"type": "string", "enum": list(ACTIONS)},
                                  "path": {"type": "string"}, "seconds": {"type": "number"}},
                   "required": ["action", "path", "seconds"]},
}

# This bootstrap is only an argument to python3 in the isolated guest.
GUEST = r"""
import io,json,os,subprocess,sys,zipfile
from pathlib import Path
os.chdir('/tmp')
os.environ['HOME']='/tmp'
action,path,seconds=sys.argv[1:]
if action=='probe':
    for cli in ('node','tsc','ffmpeg','ffprobe'):
        subprocess.run([cli,'-version' if cli.startswith('ff') else '--version'],check=True,stdout=subprocess.DEVNULL)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b=p.chromium.launch()
        b.close()
    print('ready')
    sys.exit()
with zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())) as z:
    z.extractall('/tmp/project')
os.chdir('/tmp/project')
if action=='preview':
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b=p.chromium.launch(args=['--allow-file-access-from-files'])
        page=b.new_page(viewport={'width':360,'height':640})
        page.goto(Path('index.html').resolve().as_uri(),timeout=8000)
        page.wait_for_function('window.__AVS_READY__ === true',timeout=4000)
        duration=float(json.loads(Path('video_spec.json').read_text())['duration_target_seconds'])
        page.evaluate('([t,d])=>window.__AVS_RENDER_FRAME__(Math.round(t*24),t,d,360,640)',[float(seconds),duration])
        sys.stdout.buffer.write(page.screenshot(type='jpeg',quality=75))
        b.close()
else:
    command={'python':['python3','-B'], 'node':['node'], 'typescript':['tsc','--noEmit','--skipLibCheck'],
             'media':['ffprobe','-v','error','-show_streams','-show_format']}[action]
    with open('/tmp/results','wb') as log:
        result=subprocess.run(command+['./'+path],stdin=subprocess.DEVNULL,stdout=log,stderr=log,timeout=15)
    with open('/tmp/results','rb') as log:
        print(json.dumps({'exit_code':result.returncode,'output':log.read(2048).decode('utf8','replace')}))
"""


def configuration():
    image = os.getenv("STUDIO_DEV_IMAGE", "")
    docker = shutil.which("docker.exe" if os.name == "nt" else "docker")
    if os.getenv("STUDIO_DEV_PREVIEWS") != "1" or not docker or not re.fullmatch("sha256:[a-f0-9]{64}", image):
        raise Error("RUNTIME_NOT_READY", "Offline development previews are disabled.", 409)
    return docker, image


def probe():
    docker, image = configuration()
    if _run(docker, image, "python3", b"", probe=True,
            guest_args=["-I", "-c", GUEST, "probe", "", "0"]).strip() != b"ready":
        raise Error("RUNTIME_NOT_READY", "Development toolchain check failed.", 409)
    return image


def snapshot(project: Path):
    if project.is_symlink() or not project.is_dir():
        raise Error("ARTIFACT_INVALID", "Invalid development workspace.", 422)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for file in sorted(project.rglob("*")):
            if file.is_symlink() or file.is_junction() or not file.resolve().is_relative_to(project.resolve()):
                raise Error("ARTIFACT_INVALID", "Unsafe development input.", 422)
            if file.is_dir():
                continue
            name = file.relative_to(project).as_posix()
            if (not file.is_file() or len(archive.filelist) >= 200 or ":" in name or "\\" in name
                    or buffer.tell() + file.stat().st_size > 16 * 1024**2):
                raise Error("ARTIFACT_INVALID", "Development input violates workspace limits.", 422)
            archive.writestr(zipfile.ZipInfo(name), file.read_bytes())
    return buffer.getvalue()


def experiment(root, image, args, index):
    docker, active = configuration()
    if image != active or not 1 <= index <= 4:
        raise Error("SKILL_BLOCKED", "Development allowance unavailable or image changed.", 409)
    action, path, seconds = (args.get(k) for k in ("action", "path", "seconds"))
    if (action not in ACTIONS or not isinstance(path, str) or not path or len(path) > 240
            or PurePosixPath(path).is_absolute() or ".." in PurePosixPath(path).parts
            or any(c in path for c in ("\\", ":", "\x00")) or type(seconds) not in (int, float)
            or not 0 <= seconds <= 600 or (action == "preview" and path != "index.html")):
        raise Error("SKILL_INVALID", "Invalid development action or relative file.", 422)
    content = snapshot(root / "project")
    digest = hashlib.sha256(content).hexdigest()
    folder = root / "experiments" / str(index)
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "project.zip").write_bytes(content)
    if hashlib.sha256((folder / "project.zip").read_bytes()).hexdigest() != digest:
        raise Error("ARTIFACT_INVALID", "Workspace snapshot changed.", 409)
    metadata = {"snapshot_sha256": digest, "image": image, "action": action, "seconds": seconds, "path": path}
    (folder / "request.json").write_text(json.dumps(metadata))
    result = _run(docker, image, "python3", content, guest_args=["-I", "-c", GUEST, action, path, str(seconds)],
                  max_bytes=256000 if action == "preview" else 16384, cancel=root / "cancel.requested")
    if action == "preview" and not (result.startswith(b"\xff\xd8") and result.endswith(b"\xff\xd9")):
        raise Error("ARTIFACT_INVALID", "Preview did not produce a JPEG.", 422)
    (folder / ("preview.jpg" if action == "preview" else "output.txt")).write_bytes(result)
    metadata["output_sha256"] = hashlib.sha256(result).hexdigest()
    (folder / "receipt.json").write_text(json.dumps(metadata))
    if action == "preview":
        return [{"type": "input_image", "image_url": "data:image/jpeg;base64," + base64.b64encode(result).decode()}]
    return result.decode("utf8", "replace")[:4096]
