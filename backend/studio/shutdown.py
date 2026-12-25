"""Cooperative shutdown for the worker process and its graph threads."""

draining = False


class WorkerDraining(Exception):
    """Yield the active job to its next lease holder without failing it."""


def request_shutdown(signum, frame):
    global draining
    draining = True
