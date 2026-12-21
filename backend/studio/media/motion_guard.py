"""Private motion attempt leases. A host process exit releases the kernel lock."""
import hashlib
import json
import logging
import os
import re
import secrets
import subprocess
from contextlib import contextmanager
from pathlib import Path

LOG = logging.getLogger(__name__)
LABEL = "studio.avs.motion.attempt.v1"


def directory():
    return Path(os.environ.get("STUDIO_MOTION_LEASE_DIR") or Path.home() / ".local/state/avs/motion")


def _private_root(root):
    if root.is_symlink() or (os.name != "nt" and
                             (root.stat().st_uid != os.geteuid() or root.stat().st_mode & 0o077)):
        raise PermissionError("Motion lease directory must be private")


def _lock(stream):
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _identity(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _remove(identity):
    """Resolve the exact name and ownership label, then delete by full ID only."""
    name = "avs-motion-" + identity[:32]
    try:
        result = subprocess.run(
            ["docker", "container", "ls", "--all", "--no-trunc", "--filter", "name=^/" + name + "$",
             "--filter", "label=" + LABEL + "=" + identity, "--format", "{{json .}}"],
            capture_output=True, check=True, timeout=15)
        if not result.stdout.strip():
            return True
        match = json.loads(result.stdout)
        cid = match["ID"]
        if match["Names"] != name or not re.fullmatch("[0-9a-f]{64}", cid):
            return False
        subprocess.run(["docker", "rm", "-f", cid], capture_output=True, check=True, timeout=15)
        return True
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        LOG.warning("Motion cleanup deferred for %s", name)
        return False


def recover():
    """Reclaim abandoned attempts without waiting for or touching a live render."""
    root = directory()
    if not root.exists():
        return
    _private_root(root)
    for path in root.glob("*.lease"):
        if not re.fullmatch("[0-9a-f]{64}", path.stem) or path.is_symlink() or not path.is_file():
            continue
        try:
            with path.open("r+b") as stream:
                _lock(stream)
                if stream.read(2) != b"1" or not _remove(_identity(path.stem)):
                    continue
            path.unlink(missing_ok=True)
        except (BlockingIOError, PermissionError, FileNotFoundError):
            continue


@contextmanager
def attempt():
    root = directory()
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    _private_root(root)
    token = secrets.token_hex(32)
    path = root / (token + ".lease")
    identity = _identity(token)
    resolved = False
    try:
        with path.open("x+b") as stream:
            _lock(stream)
            stream.write(b"1")
            stream.flush()
            os.fsync(stream.fileno())
            try:
                yield "avs-motion-" + identity[:32], LABEL + "=" + identity
            except BaseException:
                resolved = _remove(identity)
                raise
            else:
                resolved = True  # docker run --rm completed
    finally:
        if resolved:
            path.unlink(missing_ok=True)
