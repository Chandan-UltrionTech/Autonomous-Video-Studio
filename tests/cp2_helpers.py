"""Shared fixtures for CP2 tests: real SQLite schema, workspaces, users and minimal jobs."""
from studio.db import Job, uid


def make_job(session, workspace_id, user_id, *, applied=None, status="generating"):
    job = Job(id=uid(), workspace_id=workspace_id, user_id=user_id, idempotency_key=uid(), request_hash="0" * 64,
              status=status, config={}, applied=applied or {}, spec={"scenes": []}, research={})
    session.add(job)
    session.flush()
    return job
