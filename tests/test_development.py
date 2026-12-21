"""Development boundary policy tests. Live probe is opt-in and uses only a pinned local image."""
import hashlib
import json
import os

import pytest
from studio import development
from studio.contracts import Error


def test_development_isolation_and_required_pins(monkeypatch):
    pin = {"execution_policy": "dev_python_v1", "sha256": "a"*64}
    monkeypatch.delenv("STUDIO_DEV_APPROVED_PACKAGES", raising=False)
    with pytest.raises(Error):
        development.pin_runtime(pin)
    image = "sha256:"+"b"*64
    args = development._command("docker", image, "test", "python3")
    assert {"--network=none", "--runtime=runsc", "--read-only", "--cap-drop=ALL", "--pull=never",
            "--security-opt=no-new-privileges", "--user=65534:65534", "--memory=256m"} <= set(args)
    assert not any(x.startswith(("--env", "--mount", "--volume", "--privileged")) for x in args)
    monkeypatch.setenv("STUDIO_DEV_IMAGE", image)
    monkeypatch.setenv("STUDIO_DEV_APPROVED_PACKAGES", pin["sha256"])
    monkeypatch.setattr(development.shutil, "which", lambda _: "docker")
    with pytest.raises(Error, match="image changed"):
        development.execute_motion(pin, b"never run")


@pytest.mark.parametrize("data", [b"NaN", b"[]", b"{}", b"invalid", b"[" + b"true,"*60 + b"1]"])
def test_output_from_guest_is_untrusted(monkeypatch, data):
    monkeypatch.setattr(development, "_policy", lambda _: ("docker", "image"))
    monkeypatch.setattr(development, "_run", lambda *args: data)
    with pytest.raises(Error, match="61 finite"):
        development.execute_motion({"execution_policy": "dev_node_v1", "development_image": "image"}, b"")


def _runsc_registered():
    import shutil

    from studio.workspace.guest import docker_runtimes
    docker = shutil.which("docker.exe" if os.name == "nt" else "docker")
    return bool(docker) and "runsc" in docker_runtimes(docker)


@pytest.mark.skipif(not os.getenv("STUDIO_DEV_IMAGE") or not _runsc_registered(),
                    reason="requires isolated development image and runsc")
def test_real_development_isolation(monkeypatch):
    program = b"""
import os, socket, json
assert os.getuid() == 65534
assert not os.path.exists('/var/run/docker.sock')
assert not any(k.startswith(('STUDIO_', 'OPENAI_', 'ANTHROPIC_', 'AWS_')) for k in os.environ)
assert {n for _,n in socket.if_nameindex()} <= {'lo'}
print(json.dumps([(i/60)**2 for i in range(61)]))
"""
    pin = {"execution_policy": "dev_python_v1", "sha256": hashlib.sha256(program).hexdigest()}
    monkeypatch.setenv("STUDIO_DEV_APPROVED_PACKAGES", pin["sha256"])
    development.pin_runtime(pin)
    result, record = development.execute_motion(pin, program)
    assert json.loads(result)["samples"][30] == .25
    assert record["program_sha256"] == pin["sha256"]


def test_workspace_snapshot_and_action_boundaries(tmp_path, monkeypatch):
    import io
    import zipfile

    from studio import development_workspace as workspace

    project = tmp_path / "project"
    project.mkdir()
    (tmp_path / "private").write_bytes(b"outside")
    (project / "index.html").write_bytes(b"test")
    archive = workspace.snapshot(project)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        assert z.namelist() == ["index.html"]
        assert z.read("index.html") == b"test"
    assert workspace.snapshot(project) == archive
    (project / "index.html").write_bytes(b"changed")
    assert workspace.snapshot(project) != archive
    monkeypatch.setattr(workspace, "configuration", lambda: ("docker", "pinned"))
    args = {"action": "preview", "path": "index.html", "seconds": 0}
    for key, value in [("action", "shell"), ("path", "../private"), ("path", "C:/private"), ("seconds", -1)]:
        with pytest.raises(Error):
            workspace.experiment(tmp_path, "pinned", args | {key: value}, 1)
    with pytest.raises(Error):
        workspace.experiment(tmp_path, "changed", args, 1)
    with pytest.raises(Error):
        workspace.experiment(tmp_path, "pinned", args, 5)
    assert not (tmp_path / "experiments").exists()
    compile(workspace.GUEST, "<isolated-entrypoint>", "exec")


@pytest.mark.skipif(os.getenv("STUDIO_DEV_PREVIEWS") != "1", reason="requires approved developer toolchain")
def test_real_offline_preview(tmp_path):
    from studio.development_workspace import experiment, probe

    image = probe()
    project = tmp_path / "project"
    project.mkdir()
    (project / "video_spec.json").write_text('{"duration_target_seconds":2}')
    (project / "index.html").write_text("""<canvas></canvas><script>
      window.__AVS_READY__=true;
      window.__AVS_RENDER_FRAME__=(_,t)=>{document.body.style.background=t?'red':'green'};
    </script>""")
    args = {"action": "preview", "path": "index.html", "seconds": 0}
    first = experiment(tmp_path, image, args, 1)
    second = experiment(tmp_path, image, args | {"seconds": 1}, 2)
    assert first != second
    assert (tmp_path / "experiments/1/receipt.json").exists()
