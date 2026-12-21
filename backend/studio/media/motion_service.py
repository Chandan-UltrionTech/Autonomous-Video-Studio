"""Optional Linux runsc service for the two locked motion profiles."""
import os
import re
import select
import signal
from pathlib import Path

from ..runtime_adapters import ADAPTERS
from . import motion_guard
from .motion import _local_render, isolated_runtime
from .render_service import Handler, Server


def validate_request(header, profiles):
    engine = header["profile"]
    if (engine not in {"manim", "remotion"} or not profiles.get(engine)
            or header["image"] != profiles[engine] or header["outputs"] != ["motion.mp4"]
            or header.get("audio") or not re.fullmatch("[A-Z][A-Za-z0-9_]{0,63}", header["identity"])):
        raise ValueError("Invalid motion request")
    for key in ("width", "height"):
        value = header[key]
        if type(value) is not int or not 320 <= value <= 2160 or value % 2:
            raise ValueError("Invalid dimensions")
    fps, duration = header["fps"], header["duration"]
    if type(fps) is not int or not 12 <= fps <= 60 or type(duration) not in (int, float) or not 1 / fps <= duration <= 180:
        raise ValueError("Invalid timeline")


class MotionServer(Server):
    # Let active handlers remove their containers before the broker exits.
    daemon_threads = False
    stopping = False


class MotionHandler(Handler):
    def execute_profile(self, profile, header, project, output, timeout, audio):
        if self.server.stopping:
            raise ConnectionAbortedError
        validate_request(header, self.server.profiles)

        def connected(done, total):
            if self.server.stopping or select.select([self.connection], [], [], 0)[0]:
                raise ConnectionAbortedError

        connected(0, 0)
        props = {key: header[key] for key in ("width", "height", "fps")}
        props["frames"] = round(header["duration"] * header["fps"])
        try:
            _local_render(project, output / "motion.mp4", props, profile, header["identity"],
                          self.server.profiles[profile], "runsc", header["duration"], connected, timeout=timeout)
        except Exception:
            raise ValueError("Motion render failed") from None


def main():
    path = Path(os.environ.pop("STUDIO_MOTION_SOCKET"))
    if not path.is_absolute() or isolated_runtime() != "runsc":
        raise SystemExit("A private absolute socket path and local runsc are required.")
    motion_guard.recover()
    profiles = {}
    for engine in ("manim", "remotion"):
        probe = ADAPTERS[engine].probe()
        profiles[engine] = probe.evidence["image"] if probe.available else None
    if not any(profiles.values()):
        raise SystemExit("No pinned motion renderer passed preflight.")
    def terminate(*_):
        raise SystemExit

    signal.signal(signal.SIGTERM, terminate)
    os.umask(0o007)
    from ..socket_owner import owned_socket

    with owned_socket(path), MotionServer(str(path), MotionHandler) as server:
        server.profiles = profiles
        try:
            server.serve_forever()
        finally:
            server.stopping = True
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
