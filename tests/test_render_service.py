import io
import stat
import zipfile

import pytest
from studio.media import sandbox_runner
from studio.media.render_service import unpack
from studio.media.render_socket import read_header, transfer, write_header
from studio.story import rate


@pytest.mark.parametrize("name", ["../outside.js", "/outside.js", "src/../outside.js", "src\\outside.js"])
def test_render_input_rejects_path_traversal(tmp_path, name):
    with zipfile.ZipFile(io.BytesIO(), "w") as archive:
        entry = zipfile.ZipInfo(name)
        entry.filename = name
        archive.writestr(entry, b"data")
        with pytest.raises(ValueError, match="Invalid project member"):
            unpack(archive, tmp_path)
    assert not list(tmp_path.iterdir())


def test_render_input_rejects_symlinks(tmp_path):
    link = zipfile.ZipInfo("index.html")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(io.BytesIO(), "w") as archive:
        archive.writestr(link, "/etc/passwd")
        with pytest.raises(ValueError, match="Invalid project member"):
            unpack(archive, tmp_path)
    assert not list(tmp_path.iterdir())


def test_render_protocol_requires_version_and_bounded_complete_body():
    stream = io.BytesIO()
    write_header(stream, profile="status")
    stream.seek(0)
    assert read_header(stream) == {"version": 1, "profile": "status"}
    with pytest.raises(ValueError, match="version"):
        read_header(io.BytesIO(b'{"version":2}\n'))
    with pytest.raises(ValueError, match="Incomplete"):
        transfer(io.BytesIO(b"x"), io.BytesIO(), 2, 3)
    with pytest.raises(ValueError, match="size"):
        transfer(io.BytesIO(b"x"), io.BytesIO(), 2, 1)


def test_configured_renderer_fails_closed_when_one_probe_fails(monkeypatch):
    monkeypatch.setenv("STUDIO_RENDER_SOCKET", "/test/render.sock")
    monkeypatch.setattr(sandbox_runner.shutil, "which", lambda name: name)
    monkeypatch.setattr(sandbox_runner, "socket_status", lambda: {"python_frame": True, "web_canvas": False})
    status = sandbox_runner.dynamic_renderer_status()
    assert status["execution_boundary"] == "render_socket_v1"
    assert status["python_frame_ready"] is True
    assert status["web_canvas_ready"] is False
    assert status["ready"] is False


def test_compose_default_preserves_known_model_pricing(monkeypatch):
    monkeypatch.setenv("STUDIO_STAGE1_RATES_JSON", "")
    monkeypatch.setenv("STUDIO_STRICT_PRICING", "1")
    assert rate("gpt-5.4-mini") == (0.75, 4.50)
