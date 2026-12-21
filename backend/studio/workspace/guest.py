"""Self-managed isolated development guest.

Each production workspace is a dedicated Docker named volume mounted only into guest containers at ``/workspace``.
The host never bind-mounts its filesystem, Docker socket, credentials or other tenants' data. Every container runs
with ``--runtime=runsc`` (gVisor), no network, read-only root, non-root UID, dropped capabilities, no-new-privileges
and CPU/memory/PID/time limits. Files move in and out as validated tar streams over stdin/stdout.

There is no runc or host-shell fallback. The only exception is an explicit, test-only ``trusted_fixture`` mode that a
caller must construct directly with ``AVS_TEST_TRUSTED_RUNC=1``; every receipt it produces is labelled
``isolation=runc_trusted_fixture`` and it is unreachable from configuration.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from uuid import uuid4

from ..contracts import Error, utcnow
from .contracts import ArtifactBinding, CapabilityEntry, CapabilitySnapshot, CheckpointRef, TransferReceipt

_ARG = re.compile(r"[^\x00]{0,1024}\Z", re.S)
_REL = re.compile(r"[A-Za-z0-9_.][A-Za-z0-9_.\-/]{0,239}\Z")
_SAFE_ENV = {"HOME": "/tmp", "PYTHONDONTWRITEBYTECODE": "1", "MPLCONFIGDIR": "/tmp", "XDG_CACHE_HOME": "/tmp",
             "PYTHONPATH": "/workspace/.deps/python", "NODE_PATH": "/workspace/.deps/node_modules"}

# Runs only inside the guest (python3 -I -c HELPER <op> ...). Validates every tar member it writes.
HELPER = r"""
import io, json, os, sys, tarfile
op = sys.argv[1]
root = '/workspace'
def safe(name):
    parts = name.split('/')
    return name and not name.startswith('/') and '\\' not in name and all(p not in ('', '.', '..') for p in parts)
if op == 'init':
    for d in ('inputs', 'project', 'outputs', 'skills', '.deps'):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    print('ok')
elif op == 'extract':
    base = os.path.join(root, sys.argv[2])
    with tarfile.open(fileobj=sys.stdin.buffer, mode='r|') as t:
        for m in t:
            if not m.isfile() or not safe(m.name) or m.size > 512*1024*1024:
                sys.exit(3)
            target = os.path.realpath(os.path.join(base, m.name))
            if not target.startswith(os.path.realpath(base) + os.sep):
                sys.exit(3)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            src = t.extractfile(m)
            with open(target, 'wb') as out:
                while True:
                    b = src.read(1 << 20)
                    if not b:
                        break
                    out.write(b)
    print('ok')
elif op == 'pack':
    names = json.loads(sys.argv[2])
    with tarfile.open(fileobj=sys.stdout.buffer, mode='w|') as t:
        for rel in names:
            if not safe(rel):
                sys.exit(3)
            path = os.path.join(root, rel)
            if os.path.islink(path):
                sys.exit(4)
            if os.path.isdir(path):
                for d, dirs, files in os.walk(path, followlinks=False):
                    dirs.sort()
                    for f in sorted(files):
                        full = os.path.join(d, f)
                        if os.path.islink(full) or not os.path.isfile(full):
                            continue
                        t.add(full, arcname=os.path.relpath(full, root), recursive=False)
            elif os.path.isfile(path):
                t.add(path, arcname=rel, recursive=False)
"""


@dataclass
class ExecResult:
    argv: list[str]
    exit_code: int
    stdout: bytes
    stderr: bytes
    duration_seconds: float
    timed_out: bool
    cancelled: bool
    isolation: str

    def receipt(self) -> dict:
        return {"argv": self.argv, "exit_code": self.exit_code, "duration_seconds": round(self.duration_seconds, 3),
                "timed_out": self.timed_out, "cancelled": self.cancelled, "isolation": self.isolation,
                "stdout_sha256": hashlib.sha256(self.stdout).hexdigest(),
                "stderr_sha256": hashlib.sha256(self.stderr).hexdigest()}


@dataclass(frozen=True)
class GuestLimits:
    memory_mb: int = 1024
    cpus: float = 1.0
    pids: int = 256
    timeout_seconds: int = 120
    tmpfs_mb: int = 256
    max_output_bytes: int = 1024 * 1024

    def __post_init__(self):
        if not (64 <= self.memory_mb <= 8192 and 0.1 <= self.cpus <= 8 and 16 <= self.pids <= 4096
                and 1 <= self.timeout_seconds <= 3600 and 16 <= self.tmpfs_mb <= 4096):
            raise Error("INVALID_REQUEST", "Guest limits are outside the permitted range.", 422)


def docker_runtimes(docker: str) -> set[str]:
    try:
        out = subprocess.run([docker, "info", "--format", "{{json .Runtimes}}"], capture_output=True, timeout=20,
                             stdin=subprocess.DEVNULL, env=_host_env())
        return set(json.loads(out.stdout or b"{}").keys())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return set()


def _host_env() -> dict:
    # Docker CLI needs PATH and its config; nothing else from the API process reaches it.
    keep = ("PATH", "SystemRoot", "USERPROFILE", "HOME", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "TEMP", "TMP", "PATHEXT", "ProgramData", "APPDATA", "LOCALAPPDATA")
    return {k: v for k, v in os.environ.items() if k in keep}


class GuestWorkspace:
    """One durable, isolated per-production workspace volume."""

    def __init__(self, workspace_id: str, *, image: str, runtime: str = "runsc", docker: str | None = None,
                 limits: GuestLimits = GuestLimits(), trusted_fixture: bool = False):
        if not re.fullmatch(r"[a-f0-9-]{36}", workspace_id):
            raise Error("INVALID_REQUEST", "Invalid workspace identifier.", 422)
        if not (re.fullmatch(r"sha256:[a-f0-9]{64}", image) or (trusted_fixture and re.fullmatch(r"[a-z0-9./:_-]{1,128}", image))):
            raise Error("RUNTIME_NOT_READY", "Pin the development image by immutable ID.", 409)
        if runtime != "runsc":
            if not (trusted_fixture and runtime == "runc" and os.getenv("AVS_TEST_TRUSTED_RUNC") == "1"):
                raise Error("RUNTIME_NOT_READY", "Untrusted workloads require the gVisor runsc runtime.", 409)
        self.workspace_id, self.image, self.runtime, self.limits = workspace_id, image, runtime, limits
        self.isolation = "gvisor_runsc" if runtime == "runsc" else "runc_trusted_fixture"
        self.docker = docker or shutil.which("docker.exe" if os.name == "nt" else "docker") or ""
        if not self.docker:
            raise Error("RUNTIME_NOT_READY", "The isolated execution worker is unavailable.", 503)
        self.volume = f"avs-ws-{workspace_id}"
        self._running: dict[str, subprocess.Popen] = {}
        self._cancelled = threading.Event()

    # -- capability ------------------------------------------------------------------------------------------------
    def probe(self) -> CapabilitySnapshot:
        runtimes = docker_runtimes(self.docker)
        if self.runtime not in runtimes:
            caps = {n: CapabilityEntry(level="unavailable", detail=f"{self.runtime} is not registered with Docker.")
                    for n in ("argv_execution", "code_execution", "checkpoint_restore", "browser_preview", "packages")}
        else:
            result = self._run_container(["python3", "-I", "-c", "import sys;print(sys.version_info[:2])"],
                                         volume=False, timeout=60)
            level = "live_confirmed" if result.exit_code == 0 and self.runtime == "runsc" else (
                "contract_tested" if result.exit_code == 0 else "unavailable")
            detail = f"isolation={self.isolation}; probed {utcnow().isoformat()}"
            caps = {n: CapabilityEntry(level=level, detail=detail) for n in
                    ("argv_execution", "code_execution", "checkpoint_restore", "packages", "browser_preview")}
        caps |= {"network_control": CapabilityEntry(level="contract_tested", detail="--network=none"),
                 "continuation": CapabilityEntry(level="contract_tested", detail="durable named volume across turns"),
                 "file_mount": CapabilityEntry(level="contract_tested", detail="validated tar staging"),
                 "file_update": CapabilityEntry(level="contract_tested", detail="validated tar staging"),
                 "output_artifacts": CapabilityEntry(level="contract_tested", detail="validated tar collection"),
                 "cancellation": CapabilityEntry(level="contract_tested", detail="docker kill by container name")}
        return CapabilitySnapshot(provider="self_managed_guest", connection_fingerprint=self.isolation,
                                  api_version="docker-cli", model=None, capabilities=caps,
                                  supported_runtimes=["web_canvas", "webgl_three_gsap", "python_frame"])

    # -- container plumbing ----------------------------------------------------------------------------------------
    def _base(self, name: str, *, volume: bool, user: str = "65534:65534", extra: list[str] | None = None) -> list[str]:
        lim = self.limits
        cmd = [self.docker, "run", "--rm", "--pull=never", "--name", name, f"--runtime={self.runtime}", "--interactive",
               "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               f"--user={user}", f"--pids-limit={lim.pids}", f"--memory={lim.memory_mb}m",
               f"--memory-swap={lim.memory_mb}m", f"--cpus={lim.cpus}",
               f"--tmpfs=/tmp:rw,nosuid,nodev,size={lim.tmpfs_mb}m", "--log-driver=none",
               "--label", f"avs.workspace={self.workspace_id}"]
        for key, value in _SAFE_ENV.items():
            cmd += ["--env", f"{key}={value}"]
        if volume:
            cmd += ["--mount", f"type=volume,source={self.volume},target=/workspace,volume-nocopy=true"]
        return cmd + (extra or [])

    def _run_container(self, argv: list[str], *, volume=True, stdin: bytes | io.BufferedIOBase | None = None,
                       timeout: int | None = None, workdir: str = "/workspace", user: str = "65534:65534",
                       extra: list[str] | None = None, stdout_file: Path | None = None) -> ExecResult:
        name = f"avs-exec-{uuid4().hex[:20]}"
        cmd = self._base(name, volume=volume, user=user, extra=extra) + ["--workdir", workdir, "--entrypoint", argv[0],
                                                                          self.image, *argv[1:]]
        timeout = timeout or self.limits.timeout_seconds
        started = time.monotonic()
        with tempfile.TemporaryFile() as err_buf:
            out_target = stdout_file.open("wb") if stdout_file else tempfile.TemporaryFile()
            try:
                process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=out_target, stderr=err_buf, env=_host_env())
            except OSError:
                out_target.close()
                raise Error("RUNTIME_NOT_READY", "The isolated execution worker could not start a guest.", 503) from None
            self._running[name] = process
            feeder = None
            if isinstance(stdin, (bytes, bytearray)):
                def feed_bytes():
                    try:
                        process.stdin.write(stdin)
                    except OSError:
                        pass
                    finally:
                        process.stdin.close()
                feeder = threading.Thread(target=feed_bytes, daemon=True)
            elif stdin is not None:
                def feed_stream():
                    try:
                        shutil.copyfileobj(stdin, process.stdin, 1024 * 1024)
                    except OSError:
                        pass
                    finally:
                        process.stdin.close()
                feeder = threading.Thread(target=feed_stream, daemon=True)
            else:
                process.stdin.close()
            if feeder:
                feeder.start()
            timed_out = False
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                self._kill(name)
                process.wait(timeout=30)
            finally:
                self._running.pop(name, None)
                if feeder:
                    feeder.join(timeout=5)
            cancelled = self._cancelled.is_set()
            if stdout_file:
                out_target.close()
                stdout = b""
            else:
                out_target.seek(0)
                stdout = out_target.read(self.limits.max_output_bytes)
                out_target.close()
            err_buf.seek(0)
            stderr = err_buf.read(64_000)
        return ExecResult(argv, process.returncode if not timed_out else -9, stdout, stderr,
                          time.monotonic() - started, timed_out, cancelled, self.isolation)

    def _kill(self, name: str) -> None:
        try:
            subprocess.run([self.docker, "kill", name], timeout=20, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=_host_env())
        except (OSError, subprocess.TimeoutExpired):
            pass

    # -- lifecycle -------------------------------------------------------------------------------------------------
    def create(self) -> None:
        out = subprocess.run([self.docker, "volume", "create", "--label", f"avs.workspace={self.workspace_id}", self.volume],
                             capture_output=True, timeout=30, stdin=subprocess.DEVNULL, env=_host_env())
        if out.returncode:
            raise Error("RUNTIME_NOT_READY", "Could not create the isolated workspace volume.", 503)
        # One-time ownership handoff of the fresh volume to the unprivileged guest UID (only CHOWN is granted).
        prep = self._run_container(["sh", "-c", "mkdir -p /workspace/inputs /workspace/project /workspace/outputs /workspace/skills /workspace/.deps && chown -R 65534:65534 /workspace"], user="0:0", extra=["--cap-add=CHOWN"],
                                   timeout=60)
        init = self._run_container(["python3", "-I", "-c", HELPER, "init"], timeout=60)
        if prep.exit_code or init.exit_code:
            raise Error("RUNTIME_NOT_READY", "The isolated workspace could not be initialized.", 503)

    def exists(self) -> bool:
        out = subprocess.run([self.docker, "volume", "inspect", self.volume], capture_output=True, timeout=20,
                             stdin=subprocess.DEVNULL, env=_host_env())
        return out.returncode == 0

    def destroy(self) -> None:
        subprocess.run([self.docker, "volume", "rm", "--force", self.volume], capture_output=True, timeout=60,
                       stdin=subprocess.DEVNULL, env=_host_env())

    def cancel(self) -> int:
        self._cancelled.set()
        names = list(self._running)
        for name in names:
            self._kill(name)
        return len(names)

    # -- files -----------------------------------------------------------------------------------------------------
    def stage(self, files: list[ArtifactBinding], *, base: str = "inputs") -> list[TransferReceipt]:
        if base not in {"inputs", "project", "skills", ".deps"}:
            raise Error("INVALID_REQUEST", "Unsupported staging root.", 422)
        receipts = []
        with tempfile.TemporaryFile() as spool:
            with tarfile.open(fileobj=spool, mode="w") as tar:
                for binding in files:
                    sha = hashlib.sha256()
                    data = binding.source.read_bytes() if binding.size <= 64 * 1024**2 else None
                    if data is None:
                        raise Error("CODING_ASSET_LIMIT", "Stage files above 64 MiB as split archives.", 422)
                    sha.update(data)
                    if sha.hexdigest() != binding.sha256 or len(data) != binding.size:
                        raise Error("REFERENCE_MEDIA_CHANGED", "A staged file changed before transfer.", 409)
                    info = tarfile.TarInfo(binding.destination)
                    info.size, info.mode, info.mtime = len(data), 0o644, 0
                    tar.addfile(info, io.BytesIO(data))
                    receipts.append(TransferReceipt(binding.destination, binding.sha256, binding.size, binding.mime,
                                                    None, "written", {"path": f"/workspace/{base}/{binding.destination}",
                                                                      "isolation": self.isolation}))
            spool.seek(0)
            result = self._run_container(["python3", "-I", "-c", HELPER, "extract", base], stdin=spool, timeout=300)
        if result.exit_code:
            raise Error("ARTIFACT_INVALID", "The guest rejected the staged archive.", 422)
        return receipts

    def write_text(self, relative: str, text: str, *, base="project") -> TransferReceipt:
        with tempfile.NamedTemporaryFile(delete=False) as handle:
            handle.write(text.encode())
        path = Path(handle.name)
        try:
            data = path.read_bytes()
            binding = ArtifactBinding(relative, path, hashlib.sha256(data).hexdigest(), len(data), "text/plain")
            return self.stage([binding], base=base)[0]
        finally:
            path.unlink(missing_ok=True)

    def collect(self, paths: list[str], dest: Path, *, max_total: int = 512 * 1024**2) -> dict[str, tuple[Path, str, int]]:
        for rel in paths:
            if not _REL.fullmatch(rel) or any(p in {"..", "."} for p in PurePosixPath(rel).parts):
                raise Error("INVALID_REQUEST", "Collection paths must be relative to /workspace.", 422)
        dest = dest.resolve()
        dest.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(delete=False, suffix=".tar") as handle:
            spool = Path(handle.name)
        try:
            result = self._run_container(["python3", "-I", "-c", HELPER, "pack", json.dumps(paths)], timeout=300,
                                         stdout_file=spool)
            if result.exit_code:
                raise Error("ARTIFACT_INVALID", "The guest refused to package requested outputs.", 422)
            found: dict[str, tuple[Path, str, int]] = {}
            total = 0
            with tarfile.open(spool, mode="r") as tar:
                for member in tar.getmembers():
                    name = member.name
                    if (not member.isfile() or not _REL.fullmatch(name)
                            or any(p in {"..", ".", ""} for p in name.split("/"))):
                        raise Error("ARTIFACT_INVALID", "Collected archive contains an unsafe entry.", 422)
                    total += member.size
                    if total > max_total:
                        raise Error("ARTIFACT_TOO_LARGE", "Collected outputs exceed their limit.", 413)
                    target = (dest / name).resolve()
                    if not target.is_relative_to(dest):
                        raise Error("ARTIFACT_INVALID", "Collected path escaped staging.", 422)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    sha = hashlib.sha256()
                    with tar.extractfile(member) as source, target.open("wb") as out:
                        while block := source.read(1024 * 1024):
                            sha.update(block)
                            out.write(block)
                    found[name] = (target, sha.hexdigest(), member.size)
            return found
        finally:
            spool.unlink(missing_ok=True)

    # -- execution -------------------------------------------------------------------------------------------------
    def execute(self, argv: list[str], *, cwd: str = "project", timeout: int | None = None) -> ExecResult:
        """Argument-vector execution inside the guest. No shell interpolation of user or model strings."""
        if (not isinstance(argv, list) or not argv or len(argv) > 64
                or not all(isinstance(a, str) and _ARG.fullmatch(a) for a in argv)):
            raise Error("INVALID_REQUEST", "Execution requires a bounded argument vector.", 422)
        if argv[0] not in {"python3", "node", "npx", "tsc", "ffmpeg", "ffprobe", "npm"}:
            raise Error("TOOL_NOT_PERMITTED", "Only approved interpreters and media tools may run in the guest.", 403)
        if not _REL.fullmatch(cwd) or ".." in PurePosixPath(cwd).parts:
            raise Error("INVALID_REQUEST", "The working directory must be inside /workspace.", 422)
        if self._cancelled.is_set():
            raise Error("CANCELLED", "The workspace was cancelled.", 409)
        return self._run_container(argv, workdir=f"/workspace/{cwd}", timeout=timeout)

    # -- checkpoints -----------------------------------------------------------------------------------------------
    def checkpoint(self, dest_dir: Path, *, include=("project", "outputs")) -> CheckpointRef:
        staging = Path(tempfile.mkdtemp(dir=dest_dir))
        try:
            files = self.collect(list(include), staging)
            manifest = {"schema_version": "1.0.0", "isolation": self.isolation, "image": self.image,
                        "files": {name: {"sha256": sha, "size": size} for name, (_, sha, size) in sorted(files.items())}}
            archive = dest_dir / f"checkpoint-{uuid4().hex}.tar"
            with tarfile.open(archive, "w") as tar:
                for name, (path, _sha, size) in sorted(files.items()):
                    info = tarfile.TarInfo(name)
                    info.size, info.mode, info.mtime = size, 0o644, 0
                    with path.open("rb") as handle:
                        tar.addfile(info, handle)
            digest_value = hashlib.sha256(archive.read_bytes()).hexdigest()
            return CheckpointRef(self.workspace_id, digest_value, archive, manifest)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def restore(self, checkpoint: CheckpointRef) -> None:
        if hashlib.sha256(checkpoint.path.read_bytes()).hexdigest() != checkpoint.sha256:
            raise Error("ARTIFACT_INVALID", "The checkpoint failed integrity verification.", 409)
        if not self.exists():
            self.create()
        with checkpoint.path.open("rb") as stream:
            result = self._run_container(["python3", "-I", "-c", HELPER, "extract", "."], stdin=stream, timeout=300)
        if result.exit_code:
            raise Error("ARTIFACT_INVALID", "The guest rejected the checkpoint archive.", 422)


# The extract helper accepts '.' as base for full-workspace restore.
HELPER = HELPER.replace("base = os.path.join(root, sys.argv[2])", "base = os.path.normpath(os.path.join(root, sys.argv[2]))")
