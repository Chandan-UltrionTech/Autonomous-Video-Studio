"""Kill a disposable Python worker at durable submission and collection boundaries."""

import hashlib
import multiprocessing
import socket
from unittest.mock import patch

import pytest
from cp2_helpers import make_job
from sqlalchemy import select
from studio.config import Config
from studio.db import (
    User,
    Workspace,
    WorkspaceCheckpoint,
    WorkspaceSession,
    WorkspaceTurn,
    bootstrap,
    create_schema,
    db,
)
from studio.workspace import service
from studio.workspace.contracts import ArtifactRef, CodingTask, OutputSpec, TurnObservation, TurnRef, WorkspacePolicy


class LocalDriver:
    def __init__(self, journal, stop_at, ready):
        self.journal, self.stop_at, self.ready = journal, stop_at, ready

    def record(self, action):
        with self.journal.open("a") as stream:
            stream.write(action + "\n")
        if action == self.stop_at:
            self.ready.set()
            import time

            time.sleep(120)

    def submit_turn(self, ref, credentials, task, sequence):
        if ref.extra["reconcile_only"]:
            assert self.journal.read_text().splitlines() == ["submit"]
            self.record("lookup")
        else:
            self.record("submit")
        ref.provider_session_id = "local-fixture"
        return TurnRef(ref.id, sequence, "remote-turn", task.idempotency_key)

    def poll_turn(self, ref, credentials, remote):
        self.record("poll")
        return TurnObservation("COMPLETED")

    def collect(self, ref, credentials, remote, expected, target):
        self.record("collect")
        target.mkdir(parents=True)
        output = target / "project.zip"
        content = b"PK\x05\x06" + bytes(18)
        output.write_bytes(content)
        return [ArtifactRef(output.name, output, hashlib.sha256(content).hexdigest(), len(content),
                            "artifact", remote.provider_turn_id)]


def _worker(conf, sid, stop_at, ready):
    driver = LocalDriver(conf.data_dir / "operations", stop_at, ready)
    with (patch.object(socket.socket, "connect", side_effect=AssertionError("network forbidden")),
          patch("studio.spending.no_spend", return_value=False),
          patch.dict("os.environ", {"STUDIO_OBJECT_STORE": "local"})):
        for _ in range(2):
            service.run_turn(conf, driver, {}, sid, CodingTask("Fixture", "one"), purpose="final",
                             expected=[OutputSpec("project.zip", 100)], staging=conf.data_dir / "staging",
                             principal_policy={})


@pytest.mark.parametrize("action,state,operations", [
    ("submit", "SUBMITTING", ["submit", "lookup", "poll", "collect"]),
    ("collect", "COLLECTING", ["submit", "poll", "collect", "collect"]),
])
def test_killed_worker_resumes_once(tmp_path, action, state, operations):
    conf = Config(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path.as_posix()}/kill.db", encryption_key=None)
    create_schema(conf)
    bootstrap(conf, "Local", "recovery@example.test", "Local Recovery Fixture 123")
    with db(conf, write=True) as session:
        ws = session.scalar(select(Workspace.id))
        job_id = make_job(session, ws, session.scalar(select(User.id))).id
    sid = service.open_session(conf, workspace_id=ws, job_id=job_id, attempt_ref="one",
                               provider_id="openai_agents", policy=WorkspacePolicy(), capability={})
    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    for stop_at in (action, None):
        proc = context.Process(target=_worker, args=(conf, sid, stop_at, ready))
        proc.start()
        try:
            if stop_at:
                assert ready.wait(45)
                proc.kill()
            proc.join(45)
            assert not proc.is_alive()
            assert (proc.exitcode == 0) == (stop_at is None)
        finally:
            if proc.is_alive():
                proc.kill()
                proc.join(10)
        with db(conf) as session:
            turn = session.scalars(select(WorkspaceTurn)).one()
            assert turn.state == (state if stop_at else "COMPLETED")
            assert session.get(WorkspaceSession, sid).turns_used == 1
            assert len(session.scalars(select(WorkspaceCheckpoint)).all()) == (0 if stop_at else 1)
    assert (tmp_path / "operations").read_text().splitlines() == operations
