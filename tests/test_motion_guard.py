"""Run with reviewed local images, runsc and AVS_TEST_MOTION_GUARD=1. No provider access."""
import json
import os
import subprocess
import sys
import time

import pytest
from studio.media import motion_guard as guard


@pytest.fixture
def leases(tmp_path, monkeypatch):
    root = tmp_path / "leases"
    monkeypatch.setenv("STUDIO_MOTION_LEASE_DIR", str(root))
    return root


def test_active_lease_and_cleanup_retry(leases, monkeypatch):
    seen = []
    monkeypatch.setattr(guard, "_remove", lambda key: seen.append(key) or False)
    with guard.attempt() as (_, label):
        guard.recover()
        assert not seen
    assert not list(leases.iterdir())
    with pytest.raises(RuntimeError), guard.attempt() as (_, label):
        raise RuntimeError("offline")
    assert seen == [label.split("=")[1]]
    monkeypatch.setattr(guard, "_remove", lambda key: seen.append(key) or True)
    guard.recover()
    guard.recover()
    assert seen == [seen[0]] * 2 and not list(leases.iterdir())


@pytest.mark.parametrize("response", [b"invalid", b"{}", b"[]", b'{"Names":"other","ID":"xyz"}'])
def test_unproven_identity_never_removed(response, monkeypatch):
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, response)

    monkeypatch.setattr(guard.subprocess, "run", run)
    assert not guard._remove("a" * 64)
    assert len(calls) == 1


@pytest.mark.skipif(os.name == "nt", reason="Unix lease permissions")
def test_recovery_requires_private_directory(leases):
    leases.mkdir()
    leases.chmod(0o755)
    with pytest.raises(PermissionError):
        guard.recover()
    with pytest.raises(PermissionError), guard.attempt():
        pass


def test_exact_filters_and_full_id_only(monkeypatch):
    key, cid = "c" * 64, "d" * 64
    name = "avs-motion-" + key[:32]
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, json.dumps({"Names": name, "ID": cid}))

    monkeypatch.setattr(guard.subprocess, "run", run)
    assert guard._remove(key)
    assert "label=" + guard.LABEL + "=" + key in calls[0]
    assert "name=^/" + name + "$" in calls[0]
    assert calls[1] == ["docker", "rm", "-f", cid]


# This child is the actual host supervisor. Project code runs only in the guest.
_CHILD = """
import sys, os
from pathlib import Path
from studio.media.motion import _local_render
root, engine, timeout = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
def heartbeat(*args):
    if (root / "crash").exists():
        os._exit(73)
_local_render(root/"project", root/"part.mp4", dict(width=320,height=320,fps=12,frames=12),
              engine, "GuardTest", os.environ["STUDIO_"+engine.upper()+"_IMAGE"],
              "runsc", 1, heartbeat, timeout=timeout)
(root/"part.mp4").replace(root/"finished.mp4")
"""


def _start(root, engine, timeout, slow):
    project = root / "project"
    project.mkdir(parents=True)
    if engine == "manim":
        (project / "scene.py").write_text(
            "from manim import *\nimport time\nclass GuardTest(Scene):\n"
            "    def construct(self):\n"
            f"        time.sleep({90 if slow else 5})\n"
            "        self.play(Create(Circle()), run_time=1)\n")
    else:
        (project / "src").mkdir()
        (project / "src/index.tsx").write_text("""
import React from 'react';
import {Composition, registerRoot, useCurrentFrame, delayRender} from 'remotion';
""" + ("delayRender('test', {timeoutInMilliseconds: 90000});" if slow else "") + """
const Clip=()=> <div style={{fontSize:80,color:'white'}}>{useCurrentFrame()}</div>;
registerRoot(()=> <Composition id="GuardTest" component={Clip} width={320} height={320}
 fps={12} durationInFrames={12}/>);
""")
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(sys.path)
    return subprocess.Popen([sys.executable, "-c", _CHILD, str(root), engine, str(timeout)], env=env)


def _running(key):
    return subprocess.check_output(["docker", "container", "ls", "-aq", "--filter",
                                    "label=" + guard.LABEL + "=" + key], timeout=15).strip()


def _await_running(leases, child, exclude=None):
    until = time.monotonic() + 45
    while time.monotonic() < until:
        assert child.poll() is None
        for lease in leases.glob("*.lease"):
            key = guard._identity(lease.stem)
            if key != exclude and _running(key):
                return key
        time.sleep(.2)
    pytest.fail("Guest did not start")


live = pytest.mark.skipif(os.getenv("AVS_TEST_MOTION_GUARD") != "1", reason="Requires pinned local runsc images")


@live
@pytest.mark.parametrize("engine", ["manim", "remotion"])
def test_deadline_survives_hard_exit(tmp_path, leases, engine):
    root = tmp_path / "slow"
    child = _start(root, engine, 12, True)
    key = _await_running(leases, child)
    start = time.monotonic()
    (root / "crash").touch()
    assert child.wait(timeout=10) == 73
    assert _running(key)
    # No supervisor, restart, or cleanup call until Docker independently removes the container.
    while _running(key) and time.monotonic() - start < 18:
        time.sleep(.3)
    assert not _running(key) and not (root / "finished.mp4").exists()
    guard.recover()
    assert not list(leases.iterdir())


@live
@pytest.mark.parametrize("engine", ["manim", "remotion"])
def test_concurrent_restart_and_single_result(tmp_path, leases, engine):
    abandoned = tmp_path / "abandoned"
    active = tmp_path / "active"
    first = _start(abandoned, engine, 100, True)
    dead = _await_running(leases, first)
    second = _start(active, "manim", 100, False)
    other = _await_running(leases, second, dead)
    (abandoned / "crash").touch()
    assert first.wait(timeout=10) == 73
    assert _running(dead) and _running(other)
    guard.recover()
    guard.recover()
    assert not _running(dead)
    assert second.wait(timeout=120) == 0
    retry = _start(tmp_path / "retry", engine, 100, False)
    assert retry.wait(timeout=120) == 0
    assert not (abandoned / "finished.mp4").exists()
    assert not list(leases.iterdir())
    for path in [active / "finished.mp4", tmp_path / "retry/finished.mp4"]:
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"],
                       check=True, timeout=30)
