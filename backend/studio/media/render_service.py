"""Compose renderer. Each request runs with a fresh Linux filesystem and PID namespace."""

import ctypes
import errno
import logging
import os
import re
import shutil
import socket
import socketserver
import stat
import subprocess
import tempfile
import threading
import zipfile
from pathlib import Path, PurePosixPath

from . import FILE_NAMES
from .render_socket import (
    INPUT_LIMIT,
    OUTPUT_LIMIT,
    read_header,
    socket_path,
    socket_status,
    transfer,
    write_header,
)

LOG = logging.getLogger("studio.render_service")
WEB_OUTPUTS = (FILE_NAMES["video"], FILE_NAMES["thumbnail"])
PROFILES = ("web_canvas", "python_frame")
RUNNER = Path(__file__).with_name("web_render_runner.mjs")
PLAYWRIGHT = "/opt/playwright/node_modules/playwright/index.mjs"


class SyscallComparison(ctypes.Structure):
    _fields_ = [
        ("arg", ctypes.c_uint), ("op", ctypes.c_uint),
        ("mask", ctypes.c_uint64), ("value", ctypes.c_uint64),
    ]


def restrict_python_namespaces(fd: int):
    """Export a post-mount seccomp filter while retaining normal thread creation."""
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_release.argtypes = [ctypes.c_void_p]
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    lib.seccomp_export_bpf.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.seccomp_rule_add_array.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint,
        ctypes.POINTER(SyscallComparison),
    ]
    context = lib.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not context:
        raise OSError("Cannot initialize the namespace filter")
    try:
        new_user_namespace = SyscallComparison(0, 7, 0x10000000, 0x10000000)
        for name, error, comparison in (
            (b"unshare", errno.EPERM, None), (b"setns", errno.EPERM, None),
            (b"clone3", errno.ENOSYS, None), (b"clone", errno.EPERM, new_user_namespace),
        ):
            syscall = lib.seccomp_syscall_resolve_name(name)
            rule = ctypes.pointer(comparison) if comparison is not None else None
            if syscall < 0 or lib.seccomp_rule_add_array(context, 0x00050000 | error, syscall, bool(rule), rule):
                raise OSError("Cannot install the namespace filter rules")
        if lib.seccomp_export_bpf(context, fd):
            raise OSError("Cannot export the namespace filter")
    finally:
        lib.seccomp_release(context)


def unpack(archive: zipfile.ZipFile, project: Path):
    entries = archive.infolist()
    if len(entries) > 4096 or sum(entry.file_size for entry in entries) > INPUT_LIMIT:
        raise ValueError("Excessive project input")
    for entry in entries:
        name = entry.orig_filename
        path = PurePosixPath(name)
        kind = stat.S_IFMT(entry.external_attr >> 16)
        if (path.is_absolute() or path.as_posix() != name or ".." in path.parts
                or "\\" in name or kind not in (0, stat.S_IFREG) or entry.is_dir()):
            raise ValueError("Invalid project member")
        target = project.joinpath(*path.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(entry) as source, target.open("xb") as destination:
            transfer(source, destination, entry.file_size, INPUT_LIMIT)


def web_command(header):
    settings = header["settings"]
    if not isinstance(settings, dict) or settings.keys() != {
        "width", "height", "fps", "duration", "crf", "preset", "concurrency"
    }:
        raise ValueError("Invalid web render settings")
    for key, minimum, maximum in (
        ("width", 16, 4096), ("height", 16, 4096), ("fps", 1, 60), ("duration", 0.01, 180),
        ("crf", 0, 51), ("concurrency", 1, 8),
    ):
        if type(settings[key]) not in (int, float) or not minimum <= settings[key] <= maximum:
            raise ValueError("Invalid web render parameter")
    if settings["preset"] not in {"ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow"}:
        raise ValueError("Invalid encoder preset")
    return [
        "node", "/runner.mjs", "--project-dir", "/job/project", "--entry", "index.html",
        "--out-video", f"/job/output/{WEB_OUTPUTS[0]}",
        "--out-thumb", f"/job/output/{WEB_OUTPUTS[1]}",
        "--out-log", "/job/output/render-log.txt", "--playwright-entry", PLAYWRIGHT,
        *[part for key, value in settings.items() for part in (f"--{key}", str(value))],
        *(["--audio", "/job/audio.wav"] if header.get("audio") else []),
    ]


def run_profile(profile, header, project, output, timeout, audio=None):
    cmd = [
        "prlimit", f"--fsize={OUTPUT_LIMIT}", "--",
        "bwrap", "--unshare-all", "--unshare-user", "--die-with-parent", "--new-session",
        "--uid", str(os.getuid()), "--gid", str(os.getgid()), "--cap-drop", "ALL",
        "--clearenv", "--setenv", "PATH", "/opt/studio-venv/bin:/usr/local/bin:/usr/bin:/bin",
        "--setenv", "HOME", "/tmp", "--setenv", "LANG", "C.UTF-8",
        "--ro-bind", "/usr", "/usr", "--ro-bind", "/lib", "/lib",
        "--ro-bind-try", "/lib64", "/lib64", "--ro-bind", "/bin", "/bin",
        "--ro-bind", "/etc/fonts", "/etc/fonts", "--ro-bind", "/etc/passwd", "/etc/passwd",
        "--ro-bind", "/etc/ld.so.cache", "/etc/ld.so.cache",
        "--ro-bind", "/etc/alternatives", "/etc/alternatives",
        "--ro-bind", "/opt/studio-venv", "/opt/studio-venv",
        "--proc", "/proc", "--dev", "/dev", "--bind", str(output.parent / "temp"), "/tmp",
        "--ro-bind", str(project), "/job/project", "--bind", str(output), "/job/output",
        "--chdir", "/job/project",
    ]
    if profile == "web_canvas":
        cmd += [
            "--ro-bind", str(RUNNER), "/runner.mjs", "--ro-bind", "/opt/playwright", "/opt/playwright",
            "--ro-bind", "/ms-playwright", "/ms-playwright",
            "--setenv", "PLAYWRIGHT_BROWSERS_PATH", "/ms-playwright",
            "--setenv", "STUDIO_PACKAGED_CHROMIUM", "1",
        ]
        if audio:
            cmd += ["--ro-bind", str(audio), "/job/audio.wav"]
        cmd += ["--remount-ro", "/", "--", *web_command(header)]
        run(cmd, header, timeout, progress_writer=header.get("_progress_writer"))
    else:
        script, args = header["script"], header["args"]
        if not isinstance(script, str) or not isinstance(args, list) or not all(isinstance(x, str) for x in args):
            raise ValueError("Invalid Python arguments")
        target = (project / script).resolve()
        if not target.is_relative_to(project) or not target.is_file():
            raise ValueError("Invalid Python entry point")
        with tempfile.TemporaryFile() as policy:
            restrict_python_namespaces(policy.fileno())
            policy.seek(0)
            cmd += [
                "--seccomp", str(policy.fileno()), "--remount-ro", "/", "--",
                "python", "-B", f"/job/project/{target.relative_to(project)}", *args,
            ]
            run(cmd, header, timeout, pass_fds=(policy.fileno(),))


def run(cmd, header, timeout, *, pass_fds=(), progress_writer=None):
    if progress_writer is None or header.get("_startup_probe"):
        subprocess.run(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=None if header.get("_startup_probe") else subprocess.DEVNULL,
            timeout=timeout, check=True, pass_fds=pass_fds,
        )
        return
    import time

    started = time.monotonic()
    last_sent = 0.0
    last_pct = -1
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        pass_fds=pass_fds,
    )
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            if line.startswith("AVS_PROGRESS "):
                parts = line.strip().split()
                if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
                    done, total = int(parts[1]), int(parts[2])
                    now_m = time.monotonic()
                    pct = int(done * 100 / total) if total > 0 else 0
                    if done == 0 or done >= total or (now_m - last_sent >= 2.0 and pct != last_pct):
                        try:
                            progress_writer(done, total, "rendering_frames")
                        except OSError:
                            pass
                        last_sent = now_m
                        last_pct = pct
            if time.monotonic() - started > timeout:
                proc.kill()
                raise subprocess.TimeoutExpired(cmd, timeout)
        remaining = max(1.0, timeout - (time.monotonic() - started))
        rc = proc.wait(timeout=remaining)
        if rc != 0:
            raise subprocess.CalledProcessError(rc, cmd)
    except Exception:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)
        raise


def pack(output, names, result):
    with zipfile.ZipFile(result, "w") as archive:
        total = 0
        directory = os.open(output, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for name in names:
                try:
                    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
                except FileNotFoundError:
                    continue
                with os.fdopen(fd, "rb") as file:
                    details = os.fstat(file.fileno())
                    total += details.st_size
                    if not stat.S_ISREG(details.st_mode) or total > OUTPUT_LIMIT:
                        raise ValueError("Invalid renderer output")
                    with archive.open(name, "w") as member:
                        transfer(file, member, details.st_size, OUTPUT_LIMIT)
        finally:
            os.close(directory)


def make_dirs(root):
    project, output = root / "project", root / "output"
    for path in (project, output, root / "temp"):
        path.mkdir()
    return project, output


def probe(profile):
    with tempfile.TemporaryDirectory() as work:
        project, output = make_dirs(Path(work))
        header = {"_startup_probe": True}
        if profile == "web_canvas":
            (project / "index.html").write_text(
                "<script>window.__AVS_RENDER_FRAME__=()=>{document.body.style.background='green'}</script>",
                encoding="utf-8",
            )
            header["settings"] = dict(width=64, height=64, fps=1, duration=1, crf=24, preset="fast", concurrency=1)
            expected = output / WEB_OUTPUTS[0]
        else:
            (project / "probe.py").write_text(
                "import ctypes, errno, os\nfrom pathlib import Path\nfrom PIL import Image\n"
                "assert os.getuid() != 0 and not Path('/run/avs-render').exists()\n"
                "assert not os.access('/job/project', os.W_OK)\n"
                "assert not Path('/sys').exists()\n"
                "libc = ctypes.CDLL(None, use_errno=True)\n"
                "assert libc.unshare(0x10000000) == -1 and ctypes.get_errno() == errno.EPERM\n"
                "Image.new('RGB', (8, 8)).save('/job/output/probe.png')\n",
                encoding="utf-8",
            )
            header.update(script="probe.py", args=[])
            expected = output / "probe.png"
        run_profile(profile, header, project, output, 25)
        return expected.stat().st_size > 0


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(30)
        try:
            self.respond()
        except (ValueError, KeyError, TypeError, OSError, zipfile.BadZipFile, subprocess.SubprocessError):
            try:
                write_header(self.wfile, error="execution_failed")
            except OSError:
                pass

    def respond(self):
        header = read_header(self.rfile)
        profile = header["profile"]
        if profile == "status":
            write_header(self.wfile, **self.server.profiles)
            return
        if not self.server.profiles.get(profile) or not self.server.slot.acquire(timeout=300):
            write_header(self.wfile, error="unavailable")
            return
        try:
            self.render(profile, header)
        finally:
            self.server.slot.release()

    def execute_profile(self, profile, header, project, output, timeout, audio):
        run_profile(profile, header, project, output, timeout, audio=audio)

    def render(self, profile, header):
        names, timeout = header["outputs"], header["timeout"]
        if (not isinstance(names, list) or len(names) > 8 or len(set(names)) != len(names)
                or any(not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", name) for name in names)
                or type(timeout) is not int or not 1 <= timeout <= 1800):
            raise ValueError("Invalid render request")
        header.pop("_startup_probe", None)
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            project, output = make_dirs(root)
            with tempfile.TemporaryFile() as source:
                transfer(self.rfile, source, header["size"], INPUT_LIMIT)
                with zipfile.ZipFile(source) as archive:
                    unpack(archive, project)
            audio = project / ".avs-brokered-audio.wav"
            staged_audio = None
            if profile == "web_canvas" and header.get("audio"):
                staged_audio = root / "audio.wav"
                audio.rename(staged_audio)
            if profile == "web_canvas" and header.get("stream_progress"):
                def _write_progress(done: int, total: int, phase: str) -> None:
                    write_header(self.wfile, type="progress", done=done, total=total, phase=phase)

                header["_progress_writer"] = _write_progress
            try:
                self.execute_profile(profile, header, project, output, timeout, staged_audio)
            finally:
                header.pop("_progress_writer", None)
            with tempfile.TemporaryFile() as result:
                pack(output, names, result)
                size = result.tell()
                if size > OUTPUT_LIMIT:
                    raise ValueError("Renderer result exceeds transfer limit")
                write_header(self.wfile, size=size)
                result.seek(0)
                shutil.copyfileobj(result, self.wfile, length=1024**2)


class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    address_family = getattr(socket, "AF_UNIX", None)
    daemon_threads = True
    slot = threading.BoundedSemaphore(1)
    connections = threading.BoundedSemaphore(8)

    def process_request(self, request, address):
        if self.connections.acquire(blocking=False):
            super().process_request(request, address)
        else:
            self.shutdown_request(request)

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.connections.release()


def main():
    import sys

    if sys.argv[1:] == ["--check"]:
        status = socket_status()
        raise SystemExit(0 if all(status.get(name) for name in PROFILES) else 1)
    logging.basicConfig(level=logging.INFO)
    status = {}
    for profile in PROFILES:
        try:
            status[profile] = probe(profile)
        except (OSError, subprocess.SubprocessError):
            status[profile] = False
        LOG.info("Renderer startup probe %s ready=%s", profile, status[profile])
    path = Path(socket_path() or "/run/avs-render/render.sock")
    from ..socket_owner import owned_socket
    os.umask(0o077)
    with owned_socket(path), Server(str(path), Handler) as server:
        server.profiles = status
        server.serve_forever()


if __name__ == "__main__":
    main()
