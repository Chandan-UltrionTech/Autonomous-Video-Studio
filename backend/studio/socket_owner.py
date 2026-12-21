"""Lifecycle guard for renderer sockets in private Linux runtime directories."""
import os
import socket
import stat
from contextlib import contextmanager


@contextmanager
def owned_socket(path):
    import fcntl

    # Serialize bind/cleanup, including the short interval between bind and listen.
    # The kernel releases this lock even after SIGKILL.
    fd = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            prior = path.lstat()
        except FileNotFoundError:
            prior = None
        if prior:
            if not stat.S_ISSOCK(prior.st_mode) or prior.st_uid != os.geteuid():
                raise FileExistsError("Refusing to replace an unrelated renderer endpoint")
            with socket.socket(socket.AF_UNIX) as probe:
                probe.settimeout(1)
                try:
                    probe.connect(str(path))
                except ConnectionRefusedError:
                    if os.path.samestat(prior, path.lstat()):
                        path.unlink()
                else:
                    raise FileExistsError("Renderer endpoint is already live")
        yield
    finally:
        os.close(fd)
