"""Real built client, authentication, local TTS, playback and downloads with default no-spend."""

import json
import os
import shutil
import socket
import subprocess
import threading
import time
import wave
from pathlib import Path

import pytest
import uvicorn
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from studio.api import create_app
from studio.config import Config
from studio.db import BudgetReservation, Job, bootstrap, create_schema, db
from studio.media.audio import speech_engine


def test_rehearsal_in_browser(tmp_path, monkeypatch):
    web = Path(__file__).resolve().parents[1] / "web"
    if not (speech_engine() and shutil.which("ffmpeg") and shutil.which("node") and shutil.which("ffprobe")
            and (web / "dist/index.html").exists() and (web / "node_modules/@playwright/test").is_dir()):
        pytest.skip("Built UI, Playwright, FFmpeg and local speech engine required")
    monkeypatch.delenv("STUDIO_NO_SPEND", raising=False)
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                    "testsrc2=size=320x180:rate=24:duration=1", "-pix_fmt", "yuv420p",
                    "-c:v", "libx264", str(tmp_path / "timing.mp4")], check=True, timeout=20)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
        conf = Config(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path.as_posix()}/ui.db",
                      public_base_url=origin, permit_http=True, environment_workspace="")
        monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
        monkeypatch.setenv("DATABASE_URL", conf.dsn)
        monkeypatch.setenv("PUBLIC_BASE_URL", origin)
        monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
        monkeypatch.setenv("STUDIO_PROVIDER_WORKSPACE", "")
        create_schema(conf)
        slug = bootstrap(conf, "Rehearsal", "local@example.test", "Local Voice Test 123")
        app = create_app(conf)
        app.mount("/", StaticFiles(directory=web / "dist", html=True))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.1)
            assert server.started
            safe = {k: v for k, v in os.environ.items() if k.upper() in {
                "PATH", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP",
                "SYSTEMROOT", "WINDIR", "PLAYWRIGHT_BROWSERS_PATH", "PROGRAMFILES", "PROGRAMFILES(X86)"}}
            process = subprocess.run(
                ["node", "tests/rehearsal_runner.mjs", origin, slug, str(tmp_path)], cwd=web,
                timeout=100, capture_output=True, text=True, env=safe,
            )
            assert process.returncode == 0, process.stderr[:1800] + process.stderr[-600:]
        finally:
            server.should_exit = True
            thread.join(10)
    with wave.open(str(tmp_path / "voice.wav"), "rb") as audio:
        seconds = audio.getnframes() / audio.getframerate()
        assert audio.getnframes() > 24000 and audio.getframerate() == 48000
    assert (tmp_path / "lines.srt").read_text(encoding="utf8").count("-->") == 2
    assert (tmp_path / "lines.vtt").read_text(encoding="utf8").startswith("WEBVTT\n\n00:00:")
    movie = str(tmp_path / "timing.webm")
    info = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height:packet=pts_time,stream_index",
        "-of", "json", movie], timeout=15))
    assert {s["codec_name"] for s in info["streams"]} == {"vp8", "opus"}
    assert any(s.get("width") == 1280 and s.get("height") == 720 for s in info["streams"])
    for index in (0, 1):
        timestamps = [float(p["pts_time"]) for p in info["packets"] if p["stream_index"] == index]
        assert abs(min(timestamps)) < 0.25
        end = max(timestamps)
        assert abs(seconds - end) < 0.4
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", movie, "-f", "null", "-"], check=True, timeout=20)
    with db(conf) as session:
        for table in (Job, BudgetReservation):
            assert session.scalar(select(func.count()).select_from(table)) == 0
