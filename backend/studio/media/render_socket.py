"""Client for the local, networkless render service."""

import json
import os
import shutil
import socket
import tempfile
import zipfile
from pathlib import Path

from ..contracts import Error

HEADER_LIMIT = 8192
INPUT_LIMIT = 192 * 1024**2
OUTPUT_LIMIT = 128 * 1024**2
VERSION = 1


def socket_path() -> str | None:
    return os.getenv("STUDIO_RENDER_SOCKET") or None


def read_header(stream):
    payload = stream.readline(HEADER_LIMIT + 1)
    if not payload.endswith(b"\n") or len(payload) > HEADER_LIMIT:
        raise ValueError("Invalid render header")
    header = json.loads(payload)
    if not isinstance(header, dict) or header.get("version") != VERSION:
        raise ValueError("Invalid render protocol version")
    return header


def write_header(stream, **values):
    payload = (json.dumps({"version": VERSION, **values}) + "\n").encode()
    if len(payload) > HEADER_LIMIT:
        raise ValueError("Render header exceeds limit")
    stream.write(payload)
    stream.flush()


def transfer(source, destination, size: int, maximum: int):
    if type(size) is not int or not 0 <= size <= maximum:
        raise ValueError("Invalid render transfer size")
    while size:
        block = source.read(min(1024**2, size))
        if not block:
            raise ValueError("Incomplete render transfer")
        destination.write(block)
        size -= len(block)


def socket_status(endpoint: str | None = None) -> dict:
    if not hasattr(socket, "AF_UNIX"):
        return {}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(3)
            client.connect(endpoint or socket_path() or "")
            with client.makefile("rwb") as stream:
                write_header(stream, profile="status")
                return read_header(stream)
    except (OSError, ValueError):
        return {}


def execute(project: Path, outputs: dict[str, Path], *, profile: str, timeout: int, audio: Path | None = None,
            endpoint: str | None = None, heartbeat=None, on_progress=None, **settings):
    if not hasattr(socket, "AF_UNIX"):
        raise Error("RUNTIME_NOT_READY", "The render socket requires a Linux deployment.", 503)
    try:
        with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as result:
            with zipfile.ZipFile(source, "w") as archive:
                for file in sorted(project.rglob("*")):
                    if file.is_symlink():
                        raise ValueError("Symlink in render input")
                    if file.is_file():
                        if file.relative_to(project).as_posix() == ".avs-brokered-audio.wav":
                            raise ValueError("Reserved render input name")
                        if source.tell() + file.stat().st_size > INPUT_LIMIT:
                            raise ValueError("Render input exceeds limit")
                        archive.write(file, file.relative_to(project).as_posix())
                if audio:
                    if source.tell() + audio.stat().st_size > INPUT_LIMIT:
                        raise ValueError("Render audio exceeds limit")
                    archive.write(audio, ".avs-brokered-audio.wav")
            size = source.tell()
            source.seek(0)
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(timeout + 330)
                try:
                    client.connect(endpoint or socket_path() or "")
                except OSError as exc:
                    raise Error("RUNTIME_NOT_READY", "The isolated render service is unavailable.", 503) from exc
                with client.makefile("rwb") as stream:
                    write_header(
                        stream, profile=profile, size=size, timeout=timeout,
                        outputs=list(outputs), audio=audio is not None,
                        stream_progress=bool(on_progress and profile == "web_canvas"),
                        **settings,
                    )
                    transfer(source, stream, size, INPUT_LIMIT)
                    stream.flush()
                    import time

                    deadline = time.monotonic() + timeout + 330
                    while True:
                        if heartbeat:
                            import select

                            while not select.select([client], [], [], 1)[0]:
                                heartbeat()
                                if time.monotonic() > deadline:
                                    raise TimeoutError
                        response = read_header(stream)
                        if response.get("type") == "progress":
                            if on_progress:
                                done = response.get("done")
                                total = response.get("total")
                                if type(done) is int and type(total) is int and total > 0:
                                    on_progress(done, total)
                            if time.monotonic() > deadline:
                                raise TimeoutError
                            continue
                        break
                    if response.get("error") == "unavailable":
                        raise Error("RUNTIME_NOT_READY", "The isolated render profile is unavailable or busy.", 503)
                    if response.get("error"):
                        raise Error("RENDER_FAILED", "Source execution failed inside the isolated renderer.", 422)
                    transfer(stream, result, response.get("size"), OUTPUT_LIMIT)
            result.seek(0)
            with zipfile.ZipFile(result) as archive:
                members = archive.infolist()
                names = {entry.filename for entry in members}
                if not names <= outputs.keys() or len(names) != len(members):
                    raise ValueError("Unexpected renderer output")
                if sum(entry.file_size for entry in members) > OUTPUT_LIMIT:
                    raise ValueError("Renderer output exceeds limit")
                for entry in members:
                    with archive.open(entry) as incoming, outputs[entry.filename].open("wb") as outgoing:
                        shutil.copyfileobj(incoming, outgoing)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        raise Error("RENDER_FAILED", "The isolated render exchange failed.", 422) from exc
