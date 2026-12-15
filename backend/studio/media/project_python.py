"""Execute generated Python in a disposable, networkless container."""

import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path
from uuid import uuid4

from ..contracts import Error
from .audio import child_env
from .render_socket import execute, socket_path, socket_status

_MAX_OUTPUT = 128 * 1024**2
_MAX_INPUT = 192 * 1024**2
_CONTAINER_RUNNER = """
import os
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

project = Path("/job/project")
project.mkdir()
with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as archive:
    archive.extractall(project, filter="data")
os.chdir(project)
out = Path("/job/output")
out.mkdir()
output_fd = os.open(out, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
script, timeout, output_count, *rest = sys.argv[1:]
outputs, args = rest[:int(output_count)], rest[int(output_count):]
subprocess.run(
    [sys.executable, "-B", script, *args],
    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    check=True, timeout=int(timeout),
)
maximum = 128 * 1024**2
written = 0
with zipfile.ZipFile(sys.stdout.buffer, "w") as result:
    for name in outputs:
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=output_fd)
        except FileNotFoundError:
            continue
        with os.fdopen(fd, "rb") as stream:
            details = os.fstat(stream.fileno())
            if not stat.S_ISREG(details.st_mode):
                raise ValueError("Invalid output file")
            body = stream.read(maximum - written + 1)
        written += len(body)
        if written > maximum:
            raise ValueError("Output exceeds the limit")
        result.writestr(name, body)
os.close(output_fd)
"""


def _configuration() -> tuple[str, str] | None:
    docker = shutil.which("docker.exe" if os.name == "nt" else "docker")
    image = os.getenv("STUDIO_PYTHON_SANDBOX_IMAGE", "")
    if docker and re.fullmatch(r"(?:[A-Za-z0-9][A-Za-z0-9_.:/-]*@)?sha256:[a-f0-9]{64}", image):
        return docker, image
    return None


def python_sandbox_ready() -> bool:
    if socket_path():
        return socket_status().get("python_frame") is True
    runtime = _configuration()
    if not runtime:
        return False
    try:
        return subprocess.run(
            [runtime[0], "image", "inspect", runtime[1]], stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3, check=False,
        ).returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def run_project_python(
    project: Path, script: Path, args: list[str], outputs: dict[str, Path], *, timeout: int,
) -> None:
    if socket_path():
        execute(
            project, outputs, profile="python_frame", timeout=timeout,
            script=script.relative_to(project).as_posix(), args=args,
        )
        return
    configuration = _configuration()
    if not configuration:
        raise Error("RUNTIME_NOT_READY", "This project needs a configured isolated Python render runtime.", 503)
    docker, image = configuration
    name = f"avs-render-{uuid4().hex}"
    command = [
        docker, "run", "--rm", "--name", name, "--pull", "never", "--interactive",
        "--network", "none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--user", "65534:65534", "--pids-limit", "64", "--memory", "768m", "--cpus", "2",
        "--tmpfs", "/job:rw,nosuid,nodev,noexec,size=384m,uid=65534,gid=65534,mode=0700",
        "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=32m", "--entrypoint", "python", image,
        "-I", "-c", _CONTAINER_RUNNER, script.relative_to(project).as_posix(), str(timeout),
        str(len(outputs)), *outputs, *args,
    ]
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as result:
        with tarfile.open(fileobj=source, mode="w") as archive:
            for file in sorted(project.rglob("*")):
                if file.is_symlink():
                    raise Error("ARTIFACT_INVALID", "A symbolic link was found in the render input.", 422)
                if file.is_file():
                    archive.add(file, arcname=file.relative_to(project), recursive=False)
                    if source.tell() > _MAX_INPUT:
                        raise Error("ARTIFACT_INVALID", "The isolated Python input exceeded the size limit.", 422)
        source.seek(0)
        try:
            completed = subprocess.run(
                command, stdin=source, stdout=result, stderr=subprocess.DEVNULL,
                env=child_env(), timeout=timeout + 20, check=False,
            )
        except subprocess.TimeoutExpired:
            try:
                subprocess.run(
                    [docker, "rm", "--force", name], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, env=child_env(), timeout=10, check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
            raise Error("RENDER_FAILED", "The isolated Python renderer timed out.", 422) from None
        except OSError:
            raise Error("RUNTIME_NOT_READY", "The isolated Python runtime could not be started.", 503) from None
        if completed.returncode == 125:
            raise Error("RUNTIME_NOT_READY", "The isolated Python runtime or approved image is unavailable.", 503)
        if completed.returncode:
            raise Error("SOURCE_UNVERIFIED", "Generated Python failed inside the isolated render runtime.", 422)
        if result.seek(0, os.SEEK_END) > _MAX_OUTPUT + 4096:
            raise Error("ARTIFACT_INVALID", "The isolated Python output exceeded the size limit.", 422)
        result.seek(0)
        try:
            with zipfile.ZipFile(result) as archive:
                records = archive.infolist()
                if any(record.filename not in outputs for record in records) or sum(r.file_size for r in records) > _MAX_OUTPUT:
                    raise zipfile.BadZipFile
                for record in records:
                    outputs[record.filename].write_bytes(archive.read(record))
        except (RuntimeError, zipfile.BadZipFile):
            raise Error("ARTIFACT_INVALID", "The isolated Python runtime returned invalid outputs.", 422) from None
